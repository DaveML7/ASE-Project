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
    1: ("nature", "common", 55, 13, 8),  # Sproutle
    2: ("water", "common", 50, 12, 9),  # Dewlet
    3: ("earth", "common", 90, 17, 24),  # Terrabeetle
    4: ("fire", "rare", 78, 22, 11),  # Flameox
    5: ("air", "rare", 80, 24, 10),  # Galecrow
    6: ("water", "rare", 82, 20, 15),  # Tidefin
    7: ("nature", "rare", 88, 21, 17),  # Thornback
    8: ("earth", "rare", 105, 19, 30),  # Stonehide
    9: ("nature", "epic", 120, 26, 20),  # Verdantaur
    10: ("water", "legendary", 110, 28, 18),  # Abyssmaw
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


# (level, difficulty, low, high) in percent. At level 1 the starters win the easy templates and lose
# the hard ones; every difficulty is about a coin flip at the level written in docs/game-rules.md.
QUICK_BANDS = [
    (1, 1, 84, 94),
    (1, 2, 65, 77),
    (1, 3, 43, 55),
    (1, 4, 24, 36),
    (1, 5, 7, 17),
    (1, 6, 0, 1),
    (3, 5, 41, 53),
    (5, 7, 36, 48),
    (7, 8, 47, 59),
    (10, 9, 61, 73),
    (10, 10, 51, 63),
]
BATTLE_BANDS = [
    (1, 1, 83, 95),
    (1, 2, 67, 79),
    (1, 3, 45, 57),
    (1, 4, 17, 29),
    (2, 5, 17, 29),
    (5, 6, 59, 71),
    (7, 7, 46, 58),
    (7, 8, 47, 59),
    (10, 9, 56, 68),
    (10, 10, 46, 58),
]


@pytest.mark.parametrize(("level", "difficulty", "low", "high"), QUICK_BANDS)
def test_quick_fight_win_rates(level, difficulty, low, high):
    assert low <= quick_rate(level, difficulty) <= high


@pytest.mark.parametrize(("level", "difficulty", "low", "high"), BATTLE_BANDS)
def test_battle_win_rates(level, difficulty, low, high):
    assert low <= battle_rate(level, difficulty)[0] <= high


def test_a_battle_of_the_starters_lasts_about_five_turns():
    for difficulty in range(1, 6):
        assert 4.3 <= battle_rate(1, difficulty)[1] <= 6.8


def test_a_late_battle_is_never_over_in_one_or_two_turns():
    assert all(battle_rate(10, difficulty)[1] >= 2.0 for difficulty in range(1, 11))


def test_the_difficulty_ladder_has_ten_steps():
    assert sorted(WILDS) == list(range(1, 11))
    assert sorted(encounter_rules.THRESHOLD_FACTOR) == sorted(battle_rules.WILD_SCALE)


def test_a_single_monster_cannot_win_alone_at_level_one():
    for difficulty in range(1, 11):
        assert quick_rate(1, difficulty, size=1) == 0
        assert battle_rate(1, difficulty, size=1)[0] == 0


def test_levelling_up_never_hurts():
    for difficulty in range(4, 11):
        rates = [quick_rate(level, difficulty) for level in (1, 3, 5, 10)]
        assert rates == sorted(rates)
