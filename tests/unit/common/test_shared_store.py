"""The shared store: counters and used service tokens seen by every process, never a single point of failure."""

import pytest
from ase_common import service_identity
from ase_common.rate_limiter import RateLimiter
from ase_common.shared_store import DOWN_FOR, SharedStore


class FakeRedis:
    """Just enough of a Redis client: a scripted rate answer and an SET NX store."""

    def __init__(self, waits=None, broken=False):
        self.waits, self.broken, self.seen, self.script_calls = list(waits or []), broken, set(), []

    def register_script(self, source):
        def call(keys, args):
            if self.broken:
                raise ConnectionError("redis is down")
            self.script_calls.append((keys, args))
            return self.waits.pop(0) if self.waits else 0

        return call

    def set(self, key, value, nx, px):
        if self.broken:
            raise ConnectionError("redis is down")
        if key in self.seen:
            return None
        self.seen.add(key)
        return True


def test_the_limiter_counts_in_the_shared_store_when_it_answers():
    fake = FakeRedis(waits=[0, 0, 2500])
    store = SharedStore(fake)
    limiter = RateLimiter(shared=lambda: store)
    assert limiter.check("ip:1", 2, 60) == 0
    assert limiter.check("ip:1", 2, 60) == 0
    assert limiter.check("ip:1", 2, 60) == 2.5, "the wait comes from the store, in seconds"
    keys, args = fake.script_calls[0]
    assert keys == ["rl:ip:1"] and args[:2] == [60000, 2]
    assert len(limiter) == 0, "nothing was counted in memory"


def test_when_the_store_is_down_the_limiter_counts_in_memory_and_does_not_ask_again_for_a_while():
    now = [100.0]
    fake = FakeRedis(broken=True)
    store = SharedStore(fake, clock=lambda: now[0])
    limiter = RateLimiter(clock=lambda: now[0], shared=lambda: store)
    assert limiter.check("k", 1, 60) == 0
    assert limiter.check("k", 1, 60) > 0, "the local counter still enforces the limit"
    assert len(limiter) == 1
    fake.broken = False
    now[0] += DOWN_FOR - 1
    assert store.rate_check("k", 5, 60) is None, "still inside the pause: Redis is not asked"
    now[0] += 2
    assert store.rate_check("k", 5, 60) == 0.0, "back after the pause"


def test_a_token_id_is_accepted_once_across_processes():
    store = SharedStore(FakeRedis())
    assert store.first_use("abc", 60) is True
    assert store.first_use("abc", 60) is False, "another process presenting the same token"


def test_the_replay_guard_asks_the_shared_store_and_survives_its_failure(monkeypatch):
    shared = SharedStore(FakeRedis())
    monkeypatch.setattr(service_identity, "shared_store", lambda: shared)
    other_process = SharedStore(shared._client)  # same Redis, another process
    guard = service_identity.ReplayGuard(clock=lambda: 1000.0)
    assert other_process.first_use("t1", 60) is True  # the token was first presented elsewhere
    assert guard.first_use("t1", 1060.0) is False, "this process has never seen it, the store has"
    assert guard.first_use("t2", 1060.0) is True
    broken = SharedStore(FakeRedis(broken=True))
    monkeypatch.setattr(service_identity, "shared_store", lambda: broken)
    assert guard.first_use("t3", 1060.0) is True and guard.first_use("t3", 1060.0) is False


@pytest.mark.parametrize("host", [None, ""])
def test_without_a_configured_host_there_is_no_store(monkeypatch, host):
    from ase_common import shared_store as module

    monkeypatch.delenv("REDIS_HOST", raising=False)
    if host is not None:
        monkeypatch.setenv("REDIS_HOST", host)
    assert module.shared_store() is None
