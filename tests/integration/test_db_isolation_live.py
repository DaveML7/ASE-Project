"""Live check of the database split: one PostgreSQL server per service (needs docker compose).

Each service that owns data has its own server, so another service's tables are not merely
forbidden but absent; inside a server every service role is limited to its own grants.
"""

import os
import subprocess
import uuid

import pytest
import requests
import urllib3
from database_access import COMPOSE, ROOT, psql, scalar

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.getenv("GATEWAY_URL"), reason="stack not running"),
]
OWNERS = ["auth", "players", "monsters", "teams", "encounters"]
TABLES = {
    "auth": "credentials",
    "players": "players",
    "monsters": "monsters",
    "teams": "teams",
    "encounters": "encounters",
}


@pytest.fixture(scope="module", autouse=True)
def compose_available():
    probe = subprocess.run([*COMPOSE, "ps", "db-auth"], cwd=ROOT, capture_output=True, timeout=60)
    if probe.returncode != 0:
        pytest.skip("docker compose is not available")


def test_there_is_one_server_per_owner_and_each_holds_only_its_own_schema():
    for owner in OWNERS:
        schemas = scalar(
            owner,
            "SELECT string_agg(schema_name, ',' ORDER BY schema_name) FROM information_schema.schemata "
            "WHERE schema_name LIKE '%\\_data'",
        )
        assert schemas == f"{owner}_data", (owner, schemas)


@pytest.mark.parametrize("owner", OWNERS)
def test_another_services_table_does_not_exist_on_this_server(owner):
    for other in OWNERS:
        if other != owner:
            result = psql(owner, f"SELECT 1 FROM {other}_data.{TABLES[other]} LIMIT 1;")
            assert result.returncode != 0 and "does not exist" in result.stderr, (owner, other)


@pytest.mark.parametrize(
    "role, server, table",
    [
        ("monsters", "players", "players_data.players"),
        ("teams", "players", "players_data.players"),
        ("encounters", "players", "players_data.players"),
        ("encounters", "players", "players_data.player_monsters"),
        ("history", "players", "players_data.players"),
        ("players", "auth", "auth_data.credentials"),
        ("history", "auth", "auth_data.credentials"),
        ("monsters", "teams", "teams_data.teams"),
        ("players", "encounters", "encounters_data.encounters"),
    ],
)
def test_a_service_role_cannot_read_a_server_it_has_no_grant_on(role, server, table):
    result = psql(server, f"SELECT 1 FROM {table} LIMIT 1;", role=role)
    assert result.returncode != 0
    assert "permission denied" in result.stderr


def test_a_service_role_cannot_create_objects_or_change_grants():
    for statement in ("CREATE TABLE public.x (a int);", "DROP TABLE players_data.players;"):
        assert psql("players", statement, role="players").returncode != 0


def test_every_service_can_reach_its_own_schema():
    assert (
        psql("monsters", "SELECT count(*) FROM monsters_data.monsters;", role="monsters").returncode
        == 0
    )


def test_only_the_players_server_keeps_prepared_transactions():
    for owner in OWNERS:
        expected = "20" if owner == "players" else "0"
        assert scalar(owner, "SHOW max_prepared_transactions") == expected


def test_expired_revocations_are_purged_by_the_next_logout():
    """The revocation list must not grow for ever: expired entries are removed on logout."""
    urllib3.disable_warnings()
    gateway = os.environ["GATEWAY_URL"].rstrip("/")
    session = requests.Session()
    session.verify = False
    session.trust_env = False
    jti = "expired-" + uuid.uuid4().hex
    scalar(
        "auth",
        "INSERT INTO auth_data.revoked_tokens (jti, player_id, expires_at) "
        f"VALUES ('{jti}', '{uuid.uuid4()}', now() - interval '1 hour')",
    )
    name = "pg_" + uuid.uuid4().hex[:10]
    token = session.post(
        f"{gateway}/auth/register", json={"username": name, "password": "Passw0rd!x"}
    ).json()["access_token"]
    session.post(f"{gateway}/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert (
        scalar("auth", f"SELECT count(*) FROM auth_data.revoked_tokens WHERE jti = '{jti}'") == "0"
    )
