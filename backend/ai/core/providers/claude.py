"""
Anthropic Claude AI Provider Implementation with Multi-API-Key Rotation.

Uses Anthropic's Messages REST API over httpx (zero extra SDK dependency required)
and supports synchronous, asynchronous, streaming (SSE), and structured JSON Pydantic outputs.
"""

import os
import json
import asyncio
from typing import Type, TypeVar, Generator, Optional, List, Any, Dict, Sequence
from pydantic import BaseModel

from ai.core.providers.base import BaseAIProvider
from ai.core.key_rotator import APIKeyRotator, parse_api_keys
from ai.core.structured_output import StructuredOutputValidator, StructuredOutputValidationError
import config

T = TypeVar("T", bound=BaseModel)


class ClaudeProviderError(RuntimeError):
    """Exception raised when an Anthropic Claude API call fails or is misconfigured."""
    pass


class ClaudeProvider(BaseAIProvider):
    """AI Provider for Anthropic Claude Messages API with automatic multi-key rotation."""

    ANTHROPIC_VERSION = "2023-06-01"

    def __init__(
        self,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
        api_key: Optional[str] = None,
        api_keys: Optional[Sequence[str] | str] = None,
        base_url: Optional[str] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ):
        model_name = (
            model
            or getattr(config, "CLAUDE_MODEL", None)
            or os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")
        )
        temp = (
            temperature
            if temperature is not None
            else getattr(config, "CLAUDE_TEMPERATURE", getattr(config, "AI_TEMPERATURE", 0.5))
        )
        t_out = timeout if timeout is not None else getattr(config, "AI_TIMEOUT", 60.0)

        super().__init__(
            model=model_name,
            temperature=temp,
            timeout=t_out,
            **kwargs,
        )

        # Support single key or multiple keys across CLAUDE_* / ANTHROPIC_* env vars
        explicit: List[str] = []
        if api_keys is not None:
            if isinstance(api_keys, str):
                explicit.append(api_keys)
            else:
                explicit.extend(str(k) for k in api_keys)
        if api_key is not None:
            explicit.append(api_key)

        if explicit:
            resolved_keys = parse_api_keys(explicit_keys=explicit)
        else:
            resolved_keys = parse_api_keys(
                env_var_names=(
                    "CLAUDE_API_KEYS",
                    "ANTHROPIC_API_KEYS",
                    "CLAUDE_API_KEY",
                    "ANTHROPIC_API_KEY",
                ),
                numbered_prefixes=("CLAUDE_API_KEY", "ANTHROPIC_API_KEY"),
            )

        self._rotator = APIKeyRotator(resolved_keys)
        self.api_key = resolved_keys[0] if resolved_keys else ""
        self.base_url = (
            base_url
            or getattr(config, "CLAUDE_BASE_URL", None)
            or os.getenv("CLAUDE_BASE_URL", "https://api.anthropic.com/v1")
        ).strip().rstrip("/")
        self.default_max_tokens = (
            max_tokens
            if max_tokens is not None
            else getattr(config, "CLAUDE_MAX_TOKENS", 2048)
        )

    @property
    def provider_name(self) -> str:
        return "claude"

    @property
    def key_count(self) -> int:
        return self._rotator.count

    @staticmethod
    def _format_anthropic_payload(
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
    ) -> tuple[str, List[Dict[str, str]]]:
        """Convert OpenAI-style messages + prompt into Anthropic system string and alternating user/assistant turns."""
        system_parts: List[str] = []
        if system_prompt and system_prompt.strip():
            system_parts.append(system_prompt.strip())

        raw_turns: List[Dict[str, str]] = []
        if messages:
            for msg in messages:
                role = (msg.get("role") or "user").strip().lower()
                content = (msg.get("content") or "").strip()
                if not content:
                    continue
                if role == "system":
                    system_parts.append(content)
                elif role in ("assistant", "agent"):
                    raw_turns.append({"role": "assistant", "content": content})
                else:
                    raw_turns.append({"role": "user", "content": content})

        if prompt and prompt.strip():
            raw_turns.append({"role": "user", "content": prompt.strip()})

        # Merge consecutive same-role messages (Anthropic requires alternating user/assistant)
        merged: List[Dict[str, str]] = []
        for turn in raw_turns:
            if merged and merged[-1]["role"] == turn["role"]:
                merged[-1]["content"] += f"\n\n{turn['content']}"
            else:
                merged.append(turn)

        if not merged:
            merged.append({"role": "user", "content": "Hello"})
        elif merged[0]["role"] == "assistant":
            merged.insert(0, {"role": "user", "content": "Continue the conversation."})

        return "\n\n".join(system_parts), merged

    def _headers(self, key: str) -> Dict[str, str]:
        return {
            "x-api-key": key,
            "anthropic-version": self.ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    def _classify_and_cooldown(self, key: str, status_code: Optional[int], err_text: str) -> bool:
        """
        Record cooldown on key and return True if the request should be retried on another key.
        """
        lower = (err_text or "").lower()
        if status_code in (429, 529) or "rate_limit" in lower or "overloaded" in lower:
            self._rotator.mark_rate_limited(key)
            return True
        if status_code in (401, 403) or "authentication_error" in lower or "invalid x-api-key" in lower or "credit" in lower:
            self._rotator.mark_invalid(key)
            return True
        if status_code is not None and status_code >= 500:
            self._rotator.mark_rate_limited(key, retry_after=15.0)
            return True
        return False

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        keys = self._rotator.iter_keys()
        if not keys:
            raise ClaudeProviderError(
                "CLAUDE_API_KEY / ANTHROPIC_API_KEY is not set. Add one or more keys in backend/.env."
            )

        import httpx

        system_text, chat_msgs = self._format_anthropic_payload(prompt, system_prompt, messages)
        temp = temperature if temperature is not None else self.temperature
        tokens = max_tokens or self.default_max_tokens

        payload: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": int(tokens),
            "temperature": float(temp),
            "messages": chat_msgs,
        }
        if system_text:
            payload["system"] = system_text

        last_error: Optional[Exception] = None
        for key in keys:
            try:
                res = httpx.post(
                    f"{self.base_url}/messages",
                    headers=self._headers(key),
                    json=payload,
                    timeout=self.timeout,
                )
                if res.status_code >= 400:
                    should_retry = self._classify_and_cooldown(key, res.status_code, res.text)
                    last_error = ClaudeProviderError(
                        f"Claude API HTTP {res.status_code} ({self.model}): {res.text}"
                    )
                    if should_retry:
                        continue
                    raise last_error

                data = res.json()
                blocks = data.get("content") or []
                texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
                return "".join(texts).strip()
            except ClaudeProviderError:
                raise
            except Exception as exc:
                last_error = ClaudeProviderError(f"Claude generation error ({self.model}): {exc}")
                self._rotator.mark_rate_limited(key, retry_after=10.0)
                continue

        raise last_error or ClaudeProviderError("All configured Claude API keys failed.")

    async def generate_async(
        self,
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        return await asyncio.to_thread(
            self.generate,
            prompt,
            system_prompt=system_prompt,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    def generate_stream(
        self,
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> Generator[str, None, None]:
        keys = self._rotator.iter_keys()
        if not keys:
            raise ClaudeProviderError(
                "CLAUDE_API_KEY / ANTHROPIC_API_KEY is not set. Add one or more keys in backend/.env."
            )

        import httpx

        system_text, chat_msgs = self._format_anthropic_payload(prompt, system_prompt, messages)
        temp = temperature if temperature is not None else self.temperature
        tokens = max_tokens or self.default_max_tokens

        payload: Dict[str, Any] = {
            "model": self.model,
            "max_tokens": int(tokens),
            "temperature": float(temp),
            "messages": chat_msgs,
            "stream": True,
        }
        if system_text:
            payload["system"] = system_text

        last_error: Optional[Exception] = None
        for key in keys:
            yielded_any = False
            try:
                with httpx.stream(
                    "POST",
                    f"{self.base_url}/messages",
                    headers=self._headers(key),
                    json=payload,
                    timeout=self.timeout,
                ) as res:
                    if res.status_code >= 400:
                        err_body = res.read().decode("utf-8", errors="ignore")
                        should_retry = self._classify_and_cooldown(key, res.status_code, err_body)
                        last_error = ClaudeProviderError(
                            f"Claude stream HTTP {res.status_code} ({self.model}): {err_body}"
                        )
                        if should_retry:
                            continue
                        raise last_error

                    for line in res.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        raw_json = line[5:].strip()
                        if not raw_json or raw_json == "[DONE]":
                            continue
                        try:
                            event = json.loads(raw_json)
                        except json.JSONDecodeError:
                            continue
                        if event.get("type") == "content_block_delta":
                            delta = event.get("delta") or {}
                            if delta.get("type") == "text_delta":
                                text = delta.get("text")
                                if text:
                                    yielded_any = True
                                    yield text
                    return
            except ClaudeProviderError:
                raise
            except Exception as exc:
                last_error = ClaudeProviderError(f"Claude streaming error ({self.model}): {exc}")
                if yielded_any:
                    raise last_error from exc
                self._rotator.mark_rate_limited(key, retry_after=10.0)
                continue

        raise last_error or ClaudeProviderError("All configured Claude API keys failed during streaming.")

    def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        **kwargs: Any,
    ) -> T:
        try:
            skeleton_dict = StructuredOutputValidator.generate_schema_skeleton(schema)
            skeleton_json = json.dumps(skeleton_dict, indent=2)
        except Exception:
            skeleton_json = "{}"

        augmented_system = (system_prompt or "").strip()
        augmented_system += (
            "\n\nCRITICAL INSTRUCTION: Return ONLY a valid JSON object matching this schema structure:\n"
            f"{skeleton_json}\n"
            "Do NOT return an empty object {}. Populate all relevant fields based on the supplied context. "
            "Output raw JSON only without markdown codeblocks or conversational text."
        )

        last_err: Optional[Exception] = None
        for _ in range(2):
            raw_content = self.generate(
                prompt=prompt,
                system_prompt=augmented_system,
                messages=messages,
                temperature=temperature,
                **kwargs,
            )
            if not raw_content or raw_content.strip() == "{}":
                last_err = StructuredOutputValidationError(
                    "Received empty JSON object from Claude model", raw_content or "", schema
                )
                continue
            try:
                return StructuredOutputValidator.validate_and_parse(raw_content, schema)
            except StructuredOutputValidationError as val_err:
                last_err = val_err
                continue

        raise last_err or StructuredOutputValidationError("Structured generation produced no output", "", schema)

    async def generate_structured_async(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        **kwargs: Any,
    ) -> T:
        return await asyncio.to_thread(
            self.generate_structured,
            prompt,
            schema,
            system_prompt=system_prompt,
            messages=messages,
            temperature=temperature,
            **kwargs,
        )
