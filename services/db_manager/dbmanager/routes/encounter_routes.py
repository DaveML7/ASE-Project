"""Routes about encounters that need more than a generic statement, for the encounters service:
saving a result, opening and advancing a battle, settling a duel; and, for the history service,
reading a page of the history."""

from ase_common import require_service
from flask import Blueprint, abort, g, jsonify, request

from dbmanager.access_policy import TABLES, authorize
from dbmanager.operations import (
    battle_operations,
    duel_operations,
    encounter_history,
    encounter_results,
)
from dbmanager.operations.team_operations import MAX_TEAM_SIZE
from dbmanager.storage import validation
from dbmanager.storage.connections import transaction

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
    with transaction(g.caller, "encounters") as cursor:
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
    battle = body.get("battle")
    if battle is not None:
        battle = _battle_ref(battle)
    members = _member_ids(body.get("member_ids"))
    return jsonify(encounter_results.record_encounter(values, reward, battle, members)), 201


def _member_ids(value) -> list[int]:
    """The ids of the player's monsters that fought: one to three distinct, valid ids."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_TEAM_SIZE:
        abort(400, f"member_ids must contain one to {MAX_TEAM_SIZE} ids")
    if not all(isinstance(member, int) and not isinstance(member, bool) for member in value):
        abort(400, "member_ids must be integers")
    ids = [validation.row_id("player_monsters", member) for member in value]
    if len(set(ids)) != len(ids):
        abort(400, "member_ids must be distinct")
    return ids


def _battle_ref(battle) -> dict:
    """`{"id", "turn", "state"}` of a battle, checked."""
    battle = validation.require_object(battle, "battle")
    turn = battle.get("turn")
    if not isinstance(turn, int) or isinstance(turn, bool) or turn < 0:
        abort(400, "battle.turn must be a non-negative integer")
    state = validation.require_object(battle.get("state"), "battle.state")
    return {"id": validation.row_id("battles", battle.get("id")), "turn": turn, "state": state}


@bp.post("/db/battles/open")
@require_service("encounters")
def open_battle():
    """POST /db/battles/open: open a battle for a player (409 if one is already open)."""
    spec = TABLES["battles"]
    body = validation.require_object(request.get_json(silent=True), "body")
    values = validation.require_object(body.get("battle"), "battle")
    if set(values) != set(spec.writable):
        abort(400, "battle must hold exactly: " + ", ".join(sorted(spec.writable)))
    values = {**values, "player_id": validation.row_id("players", values["player_id"])}
    for column in ("team_id", "template_id", "wild_monster_id"):
        values[column] = validation.row_id("battles", values[column])
    if not isinstance(values["state"], dict):
        abort(400, "battle.state must be an object")
    with transaction(g.caller, "encounters") as cursor:
        return jsonify(battle_operations.open_battle(cursor, values)), 201


@bp.post("/db/battles/<battle_id>/advance")
@require_service("encounters")
def advance_battle(battle_id: str):
    """POST /db/battles/<id>/advance: save the state after an action (409 if the turn moved on)."""
    body = validation.require_object(request.get_json(silent=True), "body")
    ref = _battle_ref({**body, "id": battle_id})
    player_id = validation.row_id("players", body.get("player_id"))
    with transaction(g.caller, "encounters") as cursor:
        row = battle_operations.advance_battle(
            cursor, ref["id"], player_id, ref["turn"], ref["state"]
        )
    return jsonify(row)


@bp.post("/db/duels/<duel_id>/settle")
@require_service("encounters")
def settle_duel(duel_id: str):
    """POST /db/duels/<id>/settle: resolve or decline a pending duel, once."""
    body = validation.require_object(request.get_json(silent=True), "body")
    status = body.get("status")
    if status not in ("resolved", "declined"):
        abort(400, "status must be 'resolved' or 'declined'")
    winner = body.get("winner_id")
    details = body.get("details")
    if status == "resolved":
        winner = validation.row_id("players", winner)
        details = validation.require_object(details, "details")
    elif winner is not None or details is not None:
        abort(400, "a declined duel has no winner and no details")
    actor = validation.row_id("players", body.get("actor_id"))
    with transaction(g.caller, "encounters") as cursor:
        row = duel_operations.settle_duel(
            cursor, validation.row_id("duels", duel_id), actor, status, winner, details
        )
    return jsonify(row)
