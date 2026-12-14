"""Encounter resolution rules (US-18, US-19).

Documented in docs/game-rules.md. Pure functions so they can be unit tested.
"""

import random

ELEMENT_STRONG_AGAINST = {
    "fire": "nature",
    "nature": "water",
    "water": "fire",
    "air": "earth",
    "earth": "air",
}
ELEMENT_BONUS = 0.15
LEVEL_BONUS = 0.10  # every statistic grows 10% per level above 1 (both quick fight and battle)
MAX_LEVEL = 10
# The threshold is the wild monster's toughness times a factor per difficulty (1..10). The factors
# are calibrated on the ten seeded templates (tests/unit/encounters/test_balance.py): the three
# starters win about 90% of the quick fights at difficulty 1, 70% at 2, 50% at 3, and then need
# one more level every difficulty or two (50% at level 2 for difficulty 4, level 7 for 8,
# about 60% at level 10 for difficulty 10).
THRESHOLD_FACTOR = {
    1: 0.73,
    2: 0.754,
    3: 0.407,
    4: 0.666,
    5: 0.738,
    6: 0.696,
    7: 0.797,
    8: 0.535,
    9: 0.717,
    10: 0.732,
}
ROLL_RANGE = (0.7, 1.3)
RARITY_WEIGHTS = {"common": 6.0, "rare": 3.0, "epic": 1.5, "legendary": 0.5}
REWARD_CHANCE = 0.5  # share of wins that also award a monster (see docs/game-rules.md)

# Outcomes and rewards must not be predictable from earlier results: the default
# generator draws from the operating system, not from a seedable Mersenne Twister.
_RNG = random.SystemRandom()


def team_power(members: list[dict]) -> float:
    """Attack raised 10% per level above 1; every member counts."""
    return sum(
        member["attack"] * (1 + LEVEL_BONUS * (max(member["level"], 1) - 1)) for member in members
    )


def toughness(wild: dict) -> int:
    """How hard the wild monster is to beat before the difficulty is applied."""
    return wild["defence"] * 3 + wild["hp"]


def element_advantage(members: list[dict], wild_element: str) -> float:
    """Share of the team that is strong against the wild element (0.0 .. 1.0)."""
    if not members:
        return 0.0
    strong = sum(
        1 for member in members if ELEMENT_STRONG_AGAINST.get(member["element"]) == wild_element
    )
    return strong / len(members)


def resolve(members: list[dict], wild: dict, difficulty: int, rng=None) -> dict:
    """Compare team power against a difficulty-scaled threshold.

    A random roll in ROLL_RANGE keeps both outcomes possible for close matchups.
    """
    rng = rng or _RNG
    power = team_power(members)
    factor = THRESHOLD_FACTOR[min(max(difficulty, 1), max(THRESHOLD_FACTOR))]
    threshold = toughness(wild) * factor
    advantage = element_advantage(members, wild["element"])
    score = power * (1 + ELEMENT_BONUS * advantage) * rng.uniform(*ROLL_RANGE)
    return {
        "success": score >= threshold,
        "score": round(score, 2),
        "threshold": round(threshold, 2),
        "team_power": round(power, 2),
        "element_advantage": round(advantage, 2),
    }


def reward_info(
    outcome: str, captured: bool, reward: dict | None, unowned: int, chance: float
) -> dict:
    """Why the player did or did not get a monster, for the result the player reads.

    `reward_status` is one of: `captured` (a battle ended with the capture), `granted` (a win
    rewarded a monster), `missed` (a win, but the roll of `reward_chance` failed), `owns_all`
    (a win, but no monster is left to win) and `not_won` (a loss or a flight rewards nothing).
    """
    if outcome != "win":
        status = "not_won"
    elif captured:
        status = "captured"
    elif reward is not None:
        status = "granted"
    elif unowned == 0:
        status = "owns_all"
    else:
        status = "missed"
    return {"reward_status": status, "reward_chance": chance}


FACTION_AFFINITY = 2.0  # a monster of the player's faction element weighs twice as much


def pick_reward(
    catalogue: list[dict], rng=None, chance: float = 1.0, faction: str | None = None
) -> dict | None:
    """Rarity-weighted reward, granted with probability `chance`.

    Monsters of the player's `faction` element weigh `FACTION_AFFINITY` times more.
    Returns None when the catalogue is empty or the roll misses.
    """
    rng = rng or _RNG
    if not catalogue or (chance < 1.0 and rng.random() >= chance):
        return None
    weights = [
        RARITY_WEIGHTS.get(monster["rarity"], 1.0)
        * (FACTION_AFFINITY if faction and monster.get("element") == faction else 1.0)
        for monster in catalogue
    ]
    return rng.choices(catalogue, weights=weights, k=1)[0]
