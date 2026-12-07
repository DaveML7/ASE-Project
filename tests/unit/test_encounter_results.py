"""Saving an encounter's result: the player's part runs as the players role, by rules kept here."""

import base64
import os

import pytest

os.environ.setdefault("DATA_ENCRYPTION_KEY", base64.b64encode(os.urandom(32)).decode())
from dbmanager import encounter_results  # noqa: E402 - needs the key set above
from werkzeug.exceptions import BadRequest

VALUES = {
    "player_id": "11111111-1111-1111-1111-111111111111",
    "team_id": 5,
    "template_id": 1,
    "wild_monster_id": 3,
    "outcome": "win",
    "details": {"template": "T"},
}


@pytest.fixture
def steps(monkeypatch):
    """Record, in order, every role switch and repository call."""
    steps = []
    monkeypatch.setattr(encounter_results, "act_as", lambda cursor, service: steps.append(service))
    monkeypatch.setattr(
        encounter_results.repository,
        "insert",
        lambda cursor, table, values: (
            steps.append(("insert", table, values)) or {"id": 7, **values}
        ),
    )
    monkeypatch.setattr(
        encounter_results.repository,
        "increment",
        lambda cursor, table, row_id, column, by: (
            steps.append(("increment", table, by)) or {"id": row_id, "xp": by, "level": 1}
        ),
    )
    return steps


def test_the_encounter_is_written_first_then_the_player_part_runs_as_players(steps):
    result = encounter_results.record_encounter(None, VALUES, reward_monster_id=2)
    assert [s if isinstance(s, str) else s[:2] for s in steps] == [
        ("insert", "encounters"),
        "players",
        ("insert", "player_monsters"),
        ("increment", "players"),
    ]
    assert result["player"]["xp"] == 20 and result["encounter"]["details"]["xp_gained"] == 20


def test_the_experience_depends_on_the_outcome_only(steps):
    result = encounter_results.record_encounter(None, {**VALUES, "outcome": "loss"}, None)
    assert result["player"]["xp"] == 5 and ("increment", "players", 5) in steps
    assert not any(s[:2] == ("insert", "player_monsters") for s in steps if isinstance(s, tuple))


def test_a_loss_cannot_carry_a_reward_and_nothing_is_written(steps):
    with pytest.raises(BadRequest):
        encounter_results.record_encounter(None, {**VALUES, "outcome": "loss"}, 2)
    assert steps == []


def test_an_unknown_outcome_is_refused(steps):
    with pytest.raises(BadRequest):
        encounter_results.record_encounter(None, {**VALUES, "outcome": "draw"}, None)
    assert steps == []
