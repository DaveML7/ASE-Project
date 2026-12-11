from encounter_rules import element_advantage, pick_reward, resolve, team_power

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


def test_team_power_scales_attack_by_level():
    assert team_power([member(attack=10, level=3)]) == 30
    assert team_power([member(attack=10, level=2), member(attack=5, level=1)]) == 25


def test_element_advantage_counts_strong_members():
    assert element_advantage([member(element="water"), member(element="fire")], "fire") == 0.5
    assert element_advantage([], "fire") == 0.0


def test_strong_team_wins_and_weak_team_loses():
    strong = resolve([member(attack=60, level=3)] * 3, WILD, difficulty=1, rng=FixedRandom(0.85))
    weak = resolve([member(attack=2, level=1)], WILD, difficulty=1, rng=FixedRandom(1.15))
    assert strong["success"] is True
    assert weak["success"] is False


def test_higher_difficulty_raises_the_threshold():
    easy = resolve([member(attack=30)], WILD, difficulty=1, rng=FixedRandom())
    hard = resolve([member(attack=30)], WILD, difficulty=5, rng=FixedRandom())
    assert hard["threshold"] > easy["threshold"]


def test_a_new_player_wins_the_easy_encounters_and_must_train_for_the_hard_ones():
    """Progression: the starters beat difficulty 1-2, difficulty 3 needs a trained team."""
    sproutle = {"element": "nature", "hp": 55, "defence": 8}
    dewlet = {"element": "water", "hp": 50, "defence": 9}
    flameox = {"element": "fire", "hp": 78, "defence": 11}
    abyssmaw = {"element": "water", "hp": 110, "defence": 18}
    starters = [member(14, element="fire"), member(22, element="fire"), member(30, element="fire")]
    unlucky, lucky = FixedRandom(0.85), FixedRandom(1.15)
    assert resolve(starters, sproutle, difficulty=1, rng=unlucky)["success"] is True
    assert resolve(starters, dewlet, difficulty=2, rng=unlucky)["success"] is True
    assert resolve(starters, flameox, difficulty=3, rng=lucky)["success"] is False
    trained = [{**m, "level": 2} for m in starters]
    assert resolve(trained, flameox, difficulty=3, rng=unlucky)["success"] is True
    assert resolve(trained, abyssmaw, difficulty=5, rng=lucky)["success"] is False


def test_the_threshold_follows_the_documented_formula():
    wild = {"element": "fire", "hp": 78, "defence": 11}  # toughness 111
    assert resolve([member()], wild, difficulty=1, rng=FixedRandom())["threshold"] == 55.5
    assert resolve([member()], wild, difficulty=5, rng=FixedRandom())["threshold"] == 144.3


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


def test_default_generator_is_not_a_seedable_mersenne_twister():
    import random

    from encounter_rules import _RNG

    assert isinstance(_RNG, random.SystemRandom)
