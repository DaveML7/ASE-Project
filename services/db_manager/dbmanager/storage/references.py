"""Referential integrity across servers.

A foreign key cannot point from one PostgreSQL server to another, so an id that refers to another
service's data (a team's player, a player's monster in the catalogue) is checked here, just
before the row is written: the referenced row must exist, otherwise the request is a 409. The
read runs as the role of the service that owns the referenced table, on its own server.
Rows are never deleted from the referenced tables (players, monsters, player monsters), so a
reference that was valid stays valid; the one rule that needs more (a team's monsters belong to
the team's player) is `owns_all`.
"""

from flask import abort
from psycopg2 import sql

from dbmanager.access_policy import REFERENCES, server_for
from dbmanager.storage import repository
from dbmanager.storage.connections import transaction
from dbmanager.storage.sql_builder import table_ref


def exists(table: str, row_id) -> bool:
    """True if the row exists, looked up on the server that owns `table`."""
    owner = server_for(table)
    with transaction(owner, owner) as cursor:
        return repository.select_one(cursor, table, row_id) is not None


def check_references(table: str, values: dict) -> None:
    """Abort with 409 if a column of `values` points to a row that does not exist."""
    for column, target in REFERENCES.get(table, {}).items():
        if column in values and not exists(target, values[column]):
            abort(409, f"{column} does not refer to an existing {target.rstrip('s')} row")


def owns_all(player_id: str, player_monster_ids: list[int]) -> bool:
    """True if every id is a monster of `player_id` (read on the players' server as teams)."""
    with transaction("teams", "players") as cursor:
        cursor.execute(
            sql.SQL("SELECT count(*) AS n FROM {} WHERE player_id = %s AND id = ANY(%s)").format(
                table_ref("player_monsters")
            ),
            [player_id, player_monster_ids],
        )
        return cursor.fetchone()["n"] == len(player_monster_ids)
