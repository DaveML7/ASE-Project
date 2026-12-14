"""Interactive battles without any HTTP routing: open one, play an action, end it.

The state of the fight is saved after every action (the db-manager checks the `turn` counter, so
parallel actions cannot both apply). When an action ends the battle, the result is saved like any
other encounter, and the battle is closed in the same transaction (see
`db-manager/encounter_results.py`), so a battle can never end twice or end without its result.
"""

import logging

from ase_common import DbError, bearer_token, error, log_event, monster_public, retry_on_conflict
from battle_rules import BattleRuleError, available_actions, perform, start_state
from encounter_inputs import load_members, player_faction, progress_view
from encounter_resolution import snapshot
from encounter_rules import pick_reward, reward_info

audit = logging.getLogger("encounters.audit")
MAX_ATTEMPTS = 3
REWARD_CONSTRAINT = "player_monsters_player_id_monster_id_key"  # two wins picked the same reward
ALREADY_OPEN = "you already have an open battle: play it or flee first"


def battle_view(row: dict) -> dict:
    """A battle as a client sees it."""
    state = row["state"]
    wild = state["wild"]
    return {
        "id": row["id"],
        "status": row["status"],
        "turn": row["turn"],
        "template": state["template"],
        "wild_monster": {
            "monster_id": wild["monster_id"],
            "name": wild["name"],
            "element": wild["element"],
            "rarity": wild["rarity"],
            "hp": wild["hp"],
            "max_hp": wild["max_hp"],
            "image_url": f"/monsters/{wild['monster_id']}/image",
        },
        "team": [
            {key: member[key] for key in ("player_monster_id", "name", "level", "hp", "max_hp")}
            for member in state["team"]
        ],
        "available_actions": available_actions(state, row["status"]),
        "log": state["log"],
        "encounter_id": row["encounter_id"],
    }


def open_battle(db, call_service, player_id: str, team: dict, template: dict, wild: dict):
    """Open a battle for one of the player's teams: `(view, None)` or `(None, failure)`."""
    collection, members, failure = load_members(call_service, bearer_token(), player_id, team)
    if failure is not None:
        return None, failure
    owned = {entry["monster_id"] for entry in collection}
    state = start_state(members, wild, template, can_capture=wild["id"] not in owned)
    try:
        row = db.open_battle(
            {
                "player_id": player_id,
                "team_id": team["id"],
                "template_id": template["id"],
                "wild_monster_id": wild["id"],
                "state": state,
            }
        )
    except DbError as exc:
        if exc.status_code == 409:
            return None, error(409, ALREADY_OPEN)
        raise
    log_event(
        audit,
        "battle opened",
        battle=row["id"],
        player=str(player_id)[:8],
        template=template["id"],
        difficulty=template["difficulty"],
    )
    return battle_view({**row, "encounter_id": None}), None


def play(db, call_service, player_id: str, row: dict, action: str, reward_chance: float, public):
    """Play one action of an open battle: `(body, None)` or `(None, failure)`.

    The body is the battle after the action; when the action ended it, `result` holds the saved
    encounter and the player's progress.
    """
    try:
        state, ended = perform(row["state"], action)
    except BattleRuleError as exc:
        return None, error(exc.status, str(exc))
    if ended is None:
        try:
            saved = db.advance_battle(row["id"], player_id, row["turn"], state)
        except DbError as exc:
            if exc.status_code == 409:
                return None, error(409, "the battle changed: reload it and choose again")
            raise
        return battle_view({**saved, "encounter_id": None}), None
    return _finish(db, call_service, player_id, row, state, ended, reward_chance, public)


# A concurrent win can take the reward first; the unique constraint refuses the loser, which re-reads
# the collection and picks again (the battle is still open: nothing of the failed attempt stays).
@retry_on_conflict(REWARD_CONSTRAINT, MAX_ATTEMPTS)
def _finish(db, call_service, player_id, row, state, ended, reward_chance, public):
    """Save the result of a battle that has just ended, and close the battle with it."""
    outcome, wild = ended["outcome"], db.catalogue_by_id()[state["wild"]["monster_id"]]
    reward = None
    unowned = 0
    if outcome == "win":
        response = call_service(
            "players", "GET", f"/internal/players/{player_id}/monsters", user_token=bearer_token()
        )
        if response.status_code != 200:
            return None, error(502, "could not read your collection")
        owned = {entry["monster_id"] for entry in response.json()}
        left = [m for m in db.catalogue() if m["id"] not in owned]
        unowned = len(left)
        if ended["captured"]:
            reward = None if wild["id"] in owned else wild
        else:
            faction = player_faction(call_service, bearer_token(), player_id)
            reward = pick_reward(left, chance=reward_chance, faction=faction)
    members = [{**member, "hp": member["max_hp"]} for member in state["team"]]
    template = {"name": state["template"]["name"], "difficulty": state["template"]["difficulty"]}
    details = snapshot(
        members,
        wild,
        template,
        {
            "mode": "battle",
            "turns": state["turns"],
            "captured": ended["captured"],
            "log": state["log"],
        },
    )
    if reward is not None:
        details["reward"] = monster_public(reward)
    details.update(reward_info(outcome, ended["captured"], reward, unowned, reward_chance))
    saved = db.record_encounter(
        {
            "player_id": player_id,
            "team_id": row["team_id"],
            "template_id": row["template_id"],
            "wild_monster_id": row["wild_monster_id"],
            "outcome": outcome,
            "details": details,
        },
        reward["id"] if reward is not None else None,
        battle={"id": row["id"], "turn": row["turn"], "state": state},
        member_ids=[member["player_monster_id"] for member in members],
    )
    encounter, player = saved["encounter"], saved["player"]
    finished = {
        **row,
        "state": state,
        "status": "finished",
        "turn": row["turn"] + 1,
        "encounter_id": encounter["id"],
    }
    log_event(
        audit,
        "battle finished",
        battle=row["id"],
        encounter=encounter["id"],
        player=str(player_id)[:8],
        outcome=outcome,
        turns=state["turns"],
        captured=ended["captured"],
        reward=reward["name"] if reward else None,
    )
    body = battle_view(finished)
    body["result"] = public(encounter) | {"progress": progress_view(encounter, player, members)}
    return body, None
