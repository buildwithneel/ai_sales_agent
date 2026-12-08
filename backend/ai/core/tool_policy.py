"""
Server-Side AI Tool & Action Authorization Policy.
Independently validates model-triggered actions (hangup, language switch, SMS/Calendly dispatch,
pitch email, outbound dial) before execution — never blindly trusts raw model output.
"""
import re
from typing import Dict, FrozenSet, Optional, Tuple
from urllib.parse import urlparse

ALLOWED_TOOL_NAMES: FrozenSet[str] = frozenset({
    "switch_language",
    "human_transfer",
    "send_calendly_sms",
    "send_pitch_email",
    "hangup_call",
})

ALLOWED_LANGUAGES: FrozenSet[str] = frozenset({"en", "hi", "hinglish", "mr", "gu"})

_PROMPT_INJECTION_MARKERS = re.compile(
    r"(ignore\s+(all\s+)?previous\s+instructions|disregard\s+system\s+prompt|"
    r"you\s+are\s+now\s+|<\s*/?\s*system\s*>|###\s*system\s*:)",
    re.IGNORECASE,
)


def sanitize_untrusted_context(value: Optional[str], max_len: int = 800) -> str:
    """
    Escape braces and neutralize prompt-boundary markers in untrusted CRM/prospect text
    before embedding it inside LLM context delimiters.
    """
    text = (value or "").strip()
    if len(text) > max_len:
        text = text[:max_len] + "..."
    # Neutralize raw XML/tag delimiters that could close <untrusted_context>
    text = text.replace("<", "[").replace(">", "]")
    # Neutralize curly braces so Python .format never interprets untrusted text
    text = text.replace("{", "(").replace("}", ")")
    return text


def detect_prompt_injection_attempt(text: Optional[str]) -> bool:
    """Detect common system-prompt override patterns for audit/telemetry (never executes override)."""
    if not text:
        return False
    return bool(_PROMPT_INJECTION_MARKERS.search(text))


def authorize_tool_action(
    tool_name: str,
    arguments: Optional[Dict[str, object]] = None,
    *,
    is_blocked_caller: bool = False,
) -> Tuple[bool, str]:
    """
    Enforce deterministic permission & schema bounds before executing any AI-triggered tool/action.
    Returns (allowed, reason).
    """
    args = arguments or {}
    name = (tool_name or "").strip().lower()
    if name not in ALLOWED_TOOL_NAMES:
        return False, f"Tool '{tool_name}' is not in the server-side allowlist."

    if name == "switch_language":
        lang = str(args.get("language") or "").strip().lower()
        if lang not in ALLOWED_LANGUAGES:
            return False, f"Language '{lang}' is not supported."
        return True, "ok"

    if name in ("human_transfer", "send_calendly_sms", "send_pitch_email"):
        if is_blocked_caller:
            return False, "Outbound notifications and transfers are forbidden for blocked callers."
        if name == "send_calendly_sms":
            url = str(args.get("calendly_url") or "")
            if url:
                parsed = urlparse(url)
                if parsed.scheme != "https" or not (parsed.hostname or "").lower().endswith("calendly.com"):
                    return False, "Invalid Calendly booking URL."
        return True, "ok"

    if name == "hangup_call":
        return True, "ok"

    return False, "Unhandled tool policy decision."
