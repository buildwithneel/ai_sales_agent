"""
Groq LoRA Adapter Provider Implementation.

Wraps GroqProvider (with multi-key APIKeyRotator) to execute inference using a
registered LoRA adapter directory:
- Uses `groq_deployed_model_id` when a BYOA LoRA adapter ZIP has been deployed to Groq Cloud.
- Applies distilled domain instructions & validated few-shot exemplars from
  `adapter_profile.json` on top of the canonical Groq base model for immediate LPU inference.
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Type, TypeVar

from pydantic import BaseModel

from ai.core.providers.groq import GroqProvider

T = TypeVar("T", bound=BaseModel)


class GroqAdapterProvider(GroqProvider):
    """Groq Cloud provider augmented with a registered AI-11 LoRA adapter."""

    def __init__(
        self,
        adapter_path: str | Path,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        timeout: Optional[float] = None,
        api_key: Optional[str] = None,
        api_keys: Optional[Any] = None,
        base_url: Optional[str] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ):
        self.adapter_path = Path(adapter_path)
        self.manifest: Dict[str, Any] = self._load_json(self.adapter_path / "adapter_manifest.json")
        self.lora_config: Dict[str, Any] = self._load_json(self.adapter_path / "adapter_config.json")
        self.profile: Dict[str, Any] = self._load_json(self.adapter_path / "adapter_profile.json")

        resolved_model = (
            model
            or self.manifest.get("groq_deployed_model_id")
            or self.lora_config.get("base_model_name_or_path")
            or self.manifest.get("base_model")
            or None
        )
        super().__init__(
            model=resolved_model,
            temperature=temperature,
            timeout=timeout,
            api_key=api_key,
            api_keys=api_keys,
            base_url=base_url,
            max_tokens=max_tokens,
            **kwargs,
        )

    @property
    def provider_name(self) -> str:
        return "groq_lora"

    @staticmethod
    def _load_json(path: Path) -> Dict[str, Any]:
        if not path.exists():
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _select_task_guidance(self, prompt: str, system_prompt: str) -> str:
        """Build distilled domain adaptation suffix matched to the request."""
        if not self.profile:
            return ""

        parts: List[str] = []
        domain_rules = self.profile.get("domain_rules") or []
        if domain_rules:
            parts.append("Fine-Tuned Domain Rules:\n- " + "\n- ".join(str(r) for r in domain_rules[:6]))

        # Match relevant distilled task exemplars by task name or keywords
        combined = f"{system_prompt}\n{prompt}".lower()
        task_profiles = self.profile.get("task_profiles") or {}
        matched_examples: List[Dict[str, Any]] = []
        for task_name, t_data in task_profiles.items():
            if task_name.replace("_", " ") in combined or task_name in combined:
                matched_examples.extend((t_data.get("exemplars") or [])[:2])

        if not matched_examples:
            for t_data in list(task_profiles.values())[:2]:
                matched_examples.extend((t_data.get("exemplars") or [])[:1])

        if matched_examples:
            ex_lines: List[str] = ["Calibrated Reference Exemplars:"]
            for idx, ex in enumerate(matched_examples[:2], start=1):
                inp_snip = json.dumps(ex.get("input", {}), ensure_ascii=False)[:260]
                out_snip = json.dumps(ex.get("output", {}), ensure_ascii=False)[:360]
                ex_lines.append(f"Example {idx} Input: {inp_snip}\nExample {idx} Output: {out_snip}")
            parts.append("\n".join(ex_lines))

        return "\n\n".join(parts)

    def _augment_system_prompt(self, prompt: str, system_prompt: str = "") -> str:
        guidance = self._select_task_guidance(prompt, system_prompt)
        if not guidance:
            return system_prompt
        if system_prompt:
            return f"{system_prompt}\n\n{guidance}"
        return guidance

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        augmented_sys = self._augment_system_prompt(prompt, system_prompt)
        return super().generate(
            prompt=prompt,
            system_prompt=augmented_sys,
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
        augmented_sys = self._augment_system_prompt(prompt, system_prompt)
        return super().generate_stream(
            prompt=prompt,
            system_prompt=augmented_sys,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    def generate_structured(
        self,
        prompt: str,
        schema: Type[T],
        system_prompt: str = "",
        messages: Optional[List[Dict[str, str]]] = None,
        temperature: Optional[float] = None,
        **kwargs: Any,
    ) -> T:
        augmented_sys = self._augment_system_prompt(prompt, system_prompt)
        return super().generate_structured(
            prompt=prompt,
            schema=schema,
            system_prompt=augmented_sys,
            messages=messages,
            temperature=temperature,
            **kwargs,
        )
