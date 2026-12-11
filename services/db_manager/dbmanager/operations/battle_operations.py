"""Interactive battles (US-21, US-22): open one, save an action, close it with its result.

A battle row holds the whole state of the fight as JSON and a `turn` counter that works as a
version: an action is saved only if the turn is still the one it was computed from, so two
parallel actions cannot both apply and a stale one is refused with a 409.
"""

from flask import abort
from psycopg2 import sql
from psycopg2.extras import Json

from dbmanager.storage import repository
from dbmanager.storage.sql_builder import table_ref

STALE_AFTER_MINUTES = 30  # an open battle nobody has played for this long is abandoned


def open_battle(cursor, values: dict) -> dict:
    """Open a battle for a player (an abandoned old one is closed first).

    The database refuses a second open battle of the same player with a 409.
    """
    cursor.execute(
        sql.SQL(
            "UPDATE {} SET status = 'abandoned' WHERE player_id = %s AND status = 'open' "
            "AND updated_at < now() - make_interval(mins => %s)"
        ).format(table_ref("battles")),
        [values["player_id"], STALE_AFTER_MINUTES],
    )
    return repository.insert(cursor, "battles", values)


def advance_battle(cursor, battle_id: int, player_id: str, turn: int, state: dict) -> dict:
    """Save the state after an action, if the battle is open and still at `turn`."""
    return _update_open_battle(cursor, "", [Json(state)], battle_id, player_id, turn)


def close_battle(
    cursor, battle_id: int, player_id: str, turn: int, state: dict, encounter_id: int
) -> dict:
    """Finish a battle with its final state and the encounter that holds the result."""
    return _update_open_battle(
        cursor,
        "status = 'finished', encounter_id = %s, ",
        [encounter_id, Json(state)],
        battle_id,
        player_id,
        turn,
    )


def _update_open_battle(cursor, extra_set: str, values: list, battle_id, player_id, turn) -> dict:
    """Compare and set: move an open battle of `player_id` from `turn` to the next one, with the
    new state and the `extra_set` assignments (fixed SQL text, never user input). A battle that is
    no longer open or has moved on is a 409."""
    cursor.execute(
        sql.SQL(
            "UPDATE {} SET {}turn = turn + 1, state = %s, updated_at = now() "
            "WHERE id = %s AND player_id = %s AND status = 'open' AND turn = %s RETURNING *"
        ).format(table_ref("battles"), sql.SQL(extra_set)),
        [*values, battle_id, player_id, turn],
    )
    row = cursor.fetchone()
    if row is None:
        abort(409, "the battle changed or is no longer open")
    return dict(row)
