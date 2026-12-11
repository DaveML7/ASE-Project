"""Team operations that are more than one generic statement, each run inside the caller's
transaction: create a team with its members, replace its members, read a team with its members."""

from flask import abort
from psycopg2 import sql

from dbmanager.storage import repository
from dbmanager.storage.sql_builder import table_ref

MAX_TEAM_SIZE = 3


def _set_members(cursor, team: dict, members: list[int], name: str | None, owns_all) -> dict:
    """Rename `team` and replace its members, after checking that the team's owner owns
    every monster. The caller holds the row lock of the team.

    :param owns_all: `(player_id, monster_ids) -> bool`; the monsters are on the players' server,
        so the check cannot be a join or a foreign key. A monster is never taken away from a
        player, so what the check saw cannot change before the slots are written.
    """
    if not owns_all(team["player_id"], members):
        abort(409, "team members must belong to the team owner")
    if name is not None:
        team = repository.update(cursor, "teams", team["id"], {"name": name})
    cursor.execute(
        sql.SQL("DELETE FROM {} WHERE team_id = %s").format(table_ref("team_slots")),
        [team["id"]],
    )
    for slot, member in enumerate(members, start=1):
        repository.insert(
            cursor, "team_slots", {"team_id": team["id"], "slot": slot, "player_monster_id": member}
        )
    return {"id": team["id"], "name": team["name"], "member_ids": members}


def replace_team_slots(
    cursor, team_id: int, members: list[int], name: str | None, owns_all
) -> dict:
    """Rename a team and replace its members in ONE transaction (the row lock serialises
    concurrent edits)."""
    cursor.execute(
        sql.SQL("SELECT * FROM {} WHERE id = %s FOR UPDATE").format(table_ref("teams")), [team_id]
    )
    team = cursor.fetchone()
    if team is None:
        abort(404, "team not found")
    return _set_members(cursor, team, members, name, owns_all)


def create_team(cursor, player_id: str, name: str, members: list[int], owns_all) -> dict:
    """Create a team and its members in ONE transaction: either all of it exists or none of
    it does (no half-created team, whatever fails or is lost). The per-player limit is
    enforced by a database trigger, so concurrent requests cannot exceed it."""
    team = repository.insert(cursor, "teams", {"player_id": player_id, "name": name})
    return _set_members(cursor, team, members, None, owns_all)


def team_with_members(cursor, team_id: int) -> dict | None:
    """A team row plus its `member_ids` in slot order, in ONE query; None if it does not exist."""
    cursor.execute(
        sql.SQL(
            """
            SELECT t.*, coalesce(
                       array_agg(s.player_monster_id ORDER BY s.slot) FILTER (WHERE s.id IS NOT NULL),
                       '{{}}') AS member_ids
            FROM {teams} AS t LEFT JOIN {slots} AS s ON s.team_id = t.id
            WHERE t.id = %s
            GROUP BY t.id
            """
        ).format(teams=table_ref("teams"), slots=table_ref("team_slots")),
        [team_id],
    )
    row = cursor.fetchone()
    return dict(row) if row else None
