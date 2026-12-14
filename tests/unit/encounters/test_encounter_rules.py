import pytest
from encounter_rules import element_advantage, pick_reward, resolve, reward_info, team_power

WILD = {"name": "Flameox", "element": "fire", "hp": 78, "attack": 22, "defence": 11}


class FixedRandom:
    """Lets the tests pin the dice."""

    def __init__(self, roll=1.0):
        self.roll = roll

    def uniform(self, low, high):
        return self.roll

    def choices(self, population, weights=None, k=1):
        return [population[0]]


def member(attack=10, level=1, element="water"):
    return {"attack": attack, "level": level, "element": element}


def test_team_power_raises_attack_ten_percent_per_level():
    assert team_power([member(attack=10, level=3)]) == 12
    assert team_power([member(attack=10, level=2), member(attack=5, level=1)]) == 16


def test_element_advantage_counts_strong_members():
    assert element_advantage([member(element="water"), member(element="fire")], "fire") == 0.5
    assert element_advantage([], "fire") == 0.0


def test_strong_team_wins_and_weak_team_loses():
    strong = resolve([member(attack=60, level=3)] * 3, WILD, difficulty=1, rng=FixedRandom(0.85))
    weak = resolve([member(attack=2, level=1)], WILD, difficulty=1, rng=FixedRandom(1.15))
    assert strong["success"] is True
    assert weak["success"] is False


def test_every_difficulty_of_the_catalogue_has_a_threshold_factor():
    from encounter_rules import THRESHOLD_FACTOR

    assert sorted(THRESHOLD_FACTOR) == list(range(1, 11))


def test_the_threshold_follows_the_documented_formula():
    wild = {"element": "fire", "hp": 78, "defence": 11}  # toughness 111
    assert resolve([member()], wild, difficulty=1, rng=FixedRandom())["threshold"] == 81.03
    assert resolve([member()], wild, difficulty=3, rng=FixedRandom())["threshold"] == 45.18
    assert resolve([member()], wild, difficulty=10, rng=FixedRandom())["threshold"] == 81.25


def test_pick_reward_returns_none_for_empty_catalogue():
    assert pick_reward([], rng=FixedRandom()) is None
    catalogue = [{"id": 1, "rarity": "common"}, {"id": 2, "rarity": "legendary"}]
    assert pick_reward(catalogue, rng=FixedRandom())["id"] == 1


def test_reward_chance_controls_how_often_a_win_pays_out():
    import random

    catalogue = [{"id": 1, "rarity": "common"}]
    rng = random.Random(7)
    paid = sum(pick_reward(catalogue, rng=rng, chance=0.5) is not None for _ in range(2000))
    assert 850 < paid < 1150  # about half
    assert all(pick_reward(catalogue, chance=0.0) is None for _ in range(50))
    assert all(pick_reward(catalogue, chance=1.0) is not None for _ in range(50))


def test_a_faction_makes_monsters_of_its_element_twice_as_likely():
    import random

    catalogue = [
        {"id": 1, "rarity": "common", "element": "fire"},
        {"id": 2, "rarity": "common", "element": "water"},
    ]
    rng = random.Random(11)
    fire = sum(pick_reward(catalogue, rng=rng, faction="fire")["id"] == 1 for _ in range(6000))
    assert 3800 < fire < 4200, "two thirds fire with the faction, a half without"
    none = sum(pick_reward(catalogue, rng=rng)["id"] == 1 for _ in range(6000))
    assert 2800 < none < 3200


def test_an_unknown_faction_changes_nothing():
    catalogue = [{"id": 1, "rarity": "common", "element": "fire"}]
    assert pick_reward(catalogue, faction="sand")["id"] == 1


def test_default_generator_is_not_a_seedable_mersenne_twister():
    import random

    from encounter_rules import _RNG

    assert isinstance(_RNG, random.SystemRandom)


@pytest.mark.parametrize(
    ("outcome", "captured", "reward", "unowned", "status"),
    [
        ("win", True, {"id": 1}, 3, "captured"),
        ("win", False, {"id": 1}, 3, "granted"),
        ("win", False, None, 3, "missed"),
        ("win", False, None, 0, "owns_all"),
        ("loss", False, None, 3, "not_won"),
        ("fled", False, None, 3, "not_won"),
    ],
)
def test_the_result_says_why_a_monster_was_or_was_not_won(
    outcome, captured, reward, unowned, status
):
    info = reward_info(outcome, captured, reward, unowned, 0.5)
    assert info == {"reward_status": status, "reward_chance": 0.5}
