"""Sliding-window rate limiter.

With the shared store (Redis) configured, the counters live there, so every gateway process and
host counts together. Without it, or while it does not answer, they live in process memory,
protected by a lock: exact for ONE process with several threads, which is how a single gateway runs.

Memory is bounded twice: expired keys are swept about once per window (so the table
holds only clients active in the last minute) and a hard cap protects against floods.
"""

import threading
import time
from collections import deque

from .shared_store import shared_store

MAX_KEYS = 50_000  # hard cap: an attacker cannot grow the table forever


class RateLimiter:
    """Sliding-window counter per key, in memory and bounded."""

    def __init__(self, clock=time.monotonic, shared=shared_store):
        """Create an empty limiter.

        :param clock: monotonic time source (replaced in tests)
        :param shared: function returning the shared store, or None to count in memory only
        """
        self._shared = shared
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()
        self._clock = clock
        self._last_sweep = clock()

    def check(self, key: str, limit: int, window: float = 60.0) -> float:
        """Record a hit. Return 0 if allowed, else the seconds until a slot frees up."""
        store = self._shared()
        if store is not None:
            waited = store.rate_check(key, limit, window)
            if waited is not None:
                return waited
        now = self._clock()
        with self._lock:
            if now - self._last_sweep >= window or len(self._hits) >= MAX_KEYS:
                self._sweep(now, window)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= window:
                hits.popleft()
            if len(hits) >= limit:
                return max(window - (now - hits[0]), 0.001)
            hits.append(now)
            return 0.0

    def _sweep(self, now: float, window: float) -> None:
        """Drop the keys with no recent hit; if still full, drop the oldest half."""
        self._last_sweep = now
        for key in [k for k, hits in self._hits.items() if not hits or now - hits[-1] >= window]:
            del self._hits[key]
        if len(self._hits) >= MAX_KEYS:  # still full of live keys: drop the oldest half
            for key in list(self._hits)[: MAX_KEYS // 2]:
                del self._hits[key]

    def __len__(self) -> int:
        """Number of keys currently tracked."""
        return len(self._hits)
