"""Resolving one encounter and persisting its consequences, without any HTTP concern.

This service writes only its own data (the encounter). What the result gives the player (the
reward monster and the experience) is applied by the db-manager, in the same transaction and
with the players' rights: the amounts are decided there, not here. The rules of the fight
itself live in `encounter_rules`.
"""

import logging

from ase_common import bearer_token, log_event, monster_public
from encounter_inputs import load_members, member_snapshot, player_faction, progress_view
from encounter_rules import pick_reward, resolve, reward_info

audit = logging.getLogger("encounters.audit")


def snapshot(members: list[dict], wild: dict, template: dict, outcome: dict) -> dict:
    """What is stored with the encounter: enough to explain the result forever."""
    return {
        "template": template["name"],
        "difficulty": template["difficulty"],
        "wild_monster": monster_public(wild),
        "team": member_snapshot(members),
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
    unowned = 0
    if won:
        owned = {entry["monster_id"] for entry in collection}
        left = [m for m in db.catalogue() if m["id"] not in owned]
        unowned = len(left)
        faction = player_faction(call_service, bearer_token(), player_id)
        reward = pick_reward(left, chance=reward_chance, faction=faction)
        if reward is not None:
            details["reward"] = monster_public(reward)
    details.update(reward_info("win" if won else "loss", False, reward, unowned, reward_chance))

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
        member_ids=[member["player_monster_id"] for member in members],
    )
    encounter, player = saved["encounter"], saved["player"]
    log_event(
        audit,
        "encounter resolved",
        encounter=encounter["id"],
        player=str(player_id)[:8],
        template=template["id"],
        difficulty=template["difficulty"],
        outcome=encounter["outcome"],
        power=outcome["team_power"],
        score=outcome["score"],
        threshold=outcome["threshold"],
        reward=reward["name"] if reward else None,
    )
    body = public(encounter)
    body["progress"] = progress_view(encounter, player, members)
    return body, None
