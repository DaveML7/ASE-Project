"""Resolving one encounter and persisting its consequences, without any HTTP concern.

This service writes only its own data (the encounter). What the result gives the player (the
reward monster and the experience) is applied by the db-manager, in the same transaction and
with the players' rights: the amounts are decided there, not here. The rules of the fight
itself live in `encounter_rules`.
"""

from ase_common import bearer_token, monster_public
from encounter_inputs import load_members
from encounter_rules import pick_reward, resolve


def snapshot(members: list[dict], wild: dict, template: dict, outcome: dict) -> dict:
    """What is stored with the encounter: enough to explain the result forever."""
    return {
        "template": template["name"],
        "difficulty": template["difficulty"],
        "wild_monster": monster_public(wild),
        "team": [
            {
                key: member[key]
                for key in (
                    "player_monster_id",
                    "monster_id",
                    "name",
                    "element",
                    "level",
                    "attack",
                    "defence",
                    "hp",
                )
            }
            for member in members
        ],
        "resolution": outcome,
    }  # the db-manager adds `xp_gained` when it applies the result to the player


def resolve_and_save(
    db,
    call_service,
    player_id: str,
    team: dict,
    template: dict,
    wild: dict,
    reward_chance: float,
    public,
):
    """One attempt: read the collection, resolve, save; (body, None) or (None, failure)."""
    collection, members, failure = load_members(call_service, bearer_token(), player_id, team)
    if failure is not None:
        return None, failure

    outcome = resolve(members, wild, template["difficulty"])
    won = outcome["success"]
    details = snapshot(members, wild, template, outcome)

    reward = None
    if won:
        owned = {entry["monster_id"] for entry in collection}
        reward = pick_reward(
            [m for m in db.catalogue() if m["id"] not in owned], chance=reward_chance
        )
        if reward is not None:
            details["reward"] = monster_public(reward)

    saved = db.record_encounter(
        {
            "player_id": player_id,
            "team_id": team["id"],
            "template_id": template["id"],
            "wild_monster_id": wild["id"],
            "outcome": "win" if won else "loss",
            "details": details,
        },
        reward["id"] if reward is not None else None,
    )
    encounter, player = saved["encounter"], saved["player"]
    body = public(encounter)
    body["progress"] = {
        "xp_gained": encounter["details"]["xp_gained"],
        "xp": player["xp"],
        "level": player["level"],
    }
    return body, None
