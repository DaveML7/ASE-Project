"""Encounter service: ownership, atomic persistence and the reward retry.

The persistence layer and the peer services are replaced by in-memory fakes, so
the real request handler runs without Docker.
"""

import importlib.util
import pathlib

import pytest
from ase_common import DbError

SERVICE = pathlib.Path(__file__).parents[3] / "services" / "encounters" / "app.py"
PLAYER = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def module(key_dir):
    spec = importlib.util.spec_from_file_location("encounters_app", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload

    def raise_for_status(self):
        assert self.status_code < 400


class FakeDb:
    """Just enough of the db-manager client for one encounter."""

    def __init__(self, batch_errors=()):
        self.saved = []
        self.batch_errors = list(batch_errors)
        self.monsters = [
            {
                "id": 1,
                "name": "A",
                "element": "fire",
                "hp": 40,
                "attack": 10,
                "defence": 5,
                "rarity": "common",
                "description": "",
            },
            {
                "id": 2,
                "name": "B",
                "element": "water",
                "hp": 40,
                "attack": 10,
                "defence": 5,
                "rarity": "common",
                "description": "",
            },
            {
                "id": 3,
                "name": "Wild",
                "element": "air",
                "hp": 1,
                "attack": 1,
                "defence": 0,
                "rarity": "common",
                "description": "",
            },
        ]

    def get(self, table, row_id):
        if table == "encounter_templates":
            return (
                {
                    "id": row_id,
                    "name": "T",
                    "difficulty": 1,
                    "description": "",
                    "wild_monster_id": 3,
                }
                if row_id == 1
                else None
            )
        if table == "monsters":
            return next(m for m in self.monsters if m["id"] == row_id)
        if table == "players":
            return {"id": PLAYER, "xp": 0, "level": 1}
        return None

    def select(self, table, **_):
        return self.monsters

    def catalogue(self):
        return self.monsters

    def catalogue_by_id(self):
        return {m["id"]: m for m in self.monsters}

    def record_encounter(self, encounter, reward_monster_id, member_ids=None):
        self.saved.append((encounter, reward_monster_id))
        if self.batch_errors:
            raise self.batch_errors.pop(0)
        xp = 20 if encounter["outcome"] == "win" else 5
        return {
            "encounter": {
                "id": 7,
                "template_id": 1,
                "team_id": 5,
                "wild_monster_id": 3,
                "outcome": encounter["outcome"],
                "details": {**encounter["details"], "xp_gained": xp},
            },
            "player": {
                "id": PLAYER,
                "xp": xp,
                "level": 1,
                "monsters": [
                    {"id": member, "xp": xp, "level": 50 + xp // 20} for member in member_ids or []
                ],
            },
        }


def _client(module, monkeypatch, db, team_owner=PLAYER):
    from ase_common import issue_token

    owned = [
        {
            "player_monster_id": 1,
            "monster_id": 1,
            "name": "A",
            "element": "fire",
            "level": 50,
            "attack": 10,
            "defence": 5,
            "hp": 40,
        }
    ]

    def fake_call(service, method, path, **_):
        if service == "teams":
            return FakeResponse({"id": 5, "player_id": team_owner, "member_ids": [1]})
        return FakeResponse(owned)

    monkeypatch.setattr(module, "db", db)
    monkeypatch.setattr(module, "call_service", fake_call)
    client = module.app.test_client()
    return client, {"Authorization": f"Bearer {issue_token(PLAYER, 'ash')}"}


def test_win_is_saved_in_one_call_and_the_player_part_is_left_to_the_db_manager(
    module, monkeypatch
):
    db = FakeDb()
    client, headers = _client(module, monkeypatch, db)
    response = client.post("/encounters", json={"team_id": 5, "template_id": 1}, headers=headers)
    assert response.status_code == 201
    assert response.json["outcome"] == "win"
    assert response.json["progress"] == {
        "xp_gained": 20,
        "xp": 20,
        "level": 1,
        # the team's only monster earned the XP too and went from level 50 to 51
        "monsters": [{"player_monster_id": 1, "level_before": 50, "level": 51, "xp": 20}],
    }

    assert len(db.saved) == 1, "encounter, reward and xp must share one transaction"
    encounter, _ = db.saved[0]
    assert set(encounter) == {
        "player_id",
        "team_id",
        "template_id",
        "wild_monster_id",
        "outcome",
        "details",
    }
    assert "xp_gained" not in encounter["details"], "the experience is not decided by this service"


def reward_conflict():
    return DbError(
        "conflict", status_code=409, constraint="player_monsters_player_id_monster_id_key"
    )


def test_reward_conflict_is_retried_and_succeeds(module, monkeypatch):
    db = FakeDb(batch_errors=[reward_conflict()])
    client, headers = _client(module, monkeypatch, db)
    response = client.post("/encounters", json={"team_id": 5, "template_id": 1}, headers=headers)
    assert response.status_code == 201
    assert len(db.saved) == 2


def test_persistent_conflicts_give_up(module, monkeypatch):
    db = FakeDb(batch_errors=[reward_conflict()] * 3)
    client, headers = _client(module, monkeypatch, db)
    response = client.post("/encounters", json={"team_id": 5, "template_id": 1}, headers=headers)
    assert response.status_code == 409  # a conflict, reported as one (retryable), not an outage
    assert len(db.saved) == module.MAX_ATTEMPTS


def test_unrelated_conflict_is_not_retried(module, monkeypatch):
    db = FakeDb(
        batch_errors=[DbError("conflict", status_code=409, constraint="encounters_outcome_check")]
    )
    client, headers = _client(module, monkeypatch, db)
    assert (
        client.post(
            "/encounters", json={"team_id": 5, "template_id": 1}, headers=headers
        ).status_code
        == 409
    )
    assert len(db.saved) == 1


def test_other_players_team_is_not_found_and_nothing_is_written(module, monkeypatch):
    db = FakeDb()
    client, headers = _client(
        module, monkeypatch, db, team_owner="22222222-2222-2222-2222-222222222222"
    )
    response = client.post("/encounters", json={"team_id": 5, "template_id": 1}, headers=headers)
    assert response.status_code == 404  # like a missing team: its existence is not revealed
    assert db.saved == []


@pytest.mark.parametrize(
    "body", [{}, {"team_id": "5", "template_id": 1}, {"team_id": True, "template_id": 1}]
)
def test_malformed_body_is_rejected(module, monkeypatch, body):
    client, headers = _client(module, monkeypatch, FakeDb())
    assert client.post("/encounters", json=body, headers=headers).status_code == 400


def test_requires_a_token(module, monkeypatch):
    client, _ = _client(module, monkeypatch, FakeDb())
    assert client.post("/encounters", json={"team_id": 5, "template_id": 1}).status_code == 401


def test_a_win_pays_a_reward_only_when_the_chance_roll_succeeds(module, monkeypatch):
    for chance, expected in ((1.0, True), (0.0, False)):
        monkeypatch.setattr(module, "REWARD_CHANCE", chance)
        db = FakeDb()
        client, headers = _client(module, monkeypatch, db)
        response = client.post(
            "/encounters", json={"team_id": 5, "template_id": 1}, headers=headers
        )
        assert response.status_code == 201 and response.json["outcome"] == "win"
        assert (db.saved[0][1] is not None) is expected


def test_a_team_with_a_monster_the_player_no_longer_owns_is_refused(module, monkeypatch):
    db = FakeDb()
    client, headers = _client(module, monkeypatch, db)
    original = module.call_service

    def team_with_a_stranger(service, method, path, **kwargs):
        response = original(service, method, path, **kwargs)
        if service == "teams":
            response._payload["member_ids"] = [1, 999]
        return response

    monkeypatch.setattr(module, "call_service", team_with_a_stranger)
    response = client.post("/encounters", json={"team_id": 5, "template_id": 1}, headers=headers)
    assert response.status_code == 422 and db.saved == []


def test_unknown_template_is_reported_as_a_missing_template(module, monkeypatch):
    client, headers = _client(module, monkeypatch, FakeDb())
    response = client.post("/encounters", json={"team_id": 5, "template_id": 99}, headers=headers)
    assert response.status_code == 404 and "template" in response.json["message"]


# ------------------------------------------------------------------ faction (US-08)
def test_the_faction_is_read_and_a_failure_means_no_affinity():
    from encounter_inputs import player_faction

    class Answer:
        def __init__(self, status, body):
            self.status_code, self._body = status, body

        def json(self):
            return self._body

    def call(status, body):
        return lambda *args, **kwargs: Answer(status, body)

    assert player_faction(call(200, {"faction": "fire"}), "t", "p") == "fire"
    assert player_faction(call(200, {"faction": None}), "t", "p") is None
    assert player_faction(call(200, ["not", "a", "dict"]), "t", "p") is None
    assert player_faction(call(500, {}), "t", "p") is None

    def broken(*args, **kwargs):
        raise ConnectionError("players is down")

    assert player_faction(broken, "t", "p") is None, "a bonus must never fail the result"
