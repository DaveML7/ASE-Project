"""encounters: browse, start and read encounters (US-17..US-20), play them action by action
(US-21, US-22) and duel a friend (US-27). Routes only; the work is in `encounter_resolution`,
`battle_flow` and `duel_flow`, the rules in `encounter_rules`, `battle_rules` and `duel_rules`."""

from ase_common import (
    DB,
    bearer_token,
    cacheable,
    call_service,
    create_app,
    created,
    error,
    is_row_id,
    json_object,
    monster_public,
    owned_resource,
    require_jwt,
    retry_on_conflict,
    run_concurrently,
    with_json_body,
)
from battle_flow import battle_view, open_battle, play
from duel_flow import answer, challenge, decline, duel_view, list_duels
from encounter_inputs import load_team, load_template
from encounter_resolution import resolve_and_save
from encounter_rules import REWARD_CHANCE
from flask import g, jsonify

app = create_app("encounters")
db = DB()

MAX_ATTEMPTS = 3
TEMPLATES_MAX_AGE = 30
REWARD_CONSTRAINT = "player_monsters_player_id_monster_id_key"


def _public(encounter: dict) -> dict:
    """The fields of an encounter a client may see."""
    return {
        key: encounter[key]
        for key in ("id", "template_id", "team_id", "wild_monster_id", "outcome", "details")
    } | {"created_at": encounter.get("created_at")}


@app.get("/encounters")
@require_jwt
@cacheable(TEMPLATES_MAX_AGE, public=False)  # private: the list is behind a login
def available_encounters():
    """The encounter templates, each with its wild monster."""
    catalogue = db.catalogue_by_id()  # O(1) per template instead of a scan of the catalogue
    return [
        {
            "id": template["id"],
            "name": template["name"],
            "difficulty": template["difficulty"],
            "description": template["description"],
            "wild_monster": monster_public(wild)
            if (wild := catalogue.get(template["wild_monster_id"]))
            else None,
        }
        for template in db.select("encounter_templates", order_by="id", limit=50)
    ]


# Two concurrent wins can pick the same unowned reward; the unique constraint rejects the loser,
# which re-reads the collection and picks again. Nothing of the failed attempt stays.
@retry_on_conflict(REWARD_CONSTRAINT, MAX_ATTEMPTS)
def _resolve(team: dict, template: dict, wild: dict):
    """One attempt at resolving and saving the encounter (see `resolve_and_save`)."""
    return resolve_and_save(
        db, call_service, str(g.player_id), team, template, wild, REWARD_CHANCE, _public
    )


@app.post("/encounters")
@require_jwt
def start_encounter():
    """POST /encounters: resolve an encounter for one of the caller's teams and save the result."""
    body = json_object()
    team_id, template_id = body.get("team_id"), body.get("template_id")
    if not (is_row_id(team_id) and is_row_id(template_id)):
        return error(400, "team_id and template_id must be positive integers")

    # The team (teams service) and the template (database) are independent: fetch both at once.
    token = bearer_token()
    (team, team_failure), (template, wild, template_failure) = run_concurrently(
        lambda: load_team(call_service, token, str(g.player_id), team_id),
        lambda: load_template(db, template_id),
    )
    if team_failure is not None or template_failure is not None:
        return team_failure if team_failure is not None else template_failure

    result, failure = _resolve(team, template, wild)
    return failure if failure is not None else created(result, f"/encounters/{result['id']}")


@app.get("/encounters/<id:encounter_id>")
@require_jwt
def encounter(encounter_id: int):
    """GET /encounters/<id>: one of the player's own encounters, with its full snapshot."""
    row = db.get("encounters", encounter_id)
    if row is None or str(row["player_id"]) != str(g.player_id):
        return error(404, "encounter not found")
    return jsonify(_public(row))


# ------------------------------------------------------------------ interactive battles
# US-21 (leave an encounter) and US-22 (choose attack or capture): the encounter is played action
# by action; the instant `POST /encounters` above stays for a one-request fight.
my_battle = owned_resource(
    lambda battle_id: db.get("battles", battle_id), not_found="battle not found", key="battle"
)


@app.post("/encounters/battles")
@require_jwt
def start_battle():
    """POST /encounters/battles: open a battle with one of the caller's teams."""
    body = json_object()
    team_id, template_id = body.get("team_id"), body.get("template_id")
    if not (is_row_id(team_id) and is_row_id(template_id)):
        return error(400, "team_id and template_id must be positive integers")
    token = bearer_token()
    (team, team_failure), (template, wild, template_failure) = run_concurrently(
        lambda: load_team(call_service, token, str(g.player_id), team_id),
        lambda: load_template(db, template_id),
    )
    if team_failure is not None or template_failure is not None:
        return team_failure if team_failure is not None else template_failure
    view, failure = open_battle(db, call_service, str(g.player_id), team, template, wild)
    return failure if failure is not None else created(view, f"/encounters/battles/{view['id']}")


@app.get("/encounters/battles/current")
@require_jwt
def current_battle():
    """GET /encounters/battles/current: the caller's open battle, if there is one."""
    rows = db.select("battles", player_id=g.player_id, status="open", limit=1)
    return jsonify(battle_view(rows[0])) if rows else error(404, "no open battle")


@app.get("/encounters/battles/<id:battle_id>")
@require_jwt
@my_battle
def battle(battle):
    """GET /encounters/battles/<id>: one of the caller's battles."""
    return jsonify(battle_view(battle))


@app.post("/encounters/battles/<id:battle_id>/actions")
@require_jwt
@my_battle
@with_json_body
def battle_action(body, battle):
    """POST /encounters/battles/<id>/actions: attack, capture or flee."""
    action = body.get("action")
    if not isinstance(action, str):
        return error(400, "action must be a string: attack, capture or flee")
    if battle["status"] != "open":
        return error(409, "the battle is over")
    result, failure = play(
        db, call_service, str(g.player_id), battle, action, REWARD_CHANCE, _public
    )
    return failure if failure is not None else jsonify(result)


# ------------------------------------------------------------------------ friendly duels
@app.post("/encounters/duels")
@require_jwt
def challenge_friend():
    """POST /encounters/duels: challenge a friend with one of the caller's teams (US-27)."""
    body = json_object()
    friend_id, team_id = body.get("friend_id"), body.get("team_id")
    if not isinstance(friend_id, str) or not is_row_id(team_id):
        return error(400, "friend_id must be a player id and team_id a positive integer")
    view, failure = challenge(
        db, call_service, str(g.player_id), g.username, str(friend_id).lower(), team_id
    )
    return failure if failure is not None else created(view, f"/encounters/duels/{view['id']}")


@app.get("/encounters/duels")
@require_jwt
def duels():
    """GET /encounters/duels: the challenges the caller sent and received, newest first."""
    return jsonify(list_duels(db, str(g.player_id)))


def _my_duel(duel_id: int):
    """`(row, None)` if the caller is one of the two players of the duel, else a 404."""
    row = db.get("duels", duel_id)
    if row is None or str(g.player_id) not in {
        str(row["challenger_id"]),
        str(row["challenged_id"]),
    }:
        return None, error(404, "duel not found")
    return row, None


@app.get("/encounters/duels/<id:duel_id>")
@require_jwt
def one_duel(duel_id: int):
    """GET /encounters/duels/<id>: a duel the caller takes part in."""
    row, failure = _my_duel(duel_id)
    return failure if failure is not None else jsonify(duel_view(row, str(g.player_id)))


@app.post("/encounters/duels/<id:duel_id>/accept")
@require_jwt
@with_json_body
def accept_duel(body, duel_id: int):
    """POST /encounters/duels/<id>/accept: fight a challenge with one of the caller's teams."""
    team_id = body.get("team_id")
    if not is_row_id(team_id):
        return error(400, "team_id must be a positive integer")
    row, failure = _my_duel(duel_id)
    if failure is None:
        view, failure = answer(db, call_service, str(g.player_id), row, team_id)
    return failure if failure is not None else jsonify(view)


@app.post("/encounters/duels/<id:duel_id>/decline")
@require_jwt
def decline_duel(duel_id: int):
    """POST /encounters/duels/<id>/decline: refuse a challenge, or cancel one the caller sent."""
    row, failure = _my_duel(duel_id)
    if failure is None:
        view, failure = decline(db, str(g.player_id), row)
    return failure if failure is not None else jsonify(view)
