"""US-13: nicknames of the caller's own monsters, and the experience their collection entry shows."""

import importlib.util
import pathlib
from unittest.mock import Mock

import pytest
from ase_common import issue_token

SERVICE = pathlib.Path(__file__).parents[3] / "services" / "players" / "app.py"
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


def test_another_players_monster_is_a_404(players):
    answer = players.client.patch(
        "/players/me/monsters/5", headers=header(BOB), json={"nickname": "x"}
    )
    assert answer.status_code == 404


def test_the_nickname_needs_a_token(players):
    assert players.client.patch("/players/me/monsters/5", json={"nickname": "x"}).status_code == 401


def test_a_monster_can_no_longer_be_trained_by_hand(players):
    """Monsters level up by fighting: the manual training route is gone."""
    answer = players.client.post("/players/me/monsters/5/train", headers=header())
    assert answer.status_code in (404, 405)


def test_the_profile_has_no_training_points(players):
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
    assert "training_points" not in me and me["monsters_owned"] == 3
    assert (me["level_start_xp"], me["next_level_xp"]) == (300, 400)  # level 4: from 300 to 400


def test_the_collection_shows_where_a_monsters_next_level_starts(players):
    players.db_mock.select.return_value = [
        {"id": 5, "monster_id": 1, "nickname": None, "level": 2, "xp": 120}
    ]
    players.db_mock.catalogue_by_id.return_value = {
        1: {
            "id": 1,
            "name": "Cinderpup",
            "element": "fire",
            "hp": 10,
            "attack": 10,
            "defence": 10,
            "rarity": "common",
            "description": "d",
        }
    }
    entry = players.client.get("/players/me/monsters", headers=header()).json[0]
    assert (entry["level"], entry["xp"]) == (2, 120)
    assert (entry["level_start_xp"], entry["next_level_xp"]) == (100, 200)


def test_the_monster_level_rule_is_the_one_the_database_applies():
    """MONSTER_XP_PER_LEVEL must follow the generated column, never drift from it."""
    from ase_common import MONSTER_MAX_LEVEL, MONSTER_XP_PER_LEVEL

    schema = (SERVICE.parents[2] / "db" / "schema" / "players.sql").read_text()
    rule = f"LEAST({MONSTER_MAX_LEVEL}, 1 + xp / {MONSTER_XP_PER_LEVEL})"
    assert f"level      integer GENERATED ALWAYS AS ({rule})" in schema


def test_the_next_level_rule_is_the_one_the_database_applies(players):
    """next_level_xp must follow the generated column, never drift from it."""
    schema = (SERVICE.parents[2] / "db" / "schema" / "players.sql").read_text()
    assert f"GENERATED ALWAYS AS (1 + xp / {players.XP_PER_LEVEL})" in schema
