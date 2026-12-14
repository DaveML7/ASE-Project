"""Integration tests against the running stack, through the gateway only.

    docker compose up -d --wait
    GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest tests/integration

Covers the "protected progress" stories: concurrent encounters must neither lose
XP nor duplicate rewards (US-25), and saved progress must survive a new login
(US-03). Skipped automatically when GATEWAY_URL is not set.
"""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
import requests
import urllib3

GATEWAY_URL = os.getenv("GATEWAY_URL", "").rstrip("/")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not GATEWAY_URL, reason="GATEWAY_URL not set (stack not running)"),
]
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)  # self-signed certificates

XP_WIN, XP_LOSS = 20, 5
PARALLEL = 12


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False  # ignore proxy / CA bundle environment variables
    session.verify = False  # self-signed CA; the Newman runs do the same
    return session


def _register(http):
    name = f"it_{uuid.uuid4().hex[:12]}"
    response = http.post(
        f"{GATEWAY_URL}/auth/register", json={"username": name, "password": "integration1"}
    )
    assert response.status_code == 201, response.text
    return name, {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def player(http):
    name, headers = _register(http)
    collection = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=headers).json()
    team = http.post(
        f"{GATEWAY_URL}/teams",
        headers=headers,
        json={"name": "it", "member_ids": [m["player_monster_id"] for m in collection]},
    )
    assert team.status_code == 201, team.text
    return {
        "name": name,
        "headers": headers,
        "team_id": team.json()["id"],
        "starters": len(collection),
    }


def test_concurrent_encounters_keep_progress_consistent(http, player):
    def fight(_):
        return http.post(
            f"{GATEWAY_URL}/encounters",
            headers=player["headers"],
            json={"team_id": player["team_id"], "template_id": 1},
        )

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        responses = list(pool.map(fight, range(PARALLEL)))

    assert [r.status_code for r in responses] == [201] * PARALLEL, [r.text for r in responses]
    wins = sum(r.json()["outcome"] == "win" for r in responses)
    losses = PARALLEL - wins
    expected_xp = wins * XP_WIN + losses * XP_LOSS

    profile = http.get(f"{GATEWAY_URL}/players/me", headers=player["headers"]).json()
    assert profile["xp"] == expected_xp, "an XP update was lost under concurrency"
    assert profile["level"] == 1 + expected_xp // 100

    history = http.get(f"{GATEWAY_URL}/history", headers=player["headers"]).json()
    assert len(history) == PARALLEL
    created = [datetime.fromisoformat(entry["created_at"]) for entry in history]
    assert created == sorted(created, reverse=True), "history must be newest first"

    collection = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=player["headers"]).json()
    monster_ids = [m["monster_id"] for m in collection]
    assert len(monster_ids) == len(set(monster_ids)), "a reward was granted twice"
    rewards = sum(
        1 for r in responses if r.json()["outcome"] == "win" and r.json()["details"].get("reward")
    )
    assert len(collection) == player["starters"] + rewards, "reward and history disagree"


def test_progress_survives_a_new_login(http, player):
    before = http.get(f"{GATEWAY_URL}/players/me", headers=player["headers"]).json()
    login = http.post(
        f"{GATEWAY_URL}/auth/login", json={"username": player["name"], "password": "integration1"}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    after = http.get(f"{GATEWAY_URL}/players/me", headers=headers).json()
    assert (after["xp"], after["level"], after["monsters_owned"]) == (
        before["xp"],
        before["level"],
        before["monsters_owned"],
    )


def test_a_player_cannot_use_or_read_another_players_data(http, player):
    _, intruder = _register(http)
    stolen = http.post(
        f"{GATEWAY_URL}/encounters",
        headers=intruder,
        json={"team_id": player["team_id"], "template_id": 1},
    )
    assert stolen.status_code == 404  # the same answer as a team that does not exist
    assert http.get(f"{GATEWAY_URL}/teams/{player['team_id']}", headers=intruder).status_code == 404
    assert http.get(f"{GATEWAY_URL}/history", headers=intruder).json() == []


def test_history_snapshot_survives_team_deletion(http, player):
    headers = player["headers"]
    _, owner = _register(http)
    collection = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=owner).json()
    team = http.post(
        f"{GATEWAY_URL}/teams",
        headers=owner,
        json={"member_ids": [collection[0]["player_monster_id"]]},
    )
    assert team.status_code == 201, team.text
    team_id = team.json()["id"]
    encounter = http.post(
        f"{GATEWAY_URL}/encounters", headers=owner, json={"team_id": team_id, "template_id": 1}
    )
    assert encounter.status_code == 201, encounter.text
    assert http.delete(f"{GATEWAY_URL}/teams/{team_id}", headers=owner).status_code == 204
    url = f"{GATEWAY_URL}/history/{encounter.json()['id']}"
    assert http.get(url, headers=headers).status_code == 404
    detail = http.get(url, headers=owner)
    assert detail.status_code == 200, detail.text
    assert detail.json()["details"] == encounter.json()["details"]


def test_the_history_list_shows_the_experience_the_encounter_gave(http, player):
    """The list summary and the detail agree with the result (the list once showed 0 XP)."""
    headers = player["headers"]
    result = http.post(
        f"{GATEWAY_URL}/encounters",
        headers=headers,
        json={"team_id": player["team_id"], "template_id": 1},
    ).json()
    page = http.get(f"{GATEWAY_URL}/history", headers=headers).json()
    entry = next(e for e in page if e["id"] == result["id"])
    assert entry["summary"]["xp_gained"] == result["progress"]["xp_gained"] > 0
    detail = http.get(f"{GATEWAY_URL}/history/{result['id']}", headers=headers).json()
    assert detail["summary"]["xp_gained"] == detail["details"]["xp_gained"]


def test_concurrent_edits_keep_team_names_and_members_together(http):
    _, headers = _register(http)
    collection = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=headers).json()
    first, second = [row["player_monster_id"] for row in collection[:2]]
    created = http.post(
        f"{GATEWAY_URL}/teams", headers=headers, json={"name": "before", "member_ids": [first]}
    )
    assert created.status_code == 201, created.text
    url = f"{GATEWAY_URL}/teams/{created.json()['id']}"
    updates = {"first": [first], "second": [second]}

    def edit(entry):
        name, members = entry
        return http.put(url, headers=headers, json={"name": name, "member_ids": members})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(edit, updates.items()))
    assert [response.status_code for response in responses] == [200, 200]
    for response in responses:
        payload = response.json()
        assert payload["member_ids"] == updates[payload["name"]]
    final = http.get(url, headers=headers).json()
    assert final["member_ids"] == updates[final["name"]]


def test_listing_many_teams_returns_every_member_in_slot_order(http):
    _, headers = _register(http)
    collection = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=headers).json()
    ids = [m["player_monster_id"] for m in collection]
    for members in ([ids[0]], [ids[2], ids[1]], ids):
        assert (
            http.post(
                f"{GATEWAY_URL}/teams", headers=headers, json={"name": "t", "member_ids": members}
            ).status_code
            == 201
        )
    teams = http.get(f"{GATEWAY_URL}/teams", headers=headers).json()
    assert [t["member_ids"] for t in teams] == [[ids[0]], [ids[2], ids[1]], ids]
    profile = http.get(f"{GATEWAY_URL}/players/me", headers=headers).json()
    assert profile["monsters_owned"] == len(collection)


def test_a_player_cannot_create_more_than_twenty_teams(http):
    _, headers = _register(http)
    owned = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=headers).json()
    member = [owned[0]["player_monster_id"]]
    codes = [
        http.post(
            f"{GATEWAY_URL}/teams", headers=headers, json={"name": f"t{i}", "member_ids": member}
        ).status_code
        for i in range(21)
    ]
    assert codes == [201] * 20 + [409]
    assert len(http.get(f"{GATEWAY_URL}/teams", headers=headers).json()) == 20


def test_a_harder_encounter_is_worth_more_experience(http):
    """Farming the easiest encounter does not pay: a win is 10 XP plus 10 per difficulty point,
    decided by the db-manager from the template (difficulty 3: 40 XP), a loss is always 5."""
    _, headers = _register(http)
    collection = http.get(f"{GATEWAY_URL}/players/me/monsters", headers=headers).json()
    team = http.post(
        f"{GATEWAY_URL}/teams",
        headers=headers,
        json={"name": "hard", "member_ids": [m["player_monster_id"] for m in collection]},
    ).json()
    gained = set()
    for _ in range(6):
        answer = http.post(
            f"{GATEWAY_URL}/encounters",
            headers=headers,
            json={"team_id": team["id"], "template_id": 3},
        )
        assert answer.status_code == 201, answer.text
        result = answer.json()
        expected = 40 if result["outcome"] == "win" else XP_LOSS
        assert result["progress"]["xp_gained"] == expected
        gained.add(expected)
    assert gained <= {40, XP_LOSS}
