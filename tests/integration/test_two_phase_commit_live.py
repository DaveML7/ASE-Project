"""Live checks of what the split into one server per service costs: the checks that replace
foreign keys, and the two-phase commit of an encounter's result with its crash recovery."""

import os
import time
import uuid

import pytest
import requests
import urllib3
from database_access import run_script, scalar
from test_service_identity_live import DB_MANAGER, register, service_token

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.getenv("GATEWAY_URL"), reason="stack not running"),
]


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def as_service(caller):
    return {"X-Service-Token": service_token(caller, "db-manager")}


# ------------------------------------------------------- references replace foreign keys
def test_a_team_for_a_player_that_does_not_exist_is_refused(http):
    body = {"player_id": str(uuid.uuid4()), "name": "ghost", "member_ids": [1]}
    answer = http.post(f"{DB_MANAGER}/db/teams/with-slots", headers=as_service("teams"), json=body)
    assert answer.status_code == 409 and "player" in answer.json()["message"]


def test_a_player_monster_must_be_a_monster_of_the_catalogue(http):
    player_id, _ = register(http)
    values = {"player_id": player_id, "monster_id": 999999, "source": "reward"}
    answer = http.post(
        f"{DB_MANAGER}/db/player_monsters", headers=as_service("players"), json=values
    )
    assert answer.status_code == 409


def test_a_batch_cannot_span_two_servers(http):
    operations = [
        {"op": "select", "table": "monsters", "filters": {}},
        {"op": "select", "table": "players", "filters": {}},
    ]
    answer = http.post(
        f"{DB_MANAGER}/db/batch", headers=as_service("players"), json={"operations": operations}
    )
    assert answer.status_code == 400


# ------------------------------------------------------------------- the two-phase commit
def player_xp(player_id):
    return int(scalar("players", f"SELECT xp FROM players_data.players WHERE id = '{player_id}'"))


def prepared():
    return int(scalar("players", "SELECT count(*) FROM pg_prepared_xacts"))


def prepare_on_players_server(player_id, gid):
    """What the db-manager did before it died: +20 xp prepared, never committed."""
    script = f"""
SET SESSION AUTHORIZATION monster_tamers_app;
BEGIN;
SET LOCAL ROLE svc_players;
UPDATE players_data.players SET xp = xp + 20 WHERE id = '{player_id}';
RESET ROLE;
PREPARE TRANSACTION '{gid}';
"""
    done = run_script("players", script)
    assert done.returncode == 0, done.stderr


def wait_until(condition, seconds=40):
    for _ in range(seconds):
        if condition():
            return True
        time.sleep(1)
    return condition()


def test_an_encounter_leaves_no_prepared_transaction_behind(http):
    player_id, _ = register(http)
    encounter = {
        "player_id": player_id,
        "team_id": 1,
        "template_id": 1,
        "wild_monster_id": 7,
        "outcome": "win",
        "details": {"template": "Forest Ambush"},
    }
    done = http.post(
        f"{DB_MANAGER}/db/encounters/resolution",
        headers=as_service("encounters"),
        json={"encounter": encounter, "reward_monster_id": 7, "member_ids": [1]},
    )
    assert done.status_code == 201, done.text
    assert player_xp(player_id) == 20
    row = done.json()["encounter"]
    assert (
        scalar(
            "encounters",
            f"SELECT resolution_id IS NOT NULL FROM encounters_data.encounters WHERE id = {row['id']}",
        )
        == "t"
    )
    assert prepared() == 0


def test_recovery_commits_a_prepared_transaction_whose_encounter_was_saved(http):
    """The db-manager died after the decision (the encounter row) but before phase 2."""
    player_id, _ = register(http)
    resolution_id = str(uuid.uuid4())
    prepare_on_players_server(player_id, f"encounter:{resolution_id}")
    assert player_xp(player_id) == 0, "a prepared transaction is invisible until committed"
    scalar(
        "encounters",
        "INSERT INTO encounters_data.encounters (player_id, team_id, template_id, wild_monster_id, "
        f"outcome, details, resolution_id) VALUES ('{player_id}', 1, 1, 7, 'win', '{{}}', '{resolution_id}')",
    )
    assert wait_until(lambda: prepared() == 0), "the recovery did not finish the transaction"
    assert player_xp(player_id) == 20


def test_recovery_rolls_back_a_prepared_transaction_without_an_encounter(http):
    """The db-manager died before the decision: nothing may remain of the player's part."""
    player_id, _ = register(http)
    prepare_on_players_server(player_id, f"encounter:{uuid.uuid4()}")
    assert wait_until(lambda: prepared() == 0), "the recovery did not finish the transaction"
    assert player_xp(player_id) == 0
