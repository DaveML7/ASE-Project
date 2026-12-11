"""Routes reserved for the players service that need more than one generic statement: training a
monster (US-13) and reading a player's friendships with the other players' names (US-26)."""

from ase_common import json_object, require_service
from flask import Blueprint, g, jsonify

from dbmanager.operations import friend_operations, monster_training
from dbmanager.storage import validation
from dbmanager.storage.connections import transaction

bp = Blueprint("player_routes", __name__)


@bp.post("/db/player_monsters/<monster_id>/train")
@require_service("players")
def train_monster(monster_id: str):
    """POST /db/player_monsters/<id>/train: spend a training point of the owner on the monster."""
    monster_id = validation.row_id("player_monsters", monster_id)
    player_id = validation.row_id("players", json_object().get("player_id"))
    with transaction(g.caller, "players") as cursor:
        return jsonify(monster_training.train_monster(cursor, player_id, monster_id))


@bp.get("/db/players/<player_id>/friends")
@require_service("players")
def friends(player_id: str):
    """GET /db/players/<id>/friends: the player's friendships, with the other player's name."""
    player_id = validation.row_id("players", player_id)
    with transaction(g.caller, "players") as cursor:
        return jsonify(friend_operations.friends_of(cursor, player_id))
