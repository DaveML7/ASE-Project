"""Routes reserved for the players service that need one transaction: training a monster."""

from ase_common import json_object, require_service
from flask import Blueprint, g, jsonify

from . import monster_training, validation
from .connections import transaction

bp = Blueprint("player_routes", __name__)


@bp.post("/db/player_monsters/<monster_id>/train")
@require_service("players")
def train_monster(monster_id: str):
    """POST /db/player_monsters/<id>/train: spend a training point of the owner on the monster."""
    monster_id = validation.row_id("player_monsters", monster_id)
    player_id = validation.row_id("players", json_object().get("player_id"))
    with transaction(g.caller, "players") as cursor:
        return jsonify(monster_training.train_monster(cursor, player_id, monster_id))
