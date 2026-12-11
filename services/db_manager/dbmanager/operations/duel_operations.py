"""Friendly duels (US-27): settle a pending challenge, once, by one of its two players."""

from flask import abort
from psycopg2 import sql
from psycopg2.extras import Json

from dbmanager.storage import repository
from dbmanager.storage.sql_builder import table_ref


def settle_duel(
    cursor, duel_id: int, actor_id: str, status: str, winner_id: str | None, details: dict | None
) -> dict:
    """Move a pending duel to `resolved` (only the challenged player settles it that way) or
    `declined` (either player: declining or cancelling). A duel that is not pending is a 409."""
    duel = repository.select_one(cursor, "duels", duel_id)
    players = (duel or {}).get("challenger_id"), (duel or {}).get("challenged_id")
    if duel is None or actor_id not in {str(p) for p in players}:
        abort(404, "duel not found")
    if status == "resolved" and actor_id != str(duel["challenged_id"]):
        abort(403, "only the challenged player can answer a duel")
    cursor.execute(
        sql.SQL(
            "UPDATE {} SET status = %s, winner_id = %s, details = %s, resolved_at = now() "
            "WHERE id = %s AND status = 'pending' RETURNING *"
        ).format(table_ref("duels")),
        [status, winner_id, Json(details) if details is not None else None, duel_id],
    )
    row = cursor.fetchone()
    if row is None:
        abort(409, "the duel is no longer pending")
    return dict(row)
