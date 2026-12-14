"""US-08: the faction is an element, and the encounters service may read it (owner token only)."""

import importlib.util
import pathlib
from unittest.mock import Mock

import pytest
from ase_common import issue_token, service_token

SERVICE = pathlib.Path(__file__).parents[3] / "services" / "players" / "app.py"
ALICE, BOB = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"


@pytest.fixture
def players(key_dir, monkeypatch):
    spec = importlib.util.spec_from_file_location("players_app", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db = Mock()
    db.get.return_value = {"id": ALICE, "faction": "water"}
    monkeypatch.setattr(module, "db", db)
    module.client = module.app.test_client()
    return module


def as_encounters(monkeypatch, key_dir, player):
    """Headers of a call from the encounters service holding the player's own token."""
    monkeypatch.setenv("SERVICE_NAME", "encounters")
    key_dir.grant("encounters", key_dir.identity("encounters"))
    token = service_token("players")
    monkeypatch.setenv("SERVICE_NAME", "players")
    return {"X-Service-Token": token, "Authorization": f"Bearer {issue_token(player, 'ash')}"}


def test_the_owner_token_gives_the_faction(players, key_dir, monkeypatch):
    headers = as_encounters(monkeypatch, key_dir, ALICE)
    answer = players.client.get(f"/internal/players/{ALICE}/faction", headers=headers)
    assert answer.status_code == 200 and answer.json == {"faction": "water"}


def test_another_players_token_does_not_give_it(players, key_dir, monkeypatch):
    headers = as_encounters(monkeypatch, key_dir, BOB)
    answer = players.client.get(f"/internal/players/{ALICE}/faction", headers=headers)
    assert answer.status_code == 403


def test_without_a_service_token_it_is_refused(players):
    headers = {"Authorization": f"Bearer {issue_token(ALICE, 'ash')}"}
    assert (
        players.client.get(f"/internal/players/{ALICE}/faction", headers=headers).status_code == 403
    )
