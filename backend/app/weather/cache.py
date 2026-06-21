"""TTL cache for the weather provider (issue 09).

Weather changes on a 15-minute timescale, not a per-request one.
Caching the provider's return value by (rounded lat, rounded lon)
costs O(1) memory per user, eliminates redundant outbound HTTP,
and protects the third-party provider from being hammered.

The cache is intentionally a tiny in-process dict — no Redis, no
TTLCache library. The process-scope means a multi-worker deployment
will have N independent caches, which is fine for an MVP (a few
workers, weather changes slowly, worst case we miss the cache and
hit the provider). The orchestrator treats a cache miss and a
provider failure identically: both surface as "no auto band, fall
back to the user's manual pick".

`get` returns `(value, hit)` so the caller can distinguish
"cached as None" (provider said "I don't know") from
"key not in cache" (need to call the provider). Without this, a
provider that returns None on failure would be hit on every
request — the whole point of the cache would be defeated.
"""
import time
from threading import Lock
from typing import Generic, Optional, Tuple, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    """Thread-safe dict-with-expiry. Values live for `ttl_seconds`
    from the time they were inserted; reads after expiry behave as
    misses. The dict is bounded by caller discipline — set a sane
    key space, don't pass user-tainted keys."""

    def __init__(self, ttl_seconds: float) -> None:
        self._ttl = ttl_seconds
        self._store: dict[Tuple[float, float], tuple[float, Optional[T]]] = {}
        self._lock = Lock()

    def get(self, key: Tuple[float, float]) -> tuple[Optional[T], bool]:
        """Return (value, hit). hit=True means the key was present
        and unexpired (value may be None if that's what was stored).
        hit=False means caller must fetch fresh."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None, False
            inserted_at, value = entry
            if now - inserted_at > self._ttl:
                # Expired — drop it and report miss.
                self._store.pop(key, None)
                return None, False
            return value, True

    def set(self, key: Tuple[float, float], value: Optional[T]) -> None:
        now = time.monotonic()
        with self._lock:
            self._store[key] = (now, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


# Module-level cache used by the provider factory. 15 minutes is the
# spec's "good enough" — short enough that a user who checks the
# recommender twice on a temperature swing gets an updated band,
# long enough that 100 reqs/min from one user only hits the provider
# 4 times.
weather_cache: TTLCache[float] = TTLCache(ttl_seconds=15 * 60)
