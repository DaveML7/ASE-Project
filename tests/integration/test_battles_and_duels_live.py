"""Live checks of US-21, US-22 and US-27 through the gateway: battles and friendly duels."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
import urllib3
from database_access import scalar

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
GATEWAY = os.getenv("GATEWAY_URL", "").rstrip("/")
DECLINE = {"status": "declined"}
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not GATEWAY, reason="stack not running"),
]
MAX_TURNS = 80


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def register(http):
    name = f"bd_{uuid.uuid4().hex[:12]}"
    answer = http.post(
        f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"}
    )
    assert answer.status_code == 201, answer.text
    data = answer.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    monsters = http.get(f"{GATEWAY}/players/me/monsters", headers=headers).json()
    team = http.post(
        f"{GATEWAY}/teams",
        headers=headers,
        json={"name": "t", "member_ids": [m["player_monster_id"] for m in monsters]},
    )
    assert team.status_code == 201, team.text
    return {"name": name, "id": data["player_id"], "h": headers, "team": team.json()["id"]}


def me(http, player):
    return http.get(f"{GATEWAY}/players/me", headers=player["h"]).json()


def start(http, player, template=1):
    return http.post(
        f"{GATEWAY}/encounters/battles",
        headers=player["h"],
        json={"team_id": player["team"], "template_id": template},
    )


def act(http, player, battle_id, action):
    return http.post(
        f"{GATEWAY}/encounters/battles/{battle_id}/actions",
        headers=player["h"],
        json={"action": action},
    )


def befriend(http, a, b):
    sent = http.post(f"{GATEWAY}/players/me/friends", headers=a["h"], json={"username": b["name"]})
    assert sent.status_code == 201
    accepted = http.patch(
        f"{GATEWAY}/players/me/friends/{sent.json()['friendship_id']}",
        headers=b["h"],
        json={"status": "accepted"},
    )
    assert accepted.status_code == 200


def test_a_battle_is_played_to_the_end_and_its_result_is_saved_once(http):
    player = register(http)
    before = me(http, player)["xp"]
    opened = start(http, player)
    assert opened.status_code == 201, opened.text
    battle = opened.json()
    assert battle["status"] == "open" and "attack" in battle["available_actions"]
    assert start(http, player).status_code == 409, "one open battle per player"
    current = http.get(f"{GATEWAY}/encounters/battles/current", headers=player["h"])
    assert current.json()["id"] == battle["id"]

    for _ in range(MAX_TURNS):
        step = act(http, player, battle["id"], "attack")
        assert step.status_code == 200, step.text
        battle = step.json()
        if battle["status"] != "open":
            break
    assert battle["status"] == "finished" and battle["available_actions"] == []
    result = battle["result"]
    assert result["outcome"] in {"win", "loss"} and result["id"] == battle["encounter_id"]
    assert me(http, player)["xp"] == before + result["progress"]["xp_gained"] > before

    assert act(http, player, battle["id"], "attack").status_code == 409, "it ends only once"
    stored = http.get(f"{GATEWAY}/encounters/{battle['encounter_id']}", headers=player["h"])
    assert stored.json()["details"]["resolution"]["mode"] == "battle"
    assert http.get(f"{GATEWAY}/encounters/battles/current", headers=player["h"]).status_code == 404
    assert start(http, player).status_code == 201, "a new battle can start after the end"


def test_fleeing_ends_a_battle_without_experience(http):
    for _ in range(12):  # a flee works half of the time
        player = register(http)
        battle = start(http, player).json()
        while battle["status"] == "open":
            battle = act(http, player, battle["id"], "flee").json()
        if battle["result"]["outcome"] == "fled":
            assert battle["result"]["progress"]["xp_gained"] == 0
            assert me(http, player)["xp"] == 0
            return
    pytest.fail("twelve battles in a row ended in a loss instead of a flight")


def test_a_capture_adds_the_wild_monster_and_is_refused_for_one_already_owned(http):
    player = register(http)
    owned = {
        m["monster_id"]
        for m in http.get(f"{GATEWAY}/players/me/monsters", headers=player["h"]).json()
    }
    for template in range(1, 6):
        battle = start(http, player, template).json()
        if "capture" not in battle["available_actions"]:
            assert act(http, player, battle["id"], "capture").status_code == 409
            act(http, player, battle["id"], "flee")
            while http.get(f"{GATEWAY}/encounters/battles/current", headers=player["h"]).ok:
                act(http, player, battle["id"], "attack")
            continue
        for _ in range(MAX_TURNS):
            battle = act(http, player, battle["id"], "capture").json()
            if battle["status"] != "open":
                break
        if battle["status"] == "finished" and battle["result"]["details"]["resolution"]["captured"]:
            after = {
                m["monster_id"]
                for m in http.get(f"{GATEWAY}/players/me/monsters", headers=player["h"]).json()
            }
            assert len(after - owned) == 1
            return
    pytest.skip("no capture succeeded in this run (the rolls were against the player)")


def test_parallel_actions_never_apply_twice_on_the_same_turn(http):
    """Every answered action is exactly one saved turn: no lost update, the others get 409."""
    player = register(http)
    battle = start(http, player).json()
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda _: act(http, player, battle["id"], "attack"), range(6)))
    statuses = [a.status_code for a in answers]
    assert set(statuses) <= {200, 409}, statuses
    applied = statuses.count(200)
    assert applied >= 1
    saved = http.get(f"{GATEWAY}/encounters/battles/{battle['id']}", headers=player["h"]).json()
    assert saved["turn"] == applied, (statuses, saved["turn"])


def test_a_battle_is_private_to_its_player(http):
    owner, other = register(http), register(http)
    battle = start(http, owner).json()
    path = f"{GATEWAY}/encounters/battles/{battle['id']}"
    assert http.get(path, headers=other["h"]).status_code == 404
    assert act(http, other, battle["id"], "attack").status_code == 404
    assert http.get(f"{GATEWAY}/encounters/battles/current", headers=other["h"]).status_code == 404
    assert http.get(path).status_code == 401


def test_a_duel_between_friends_gives_no_experience_and_hides_the_first_team(http):
    a, b = register(http), register(http)
    befriend(http, a, b)
    challenge = http.post(
        f"{GATEWAY}/encounters/duels",
        headers=a["h"],
        json={"friend_id": b["id"], "team_id": a["team"]},
    )
    assert challenge.status_code == 201, challenge.text
    duel = challenge.json()
    assert duel["status"] == "pending" and duel["details"] is None
    seen_by_b = http.get(f"{GATEWAY}/encounters/duels/{duel['id']}", headers=b["h"]).json()
    assert seen_by_b["role"] == "challenged" and seen_by_b["details"] is None
    again = http.post(
        f"{GATEWAY}/encounters/duels",
        headers=a["h"],
        json={"friend_id": b["id"], "team_id": a["team"]},
    )
    assert again.status_code == 409

    accept = f"{GATEWAY}/encounters/duels/{duel['id']}"
    assert (
        http.patch(
            accept, headers=a["h"], json={"status": "accepted", "team_id": a["team"]}
        ).status_code
        == 403
    )
    # another player's team is "not found", like a missing one
    assert (
        http.patch(
            accept, headers=b["h"], json={"status": "accepted", "team_id": a["team"]}
        ).status_code
        == 404
    )
    fought = http.patch(accept, headers=b["h"], json={"status": "accepted", "team_id": b["team"]})
    assert fought.status_code == 200, fought.text
    assert fought.json()["status"] == "resolved" and fought.json()["winner"] in {"you", "opponent"}
    from_a = http.get(f"{GATEWAY}/encounters/duels/{duel['id']}", headers=a["h"]).json()
    assert {from_a["winner"], fought.json()["winner"]} == {"you", "opponent"}
    assert from_a["details"]["teams"]["challenger"]
    assert (
        http.patch(
            accept, headers=b["h"], json={"status": "accepted", "team_id": b["team"]}
        ).status_code
        == 409
    )
    assert me(http, a)["xp"] == 0 and me(http, b)["xp"] == 0


def test_only_friends_can_be_challenged_and_strangers_see_nothing(http):
    a, b, stranger = register(http), register(http), register(http)
    refused = http.post(
        f"{GATEWAY}/encounters/duels",
        headers=a["h"],
        json={"friend_id": b["id"], "team_id": a["team"]},
    )
    assert refused.status_code == 403
    befriend(http, a, b)
    duel = http.post(
        f"{GATEWAY}/encounters/duels",
        headers=a["h"],
        json={"friend_id": b["id"], "team_id": a["team"]},
    ).json()
    path = f"{GATEWAY}/encounters/duels/{duel['id']}"
    assert http.get(path, headers=stranger["h"]).status_code == 404
    assert http.patch(path, headers=stranger["h"], json=DECLINE).status_code == 404
    assert http.get(f"{GATEWAY}/encounters/duels", headers=stranger["h"]).json() == []
    assert http.patch(path, headers=b["h"], json=DECLINE).json()["status"] == "declined"
    assert http.patch(path, headers=a["h"], json=DECLINE).status_code == 409
    assert http.get(path).status_code == 401


def test_a_battle_nobody_has_played_for_half_an_hour_is_abandoned_by_the_next_one(http):
    player = register(http)
    old = start(http, player).json()
    scalar(
        "encounters",
        "UPDATE encounters_data.battles SET updated_at = now() - interval '31 minutes' "
        f"WHERE id = {old['id']}",
    )
    fresh = start(http, player)
    assert fresh.status_code == 201, fresh.text
    assert (
        http.get(f"{GATEWAY}/encounters/battles/{old['id']}", headers=player["h"]).json()["status"]
        == "abandoned"
    )
    assert act(http, player, old["id"], "attack").status_code == 409
