"""
Groq Cloud AI Provider Implementation.

Encapsulates all interaction with Groq's ultra-low-latency OpenAI-compatible inference API
(https://api.groq.com/openai/v1). Provides synchronous, asynchronous, streaming, and
structured JSON Pydantic output generation.
"""

import os
import json
import asyncio
from typing import Type, TypeVar, Generator, Optional, List, Any, Dict, Sequence
from pydantic import BaseModel

from ai.core.providers.base import BaseAIProvider
from ai.core.key_rotator import APIKeyRotator, parse_api_keys
from ai.core.structured_output import StructuredOutputValidator
import config

T = TypeVar("T", bound=BaseModel)


class GroqProviderError(RuntimeError):
    """Exception raised when a Groq API call fails or is misconfigured."""
    pass


class GroqProvider(BaseAIProvider):
    """AI Provider for Groq Cloud Inference API."""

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
            or getattr(config, "GROQ_MODEL", None)
            or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        )
        temp = (
            temperature
            if temperature is not None
            else getattr(config, "GROQ_TEMPERATURE", getattr(config, "AI_TEMPERATURE", 0.5))
        )
        t_out = timeout if timeout is not None else getattr(config, "AI_TIMEOUT", 60.0)

        super().__init__(
            model=model_name,
            temperature=temp,
            timeout=t_out,
            **kwargs,
        )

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
                env_var_names=("GROQ_API_KEYS", "GROQ_API_KEY"),
                numbered_prefixes=("GROQ_API_KEY",),
            )
            if not resolved_keys:
                cfg_key = (getattr(config, "GROQ_API_KEY", "") or "").strip()
                resolved_keys = parse_api_keys(explicit_keys=cfg_key)

        self._rotator = APIKeyRotator(resolved_keys)
        self.api_key = resolved_keys[0] if resolved_keys else ""
        self.base_url = (
            base_url
            or getattr(config, "GROQ_BASE_URL", None)
            or os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        ).strip()
        self.default_max_tokens = (
            max_tokens
            if max_tokens is not None
            else getattr(config, "GROQ_MAX_TOKENS", 2048)
        )
        self._client = None
        self._clients: Dict[str, Any] = {}

    @property
    def provider_name(self) -> str:
        return "groq"

    @property
    def key_count(self) -> int:
        return self._rotator.count

    def _build_client_for_key(self, key: str):
        """Instantiate or retrieve cached Groq/OpenAI-compatible client for a specific API key."""
        if key in self._clients:
            return self._clients[key]

        try:
            from groq import Groq
            groq_sdk_base_url = self.base_url.rstrip("/")
            if groq_sdk_base_url.endswith("/openai/v1"):
                groq_sdk_base_url = groq_sdk_base_url[: -len("/openai/v1")]
            client = Groq(api_key=key, base_url=groq_sdk_base_url, timeout=self.timeout)
            self._clients[key] = client
            return client
        except ImportError:
            pass

        try:
            from openai import OpenAI
            client = OpenAI(
                api_key=key,
                base_url=self.base_url,
                timeout=self.timeout,
            )
            self._clients[key] = client
            return client
        except ImportError as exc:
            raise GroqProviderError(
                "Neither 'groq' nor 'openai' Python package is installed. Run 'pip install groq' or 'pip install openai'."
            ) from exc
        except Exception as exc:
            raise GroqProviderError(f"Failed to initialize Groq client: {exc}") from exc

    def _get_client(self):
        """Lazy-instantiate Groq or OpenAI-compatible client (supports single-client test injection)."""
        if self._client is not None:
            return self._client

        key = self._rotator.next_key()
        if not key:
            raise GroqProviderError(
                "GROQ_API_KEY is not set. Add one or more valid Groq API keys (gsk_...) in backend/.env."
            )
        return self._build_client_for_key(key)

    def _iter_clients(self) -> List[tuple[str, Any]]:
        """Yield (api_key, client) pairs in round-robin failover order."""
        if self._client is not None:
            return [(self.api_key or "injected", self._client)]
        keys = self._rotator.iter_keys()
        if not keys:
            raise GroqProviderError(
                "GROQ_API_KEY is not set. Add one or more valid Groq API keys (gsk_...) in backend/.env."
            )
        return [(k, self._build_client_for_key(k)) for k in keys]

    def _classify_and_cooldown(self, key: str, exc: Exception) -> bool:
        """Record cooldown on key and return True if the request should retry on the next key."""
        err_str = str(exc).lower()
        status_code = getattr(exc, "status_code", None)
        if status_code == 429 or "rate_limit" in err_str or "rate limit" in err_str:
            self._rotator.mark_rate_limited(key)
            return True
        if status_code in (401, 403) or "invalid_api_key" in err_str or "invalid api key" in err_str or "quota" in err_str:
            self._rotator.mark_invalid(key)
            return True
        if status_code is not None and status_code >= 500:
            self._rotator.mark_rate_limited(key, retry_after=15.0)
            return True
        return False

    @staticmethod
    def _build_messages(
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
    ) -> List[Dict[str, str]]:
        msgs: List[Dict[str, str]] = []
        if system_prompt:
            msgs.append({"role": "system", "content": system_prompt})
        if messages:
            msgs.extend(messages)
        if prompt:
            msgs.append({"role": "user", "content": prompt})
        return msgs

    def _handle_groq_exception(self, exc: Exception, action: str = "generation") -> GroqProviderError:
        err_str = str(exc)
        lower = err_str.lower()
        status_code = getattr(exc, "status_code", None)

        if status_code == 401 or "invalid_api_key" in lower or "invalid api key" in lower:
            return GroqProviderError(
                f"Groq authentication failed (invalid GROQ_API_KEY). Original error: {exc}"
            )
        if status_code == 429 or "rate_limit" in lower or "rate limit" in lower:
            return GroqProviderError(
                f"Groq rate limit exceeded for model '{self.model}' during {action}. Original error: {exc}"
            )
        if status_code == 404 or "model_not_found" in lower:
            return GroqProviderError(
                f"Groq model '{self.model}' not found or unavailable. Verify GROQ_MODEL in backend/.env. Original error: {exc}"
            )
        if "timed out" in lower or "timeout" in lower:
            return GroqProviderError(
                f"Groq {action} timed out after {self.timeout}s with model '{self.model}'. Original error: {exc}"
            )
        return GroqProviderError(f"Groq {action} failed with model '{self.model}': {exc}")

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        """Generate text response synchronously via Groq Chat Completions with key rotation."""
        client_pairs = self._iter_clients()
        msgs = self._build_messages(prompt, system_prompt, messages)
        temp = temperature if temperature is not None else self.temperature
        tokens = max_tokens or self.default_max_tokens

        call_kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "temperature": temp,
            "max_tokens": tokens,
        }
        if "gpt-oss" in (self.model or "").lower():
            call_kwargs["reasoning_effort"] = kwargs.get("reasoning_effort", "low")
        if "response_format" in kwargs and kwargs["response_format"] is not None:
            call_kwargs["response_format"] = kwargs["response_format"]

        last_exc: Optional[Exception] = None
        for idx, (key, client) in enumerate(client_pairs):
            try:
                res = client.chat.completions.create(**call_kwargs)
                if getattr(res, "choices", None):
                    content = getattr(res.choices[0].message, "content", None)
                    if content:
                        return content.strip()
                return ""
            except Exception as exc:
                last_exc = exc
                if isinstance(exc, GroqProviderError):
                    raise
                if idx < len(client_pairs) - 1 and self._classify_and_cooldown(key, exc):
                    continue
                raise self._handle_groq_exception(exc, action="generation") from exc

        raise self._handle_groq_exception(last_exc or RuntimeError("No Groq keys available"), action="generation")

    async def generate_async(
        self,
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        """Generate text response asynchronously via thread offload."""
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
        """Stream text response tokens synchronously from Groq Chat Completions with key rotation."""
        client_pairs = self._iter_clients()
        msgs = self._build_messages(prompt, system_prompt, messages)
        temp = temperature if temperature is not None else self.temperature
        tokens = max_tokens or self.default_max_tokens

        stream_kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "temperature": temp,
            "max_tokens": tokens,
            "stream": True,
        }
        if "gpt-oss" in (self.model or "").lower():
            stream_kwargs["reasoning_effort"] = kwargs.get("reasoning_effort", "low")

        last_exc: Optional[Exception] = None
        for idx, (key, client) in enumerate(client_pairs):
            yielded_any = False
            try:
                stream = client.chat.completions.create(**stream_kwargs)
                for chunk in stream:
                    if getattr(chunk, "choices", None):
                        delta = chunk.choices[0].delta
                        content = getattr(delta, "content", None)
                        if content:
                            yielded_any = True
                            yield content
                return
            except Exception as exc:
                last_exc = exc
                if isinstance(exc, GroqProviderError):
                    raise
                if not yielded_any and idx < len(client_pairs) - 1 and self._classify_and_cooldown(key, exc):
                    continue
                raise self._handle_groq_exception(exc, action="streaming") from exc

        raise self._handle_groq_exception(last_exc or RuntimeError("No Groq keys available"), action="streaming")

    def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        **kwargs: Any,
    ) -> T:
        """Generate structured JSON validated against a Pydantic schema."""
        from ai.core.structured_output import StructuredOutputValidationError

        try:
            skeleton_dict = StructuredOutputValidator.generate_schema_skeleton(schema)
            skeleton_json = json.dumps(skeleton_dict, indent=2)
        except Exception:
            skeleton_json = "{}"

        augmented_system = system_prompt or ""
        augmented_system += (
            "\n\nCRITICAL INSTRUCTION: You MUST return a valid JSON object matching this schema structure:\n"
            f"{skeleton_json}\n"
            "Do NOT return an empty object {}. Populate all relevant fields based on the supplied context. "
            "Output raw JSON only without markdown codeblocks or conversational text."
        )

        # Prefer native json_schema when available, then json_object, then unconstrained fallback
        attempts: List[Optional[Dict[str, Any]]] = []
        try:
            attempts.append({
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                },
            })
        except Exception:
            pass
        attempts.extend([{"type": "json_object"}, None])

        last_err: Optional[Exception] = None
        for idx, resp_fmt in enumerate(attempts):
            try:
                raw_content = self.generate(
                    prompt=prompt,
                    system_prompt=augmented_system,
                    messages=messages,
                    temperature=temperature,
                    response_format=resp_fmt,
                    **kwargs,
                )
            except GroqProviderError as exc:
                err_lower = str(exc).lower()
                if idx < len(attempts) - 1 and (
                    "json" in err_lower or "response_format" in err_lower or "schema" in err_lower
                ):
                    last_err = exc
                    continue
                raise

            if not raw_content or raw_content.strip() == "{}":
                last_err = StructuredOutputValidationError(
                    "Received empty JSON object from Groq model", raw_content or "", schema
                )
                continue

            try:
                return StructuredOutputValidator.validate_and_parse(raw_content, schema)
            except StructuredOutputValidationError as val_err:
                last_err = val_err
                if idx < len(attempts) - 1:
                    continue
                raise

        if last_err is not None:
            raise last_err
        raise StructuredOutputValidationError("Structured generation produced no output", "", schema)

    async def generate_structured_async(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        **kwargs: Any,
    ) -> T:
        """Generate structured Pydantic response asynchronously."""
        return await asyncio.to_thread(
            self.generate_structured,
            prompt,
            schema,
            system_prompt=system_prompt,
            messages=messages,
            temperature=temperature,
            **kwargs,
        )
