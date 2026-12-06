"""Every query on a hot path can use an index (needs docker compose).

The tables of a test database are tiny, so PostgreSQL would scan them anyway; with sequential
scans disabled the planner still falls back to a `Seq Scan` when NO usable index exists, which is
exactly what these tests catch: a query that would read the whole table once it grows.
"""

import os
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.test.yml"]
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.getenv("GATEWAY_URL"), reason="stack not running"),
]
PLAYER = "11111111-1111-1111-1111-111111111111"

HOT_QUERIES = {
    "login: credential by username": "SELECT * FROM auth_data.credentials WHERE username = 'ash' LIMIT 1",
    "profile: player by id": f"SELECT * FROM players_data.players WHERE id = '{PLAYER}'",
    "collection of a player": f"SELECT * FROM players_data.player_monsters WHERE player_id = '{PLAYER}' ORDER BY id LIMIT 500",
    "monsters owned (count)": f"SELECT count(*) FROM players_data.player_monsters WHERE player_id = '{PLAYER}'",
    "teams of a player": f"SELECT * FROM teams_data.teams WHERE player_id = '{PLAYER}' ORDER BY id LIMIT 20",
    "team limit trigger (count)": f"SELECT count(*) FROM teams_data.teams WHERE player_id = '{PLAYER}'",
    "members of several teams": "SELECT * FROM teams_data.team_slots WHERE team_id = ANY('{1,2,3}'::bigint[]) ORDER BY slot LIMIT 500",
    "one team with its members": """
        SELECT t.id, array_agg(s.player_monster_id ORDER BY s.slot)
        FROM teams_data.teams AS t LEFT JOIN teams_data.team_slots AS s ON s.team_id = t.id
        WHERE t.id = 7 GROUP BY t.id""",
    "history page (keyset)": f"""
        SELECT id FROM encounters_data.encounters
        WHERE player_id = '{PLAYER}' AND (created_at, id) < (
            SELECT created_at, id FROM encounters_data.encounters WHERE id = 5 AND player_id = '{PLAYER}')
        ORDER BY created_at DESC, id DESC LIMIT 51""",
    "history detail": f"SELECT * FROM encounters_data.encounters WHERE player_id = '{PLAYER}' AND id = 5 LIMIT 1",
    "revocation list page": "SELECT * FROM auth_data.revoked_tokens WHERE expires_at > now() AND id > 0 ORDER BY id LIMIT 500",
    "purge of expired revocations": "DELETE FROM auth_data.revoked_tokens WHERE expires_at < now()",
}


def explain(sql: str) -> str:
    """The plan PostgreSQL chooses for `sql` when it may not scan whole tables."""
    script = f"SET enable_seqscan = off; EXPLAIN {sql};"
    done = subprocess.run(
        [
            *COMPOSE,
            "exec",
            "-T",
            "db",
            "sh",
            "-c",
            'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$0"',
            script,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.parametrize("name", HOT_QUERIES)
def test_hot_query_uses_an_index(name):
    plan = explain(HOT_QUERIES[name])
    assert "Seq Scan" not in plan, f"{name} reads the whole table:\n{plan}"
