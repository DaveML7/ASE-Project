"""Live check that one account never reads or changes another account's data (no IDOR).

Player A owns a team, a monster, an encounter, an open battle, a duel and a friendship. A stranger
C, with a valid token of their own, tries every public route on A's resources: each attempt is a
404 (as if it did not exist), nothing of A's appears in C's answers, and A's data is unchanged afterwards.
"""

import os
import uuid

import pytest
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
GATEWAY = os.getenv("GATEWAY_URL", "").rstrip("/")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not GATEWAY, reason="stack not running"),
]
REFUSED = {404}  # a missing resource and somebody else's look the same


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def register(http) -> dict:
    """A new player with a team made of their starting monsters."""
    name = f"iso_{uuid.uuid4().hex[:12]}"
    answer = http.post(
        f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"}
    )
    assert answer.status_code == 201, answer.text
    data = answer.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    monsters = http.get(f"{GATEWAY}/players/me/monsters", headers=headers).json()
    members = [m["player_monster_id"] for m in monsters]
    team = http.post(
        f"{GATEWAY}/teams", headers=headers, json={"name": "mine", "member_ids": members}
    )
    assert team.status_code == 201, team.text
    return {
        "name": name,
        "id": data["player_id"],
        "h": headers,
        "team": team.json()["id"],
        "monster": members[0],
    }


@pytest.fixture(scope="module")
def world(http):
    """A with every kind of resource, B as A's friend (the duel), C a stranger."""
    a, b, c = register(http), register(http), register(http)
    sent = http.post(f"{GATEWAY}/players/me/friends", headers=a["h"], json={"username": b["name"]})
    friendship = sent.json()["friendship_id"]
    assert (
        http.patch(
            f"{GATEWAY}/players/me/friends/{friendship}",
            headers=b["h"],
            json={"status": "accepted"},
        ).status_code
        == 200
    )
    encounter = http.post(
        f"{GATEWAY}/encounters", headers=a["h"], json={"team_id": a["team"], "template_id": 1}
    )
    assert encounter.status_code == 201, encounter.text
    battle = http.post(
        f"{GATEWAY}/encounters/battles",
        headers=a["h"],
        json={"team_id": a["team"], "template_id": 1},
    )
    assert battle.status_code == 201, battle.text
    duel = http.post(
        f"{GATEWAY}/encounters/duels",
        headers=a["h"],
        json={"friend_id": b["id"], "team_id": a["team"]},
    )
    assert duel.status_code == 201, duel.text
    a.update(
        friendship=friendship,
        encounter=encounter.json()["id"],
        battle=battle.json()["id"],
        duel=duel.json()["id"],
    )
    return a, b, c


def attempts(a: dict, c: dict) -> list[tuple[str, str, dict | None]]:
    """Every public route that names one of A's resources, with a body valid for C."""
    return [
        ("GET", f"/teams/{a['team']}", None),
        ("PUT", f"/teams/{a['team']}", {"name": "stolen", "member_ids": [c["monster"]]}),
        ("DELETE", f"/teams/{a['team']}", None),
        ("GET", f"/teams/{a['team']}/validation", None),
        ("POST", "/encounters", {"team_id": a["team"], "template_id": 1}),
        ("POST", "/encounters/battles", {"team_id": a["team"], "template_id": 1}),
        ("GET", f"/encounters/{a['encounter']}", None),
        ("GET", f"/history/{a['encounter']}", None),
        ("GET", f"/encounters/battles/{a['battle']}", None),
        ("POST", f"/encounters/battles/{a['battle']}/actions", {"action": "flee"}),
        ("GET", f"/encounters/duels/{a['duel']}", None),
        ("PATCH", f"/encounters/duels/{a['duel']}", {"status": "accepted", "team_id": c["team"]}),
        ("PATCH", f"/encounters/duels/{a['duel']}", {"status": "declined"}),
        ("PATCH", f"/players/me/monsters/{a['monster']}", {"nickname": "stolen"}),
        ("PATCH", f"/players/me/friends/{a['friendship']}", {"status": "accepted"}),
        ("DELETE", f"/players/me/friends/{a['friendship']}", None),
    ]


def test_a_stranger_is_refused_on_every_resource_of_another_player(http, world):
    a, _, c = world
    allowed = []
    for method, path, body in attempts(a, c):
        answer = http.request(method, f"{GATEWAY}{path}", headers=c["h"], json=body)
        if answer.status_code not in REFUSED:
            allowed.append((method, path, answer.status_code, answer.text[:120]))
        else:
            assert set(answer.json()) >= {"error", "message"}
            assert a["name"] not in answer.text and a["id"] not in answer.text
    assert allowed == []


def test_a_team_cannot_be_made_of_another_players_monster(http, world):
    a, _, c = world
    for method, path in (("POST", "/teams"), ("PUT", f"/teams/{c['team']}")):
        answer = http.request(
            method,
            f"{GATEWAY}{path}",
            headers=c["h"],
            json={"name": "x", "member_ids": [a["monster"]]},
        )
        assert answer.status_code in {400, 403, 404, 422}, answer.text


def test_the_lists_of_a_stranger_hold_nothing_of_another_player(http, world):
    a, _, c = world
    for path in (
        "/teams",
        "/players/me/monsters",
        "/players/me/friends",
        "/history",
        "/encounters/duels",
        "/encounters/battles/current",
    ):
        answer = http.get(f"{GATEWAY}{path}", headers=c["h"])
        assert answer.status_code in {200, 404}, (path, answer.text)
        assert a["name"] not in answer.text and a["id"] not in answer.text, path
    teams = http.get(f"{GATEWAY}/teams", headers=c["h"]).json()
    assert [t["id"] for t in teams] == [c["team"]]
    monsters = http.get(f"{GATEWAY}/players/me/monsters", headers=c["h"]).json()
    assert a["monster"] not in {m["player_monster_id"] for m in monsters}
    history = http.get(f"{GATEWAY}/history", headers=c["h"]).json()
    entries = history["items"] if isinstance(history, dict) else history
    assert entries == []


def test_the_friend_who_was_challenged_still_cannot_read_the_challengers_team(http, world):
    a, b, _ = world
    duel = http.get(f"{GATEWAY}/encounters/duels/{a['duel']}", headers=b["h"])
    assert duel.status_code == 200 and duel.json()["details"] is None
    assert http.get(f"{GATEWAY}/teams/{a['team']}", headers=b["h"]).status_code == 404
    assert http.get(f"{GATEWAY}/encounters/{a['encounter']}", headers=b["h"]).status_code == 404


def test_the_owners_data_is_unchanged_after_the_attempts(http, world):
    a, _, _ = world
    team = http.get(f"{GATEWAY}/teams/{a['team']}", headers=a["h"])
    assert team.status_code == 200 and team.json()["name"] == "mine"
    monsters = http.get(f"{GATEWAY}/players/me/monsters", headers=a["h"]).json()
    mine = next(m for m in monsters if m["player_monster_id"] == a["monster"])
    assert mine.get("nickname") is None
    battle = http.get(f"{GATEWAY}/encounters/battles/{a['battle']}", headers=a["h"]).json()
    assert battle["status"] == "open"
    duel = http.get(f"{GATEWAY}/encounters/duels/{a['duel']}", headers=a["h"]).json()
    assert duel["status"] == "pending"
    friends = http.get(f"{GATEWAY}/players/me/friends", headers=a["h"]).json()
    assert [f["status"] for f in friends] == ["friend"]


def test_internal_routes_are_not_reachable_through_the_gateway(http, world):
    a, _, c = world
    for path in (
        f"/teams/internal/teams/{a['team']}",
        f"/players/internal/players/{a['id']}/monsters",
        f"/players/internal/players/{a['id']}/friends",
    ):
        assert http.get(f"{GATEWAY}{path}", headers=c["h"]).status_code == 404, path
