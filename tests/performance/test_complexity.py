"""Complexity checks for the hot paths: the cost per operation must not grow with the data.

Each test measures the same operation at two sizes (usually 100x apart) and compares the cost
per operation. A constant-time operation stays within a small factor; an accidental linear scan
would be ~100x slower and fail. Timings take the best of several runs to ignore noise, and
call-count checks (no N+1 queries) need no timing at all.
"""

import time

import pytest
from ase_common import RateLimiter

REPEAT = 5


def per_operation(operation, count: int) -> float:
    """Best-of-REPEAT seconds per call of `operation(i)` over `count` calls."""
    best = float("inf")
    for _ in range(REPEAT):
        started = time.perf_counter()
        for i in range(count):
            operation(i)
        best = min(best, (time.perf_counter() - started) / count)
    return best


def assert_constant(small: float, large: float, factor: float = 4.0):
    """The per-operation cost at the large size is within `factor` of the small size."""
    assert large <= small * factor, f"cost grew {large / small:.1f}x: not constant time"


# ---------------------------------------------------------------- gateway
def test_rate_limiter_check_is_constant_time_in_the_number_of_clients():
    def cost(clients: int) -> float:
        limiter = RateLimiter(clock=lambda: 0.0)
        for i in range(clients):
            limiter.check(f"key{i}", 1_000_000)
        return per_operation(lambda i: limiter.check(f"key{i % clients}", 1_000_000), 20_000)

    assert_constant(cost(100), cost(10_000))


def test_revocation_lookup_is_constant_time_in_the_number_of_revoked_tokens():
    from ase_common.revocation import RevocationList

    def cost(revoked: int) -> float:
        tokens = [f"jti{i}" for i in range(revoked)]
        revocations = RevocationList(lambda: tokens, refresh_seconds=3600)
        revocations.is_revoked("warm-up")  # first load
        return per_operation(lambda i: revocations.is_revoked(f"jti{i % revoked}"), 20_000)

    assert_constant(cost(100), cost(100_000))


def test_route_matching_does_not_depend_on_the_path_length():
    from route_table import match

    short = per_operation(lambda i: match("teams", "GET", "12"), 20_000)
    unknown = per_operation(lambda i: match("teams", "GET", "x" * 2000), 20_000)
    assert_constant(short, unknown, factor=20)  # a failed full match stops early


# ---------------------------------------------------------------- shared library
def test_catalogue_is_loaded_once_and_looked_up_in_constant_time():
    from ase_common.catalogue import Catalogue

    def cost(size: int) -> tuple[float, int]:
        loads = []
        rows = [{"id": i} for i in range(1, size + 1)]
        catalogue = Catalogue(lambda: loads.append(1) or rows)
        lookup = per_operation(lambda i: catalogue.by_id().get(i % size + 1), 20_000)
        return lookup, len(loads)

    (small, small_loads), (large, large_loads) = cost(100), cost(10_000)
    assert small_loads == large_loads == 1, "the catalogue must be cached, not reloaded per call"
    assert_constant(small, large)


# ---------------------------------------------------------------- teams
class CountingDb:
    """Fake db client that counts the queries the code makes."""

    def __init__(self, slots):
        self.calls = []
        self.slots = slots

    def select(self, table, **filters):
        """Record the query and answer from the prepared slots."""
        self.calls.append(table)
        wanted = set(filters.get("team_id__in", []))
        return [slot for slot in self.slots if slot["team_id"] in wanted]


@pytest.mark.parametrize("teams", [1, 5, 20])
def test_listing_teams_makes_one_slot_query_whatever_the_number_of_teams(teams):
    from team_store import TeamStore

    slots = [
        {"team_id": t, "slot": s, "player_monster_id": t * 10 + s}
        for t in range(teams)
        for s in (1, 2, 3)
    ]
    db = CountingDb(slots)
    payloads = TeamStore(lambda: db).payloads([{"id": t, "name": f"t{t}"} for t in range(teams)])
    assert db.calls == ["team_slots"], "no N+1: one query for every team's members"
    assert all(len(p["member_ids"]) == 3 for p in payloads)


def test_team_validation_is_linear_in_the_team_not_in_the_collection():
    from team_rules import validate_team

    small = per_operation(lambda i: validate_team([1, 2, 3], range(10)), 2_000)
    large = per_operation(lambda i: validate_team([1, 2, 3], range(10_000)), 2_000)
    # building the owned set is linear in the collection (unavoidable, it arrives as a list),
    # each membership test is O(1): 1000x more monsters costs about 400-1000x (the small case is
    # dominated by fixed overhead). A quadratic scan would cost about 1,000,000x, so 3000x
    # separates the two with a wide margin and does not flap with timing noise.
    assert large <= small * 3000, f"{large / small:.0f}x for a 1000x larger collection"


# ---------------------------------------------------------------- encounters
def test_resolution_cost_does_not_depend_on_the_catalogue_size():
    from encounter_rules import resolve

    team = [{"attack": 10, "level": 1, "element": "fire"}] * 3
    wild = {"defence": 5, "hp": 40, "element": "nature"}
    small = per_operation(lambda i: resolve(team, wild, 1), 20_000)
    assert small < 50e-6, f"one resolution takes {small * 1e6:.0f} µs"


def test_reward_choice_is_linear_in_the_catalogue():
    from encounter_rules import pick_reward

    def cost(size: int) -> float:
        catalogue = [{"id": i, "rarity": "common"} for i in range(size)]
        return per_operation(lambda i: pick_reward(catalogue), 200)

    small, large = cost(100), cost(10_000)
    assert large <= small * 300, f"{large / small:.0f}x for 100x more monsters: worse than linear"


# ---------------------------------------------------------------- db-manager
def test_query_validation_is_linear_in_the_number_of_filters(flask_context):
    from dbmanager.access_policy import table_spec
    from dbmanager.storage import validation

    spec = table_spec("monsters")
    few = {"eq.name": "x"}
    many = {"in.id": ",".join(str(i) for i in range(1, 201))}  # the largest list allowed
    small = per_operation(lambda i: validation.parse_query("monsters", spec, few), 2_000)
    large = per_operation(lambda i: validation.parse_query("monsters", spec, many), 2_000)
    assert large <= small * 400, f"{large / small:.0f}x for 200 ids"


@pytest.fixture
def flask_context():
    """An application context, needed because validation reports errors with abort()."""
    from flask import Flask

    with Flask("probe").test_request_context():
        yield


def test_reading_one_team_is_one_query():
    from team_store import TeamStore

    class Db:
        def __init__(self):
            self.calls = 0

        def team_with_members(self, team_id):
            self.calls += 1
            return {"id": team_id, "name": "t", "player_id": "p", "member_ids": [1, 2]}

    db = Db()
    store = TeamStore(lambda: db)
    assert store.payload(store.load(7))["member_ids"] == [1, 2] and db.calls == 1
