"""The shared store (Redis over TLS with a password): state that every process must see.

It holds two things that a per-process memory cannot do alone:

* the sliding-window counters of the rate limiter, so several gateways (or workers) count together;
* the ids of the service tokens already used, so a replay is refused by whichever process it reaches.

It is optional and never a single point of failure: without `REDIS_HOST` nothing changes, and when
Redis does not answer, each call returns `None`, which tells the caller to use its own memory (the
limits and the replay check then hold per process, as before) until Redis is back.
"""

import logging
import os
import threading
import time
import uuid

from .config import CA_CERT
from .secret_files import read_secret

log = logging.getLogger("ase.shared_store")

# Sliding window in one atomic step. The clock is Redis's own, so processes on several hosts agree.
# Returns 0 when the hit is allowed, else the milliseconds until a slot frees up.
RATE_SCRIPT = """
local t = redis.call('TIME')
local now = t[1] * 1000 + math.floor(t[2] / 1000)
local window, limit = tonumber(ARGV[1]), tonumber(ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - window)
if redis.call('ZCARD', KEYS[1]) >= limit then
  local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return math.max(window - (now - tonumber(first[2])), 1)
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window)
return 0
"""
DOWN_FOR = 5.0  # seconds without asking Redis after a failure, so a dead store costs one timeout
UNAVAILABLE = object()  # what `_guard` returns when Redis could not be asked
SOCKET_TIMEOUT = 0.25  # a request thread never waits longer for it


class SharedStore:
    """A thin, failure-tolerant client of the shared store."""

    def __init__(self, client, clock=time.monotonic):
        """Wrap a Redis client.

        :param client: a `redis.Redis`-like object (replaced by a fake in tests)
        :param clock: monotonic time source
        """
        self._client, self._clock = client, clock
        self._rate = client.register_script(RATE_SCRIPT)
        self._down_until = 0.0
        self._lock = threading.Lock()

    def _guard(self, operation):
        """Run `operation`; `UNAVAILABLE` when the store is known to be down or fails now."""
        if self._clock() < self._down_until:
            return UNAVAILABLE
        try:
            return operation()
        except Exception as problem:  # noqa: BLE001 - any failure means "use the local memory"
            with self._lock:
                if self._clock() >= self._down_until:
                    log.warning("shared store unavailable, using local memory: %s", problem)
                self._down_until = self._clock() + DOWN_FOR
            return UNAVAILABLE

    def rate_check(self, key: str, limit: int, window: float) -> float | None:
        """Record a hit: 0.0 if allowed, else seconds to wait; None if the store did not answer."""
        waited = self._guard(
            lambda: self._rate(
                keys=[f"rl:{key}"], args=[int(window * 1000), limit, uuid.uuid4().hex]
            )
        )
        return None if waited is UNAVAILABLE else int(waited) / 1000.0

    def first_use(self, jti: str, ttl: float) -> bool | None:
        """True the first time a token id is seen anywhere, False for a replay, None if unknown."""
        stored = self._guard(
            lambda: self._client.set(f"sj:{jti}", 1, nx=True, px=max(int(ttl * 1000), 1))
        )
        return None if stored is UNAVAILABLE else bool(stored)  # SET NX answers None when it exists


_store: SharedStore | None = None
_store_lock = threading.Lock()


def shared_store() -> SharedStore | None:
    """The process's store, created on first use; None when `REDIS_HOST` is not set."""
    global _store
    host = os.getenv("REDIS_HOST")
    if not host:
        return None
    with _store_lock:
        if _store is None:
            import redis  # imported here: a service without the store never needs the package

            client = redis.Redis(
                host=host,
                port=int(os.getenv("REDIS_PORT", "6379")),
                password=read_secret("REDIS_PASSWORD"),
                ssl=True,
                ssl_ca_certs=CA_CERT,
                socket_timeout=SOCKET_TIMEOUT,
                socket_connect_timeout=SOCKET_TIMEOUT,
            )
            _store = SharedStore(client)
        return _store
