"""Live checks of US-07 (first monster) and US-13 (nickname, training) through the gateway."""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests
import urllib3
from database_access import scalar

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


def set_xp(player_id, xp):
    scalar("players", f"UPDATE players_data.players SET xp = {xp} WHERE id = '{player_id}'")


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


def test_training_spends_one_point_per_level_and_stops_at_zero(http):
    player_id, headers = register(http)
    monster = collection(http, headers)[0]["player_monster_id"]
    set_xp(player_id, 200)  # level 3: two training points
    profile = http.get(f"{GATEWAY}/players/me", headers=headers).json()
    assert profile["level"] == 3 and profile["training_points"] == 2
    first = http.post(f"{GATEWAY}/players/me/monsters/{monster}/train", headers=headers)
    assert first.status_code == 200 and first.json()["level"] == 2
    assert first.json()["training_points"] == 1
    second = http.post(f"{GATEWAY}/players/me/monsters/{monster}/train", headers=headers)
    assert second.json()["level"] == 3 and second.json()["training_points"] == 0
    third = http.post(f"{GATEWAY}/players/me/monsters/{monster}/train", headers=headers)
    assert third.status_code == 409
    levels = {m["player_monster_id"]: m["level"] for m in collection(http, headers)}
    assert levels[monster] == 3
    assert http.get(f"{GATEWAY}/players/me", headers=headers).json()["training_points"] == 0


def test_parallel_trainings_cannot_spend_the_same_point_twice(http):
    player_id, headers = register(http)
    monsters = [m["player_monster_id"] for m in collection(http, headers)]
    set_xp(player_id, 200)  # two points, eight parallel requests
    with ThreadPoolExecutor(8) as pool:
        answers = list(
            pool.map(
                lambda i: http.post(
                    f"{GATEWAY}/players/me/monsters/{monsters[i % 3]}/train", headers=headers
                ).status_code,
                range(8),
            )
        )
    assert sorted(answers).count(200) == 2 and answers.count(409) == 6, answers
    assert sum(m["level"] - 1 for m in collection(http, headers)) == 2


def test_training_raises_only_the_chosen_monster(http):
    player_id, headers = register(http)
    monsters = collection(http, headers)
    set_xp(player_id, 200)
    for _ in range(2):
        assert (
            http.post(
                f"{GATEWAY}/players/me/monsters/{monsters[0]['player_monster_id']}/train",
                headers=headers,
            ).status_code
            == 200
        )
    levels = [m["level"] for m in collection(http, headers)]
    assert max(levels) == 3 and sorted(levels) == [1, 1, 3]
