"""Route reserved for the players service that needs more than one generic statement: reading a
player's friendships with the other players' names (US-26)."""

from ase_common import require_service
from flask import Blueprint, g, jsonify

from dbmanager.operations import friend_operations
from dbmanager.storage import validation
from dbmanager.storage.connections import transaction

bp = Blueprint("player_routes", __name__)


@bp.get("/db/players/<player_id>/friends")
@require_service("players")
def friends(player_id: str):
    """GET /db/players/<id>/friends: the player's friendships, with the other player's name."""
    player_id = validation.row_id("players", player_id)
    with transaction(g.caller, "players") as cursor:
        return jsonify(friend_operations.friends_of(cursor, player_id))
