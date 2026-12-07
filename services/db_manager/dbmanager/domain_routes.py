"""Routes that are more than one generic statement: each runs in ONE transaction and is reserved
for the service that needs it (teams, history, auth)."""

from ase_common import json_object, require_service
from flask import Blueprint, abort, g, jsonify, request

from . import domain_operations, encounter_results, validation
from .access_policy import TABLES, authorize
from .connections import transaction

bp = Blueprint("domain", __name__)


def _team_members(body: dict) -> list[int]:
    """The `member_ids` of a team request: 1-3 distinct, valid player-monster ids."""
    members = body.get("member_ids")
    if not isinstance(members, list) or not 1 <= len(members) <= domain_operations.MAX_TEAM_SIZE:
        abort(400, "member_ids must contain one to three IDs")
    if not all(type(member) is int for member in members):
        abort(400, "member IDs must be integers")
    members = [validation.row_id("player_monsters", member) for member in members]
    if len(set(members)) != len(members):
        abort(400, "member IDs must be distinct")
    return members


@bp.get("/db/teams/<team_id>/with-slots")
@require_service("teams")
def team_with_members(team_id: str):
    """GET /db/teams/<id>/with-slots: one team and its members in a single query."""
    team_id = validation.row_id("teams", team_id)
    with transaction(g.caller) as cursor:
        team = domain_operations.team_with_members(cursor, team_id)
    if team is None:
        abort(404, "team not found")
    return jsonify(team)


@bp.put("/db/teams/<team_id>/slots")
@require_service("teams")
def replace_team_slots(team_id: str):
    """PUT /db/teams/<id>/slots: rename a team and replace its members in one transaction."""
    team_id = validation.row_id("teams", team_id)
    body = json_object()
    members = _team_members(body)
    name = body.get("name")
    if name is not None and (not isinstance(name, str) or len(name) > 40):
        abort(400, "name must be a string of at most 40 characters")
    with transaction(g.caller) as cursor:
        return jsonify(domain_operations.replace_team_slots(cursor, team_id, members, name))


@bp.post("/db/teams/with-slots")
@require_service("teams")
def create_team():
    """POST /db/teams/with-slots: create a team and its members in one transaction."""
    body = json_object()
    player_id = validation.row_id("players", body.get("player_id"))
    members = _team_members(body)
    name = body.get("name")
    if not isinstance(name, str) or not 0 < len(name) <= 40:
        abort(400, "name must be a string of 1 to 40 characters")
    with transaction(g.caller) as cursor:
        return jsonify(domain_operations.create_team(cursor, player_id, name, members)), 201


@bp.delete("/db/revoked_tokens/expired")
@require_service("auth")
def purge_revocations():
    """DELETE /db/revoked_tokens/expired: remove the revocations whose token has expired."""
    with transaction(g.caller) as cursor:
        return jsonify(deleted=domain_operations.purge_expired_revocations(cursor))


@bp.get("/db/encounters/history")
@require_service("history")
def encounter_history():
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
        return jsonify(domain_operations.encounter_history(cursor, player_id, before, limit))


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
