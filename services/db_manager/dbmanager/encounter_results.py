"""Saving the result of an encounter: the one place where an encounter touches a player's data.

The encounters service never writes to the players' tables. It hands the result to this module,
which runs in ONE transaction: the encounter row as the encounters role, then the consequences
(reward monster, experience) as the PLAYERS role. The rules about what a player gains are
decided here, on the players' side, not sent by the caller: experience depends only on the
outcome, and only a win can carry a reward.
"""

from flask import abort

from . import repository
from .connections import act_as

XP_BY_OUTCOME = {"win": 20, "loss": 5}  # the level is derived from the XP by the database


def record_encounter(cursor, values: dict, reward_monster_id: int | None) -> dict:
    """Save an encounter and apply its consequences to the player; return both rows.

    :param values: the encounter row (player, team, template, wild monster, outcome, details)
    :param reward_monster_id: the monster won, only allowed when the outcome is a win
    :return: `{"encounter": row, "player": {"id", "xp", "level"}}`
    """
    outcome = values["outcome"]
    if outcome not in XP_BY_OUTCOME:
        abort(400, "outcome must be 'win' or 'loss'")
    if reward_monster_id is not None and outcome != "win":
        abort(400, "only a win can carry a reward")
    xp = XP_BY_OUTCOME[outcome]
    details = {**values["details"], "xp_gained": xp}
    encounter = repository.insert(cursor, "encounters", {**values, "details": details})

    act_as(cursor, "players")  # from here on the database applies the players' own rights
    if reward_monster_id is not None:
        repository.insert(
            cursor,
            "player_monsters",
            {"player_id": values["player_id"], "monster_id": reward_monster_id, "source": "reward"},
        )
    player = repository.increment(cursor, "players", values["player_id"], "xp", xp)
    if player is None:
        abort(404, f"no row {values['player_id']} in players")
    return {"encounter": encounter, "player": player}
