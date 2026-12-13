"""The rules of an interactive battle (US-21 leave, US-22 attack or capture). Pure functions.

The player's team fights ONE wild monster, turn by turn. Each turn the player chooses one action
and then the wild monster strikes back (unless the action ended the battle):

* `attack`: the team's alive members hit together. Damage = sum(attack of the alive members, each
  raised 10% per level above 1) x (1 + 15% x the share of the team strong against the wild
  element) x a roll in 0.7..1.3, minus half the wild defence, at least 1.
* `capture`: succeeds with a chance that depends on the rarity (common 50%, rare 35%, epic 20%,
  legendary 10%) and grows as the wild monster loses hit points (x1.5 at 0 hp, x0.5 at full hp,
  at most 95%). A captured monster ends the battle as a win and is the reward. Not allowed if the
  player already owns that monster.
* `flee`: succeeds with a 50% chance and ends the battle as `fled` (no experience, no reward).

The wild monster hits the first member still standing: its attack (the catalogue value times
the attack factor of WILD_SCALE) x a roll, minus half the member's defence, at least 1. A member at
0 hp is out; with every member out the battle is lost. Hit points: the wild monster's catalogue
value times the hit-point factor of WILD_SCALE for the difficulty (a table calibrated by simulation,
so the hard templates take several turns and a weak team is beaten before it wins).

Documented in docs/game-rules.md.
"""

import copy
import random

from encounter_rules import ELEMENT_BONUS, ELEMENT_STRONG_AGAINST, LEVEL_BONUS, ROLL_RANGE

FLEE_CHANCE = 0.5
CAPTURE_BASE = {"common": 0.50, "rare": 0.35, "epic": 0.20, "legendary": 0.10}
CAPTURE_LIMITS = (0.05, 0.95)
# Per difficulty: (hit-point multiplier, attack multiplier) applied to the wild monster's catalogue
# values. Calibrated by simulation (tests/unit/encounters/test_balance.py) so that a battle of
# plain attacks lasts about 5 turns and the three starters win about as often as in a quick fight.
WILD_SCALE = {
    1: (5.5, 3.25),
    2: (4.0, 5.25),
    3: (2.0, 3.5),
    4: (3.0, 2.75),
    5: (3.0, 3.0),
    6: (4.0, 2.5),
    7: (5.0, 2.5),
    8: (3.0, 3.0),
    9: (3.5, 2.75),
    10: (4.5, 1.75),
}
LOG_LIMIT = 20  # the last turns kept in the state
ACTIONS = ("attack", "capture", "flee")

_RNG = random.SystemRandom()


class BattleRuleError(ValueError):
    """An action the rules do not allow right now (`status`: 400 for nonsense, 409 for a state)."""

    def __init__(self, message: str, status: int = 400):
        """Build the error with the HTTP status it should become."""
        super().__init__(message)
        self.status = status


def scaled(value: int, level: int) -> int:
    """A statistic raised by the monster's level."""
    return round(value * (1 + LEVEL_BONUS * (max(level, 1) - 1)))


def wild_scale(difficulty: int) -> tuple[float, float]:
    """The (hit points, attack) multipliers of a difficulty; out-of-range values are clamped."""
    return WILD_SCALE[min(max(difficulty, 1), max(WILD_SCALE))]


def wild_hp(wild: dict, difficulty: int) -> int:
    """The wild monster's hit points in a battle of this difficulty."""
    return round(wild["hp"] * wild_scale(difficulty)[0])


def start_state(members: list[dict], wild: dict, template: dict, can_capture: bool) -> dict:
    """The state of a battle that has just begun."""
    hp = wild_hp(wild, template["difficulty"])
    return {
        "template": {
            "id": template["id"],
            "name": template["name"],
            "difficulty": template["difficulty"],
        },
        "wild": {
            "monster_id": wild["id"],
            "name": wild["name"],
            "element": wild["element"],
            "rarity": wild["rarity"],
            "attack": wild["attack"],
            "defence": wild["defence"],
            "hp": hp,
            "max_hp": hp,
        },
        "team": [
            {
                "player_monster_id": member["player_monster_id"],
                "monster_id": member["monster_id"],
                "name": member["name"],
                "element": member["element"],
                "level": member["level"],
                "attack": member["attack"],
                "defence": member["defence"],
                "hp": member["hp"],
                "max_hp": member["hp"],
            }
            for member in members
        ],
        "can_capture": can_capture,
        "turns": 0,
        "log": [],
    }


def alive(state: dict) -> list[dict]:
    """The team members that can still fight."""
    return [member for member in state["team"] if member["hp"] > 0]


def team_damage(state: dict, rng) -> int:
    """The damage the standing members deal to the wild monster this turn."""
    wild, standing = state["wild"], alive(state)
    strong = sum(
        1 for member in standing if ELEMENT_STRONG_AGAINST.get(member["element"]) == wild["element"]
    )
    advantage = strong / len(standing) if standing else 0.0
    power = sum(scaled(member["attack"], member["level"]) for member in standing)
    raw = power * (1 + ELEMENT_BONUS * advantage) * rng.uniform(*ROLL_RANGE)
    return max(1, round(raw - wild["defence"] / 2))


def capture_chance(state: dict) -> float:
    """The chance that a capture attempt works now."""
    wild = state["wild"]
    base = CAPTURE_BASE.get(wild["rarity"], 0.1)
    weakness = 1.5 - wild["hp"] / wild["max_hp"]  # 0.5 at full hp .. 1.5 at 0 hp
    return min(CAPTURE_LIMITS[1], max(CAPTURE_LIMITS[0], base * weakness))


def wild_strike(state: dict, rng) -> dict:
    """The wild monster hits the first standing member; returns what happened."""
    target = alive(state)[0]
    factor = wild_scale(state["template"]["difficulty"])[1]
    raw = state["wild"]["attack"] * factor * rng.uniform(*ROLL_RANGE)
    damage = max(1, round(raw - target["defence"] / 2))
    target["hp"] = max(0, target["hp"] - damage)
    return {"target": target["name"], "damage": damage, "fainted": target["hp"] == 0}


def perform(state: dict, action: str, rng=None) -> tuple[dict, dict | None]:
    """Apply one action. Returns the new state and, if the battle is over,
    `{"outcome": "win" | "loss" | "fled", "captured": bool}` (else None).

    :raises BattleRuleError: unknown action, or a capture of a monster the player owns
    """
    rng = rng or _RNG
    if action not in ACTIONS:
        raise BattleRuleError(f"action must be one of {', '.join(ACTIONS)}")
    if action == "capture" and not state["can_capture"]:
        raise BattleRuleError("you already own that monster", status=409)
    state = copy.deepcopy(state)
    state["turns"] += 1
    entry: dict = {"turn": state["turns"], "action": action}
    ended = None

    if action == "attack":
        entry["damage"] = team_damage(state, rng)
        state["wild"]["hp"] = max(0, state["wild"]["hp"] - entry["damage"])
        if state["wild"]["hp"] == 0:
            ended = {"outcome": "win", "captured": False}
    elif action == "capture":
        entry["chance"] = round(capture_chance(state), 2)
        entry["success"] = rng.random() < capture_chance(state)
        if entry["success"]:
            ended = {"outcome": "win", "captured": True}
    else:
        entry["success"] = rng.random() < FLEE_CHANCE
        if entry["success"]:
            ended = {"outcome": "fled", "captured": False}

    if ended is None:
        entry["wild_strike"] = wild_strike(state, rng)
        if not alive(state):
            ended = {"outcome": "loss", "captured": False}
    state["log"] = [*state["log"], entry][-LOG_LIMIT:]
    return state, ended


def available_actions(state: dict, status: str) -> list[str]:
    """What the player may do now."""
    if status != "open":
        return []
    return [a for a in ACTIONS if a != "capture" or state["can_capture"]]
