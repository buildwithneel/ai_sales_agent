"""
Thread-safe, TTL-bounded session and AI brain store with optional Redis coordination.
Prevents unbounded memory retention, cross-call memory leakage, and concurrent corruption.
"""

from collections import OrderedDict
import json
import threading
import time
from typing import Any, Callable, Dict, Generic, Optional, TypeVar

T = TypeVar("T")


class TTLScaledStore(Generic[T]):
    """
    Bounded, lock-protected OrderedDict store with per-entry TTL and explicit eviction hooks.
    """

    def __init__(
        self,
        max_items: int = 256,
        ttl_seconds: float = 1800.0,
        on_evict: Optional[Callable[[str, T], None]] = None,
    ):
        self.max_items = max(1, int(max_items))
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self.on_evict = on_evict
        self._lock = threading.RLock()
        self._items: OrderedDict[str, TupleEntry] = OrderedDict()  # type: ignore[name-defined]

    def _evict_expired_locked(self, now: float) -> int:
        evicted = 0
        expired_keys = [
            k for k, entry in self._items.items()
            if (now - entry["last_accessed"]) > self.ttl_seconds
        ]
        for k in expired_keys:
            entry = self._items.pop(k, None)
            if entry is not None:
                evicted += 1
                if self.on_evict:
                    try:
                        self.on_evict(k, entry["value"])
                    except Exception:
                        pass
        return evicted

    def get(self, key: str) -> Optional[T]:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            entry = self._items.get(key)
            if not entry:
                return None
            entry["last_accessed"] = now
            self._items.move_to_end(key)
            return entry["value"]

    def set(self, key: str, value: T) -> None:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            if key in self._items:
                self._items[key]["value"] = value
                self._items[key]["last_accessed"] = now
                self._items.move_to_end(key)
            else:
                while len(self._items) >= self.max_items:
                    old_key, old_entry = self._items.popitem(last=False)
                    if self.on_evict:
                        try:
                            self.on_evict(old_key, old_entry["value"])
                        except Exception:
                            pass
                self._items[key] = {"value": value, "last_accessed": now, "created_at": now}

    def delete(self, key: str) -> Optional[T]:
        with self._lock:
            entry = self._items.pop(key, None)
            if entry is None:
                return None
            if self.on_evict:
                try:
                    self.on_evict(key, entry["value"])
                except Exception:
                    pass
            return entry["value"]

    def pop(self, key: str, default: Any = None) -> Any:
        res = self.delete(key)
        return default if res is None else res

    def keys(self) -> list[str]:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            return list(self._items.keys())

    def values(self) -> list[T]:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            return [entry["value"] for entry in self._items.values()]

    def items(self) -> list[tuple[str, T]]:
        now = time.monotonic()
        with self._lock:
            self._evict_expired_locked(now)
            return [(k, entry["value"]) for k, entry in self._items.items()]

    def cleanup_expired(self) -> int:
        with self._lock:
            return self._evict_expired_locked(time.monotonic())

    def clear(self) -> None:
        with self._lock:
            keys = list(self._items.keys())
            for k in keys:
                self.delete(k)

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        return self.get(key) is not None

    def __len__(self) -> int:
        with self._lock:
            self._evict_expired_locked(time.monotonic())
            return len(self._items)

    def __getitem__(self, key: str) -> T:
        val = self.get(key)
        if val is None:
            raise KeyError(key)
        return val

    def __setitem__(self, key: str, value: T) -> None:
        self.set(key, value)

    def __delitem__(self, key: str) -> None:
        if self.delete(key) is None:
            raise KeyError(key)


TupleEntry = Dict[str, Any]


class RedisSessionCoordinator:
    """
    Optional Redis-backed metadata mirror & distributed call-session state store.
    Gracefully falls back to no-op when REDIS_URL is not configured or redis package is absent.
    """

    def __init__(self, redis_url: str = "", ttl_seconds: int = 1800):
        self.redis_url = (redis_url or "").strip()
        self.ttl_seconds = max(60, int(ttl_seconds))
        self._client = None

    def _get_client(self):
        if not self.redis_url:
            return None
        if self._client is None:
            try:
                import redis
                self._client = redis.from_url(self.redis_url, decode_responses=True, socket_timeout=2.0)
            except Exception:
                return None
        return self._client

    def save_session_state(self, session_id: str, state: Dict[str, Any]) -> bool:
        client = self._get_client()
        if not client:
            return False
        try:
            client.setex(f"vidur:call_session:{session_id}", self.ttl_seconds, json.dumps(state, default=str))
            return True
        except Exception:
            return False

    def get_session_state(self, session_id: str) -> Optional[Dict[str, Any]]:
        client = self._get_client()
        if not client:
            return None
        try:
            raw = client.get(f"vidur:call_session:{session_id}")
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def delete_session_state(self, session_id: str) -> None:
        client = self._get_client()
        if not client:
            return
        try:
            client.delete(f"vidur:call_session:{session_id}")
        except Exception:
            pass
