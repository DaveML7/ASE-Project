"""US-13: nicknames and training of the caller's own monsters."""

import importlib.util
import pathlib
from unittest.mock import Mock

import pytest
from ase_common import DbError, issue_token

SERVICE = pathlib.Path(__file__).parents[2] / "services" / "players" / "app.py"
ALICE, BOB = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"


@pytest.fixture
def players(key_dir, monkeypatch):
    spec = importlib.util.spec_from_file_location("players_app", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db = Mock()
    monsters = {5: {"id": 5, "player_id": ALICE, "level": 1, "nickname": None}}
    db.get.side_effect = lambda table, row_id: monsters.get(row_id)
    db.update.side_effect = lambda table, row_id, values: {**monsters[row_id], **values}
    monkeypatch.setattr(module, "db", db)
    module.client = module.app.test_client()
    module.db_mock = db
    return module


def header(player=ALICE):
    return {"Authorization": f"Bearer {issue_token(player, 'ash')}"}


def test_a_nickname_is_set_and_can_be_removed(players):
    done = players.client.patch(
        "/players/me/monsters/5", headers=header(), json={"nickname": " Rex "}
    )
    assert done.status_code == 200 and done.json == {"player_monster_id": 5, "nickname": "Rex"}
    players.db_mock.update.assert_called_with("player_monsters", 5, {"nickname": "Rex"})
    cleared = players.client.patch(
        "/players/me/monsters/5", headers=header(), json={"nickname": None}
    )
    assert cleared.status_code == 200 and cleared.json["nickname"] is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"nickname": ""},
        {"nickname": "  "},
        {"nickname": "x" * 31},
        {"nickname": 3},
        {"nickname": "a\nb"},
        {"nickname": "ok", "level": 90},
        {"level": 90},
    ],
)
def test_an_invalid_customization_is_a_400_and_writes_nothing(players, body):
    assert (
        players.client.patch("/players/me/monsters/5", headers=header(), json=body).status_code
        == 400
    )
    players.db_mock.update.assert_not_called()


def test_another_players_monster_is_a_404_for_both_actions(players):
    assert (
        players.client.patch(
            "/players/me/monsters/5", headers=header(BOB), json={"nickname": "x"}
        ).status_code
        == 404
    )
    assert (
        players.client.post("/players/me/monsters/5/train", headers=header(BOB)).status_code == 404
    )
    assert (
        players.client.post("/players/me/monsters/999/train", headers=header()).status_code == 404
    )
    players.db_mock.train_monster.assert_not_called()


def test_both_actions_need_a_token(players):
    assert players.client.patch("/players/me/monsters/5", json={"nickname": "x"}).status_code == 401
    assert players.client.post("/players/me/monsters/5/train").status_code == 401


def test_training_reports_the_new_level_and_the_points_left(players):
    players.db_mock.train_monster.return_value = {
        "player_monster_id": 5,
        "level": 2,
        "training_points": 0,
    }
    done = players.client.post("/players/me/monsters/5/train", headers=header())
    assert done.status_code == 200 and done.json["level"] == 2
    players.db_mock.train_monster.assert_called_with(ALICE, 5)


def test_training_without_points_is_a_409(players):
    players.db_mock.train_monster.side_effect = DbError("no points", status_code=409)
    answer = players.client.post("/players/me/monsters/5/train", headers=header())
    assert answer.status_code == 409 and "training points" in answer.json["message"]


def test_the_profile_counts_the_unspent_training_points(players):
    players.db_mock.get.side_effect = lambda table, row_id: {
        "id": ALICE,
        "username": "ash",
        "avatar": "x",
        "faction": None,
        "level": 4,
        "xp": 300,
    }
    players.db_mock.select.return_value = [{"level": 2}, {"level": 1}, {"level": 1}]
    me = players.client.get("/players/me", headers=header()).json
    assert me["training_points"] == 4 - 1 - 1 and me["monsters_owned"] == 3
    assert (me["level_start_xp"], me["next_level_xp"]) == (300, 400)  # level 4: from 300 to 400


def test_the_next_level_rule_is_the_one_the_database_applies(players):
    """next_level_xp must follow the generated column, never drift from it."""
    schema = (SERVICE.parents[2] / "db" / "schema" / "players.sql").read_text()
    assert f"GENERATED ALWAYS AS (1 + xp / {players.XP_PER_LEVEL})" in schema
