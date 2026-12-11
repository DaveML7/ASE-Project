"""Training a monster (US-13): spend a training point to raise its level by one.

A player earns one training point for every level of the player (level 1 has none) and spends
one for every level a monster gains above 1. The points are counted from the data, never stored,
so they cannot drift: `points = player level - 1 - sum(monster level - 1)`. The player's row is
locked while the points are checked, so two parallel trainings cannot spend the same point.
"""

from flask import abort
from psycopg2 import sql

from dbmanager.storage import repository
from dbmanager.storage.sql_builder import table_ref

MAX_MONSTER_LEVEL = 100


def training_points(cursor, player_id: str) -> int | None:
    """The unspent points of a player (None if the player does not exist); the caller holds the lock."""
    cursor.execute(
        sql.SQL("SELECT level FROM {} WHERE id = %s FOR UPDATE").format(table_ref("players")),
        [player_id],
    )
    player = cursor.fetchone()
    if player is None:
        return None
    cursor.execute(
        sql.SQL("SELECT coalesce(sum(level - 1), 0) AS spent FROM {} WHERE player_id = %s").format(
            table_ref("player_monsters")
        ),
        [player_id],
    )
    return player["level"] - 1 - int(cursor.fetchone()["spent"])


def train_monster(cursor, player_id: str, player_monster_id: int) -> dict:
    """Raise the level of one of the player's monsters by one, if a point is left.

    :return: `{"player_monster_id", "level", "training_points"}` after the training
    """
    points = training_points(cursor, player_id)
    if points is None:
        abort(404, "player not found")
    monster = repository.select_one(cursor, "player_monsters", player_monster_id)
    if monster is None or str(monster["player_id"]) != str(player_id):
        abort(404, "monster not found")
    if monster["level"] >= MAX_MONSTER_LEVEL:
        abort(409, "the monster is already at the maximum level")
    if points < 1:
        abort(409, "no training points left")
    trained = repository.increment(cursor, "player_monsters", player_monster_id, "level", 1)
    return {
        "player_monster_id": player_monster_id,
        "level": trained["level"],
        "training_points": points - 1,
    }
