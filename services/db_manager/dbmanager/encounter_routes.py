"""Routes about encounters that need one transaction: saving a result (encounters service only)
and reading a page of the history (history service only)."""

from ase_common import require_service
from flask import Blueprint, abort, g, jsonify, request

from . import encounter_history, encounter_results, validation
from .access_policy import TABLES, authorize
from .connections import transaction

bp = Blueprint("encounter_routes", __name__)


@bp.get("/db/encounters/history")
@require_service("history")
def history_page():
    """GET /db/encounters/history: a page of one player's encounters, newest first."""
    authorize(g.caller, "encounters", "select")
    player_id = validation.row_id("players", request.args.get("player_id"))
    before = request.args.get("before")
    before = validation.row_id("encounters", before) if before is not None else None
    try:
        limit = int(request.args.get("limit", 51))
    except ValueError:
        abort(400, "limit must be an integer")
    if not 1 <= limit <= 201:
        abort(400, "limit must be between 1 and 201")
    with transaction(g.caller) as cursor:
        return jsonify(encounter_history.encounter_history(cursor, player_id, before, limit))


@bp.post("/db/encounters/resolution")
@require_service("encounters")
def record_encounter():
    """POST /db/encounters/resolution: save an encounter and apply its result to the player."""
    body = validation.require_object(request.get_json(silent=True), "body")
    spec = TABLES["encounters"]
    values = validation.write_values("encounters", spec, body.get("encounter"), spec.writable)
    if set(values) != set(spec.writable) or not isinstance(values["details"], dict):
        abort(400, "encounter must hold every field of an encounter, details being an object")
    validation.row_id("players", values["player_id"])
    reward = body.get("reward_monster_id")
    if reward is not None:
        reward = validation.row_id("monsters", reward)
    with transaction(g.caller) as cursor:
        result = encounter_results.record_encounter(cursor, values, reward)
    return jsonify(result), 201
