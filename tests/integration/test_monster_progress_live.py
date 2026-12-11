"""Live checks of US-07 (first monster) and US-13 (monsters level up by fighting) through the gateway."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
GATEWAY = os.getenv("GATEWAY_URL", "").rstrip("/")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not GATEWAY, reason="stack not running"),
]


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def register(http, **extra):
    body = {"username": f"tr_{uuid.uuid4().hex[:12]}", "password": "Passw0rd!x", **extra}
    answer = http.post(f"{GATEWAY}/auth/register", json=body)
    assert answer.status_code == 201, answer.text
    data = answer.json()
    return data["player_id"], {"Authorization": f"Bearer {data['access_token']}"}


def collection(http, headers):
    return http.get(f"{GATEWAY}/players/me/monsters", headers=headers).json()


def test_the_first_monster_can_be_chosen_among_the_commons(http):
    _, headers = register(http, first_monster_id=7)
    monsters = collection(http, headers)
    assert [m["monster_id"] for m in monsters][0] == 7 and len(monsters) == 3
    assert len({m["monster_id"] for m in monsters}) == 3


def test_a_first_monster_that_is_not_common_is_refused_and_the_name_stays_free(http):
    name = f"tr_{uuid.uuid4().hex[:12]}"
    refused = http.post(
        f"{GATEWAY}/auth/register",
        json={"username": name, "password": "Passw0rd!x", "first_monster_id": 2},
    )
    assert refused.status_code == 400
    retry = http.post(f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"})
    assert retry.status_code == 201, "nothing was written by the refused attempt"


def team_of(http, headers, monsters):
    body = {"name": "fighters", "member_ids": [m["player_monster_id"] for m in monsters]}
    answer = http.post(f"{GATEWAY}/teams", headers=headers, json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def test_the_manual_training_route_is_gone(http):
    _, headers = register(http)
    monster = collection(http, headers)[0]["player_monster_id"]
    answer = http.post(f"{GATEWAY}/players/me/monsters/{monster}/train", headers=headers)
    assert answer.status_code == 404
    assert "training_points" not in http.get(f"{GATEWAY}/players/me", headers=headers).json()


def test_a_new_monster_starts_at_level_one_with_no_xp(http):
    _, headers = register(http)
    for entry in collection(http, headers):
        assert (entry["level"], entry["xp"]) == (1, 0)
        assert (entry["level_start_xp"], entry["next_level_xp"]) == (0, 100)


def test_the_monsters_of_the_team_earn_the_xp_of_the_encounter_and_the_others_do_not(http):
    _, headers = register(http)
    monsters = collection(http, headers)
    team = team_of(http, headers, monsters[:2])
    done = http.post(
        f"{GATEWAY}/encounters", headers=headers, json={"team_id": team, "template_id": 1}
    )
    assert done.status_code == 201, done.text
    progress = done.json()["progress"]
    fought = {m["player_monster_id"]: m for m in progress["monsters"]}
    assert set(fought) == {m["player_monster_id"] for m in monsters[:2]}
    assert all(m["xp"] == progress["xp_gained"] for m in fought.values())
    after = {m["player_monster_id"]: m["xp"] for m in collection(http, headers)}
    assert after[monsters[2]["player_monster_id"]] == 0, "the monster at the bench earns nothing"
    assert after[monsters[0]["player_monster_id"]] == progress["xp_gained"]


def test_a_monster_levels_up_by_fighting_and_the_result_says_so(http):
    _, headers = register(http)
    monsters = collection(http, headers)
    team = team_of(http, headers, monsters)
    leveled = None
    for _ in range(15):  # 3 monsters beat difficulty 1: 20 XP each time, level 2 at 100 XP
        done = http.post(
            f"{GATEWAY}/encounters", headers=headers, json={"team_id": team, "template_id": 1}
        )
        if done.status_code == 429:
            break
        assert done.status_code == 201, done.text
        leveled = next(
            (m for m in done.json()["progress"]["monsters"] if m["level"] > m["level_before"]),
            None,
        )
        if leveled:
            break
    assert leveled is not None and leveled["level"] == 2 and leveled["xp"] >= 100
    entry = next(
        m
        for m in collection(http, headers)
        if m["player_monster_id"] == leveled["player_monster_id"]
    )
    assert entry["level"] == 2 and (entry["level_start_xp"], entry["next_level_xp"]) == (100, 200)


def test_parallel_encounters_never_lose_a_monsters_xp(http):
    player_id, headers = register(http)
    monsters = collection(http, headers)
    team = team_of(http, headers, monsters[:1])

    def play(_):
        return http.post(
            f"{GATEWAY}/encounters", headers=headers, json={"team_id": team, "template_id": 1}
        )

    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(play, range(6)))
    gained = sum(a.json()["progress"]["xp_gained"] for a in answers if a.status_code == 201)
    xp = {m["player_monster_id"]: m["xp"] for m in collection(http, headers)}
    assert xp[monsters[0]["player_monster_id"]] == gained
    assert http.get(f"{GATEWAY}/players/me", headers=headers).json()["xp"] == gained
