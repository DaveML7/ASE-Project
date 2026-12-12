"""Reading what a request names: the encounter fields a client sees, the team and template of a
start request, and a duel the caller takes part in. Shared by the routes in `app.py`."""

from ase_common import bearer_token, error, is_row_id, json_object, run_concurrently
from encounter_inputs import load_team, load_template
from flask import g


def public_encounter(encounter: dict) -> dict:
    """The fields of an encounter a client may see."""
    return {
        key: encounter[key]
        for key in ("id", "template_id", "team_id", "wild_monster_id", "outcome", "details")
    } | {"created_at": encounter.get("created_at")}


def team_and_template(db, call_service):
    """Read `team_id` and `template_id` from the body and load both: `((team, template, wild),
    None)`, or `((None, None, None), failure)` with an error answer ready to send.

    The team (teams service) and the template (database) are independent, so both are fetched at
    the same time.
    """
    body = json_object()
    team_id, template_id = body.get("team_id"), body.get("template_id")
    if not (is_row_id(team_id) and is_row_id(template_id)):
        return (None, None, None), error(400, "team_id and template_id must be positive integers")
    token = bearer_token()
    (team, team_failure), (template, wild, template_failure) = run_concurrently(
        lambda: load_team(call_service, token, str(g.player_id), team_id),
        lambda: load_template(db, template_id),
    )
    failure = team_failure if team_failure is not None else template_failure
    return (team, template, wild), failure


def my_duel(db, duel_id: int):
    """`(row, None)` if the caller is one of the two players of the duel, else a 404."""
    row = db.get("duels", duel_id)
    if row is None or str(g.player_id) not in {
        str(row["challenger_id"]),
        str(row["challenged_id"]),
    }:
        return None, error(404, "duel not found")
    return row, None
