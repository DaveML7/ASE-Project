"""encounters: browse, start and read encounters (US-17..US-20), play them action by action
(US-21, US-22) and duel a friend (US-27). Routes only; the work is in `encounter_resolution`,
`battle_flow` and `duel_flow`, the rules in `encounter_rules`, `battle_rules` and `duel_rules`."""

from ase_common import (
    DB,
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
    with_json_body,
)
from battle_flow import battle_view, open_battle, play
from duel_flow import answer, challenge, decline, duel_view, list_duels
from encounter_requests import my_duel, public_encounter, team_and_template
from encounter_resolution import resolve_and_save
from encounter_rules import REWARD_CHANCE
from flask import g, jsonify

app = create_app("encounters")
db = DB()

MAX_ATTEMPTS = 3
TEMPLATES_MAX_AGE = 30
REWARD_CONSTRAINT = "player_monsters_player_id_monster_id_key"


@app.get("/encounters")
@require_jwt
@cacheable(TEMPLATES_MAX_AGE, public=False)  # private: the list is behind a login
def available_encounters():
    """GET /encounters: The encounters the player can start.

    Private cache for 30 seconds.

    :return: 200 OK: The encounter templates, each with its wild monster.
        401 (the usual JSON error: bad input, no token, rate limit)
    """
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
        db, call_service, str(g.player_id), team, template, wild, REWARD_CHANCE, public_encounter
    )


@app.post("/encounters")
@require_jwt
def start_encounter():
    """POST /encounters: Start an encounter with one of the player's teams.

    The backend resolves the encounter (team power, element advantage and a random roll against
    the difficulty of the template) and, in ONE transaction, stores the result, the optional
    reward and the experience. The client never sends an outcome. A win gives 10 XP plus 10 per
    difficulty point of the template (20 to 110) and may award a monster the player does not
    own; a loss gives 5 XP. Limited to 30 per minute.

    :param body: JSON object; required: team_id, template_id
    :return: 201 Created: The encounter was resolved and saved.
        404 Not Found: Unknown team (or not the player's) or unknown template.
        409 Conflict: A concurrent encounter took the same reward; retry.
        422 Unprocessable Entity: The syntax is valid but the game rules refuse it;
            `violations` lists every rule broken.
        400, 401, 429 (the usual JSON error: bad input, no token, rate limit)
    """
    (team, template, wild), failure = team_and_template(db, call_service)
    if failure is not None:
        return failure
    result, failure = _resolve(team, template, wild)
    return failure if failure is not None else created(result, f"/encounters/{result['id']}")


@app.get("/encounters/<id:encounter_id>")
@require_jwt
def encounter(encounter_id: int):
    """GET /encounters/<id:encounter_id>: One of the player's encounters, as it was resolved.

    :param encounter_id: path parameter, Id of one of the player's encounters.
    :return: 200 OK: The encounter with its full snapshot.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    row = db.get("encounters", encounter_id)
    if row is None or str(row["player_id"]) != str(g.player_id):
        return error(404, "encounter not found")
    return jsonify(public_encounter(row))


# ------------------------------------------------------------------ interactive battles
# US-21 (leave an encounter) and US-22 (choose attack or capture): the encounter is played action
# by action; the instant `POST /encounters` above stays for a one-request fight.
my_battle = owned_resource(
    lambda battle_id: db.get("battles", battle_id), not_found="battle not found", key="battle"
)


@app.post("/encounters/battles")
@require_jwt
def start_battle():
    """POST /encounters/battles: Open an interactive battle (US-21, US-22).

    Like `POST /encounters`, but the fight is played action by action: `attack`, `capture` or
    `flee`. A player has at most one open battle (an abandoned one expires after 30 minutes).

    :param body: JSON object; required: team_id, template_id
    :return: 201 Created: The battle is open.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        400, 401, 429 (the usual JSON error: bad input, no token, rate limit)
    """
    (team, template, wild), failure = team_and_template(db, call_service)
    if failure is not None:
        return failure
    view, failure = open_battle(db, call_service, str(g.player_id), team, template, wild)
    return failure if failure is not None else created(view, f"/encounters/battles/{view['id']}")


@app.get("/encounters/battles/current")
@require_jwt
def current_battle():
    """GET /encounters/battles/current: The player's open battle, to resume it (US-21).

    :return: 200 OK: The open battle.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    rows = db.select("battles", player_id=g.player_id, status="open", limit=1)
    return jsonify(battle_view(rows[0])) if rows else error(404, "no open battle")


@app.get("/encounters/battles/<id:battle_id>")
@require_jwt
@my_battle
def battle(battle):
    """GET /encounters/battles/<id:battle_id>: One of the player's battles.

    :param battle_id: path parameter, Id of one of the player's battles.
    :return: 200 OK: The battle.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    return jsonify(battle_view(battle))


@app.post("/encounters/battles/<id:battle_id>/actions")
@require_jwt
@with_json_body  # a malformed body is refused before the database is read
@my_battle
def battle_action(body, battle):
    """POST /encounters/battles/<id:battle_id>/actions: Attack, try to capture or flee (US-21, US-22).

    `attack` trades blows with the wild monster; `capture` tries to tame it (the chance grows as
    its hit points drop; not allowed for a monster the player already owns); `flee` succeeds
    half of the time and then ends the battle with outcome `fled` and no experience. When the
    action ends the battle the answer also carries `result`, the saved encounter and the
    player's progress. Two parallel actions cannot both apply: the second one gets `409`.

    :param battle_id: path parameter, Id of one of the player's battles.
    :param body: JSON object; required: action
    :return: 200 OK: The battle after the action.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        400, 401 (the usual JSON error: bad input, no token, rate limit)
    """
    action = body.get("action")
    if not isinstance(action, str):
        return error(400, "action must be a string: attack, capture or flee")
    if battle["status"] != "open":
        return error(409, "the battle is over")
    result, failure = play(
        db, call_service, str(g.player_id), battle, action, REWARD_CHANCE, public_encounter
    )
    return failure if failure is not None else jsonify(result)


# ------------------------------------------------------------------------ friendly duels
@app.post("/encounters/duels")
@require_jwt
def challenge_friend():
    """POST /encounters/duels: Challenge a friend with one of the player's teams (US-27).

    Only friends can be challenged. The challenger's team is saved and stays hidden until the
    friend answers. A duel gives no experience and no reward.

    :param body: JSON object; required: friend_id, team_id
    :return: 201 Created: The challenge was sent.
        403 Forbidden: The request is valid but the player may not do it (for example
            challenging somebody who is not a friend).
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        400, 401, 429 (the usual JSON error: bad input, no token, rate limit)
    """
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
    """GET /encounters/duels: Challenges the player sent and received (US-27).

    :return: 200 OK: The duels, newest first.
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    return jsonify(list_duels(db, str(g.player_id)))


@app.get("/encounters/duels/<id:duel_id>")
@require_jwt
def one_duel(duel_id: int):
    """GET /encounters/duels/<id:duel_id>: A duel the player takes part in (US-27).

    :param duel_id: path parameter, Id of a duel the player takes part in.
    :return: 200 OK: The duel.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    row, failure = my_duel(db, duel_id)
    return failure if failure is not None else jsonify(duel_view(row, str(g.player_id)))


@app.post("/encounters/duels/<id:duel_id>/accept")
@require_jwt
@with_json_body
def accept_duel(body, duel_id: int):
    """POST /encounters/duels/<id:duel_id>/accept: Fight a challenge with one of the player's teams (US-27).

    :param duel_id: path parameter, Id of a duel the player takes part in.
    :param body: JSON object; required: team_id
    :return: 200 OK: The duel was fought; the answer names the winner.
        403 Forbidden: The request is valid but the player may not do it (for example
            challenging somebody who is not a friend).
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        400, 401, 429 (the usual JSON error: bad input, no token, rate limit)
    """
    team_id = body.get("team_id")
    if not is_row_id(team_id):
        return error(400, "team_id must be a positive integer")
    row, failure = my_duel(db, duel_id)
    if failure is None:
        view, failure = answer(db, call_service, str(g.player_id), row, team_id)
    return failure if failure is not None else jsonify(view)


@app.post("/encounters/duels/<id:duel_id>/decline")
@require_jwt
def decline_duel(duel_id: int):
    """POST /encounters/duels/<id:duel_id>/decline: Decline a challenge, or cancel one the player sent (US-27).

    :param duel_id: path parameter, Id of a duel the player takes part in.
    :return: 200 OK: The duel is declined.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    row, failure = my_duel(db, duel_id)
    if failure is None:
        view, failure = decline(db, str(g.player_id), row)
    return failure if failure is not None else jsonify(view)
