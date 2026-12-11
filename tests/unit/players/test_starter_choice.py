"""US-07: a new player may choose the first starter among the common monsters."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from account_registration import register_account
from flask import Flask
from player_creation import choose_starters, provision_player, starter_candidates

CATALOGUE = [
    {"id": 1, "rarity": "common"},
    {"id": 2, "rarity": "rare"},
    {"id": 3, "rarity": "epic"},
    {"id": 4, "rarity": "common"},
    {"id": 7, "rarity": "common"},
]


@pytest.fixture
def app_context():
    """`error()` builds a JSON answer, which needs an application context."""
    with Flask("test").app_context():
        yield


def players_db():
    db = Mock()
    db.catalogue.return_value = CATALOGUE
    db.get.return_value = None
    return db


def test_without_a_choice_the_starters_are_the_lowest_ids():
    assert [m["id"] for m in choose_starters(players_db(), None)] == [1, 2, 3]


def test_the_chosen_monster_comes_first_and_the_others_fill_the_team():
    assert [m["id"] for m in choose_starters(players_db(), 4)] == [4, 1, 2]
    assert [m["id"] for m in choose_starters(players_db(), 1)] == [1, 2, 3]


def test_only_common_monsters_of_the_catalogue_can_be_chosen():
    assert starter_candidates(players_db()) == [1, 4, 7]
    for refused in (2, 3, 99):
        assert choose_starters(players_db(), refused) is None


def test_provisioning_stores_the_chosen_starter_first_and_refuses_a_bad_choice(app_context):
    db = players_db()
    body, status = provision_player(db, "p-1", "ash", 7)
    assert status == 201 and body["starter_monsters"] == [7, 1, 2]
    inserted = [op["values"]["monster_id"] for op in db.batch.call_args[0][0][1:]]
    assert inserted == [7, 1, 2]
    answer = provision_player(players_db(), "p-2", "misty", 2)
    assert answer[1] == 400


def test_registration_refuses_a_bad_choice_before_writing_anything(app_context):
    db = Mock()
    call = Mock(return_value=SimpleNamespace(ok=True, json=lambda: {"monster_ids": [1, 4, 7]}))
    answer = register_account(db, call, "ash", "Passw0rd!x", first_monster_id=2)
    assert answer[1] == 400
    db.insert.assert_not_called()
    db.select.assert_not_called()
