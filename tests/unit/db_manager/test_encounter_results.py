"""An encounter's result is a two-phase commit across the players' and the encounters' servers."""

import base64
import os
from contextlib import contextmanager

import pytest

os.environ.setdefault("DATA_ENCRYPTION_KEY", base64.b64encode(os.urandom(32)).decode())
from dbmanager.operations import (  # noqa: E402 - needs the key above
    encounter_results,
    in_doubt_recovery,
)
from psycopg2 import OperationalError
from werkzeug.exceptions import BadRequest, NotFound

VALUES = {
    "player_id": "11111111-1111-1111-1111-111111111111",
    "team_id": 5,
    "template_id": 1,
    "wild_monster_id": 3,
    "outcome": "win",
    "details": {"template": "T"},
}


class FakePlayersConnection:
    """The players' server as seen through the psycopg2 two-phase API."""

    def __init__(self, events):
        self.events = events

    def xid(self, format_id, gtrid, bqual):
        return gtrid

    def cursor(self, cursor_factory=None):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, text):
        self.events.append(("sql", text))

    def tpc_begin(self, xid):
        self.events.append(("begin", xid))

    def tpc_prepare(self):
        self.events.append("prepare")

    def tpc_commit(self):
        self.events.append("commit prepared")

    def tpc_rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


@pytest.fixture
def steps(monkeypatch):
    """Every step, in order, of both servers."""
    events = []

    @contextmanager
    def checkout(server):
        assert server == "players"
        yield FakePlayersConnection(events)

    @contextmanager
    def transaction(caller, server):
        events.append(("encounters transaction", caller, server))
        yield "encounters-cursor"
        events.append("encounter committed")

    def insert(cursor, table, values):
        events.append(("insert", table, values.get("resolution_id") is not None))
        return {"id": 7, **values}

    def increment(cursor, table, row_id, column, by):
        events.append(("increment", table, by))
        return {"id": row_id, "xp": by, "level": 1}

    def increment_owned(cursor, table, row_ids, owner_id, column, by):
        events.append(("increment_owned", table, list(row_ids), by))
        return [{"id": row_id, "xp": by, "level": 1} for row_id in row_ids]

    monkeypatch.setattr(encounter_results, "checkout", checkout)
    monkeypatch.setattr(encounter_results, "transaction", transaction)
    monkeypatch.setattr(encounter_results, "act_as", lambda cursor, service: events.append(service))
    monkeypatch.setattr(encounter_results.repository, "insert", insert)
    monkeypatch.setattr(encounter_results.repository, "increment", increment)
    monkeypatch.setattr(encounter_results.repository, "increment_owned", increment_owned)
    monkeypatch.setattr(
        encounter_results.references, "check_references", lambda table, values: None
    )
    monkeypatch.setattr(encounter_results, "template_difficulty", lambda template_id: 1)
    return events


def kinds(events):
    return [e if isinstance(e, str) else e[0] if e[0] != "insert" else e[:2] for e in events]


def test_the_two_phases_run_in_order_and_the_encounter_row_is_the_decision(steps):
    result = encounter_results.record_encounter(VALUES, reward_monster_id=2)
    assert kinds(steps) == [
        "begin",
        "players",  # the player's part runs as the players role
        ("insert", "player_monsters"),
        "increment",
        "increment_owned",  # the monsters that fought earn the same XP
        "sql",  # RESET ROLE: the prepared transaction must belong to the login role
        "prepare",  # phase 1: the players' server promised to commit
        "encounters transaction",
        ("insert", "encounters"),
        "encounter committed",  # the decision
        "commit prepared",  # phase 2
    ]
    assert ("insert", "encounters", True) in steps, "the row carries the transaction id"
    assert result["player"]["xp"] == 20 and result["encounter"]["details"]["xp_gained"] == 20
    assert steps[0][1].startswith(encounter_results.GID_PREFIX)


def test_the_monsters_that_fought_earn_the_xp_of_the_player(steps):
    result = encounter_results.record_encounter(VALUES, None, member_ids=[3, 4])
    assert ("increment_owned", "player_monsters", [3, 4], 20) in steps
    assert [m["xp"] for m in result["player"]["monsters"]] == [20, 20]


def test_the_experience_depends_on_the_outcome_only(steps):
    result = encounter_results.record_encounter({**VALUES, "outcome": "loss"}, None)
    assert result["player"]["xp"] == 5 and ("increment", "players", 5) in steps
    assert ("insert", "player_monsters", False) not in steps


@pytest.mark.parametrize(
    ("values", "reward", "error"),
    [
        ({"outcome": "loss"}, 2, BadRequest),  # only a win carries a reward
        ({"outcome": "draw"}, None, BadRequest),
    ],
)
def test_refused_results_touch_no_server(steps, values, reward, error):
    with pytest.raises(error):
        encounter_results.record_encounter({**VALUES, **values}, reward)
    assert steps == []


def test_an_unknown_player_rolls_back_before_anything_is_prepared(steps, monkeypatch):
    monkeypatch.setattr(encounter_results.repository, "increment", lambda *args: None)
    with pytest.raises(NotFound):
        encounter_results.record_encounter(VALUES, None)
    assert "rollback" in steps and "prepare" not in steps
    assert not any(isinstance(e, tuple) and e[0] == "encounters transaction" for e in steps)


def test_a_refused_encounter_row_rolls_the_prepared_player_part_back(steps, monkeypatch):
    @contextmanager
    def failing(caller, server):
        raise ValueError("the encounter row was refused")
        yield

    monkeypatch.setattr(encounter_results, "transaction", failing)
    with pytest.raises(ValueError):
        encounter_results.record_encounter(VALUES, None)
    assert steps[-2:] == ["prepare", "rollback"]


def test_a_lost_connection_leaves_the_decision_to_the_recovery(steps, monkeypatch):
    @contextmanager
    def lost(caller, server):
        raise OperationalError("connection lost")
        yield

    monkeypatch.setattr(encounter_results, "transaction", lost)
    with pytest.raises(OperationalError):
        encounter_results.record_encounter(VALUES, None)
    assert "rollback" not in steps and "commit prepared" not in steps and steps[-1] == "close"


# --------------------------------------------------------------------------- recovery
class FakeXid:
    def __init__(self, gtrid, age):
        import datetime

        self.gtrid = gtrid
        self.prepared = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
            seconds=age
        )


class FakeRecoveryConnection:
    def __init__(self, xids):
        self.xids, self.done = xids, []

    def rollback(self):
        pass

    def tpc_recover(self):
        return self.xids

    def tpc_commit(self, xid):
        self.done.append(("commit", xid.gtrid))

    def tpc_rollback(self, xid):
        self.done.append(("rollback", xid.gtrid))


def recover(monkeypatch, xids, decided):
    connection = FakeRecoveryConnection(xids)

    @contextmanager
    def checkout(server):
        yield connection

    monkeypatch.setattr(in_doubt_recovery, "checkout", checkout)
    monkeypatch.setattr(
        in_doubt_recovery, "_decided", lambda resolution_id: resolution_id in decided
    )
    handled = in_doubt_recovery.resolve_in_doubt(min_age=30)
    return handled, connection.done


def test_recovery_commits_what_the_encounters_server_recorded_and_rolls_back_the_rest(monkeypatch):
    prefix = encounter_results.GID_PREFIX
    xids = [FakeXid(prefix + "saved", 60), FakeXid(prefix + "lost", 60)]
    handled, done = recover(monkeypatch, xids, decided={"saved"})
    assert handled == 2
    assert done == [("commit", prefix + "saved"), ("rollback", prefix + "lost")]


def test_recovery_leaves_young_and_foreign_transactions_alone(monkeypatch):
    prefix = encounter_results.GID_PREFIX
    xids = [FakeXid(prefix + "running", 2), FakeXid("something-else", 600)]
    assert recover(monkeypatch, xids, decided=set()) == (0, [])


@pytest.mark.parametrize(
    ("outcome", "difficulty", "xp"),
    [
        ("win", 1, 20),
        ("win", 3, 40),
        ("win", 5, 60),
        ("loss", 1, 5),
        ("loss", 5, 5),
        ("fled", 5, 0),
    ],
)
def test_a_win_is_worth_more_the_harder_the_encounter(outcome, difficulty, xp):
    assert encounter_results.experience(outcome, difficulty) == xp


def test_the_difficulty_comes_from_the_template_on_the_encounters_server(monkeypatch):
    seen = []

    @contextmanager
    def transaction(caller, server):
        seen.append((caller, server))
        yield "cursor"

    templates = {4: {"id": 4, "difficulty": 4}}
    monkeypatch.setattr(encounter_results, "transaction", transaction)
    monkeypatch.setattr(
        encounter_results.repository,
        "select_one",
        lambda cursor, table, row_id: templates.get(row_id)
        if table == "encounter_templates"
        else None,
    )
    assert encounter_results.template_difficulty(4) == 4
    assert seen == [("encounters", "encounters")]
    with pytest.raises(NotFound):
        encounter_results.template_difficulty(99)


def test_the_xp_of_a_win_follows_the_difficulty_of_its_template(steps, monkeypatch):
    monkeypatch.setattr(encounter_results, "template_difficulty", lambda template_id: 5)
    result = encounter_results.record_encounter(VALUES, reward_monster_id=None)
    assert result["player"]["xp"] == 60 and result["encounter"]["details"]["xp_gained"] == 60
