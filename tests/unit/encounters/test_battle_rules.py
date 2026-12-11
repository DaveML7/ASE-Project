"""US-21 and US-22: the pure rules of an interactive battle and of a friendly duel."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[3] / "services" / "encounters"))
import battle_rules as rules  # noqa: E402 - needs the path above
import duel_rules  # noqa: E402
import encounter_inputs  # noqa: E402


class Roll:
    """A random source with fixed answers."""

    def __init__(self, uniform=1.0, value=0.0):
        self._uniform, self._value = uniform, value

    def uniform(self, low, high):
        return self._uniform

    def random(self):
        return self._value


def member(name="A", element="fire", attack=10, defence=4, hp=30, level=1):
    return {
        "player_monster_id": 1,
        "monster_id": 1,
        "name": name,
        "element": element,
        "level": level,
        "attack": attack,
        "defence": defence,
        "hp": hp,
        "max_hp": hp,
    }


WILD = {
    "id": 9,
    "name": "Wild",
    "element": "air",
    "rarity": "common",
    "attack": 8,
    "defence": 4,
    "hp": 20,
}
TEMPLATE = {"id": 1, "name": "T", "difficulty": 1}


def new_state(members=None, can_capture=True):
    return rules.start_state(members or [member()], WILD, TEMPLATE, can_capture)


def test_a_battle_starts_at_full_health_with_an_empty_log():
    state = new_state()
    assert state["wild"]["hp"] == state["wild"]["max_hp"] == 90  # 20 x 4.5
    assert state["log"] == [] and state["turns"] == 0


def test_attack_hurts_the_wild_monster_and_is_answered():
    state, ended = rules.perform(new_state(), "attack", Roll())
    assert ended is None
    assert state["wild"]["hp"] < 90
    assert state["team"][0]["hp"] < 30, "the wild monster strikes back"
    assert state["log"][-1]["action"] == "attack" and state["turns"] == 1


def test_the_input_state_is_never_changed():
    before = new_state()
    snapshot = repr(before)
    rules.perform(before, "attack", Roll())
    assert repr(before) == snapshot


def test_a_blow_that_knocks_the_wild_monster_out_wins_without_a_counter_attack():
    state = new_state([member(attack=200)])
    state, ended = rules.perform(state, "attack", Roll())
    assert ended == {"outcome": "win", "captured": False}
    assert state["team"][0]["hp"] == 30


def test_the_battle_is_lost_when_every_member_is_out():
    state = new_state([member(hp=1, defence=0)])
    state, ended = rules.perform(state, "attack", Roll())
    assert ended == {"outcome": "loss", "captured": False}


def test_capture_works_or_fails_by_the_roll_and_never_for_an_owned_monster():
    won, ended = rules.perform(new_state(), "capture", Roll(value=0.0))
    assert ended == {"outcome": "win", "captured": True}
    kept, ended = rules.perform(new_state(), "capture", Roll(value=0.999))
    assert ended is None and kept["log"][-1]["success"] is False
    with pytest.raises(rules.BattleRuleError) as refused:
        rules.perform(new_state(can_capture=False), "capture", Roll())
    assert refused.value.status == 409


def test_a_weaker_wild_monster_is_easier_to_capture():
    full, hurt = new_state(), new_state()
    hurt["wild"]["hp"] = 1
    assert rules.capture_chance(hurt) > rules.capture_chance(full)
    assert 0.05 <= rules.capture_chance(hurt) <= 0.95


def test_fleeing_ends_the_battle_as_fled_only_when_it_works():
    _, ended = rules.perform(new_state(), "flee", Roll(value=0.0))
    assert ended == {"outcome": "fled", "captured": False}
    state, ended = rules.perform(new_state(), "flee", Roll(value=0.99))
    assert ended is None and state["team"][0]["hp"] < 30


@pytest.mark.parametrize("action", ["dance", "", "ATTACK", None, 3])
def test_an_unknown_action_is_a_400(action):
    with pytest.raises(rules.BattleRuleError) as refused:
        rules.perform(new_state(), action, Roll())
    assert refused.value.status == 400


def test_the_log_keeps_only_the_latest_turns():
    state = new_state([member(hp=10**6, defence=10**6, attack=1)])
    state["wild"]["hp"] = state["wild"]["max_hp"] = 10**6
    for _ in range(rules.LOG_LIMIT + 5):
        state, _ = rules.perform(state, "attack", Roll())
    assert len(state["log"]) == rules.LOG_LIMIT


def test_actions_offered_depend_on_ownership_and_status():
    assert rules.available_actions(new_state(), "open") == ["attack", "capture", "flee"]
    assert rules.available_actions(new_state(can_capture=False), "open") == ["attack", "flee"]
    assert rules.available_actions(new_state(), "finished") == []


def test_the_wild_attack_follows_the_difficulty_table():
    hard = new_state()
    hard["template"]["difficulty"] = 5
    assert rules.wild_strike(hard, Roll())["damage"] == round(8 * 2.1 - 2)  # WILD_SCALE[5]
    assert rules.wild_strike(new_state(), Roll())["damage"] == round(8 * 3.75 - 2)  # WILD_SCALE[1]


def test_the_wild_monster_has_more_hit_points_at_a_higher_difficulty():
    hard = rules.start_state([member()], WILD, {**TEMPLATE, "difficulty": 5}, True)
    assert hard["wild"]["hp"] == hard["wild"]["max_hp"] == 50  # 20 x 2.5 (WILD_SCALE[5])
    assert new_state()["wild"]["hp"] == 90  # 20 x 4.5 (WILD_SCALE[1])


def test_a_weak_team_loses_a_hard_battle_and_a_strong_one_wins_it():
    """Both outcomes are possible: the result depends on the team (always attacking, average rolls)."""

    def fight(team):
        state = rules.start_state(team, WILD, {**TEMPLATE, "difficulty": 5}, False)
        while True:
            state, ended = rules.perform(state, "attack", Roll())
            if ended:
                return ended["outcome"]

    assert fight([member(attack=8, hp=20)]) == "loss"
    assert fight([member(attack=40, hp=60), member(attack=40, hp=60)]) == "win"


# ------------------------------------------------------------------------------------- duels
def side(attack, element="fire", level=1):
    return [
        {
            "player_monster_id": 1,
            "monster_id": 1,
            "name": "X",
            "element": element,
            "level": level,
            "attack": attack,
            "defence": 1,
            "hp": 10,
            "secret": "not stored",
        }
    ]


def test_the_stronger_team_wins_a_duel_and_a_tie_goes_to_the_challenger():
    result = duel_rules.resolve_duel(side(50), side(10), Roll())
    assert result["winner"] == "challenger"
    assert duel_rules.resolve_duel(side(10), side(50), Roll())["winner"] == "challenged"
    assert duel_rules.resolve_duel(side(20), side(20), Roll())["winner"] == "challenger"
    assert set(result["scores"]) == {"challenger", "challenged"}


def test_a_snapshot_keeps_only_what_the_fight_needs():
    assert "secret" not in encounter_inputs.member_snapshot(side(10))[0]


def test_element_advantage_counts_the_share_of_the_team_that_beats_the_other_side():
    assert duel_rules.advantage([], side(1)) == 0.0
    strong = duel_rules.advantage(side(1, "water"), side(1, "fire"))
    assert strong == 1.0 and duel_rules.advantage(side(1, "fire"), side(1, "water")) == 0.0
