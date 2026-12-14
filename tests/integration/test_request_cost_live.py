"""How much work one API call costs inside the system (needs docker compose).

Every request carries an `X-Request-ID` that the gateway passes on and every service writes in
its access log, so the db-manager log tells exactly how many database calls one API request
made. The budgets below catch N+1 patterns and needless round trips; the latency check catches
a request that became slow.
"""

import os
import pathlib
import statistics
import subprocess
import time
import uuid

import pytest
import requests
import urllib3

urllib3.disable_warnings()
ROOT = pathlib.Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.test.yml"]
GATEWAY = os.getenv("GATEWAY_URL", "").rstrip("/")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not GATEWAY, reason="GATEWAY_URL not set (stack not running)"),
]


@pytest.fixture(scope="module")
def player():
    """A signed-in session with one team and one played encounter."""
    session = requests.Session()
    session.verify = False
    session.trust_env = False
    name = "cost_" + uuid.uuid4().hex[:10]
    token = session.post(
        f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"}
    ).json()["access_token"]
    session.headers["Authorization"] = f"Bearer {token}"
    members = [m["player_monster_id"] for m in session.get(f"{GATEWAY}/players/me/monsters").json()]
    team = session.post(f"{GATEWAY}/teams", json={"name": "c", "member_ids": members}).json()
    template = session.get(f"{GATEWAY}/encounters").json()[0]["id"]
    session.post(f"{GATEWAY}/encounters", json={"team_id": team["id"], "template_id": template})
    session.team_id, session.template_id, session.members = team["id"], template, members
    return session


def database_calls(request_id: str) -> int:
    """Number of requests the db-manager logged for one API request id."""
    time.sleep(0.3)  # let the access log line reach docker's log
    logs = subprocess.run(
        [*COMPOSE, "logs", "--no-log-prefix", "--since", "2m", "db-manager"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    # the periodic refills (a service's catalogue cache, the gateway's list of revoked tokens)
    # may land on any request: they are not a cost of this one
    periodic = ("GET /db/monsters?", "GET /db/revoked_tokens?")
    return sum(
        1
        for line in logs.splitlines()
        if f"rid={request_id}" in line and not any(refill in line for refill in periodic)
    )


def costed(player, method, path, **kwargs):
    """Send one request with a fresh request id; return (response, database calls)."""
    request_id = "cost" + uuid.uuid4().hex[:16]
    response = player.request(
        method, f"{GATEWAY}{path}", headers={"X-Request-ID": request_id}, **kwargs
    )
    return response, database_calls(request_id)


# budget = the database calls the request NEEDS; one more means a regression to look at
BUDGETS = [
    ("GET", "/players/me", None, 2),  # player row + count of monsters
    ("GET", "/players/me/monsters", None, 1),  # collection (catalogue cached)
    ("GET", "/monsters", None, 0),  # catalogue served from the cache
    ("GET", "/teams", None, 2),  # teams + ONE query for all members
    ("GET", "/history", None, 1),  # one keyset page
    ("GET", "/encounters", None, 1),  # templates (catalogue cached)
]


@pytest.mark.parametrize("method, path, body, budget", BUDGETS, ids=[b[1] for b in BUDGETS])
def test_read_requests_stay_within_their_database_budget(player, method, path, body, budget):
    player.get(f"{GATEWAY}{path}")  # warm the caches first
    response, calls = costed(player, method, path, json=body)
    assert response.status_code == 200
    assert calls <= budget, f"{method} {path}: {calls} database calls, budget {budget}"


def test_writing_requests_stay_within_their_database_budget(player):
    response, calls = costed(
        player, "POST", "/teams", json={"name": "x", "member_ids": player.members[:2]}
    )
    assert response.status_code == 201 and calls <= 2, f"POST /teams: {calls} calls"
    player.get(f"{GATEWAY}/encounters")  # warm the catalogue cache a win reads for its reward
    response, calls = costed(
        player,
        "POST",
        "/encounters",
        json={"team_id": player.team_id, "template_id": player.template_id},
    )
    # team with its members (one query), template, collection, the player's faction (a win draws a
    # reward, US-08) and ONE transaction for the result
    assert response.status_code == 201 and calls <= 5, f"POST /encounters: {calls} calls"


@pytest.mark.parametrize("path", ["/players/me", "/teams", "/history", "/monsters", "/encounters"])
def test_typical_requests_answer_quickly(player, path):
    durations = []
    for _ in range(25):
        started = time.perf_counter()
        assert player.get(f"{GATEWAY}{path}").status_code == 200
        durations.append(time.perf_counter() - started)
    p95 = statistics.quantiles(durations, n=20)[-1]
    assert p95 < 0.25, f"{path}: p95 {p95 * 1000:.0f} ms"


def test_one_team_costs_one_database_query(player):
    response, calls = costed(player, "GET", f"/teams/{player.team_id}")
    assert response.status_code == 200 and calls <= 1, f"GET /teams/<id>: {calls} calls"
