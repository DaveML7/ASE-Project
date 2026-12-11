"""Live checks of the internal routes with malformed input: a 4xx, never a 500 or a write.

The public routes are covered through the gateway; these requests reach the db-manager and the
players service directly, as a (possibly buggy or compromised) peer service would, with that
service's real identity. Every input is validated by the service that receives it.
"""

import os
import uuid

import pytest
import requests
import urllib3
from test_service_identity_live import DB_MANAGER, PLAYERS, register, service_token

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.getenv("GATEWAY_URL"), reason="GATEWAY_URL not set (stack not running)"
    ),
]
UNKNOWN = str(uuid.uuid4())
TEAM = {"player_id": UNKNOWN, "name": "t", "member_ids": [1]}
RESULT = {
    "encounter": {
        "player_id": UNKNOWN,
        "team_id": 1,
        "template_id": 1,
        "wild_monster_id": 7,
        "outcome": "loss",
        "details": {},
    }
}
BATTLE = {"player_id": UNKNOWN, "team_id": 1, "template_id": 1, "wild_monster_id": 1, "state": {}}


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def ask(http, caller, method, path, **kwargs):
    headers = {"X-Service-Token": service_token(caller, "db-manager")}
    return http.request(method, f"{DB_MANAGER}{path}", headers=headers, **kwargs)


def batch(*operations):
    return {"json": {"operations": list(operations)}}


MALFORMED = [
    # the transactional batch
    ("players", "POST", "/db/batch", batch(), 400),
    ("players", "POST", "/db/batch", batch({"op": "drop", "table": "players"}), 400),
    ("players", "POST", "/db/batch", batch({"op": "increment", "table": "players"}), 400),
    (
        "players",
        "POST",
        "/db/batch",
        batch({"op": "insert", "table": "players", "values": "x"}),
        400,
    ),
    (
        "players",
        "POST",
        "/db/batch",
        batch({"op": "insert", "table": "players", "values": {}}),
        400,
    ),
    (
        "players",
        "POST",
        "/db/batch",
        batch({"op": "select", "table": "players", "filters": {"order_by": 5}}),
        400,
    ),
    (
        "players",
        "POST",
        "/db/batch",
        batch({"op": "select", "table": "players", "filters": {"limit": True}}),
        400,
    ),
    (
        "players",
        "POST",
        "/db/batch",
        batch({"op": "update", "table": "players", "id": UNKNOWN, "values": {"avatar": "a"}}),
        404,
    ),
    # credentials keep their types
    ("auth", "POST", "/db/credentials", {"json": {"password_hash": 5}}, 400),
    ("auth", "POST", "/db/credentials", {"json": {"registration_complete": "yes"}}, 400),
    # history pages
    ("history", "GET", f"/db/encounters/history?player_id={UNKNOWN}&limit=abc", {}, 400),
    ("history", "GET", f"/db/encounters/history?player_id={UNKNOWN}&limit=0", {}, 400),
    # encounter results, battles and duels
    (
        "encounters",
        "POST",
        "/db/encounters/resolution",
        {"json": {"encounter": {"outcome": "win"}}},
        400,
    ),
    ("encounters", "POST", "/db/battles/open", {"json": {"battle": {"state": {}}}}, 400),
    ("encounters", "POST", "/db/battles/open", {"json": {"battle": {**BATTLE, "state": "x"}}}, 400),
    ("encounters", "POST", "/db/battles/1/advance", {"json": {"turn": -1, "state": {}}}, 400),
    ("encounters", "POST", "/db/duels/1/settle", {"json": {"status": "won"}}, 400),
    (
        "encounters",
        "POST",
        "/db/duels/1/settle",
        {"json": {"status": "declined", "winner_id": UNKNOWN, "actor_id": UNKNOWN}},
        400,
    ),
    # teams created or replaced in one transaction
    ("teams", "POST", "/db/teams/with-slots", {"json": {**TEAM, "member_ids": []}}, 400),
    ("teams", "POST", "/db/teams/with-slots", {"json": {**TEAM, "member_ids": ["1"]}}, 400),
    ("teams", "POST", "/db/teams/with-slots", {"json": {**TEAM, "member_ids": [1, 1]}}, 400),
    ("teams", "POST", "/db/teams/with-slots", {"json": {**TEAM, "name": ""}}, 400),
    ("teams", "PUT", "/db/teams/1/slots", {"json": {"member_ids": [1], "name": "x" * 41}}, 400),
    # the monsters that fought in an encounter: a list of 1-3 distinct ids
    *[
        (
            "encounters",
            "POST",
            "/db/encounters/resolution",
            {"json": {**RESULT, "member_ids": ids}},
            400,
        )
        for ids in ([], [1, 1], [1, 2, 3, 4], "1", [0], ["1"], [True])
    ],
]


@pytest.mark.parametrize(("caller", "method", "path", "kwargs", "status"), MALFORMED)
def test_the_db_manager_refuses_malformed_internal_requests(
    http, caller, method, path, kwargs, status
):
    answer = ask(http, caller, method, path, **kwargs)
    assert answer.status_code == status, answer.text
    assert set(answer.json()) >= {"error", "message"}


def test_an_encounter_gives_xp_only_to_the_monsters_of_its_own_player(http):
    """A peer that names another player's monster among the fighters changes nothing of it."""
    player, _ = register(http)
    stranger, stranger_headers = register(http)
    gateway = "https://localhost:8443/api/v1/players/me/monsters"
    strangers_monster = http.get(gateway, headers=stranger_headers).json()[0]["player_monster_id"]
    answer = ask(
        http,
        "encounters",
        "POST",
        "/db/encounters/resolution",
        json={
            "encounter": {**RESULT["encounter"], "player_id": player},
            "member_ids": [strangers_monster],
        },
    )
    assert answer.status_code == 201, answer.text
    assert answer.json()["player"]["monsters"] == [], "no row of the stranger was matched"
    after = {
        m["player_monster_id"]: m["xp"] for m in http.get(gateway, headers=stranger_headers).json()
    }
    assert after[strangers_monster] == 0


def provision(http, body):
    headers = {"X-Service-Token": service_token("auth", "players")}
    return http.post(f"{PLAYERS}/internal/players", headers=headers, json=body)


@pytest.mark.parametrize(
    "body",
    [
        {"player_id": UNKNOWN},
        {"player_id": "not-a-uuid", "username": "x"},
        {"player_id": UNKNOWN, "username": "x", "first_monster_id": "1"},
    ],
)
def test_the_players_service_refuses_a_malformed_provisioning(http, body):
    assert provision(http, body).status_code == 400


def test_provisioning_the_same_player_again_is_idempotent_and_never_steals_an_id(http):
    player_id, name = str(uuid.uuid4()), f"pv_{uuid.uuid4().hex[:10]}"
    first = provision(http, {"player_id": player_id, "username": name})
    assert first.status_code == 201, first.text
    again = provision(http, {"player_id": player_id, "username": name})
    assert again.status_code == 200 and again.json() == first.json()  # a retry, not a new player
    stolen = provision(http, {"player_id": player_id, "username": f"{name}x"})
    assert stolen.status_code == 409
