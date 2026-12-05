"""
Thread-Safe Multi-API-Key Rotator for Cloud AI Providers (Groq, Claude/Anthropic, etc.).

Supports:
- Comma/newline/semicolon-separated keys in env vars (e.g. GROQ_API_KEYS, CLAUDE_API_KEYS)
- Single key env vars (e.g. GROQ_API_KEY, ANTHROPIC_API_KEY)
- Numbered env vars (e.g. GROQ_API_KEY_1..N, CLAUDE_API_KEY_1..N)
- Round-robin load distribution across healthy keys
- Automatic cooldown and instant failover on 429 rate limits, 401/403 auth errors, or 5xx outages
"""

import os
import re
import time
import threading
from typing import Dict, Iterable, List, Optional, Sequence

_PLACEHOLDER_PREFIXES = (
    "your_",
    "replace_",
    "sk-ant-xxx",
    "gsk_xxx",
)
_PLACEHOLDER_EXACT = {
    "none",
    "null",
    "undefined",
    "changeme",
    "placeholder",
    "your_groq_api_key_here",
    "your_claude_api_key_here",
    "your_anthropic_api_key_here",
    "your_api_key_here",
}


def is_valid_api_key(key: Optional[str]) -> bool:
    """Return True when a key string is non-empty and not an obvious placeholder."""
    if not key or not isinstance(key, str):
        return False
    clean = key.strip()
    if not clean:
        return False
    lower = clean.lower()
    if lower in _PLACEHOLDER_EXACT:
        return False
    if any(lower.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
        return False
    if set(lower) <= {"x", "*", "."}:
        return False
    return True


def parse_api_keys(
    explicit_keys: Optional[Sequence[str] | str] = None,
    env_var_names: Sequence[str] = (),
    numbered_prefixes: Sequence[str] = (),
    max_numbered: int = 20,
) -> List[str]:
    """
    Collect and deduplicate API keys from explicit inputs and environment variables.
    Preserves order while removing empty/placeholder values.
    """
    raw_candidates: List[str] = []

    def _split_and_add(val: Optional[str]):
        if not val or not isinstance(val, str):
            return
        for part in re.split(r"[,;\n\r]+", val):
            cleaned = part.strip()
            if cleaned:
                raw_candidates.append(cleaned)

    if explicit_keys is not None:
        if isinstance(explicit_keys, str):
            _split_and_add(explicit_keys)
        elif isinstance(explicit_keys, Iterable):
            for item in explicit_keys:
                _split_and_add(str(item))

    for var in env_var_names:
        _split_and_add(os.getenv(var, ""))

    for prefix in numbered_prefixes:
        base_prefix = prefix.rstrip("_")
        for idx in range(1, max_numbered + 1):
            _split_and_add(os.getenv(f"{base_prefix}_{idx}", ""))

    seen = set()
    valid_keys: List[str] = []
    for k in raw_candidates:
        if is_valid_api_key(k) and k not in seen:
            seen.add(k)
            valid_keys.append(k)
    return valid_keys


class APIKeyRotator:
    """Thread-safe round-robin API key rotator with per-key health cooldowns."""

    def __init__(
        self,
        keys: Optional[Sequence[str]] = None,
        cooldown_seconds: float = 60.0,
        invalid_cooldown_seconds: float = 3600.0,
    ):
        self._keys: List[str] = [k.strip() for k in (keys or []) if is_valid_api_key(k)]
        self._cooldown_seconds = float(cooldown_seconds)
        self._invalid_cooldown_seconds = float(invalid_cooldown_seconds)
        self._cooldowns: Dict[str, float] = {}
        self._cursor: int = 0
        self._lock = threading.Lock()

    @property
    def has_keys(self) -> bool:
        return bool(self._keys)

    @property
    def count(self) -> int:
        return len(self._keys)

    @property
    def keys(self) -> List[str]:
        return list(self._keys)

    def next_key(self) -> Optional[str]:
        """Return the next healthy key in round-robin order (or soonest-recovering key if all cooled down)."""
        ordered = self.iter_keys()
        return ordered[0] if ordered else None

    def iter_keys(self) -> List[str]:
        """
        Return all configured keys ordered for failover:
        1. Healthy keys starting at current round-robin cursor (and advances cursor by 1)
        2. Cooled-down keys ordered by earliest cooldown expiration
        """
        with self._lock:
            n = len(self._keys)
            if n == 0:
                return []

            now = time.monotonic()
            start = self._cursor % n
            self._cursor = (self._cursor + 1) % n

            rotated = self._keys[start:] + self._keys[:start]
            healthy: List[str] = []
            cooling: List[tuple[float, str]] = []

            for k in rotated:
                until = self._cooldowns.get(k, 0.0)
                if until <= now:
                    self._cooldowns.pop(k, None)
                    healthy.append(k)
                else:
                    cooling.append((until, k))

            cooling.sort(key=lambda item: item[0])
            return healthy + [k for _, k in cooling]

    def mark_rate_limited(self, key: str, retry_after: Optional[float] = None) -> None:
        """Temporarily cool down a key after HTTP 429 / rate limit."""
        delay = float(retry_after) if retry_after is not None and retry_after > 0 else self._cooldown_seconds
        with self._lock:
            self._cooldowns[key] = max(self._cooldowns.get(key, 0.0), time.monotonic() + delay)

    def mark_invalid(self, key: str) -> None:
        """Cool down an invalid/revoked/quota-depleted key for an extended window."""
        with self._lock:
            self._cooldowns[key] = time.monotonic() + self._invalid_cooldown_seconds

    def reset_health(self) -> None:
        """Clear all key cooldowns."""
        with self._lock:
            self._cooldowns.clear()
