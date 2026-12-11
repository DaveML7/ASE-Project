"""The balance of the game, measured: the win rates written in docs/game-rules.md.

The seeded templates (db/schema/encounters.sql) are played thousands of times with the real rules
and the three default starters (Cinderpup 14, Flameox 22, Pyrelisk 30 attack: all fire). A fixed
seed keeps the test deterministic; the bands are wide enough to be robust, narrow enough to catch
a change of the formulas.
"""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3] / "services" / "encounters"))
import battle_rules  # noqa: E402 - needs the path above
import encounter_rules  # noqa: E402

STARTERS = [
    ("Cinderpup", "fire", 45, 14, 6),
    ("Flameox", "fire", 78, 22, 11),
    ("Pyrelisk", "fire", 95, 30, 14),
]
# difficulty -> (element, rarity, hp, attack, defence) of the wild monster of the seeded template
WILDS = {
    1: ("nature", "common", 55, 13, 8),
    2: ("water", "common", 50, 12, 9),
    3: ("fire", "rare", 78, 22, 11),
    4: ("air", "rare", 80, 24, 10),
    5: ("water", "legendary", 110, 28, 18),
}
RUNS = 1500


def team(level, size=3):
    return [
        {
            "player_monster_id": i,
            "monster_id": i,
            "name": name,
            "element": element,
            "level": level,
            "hp": hp,
            "attack": attack,
            "defence": defence,
        }
        for i, (name, element, hp, attack, defence) in enumerate(STARTERS[:size], 1)
    ]


def wild(difficulty):
    element, rarity, hp, attack, defence = WILDS[difficulty]
    return {
        "id": difficulty,
        "name": "Wild",
        "element": element,
        "rarity": rarity,
        "hp": hp,
        "attack": attack,
        "defence": defence,
    }


def quick_rate(level, difficulty, size=3):
    """Share of quick fights won, in percent."""
    rng = random.Random(1000 * level + difficulty)
    wins = sum(
        encounter_rules.resolve(team(level, size), wild(difficulty), difficulty, rng)["success"]
        for _ in range(RUNS)
    )
    return 100 * wins / RUNS


def battle_rate(level, difficulty, size=3):
    """Share of attack-only battles won (percent) and the average number of turns."""
    rng = random.Random(1000 * level + difficulty)
    template = {"id": difficulty, "name": "T", "difficulty": difficulty}
    wins = turns = 0
    for _ in range(RUNS):
        state = battle_rules.start_state(team(level, size), wild(difficulty), template, False)
        while True:
            state, ended = battle_rules.perform(state, "attack", rng)
            if ended:
                break
        wins += ended["outcome"] == "win"
        turns += state["turns"]
    return 100 * wins / RUNS, turns / RUNS


# (level, difficulty, low, high) in percent: the starters at level 1, then a levelled-up team
QUICK_BANDS = [
    (1, 1, 85, 95),
    (1, 2, 64, 78),
    (1, 3, 40, 54),
    (1, 4, 14, 27),
    (1, 5, 1, 10),
    (3, 3, 65, 82),
    (5, 4, 68, 85),
    (10, 5, 97, 100),
]
BATTLE_BANDS = [
    (1, 1, 86, 98),
    (1, 2, 64, 78),
    (1, 3, 45, 60),
    (1, 4, 15, 29),
    (1, 5, 1, 10),
    (3, 5, 15, 30),
    (5, 5, 62, 78),
]


@pytest.mark.parametrize(("level", "difficulty", "low", "high"), QUICK_BANDS)
def test_quick_fight_win_rates(level, difficulty, low, high):
    assert low <= quick_rate(level, difficulty) <= high


@pytest.mark.parametrize(("level", "difficulty", "low", "high"), BATTLE_BANDS)
def test_battle_win_rates(level, difficulty, low, high):
    assert low <= battle_rate(level, difficulty)[0] <= high


def test_a_battle_of_the_starters_lasts_about_five_turns():
    for difficulty in (1, 2, 3, 4, 5):
        assert 3.8 <= battle_rate(1, difficulty)[1] <= 6.2


def test_a_single_monster_cannot_win_alone_at_level_one():
    for difficulty in (1, 2, 3, 4, 5):
        assert quick_rate(1, difficulty, size=1) == 0
        assert battle_rate(1, difficulty, size=1)[0] == 0


def test_levelling_up_never_hurts():
    for difficulty in (3, 4, 5):
        rates = [quick_rate(level, difficulty) for level in (1, 3, 5, 10)]
        assert rates == sorted(rates)
