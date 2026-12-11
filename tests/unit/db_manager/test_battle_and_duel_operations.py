"""US-21, US-22, US-27 in the db-manager: compare-and-set on the turn, settle once, close with result."""

import base64
import os

import pytest

os.environ.setdefault("DATA_ENCRYPTION_KEY", base64.b64encode(os.urandom(32)).decode())
from dbmanager.access_policy import ACCESS, DEDICATED_RIGHTS, TABLES  # noqa: E402
from dbmanager.operations import battle_operations, duel_operations, encounter_results  # noqa: E402
from werkzeug.exceptions import BadRequest, Conflict, Forbidden, NotFound  # noqa: E402

PLAYER = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
STRANGER = "33333333-3333-3333-3333-333333333333"


class Cursor:
    """A cursor that records statements and answers the next prepared row."""

    def __init__(self, *rows):
        self.rows, self.statements = list(rows), []

    def execute(self, query, params=None):
        self.statements.append((query, params))

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None


def text(cursor, index=-1):
    return repr(cursor.statements[index][0])


# ------------------------------------------------------------------------------------ battles
def test_an_action_is_saved_only_against_the_turn_it_was_computed_from():
    cursor = Cursor({"id": 4, "turn": 3})
    row = battle_operations.advance_battle(cursor, 4, PLAYER, 2, {"turns": 3})
    assert row["turn"] == 3
    sql_text, params = cursor.statements[-1]
    assert "turn = %s" in repr(sql_text) and "status = 'open'" in repr(sql_text)
    assert params[1:] == [4, PLAYER, 2]


def test_a_stale_or_closed_battle_is_a_409():
    with pytest.raises(Conflict):
        battle_operations.advance_battle(Cursor(), 4, PLAYER, 2, {})
    with pytest.raises(Conflict):
        battle_operations.close_battle(Cursor(), 4, PLAYER, 2, {}, 9)


def test_closing_a_battle_links_the_encounter_and_checks_the_turn():
    cursor = Cursor({"id": 4, "status": "finished"})
    battle_operations.close_battle(cursor, 4, PLAYER, 2, {"turns": 3}, 9)
    sql_text, params = cursor.statements[-1]
    assert "status = 'finished'" in repr(sql_text) and "turn = %s" in repr(sql_text)
    assert "encounter_id = %s" in repr(sql_text)
    assert params[0] == 9 and params[1].adapted == {"turns": 3}
    assert params[2:] == [4, PLAYER, 2], "same compare and set as an action"


def test_opening_a_battle_first_abandons_an_old_one(monkeypatch):
    inserted = []
    monkeypatch.setattr(
        battle_operations.repository,
        "insert",
        lambda cursor, table, values: inserted.append((table, values)) or {"id": 1, **values},
    )
    cursor = Cursor()
    row = battle_operations.open_battle(cursor, {"player_id": PLAYER, "state": {}})
    assert "abandoned" in text(cursor, 0) and "make_interval" in text(cursor, 0)
    assert cursor.statements[0][1] == [PLAYER, battle_operations.STALE_AFTER_MINUTES]
    assert inserted[0][0] == "battles" and row["id"] == 1


# -------------------------------------------------------------------------------------- duels
def duel(**changes):
    return {"id": 8, "challenger_id": PLAYER, "challenged_id": OTHER, "status": "pending"} | changes


def test_only_the_challenged_player_resolves_a_duel(monkeypatch):
    monkeypatch.setattr(duel_operations.repository, "select_one", lambda *a: duel())
    with pytest.raises(Forbidden):
        duel_operations.settle_duel(Cursor(), 8, PLAYER, "resolved", PLAYER, {})


def test_a_stranger_does_not_even_see_the_duel(monkeypatch):
    monkeypatch.setattr(duel_operations.repository, "select_one", lambda *a: duel())
    with pytest.raises(NotFound):
        duel_operations.settle_duel(Cursor(), 8, STRANGER, "declined", None, None)
    monkeypatch.setattr(duel_operations.repository, "select_one", lambda *a: None)
    with pytest.raises(NotFound):
        duel_operations.settle_duel(Cursor(), 8, PLAYER, "declined", None, None)


def test_a_duel_is_settled_once(monkeypatch):
    monkeypatch.setattr(duel_operations.repository, "select_one", lambda *a: duel())
    cursor = Cursor({"id": 8, "status": "resolved"})
    assert duel_operations.settle_duel(cursor, 8, OTHER, "resolved", OTHER, {"x": 1})["id"] == 8
    assert "status = 'pending'" in text(cursor), "the update itself refuses a settled duel"
    with pytest.raises(Conflict):
        duel_operations.settle_duel(Cursor(), 8, PLAYER, "declined", None, None)


# ------------------------------------------------------------------------- results and rules
def test_a_battle_that_has_moved_on_stops_the_result_and_rolls_the_player_part_back(monkeypatch):
    events = []

    class Players:
        def xid(self, *a):
            return "xid"

        def tpc_begin(self, xid):
            events.append("begin")

        def tpc_rollback(self):
            events.append("rollback")

        def close(self):
            events.append("close")

    from contextlib import contextmanager

    @contextmanager
    def checkout(server):
        yield Players()

    @contextmanager
    def transaction(caller, server):
        yield "cursor"

    def stale(*args):
        raise Conflict("the battle changed or is no longer open")

    monkeypatch.setattr(encounter_results, "checkout", checkout)
    monkeypatch.setattr(encounter_results, "transaction", transaction)
    monkeypatch.setattr(
        encounter_results,
        "_apply_to_player",
        lambda *a: events.append("applied") or {"id": PLAYER, "xp": 0, "level": 1},
    )
    monkeypatch.setattr(encounter_results.references, "check_references", lambda *a: None)
    monkeypatch.setattr(encounter_results, "template_difficulty", lambda template_id: 1)
    monkeypatch.setattr(
        encounter_results.repository, "insert", lambda c, t, values: {"id": 5, **values}
    )
    monkeypatch.setattr(encounter_results.battle_operations, "close_battle", stale)
    Players.tpc_prepare = lambda self: events.append("prepare")
    Players.tpc_commit = lambda self: events.append("commit")
    values = {
        "player_id": PLAYER,
        "team_id": 1,
        "template_id": 1,
        "wild_monster_id": 3,
        "outcome": "fled",
        "details": {},
    }
    with pytest.raises(Conflict):
        encounter_results.record_encounter(values, None, {"id": 4, "turn": 1, "state": {}})
    assert events == ["begin", "applied", "prepare", "rollback"]
    assert "commit" not in events


def test_fleeing_gives_no_experience_and_cannot_carry_a_reward():
    assert encounter_results.XP_BY_OUTCOME["fled"] == 0
    with pytest.raises(BadRequest):
        encounter_results.record_encounter(
            {"player_id": PLAYER, "outcome": "fled", "details": {}}, 2
        )


def test_battles_and_duels_are_writable_by_the_encounters_service_only():
    assert "battles" in ACCESS["encounters"] and "duels" in ACCESS["encounters"]
    assert "battles" not in DEDICATED_RIGHTS["players"]
    for name in ("battles", "duels"):
        assert TABLES[name].server == "encounters"
    assert "state" in TABLES["battles"].writable
    assert "challenger_team" in TABLES["duels"].writable
    assert {"status", "winner_id", "details"} <= TABLES["duels"].updatable


def test_the_json_columns_of_the_new_tables_accept_objects_but_other_columns_do_not():
    from dbmanager.storage import validation as v
    from flask import Flask

    with Flask("t").test_request_context():
        spec = TABLES["duels"]
        allowed = spec.writable
        v.write_values("duels", spec, {"challenger_team": [{"a": 1}]}, allowed)
        with pytest.raises(BadRequest):
            v.write_values("duels", spec, {"challenger_name": {"a": 1}}, allowed)
