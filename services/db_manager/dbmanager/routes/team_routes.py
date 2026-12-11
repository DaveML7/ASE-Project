"""Routes of the teams service that need one transaction: create a team, replace its members,
read a team with its members. Reserved for the teams service."""

from ase_common import json_object, require_service
from flask import Blueprint, abort, g, jsonify

from dbmanager.operations import team_operations
from dbmanager.storage import references, validation
from dbmanager.storage.connections import transaction

bp = Blueprint("team_routes", __name__)


def _team_members(body: dict) -> list[int]:
    """The `member_ids` of a team request: 1-3 distinct, valid player-monster ids."""
    members = body.get("member_ids")
    if not isinstance(members, list) or not 1 <= len(members) <= team_operations.MAX_TEAM_SIZE:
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
    with transaction(g.caller, "teams") as cursor:
        team = team_operations.team_with_members(cursor, team_id)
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
    with transaction(g.caller, "teams") as cursor:
        return jsonify(
            team_operations.replace_team_slots(cursor, team_id, members, name, references.owns_all)
        )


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
    references.check_references("teams", {"player_id": player_id})
    with transaction(g.caller, "teams") as cursor:
        return jsonify(
            team_operations.create_team(cursor, player_id, name, members, references.owns_all)
        ), 201
