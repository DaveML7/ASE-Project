"""US-21, US-22, US-27: the battle and duel routes of the encounters service, with fakes."""

import importlib.util
import pathlib
from unittest.mock import Mock

import pytest
from ase_common import DbError, issue_token

SERVICE = pathlib.Path(__file__).parents[3] / "services" / "encounters" / "app.py"
ALICE, BOB, CARL = (f"{c * 8}-0000-0000-0000-000000000001" for c in "abc")
WILD = {
    "id": 3,
    "name": "Wild",
    "element": "air",
    "rarity": "common",
    "attack": 1,
    "defence": 0,
    "hp": 1,
    "description": "",
    "image": "x",
}
OWNED = [
    {
        "player_monster_id": 1,
        "monster_id": 1,
        "name": "A",
        "element": "fire",
        "level": 1,
        "attack": 50,
        "defence": 5,
        "hp": 40,
    }
]


class Response:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload

    def raise_for_status(self):
        assert self.status_code < 400


DECLINE = {"status": "declined"}


def battle_row(player=ALICE, status="open", turn=0, hp=1):
    state = {
        "template": {"id": 1, "name": "T", "difficulty": 1},
        "wild": {**{k: WILD[k] for k in ("name", "element", "rarity", "attack", "defence")}}
        | {"monster_id": 3, "hp": hp, "max_hp": 100},
        "team": [
            {**{k: OWNED[0][k] for k in ("player_monster_id", "monster_id", "name", "element")}}
            | {"level": 1, "attack": 50, "defence": 5, "hp": 40, "max_hp": 40}
        ],
        "can_capture": True,
        "turns": 0,
        "log": [],
    }
    return {
        "id": 4,
        "player_id": player,
        "team_id": 5,
        "template_id": 1,
        "wild_monster_id": 3,
        "status": status,
        "turn": turn,
        "state": state,
        "encounter_id": None,
    }


def duel_row(status="pending", challenger=ALICE, challenged=BOB, details=None, winner=None):
    return {
        "id": 8,
        "challenger_id": challenger,
        "challenged_id": challenged,
        "challenger_name": "alice",
        "challenged_name": "bob",
        "challenger_team": [{**OWNED[0], "secret": 1}],
        "status": status,
        "winner_id": winner,
        "details": details,
        "created_at": "2026-12-01T10:00:00+00:00",
        "resolved_at": None,
    }


@pytest.fixture
def service(key_dir, monkeypatch):
    spec = importlib.util.spec_from_file_location("encounters_app_battles", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db = Mock()
    db.catalogue_by_id.return_value = {3: WILD}
    db.catalogue.return_value = [WILD]
    db.get.side_effect = lambda table, row_id: {
        "encounter_templates": {"id": 1, "name": "T", "difficulty": 1, "wild_monster_id": 3},
    }.get(table)
    friends = [{"player_id": BOB, "username": "bob", "status": "friend"}]

    def fake_call(service_name, method, path, **_):
        if path.endswith("/friends"):
            return Response(friends)
        if service_name == "teams":
            owner = ALICE if path.endswith("/5") else BOB
            return Response({"id": 5, "player_id": owner, "member_ids": [1]})
        return Response(OWNED)

    monkeypatch.setattr(module, "db", db)
    monkeypatch.setattr(module, "call_service", fake_call)
    module.client, module.db_mock, module.friends = module.app.test_client(), db, friends
    return module


def header(player=ALICE, name="alice"):
    return {"Authorization": f"Bearer {issue_token(player, name)}"}


# -------------------------------------------------------------------------------------- battles
def test_a_battle_is_opened_with_the_actions_the_player_may_choose(service):
    service.db_mock.open_battle.return_value = {**battle_row(hp=100), "encounter_id": None}
    response = service.client.post(
        "/encounters/battles", json={"team_id": 5, "template_id": 1}, headers=header()
    )
    assert response.status_code == 201
    assert response.headers["Location"] == "/encounters/battles/4"
    assert response.json["available_actions"] == ["attack", "capture", "flee"]
    assert response.json["encounter_id"] is None
    saved = service.db_mock.open_battle.call_args.args[0]
    assert saved["player_id"] == ALICE and saved["state"]["can_capture"] is True


def test_a_second_open_battle_is_a_409(service):
    service.db_mock.open_battle.side_effect = DbError("conflict", status_code=409)
    response = service.client.post(
        "/encounters/battles", json={"team_id": 5, "template_id": 1}, headers=header()
    )
    assert response.status_code == 409


@pytest.mark.parametrize("body", [{}, {"team_id": "5", "template_id": 1}, {"team_id": 5}])
def test_a_bad_start_body_is_a_400(service, body):
    assert (
        service.client.post("/encounters/battles", json=body, headers=header()).status_code == 400
    )


def test_the_team_of_another_player_cannot_start_a_battle(service):
    response = service.client.post(
        "/encounters/battles", json={"team_id": 6, "template_id": 1}, headers=header()
    )
    assert response.status_code == 404
    service.db_mock.open_battle.assert_not_called()


def test_the_open_battle_can_be_resumed(service):
    service.db_mock.select.return_value = [battle_row()]
    assert service.client.get("/encounters/battles/current", headers=header()).status_code == 200
    service.db_mock.select.return_value = []
    assert service.client.get("/encounters/battles/current", headers=header()).status_code == 404


def test_a_battle_of_another_player_is_a_404(service):
    service.db_mock.get.side_effect = lambda table, row_id: battle_row(player=BOB)
    for method, path in (
        ("get", "/encounters/battles/4"),
        ("post", "/encounters/battles/4/actions"),
    ):
        response = getattr(service.client, method)(
            path, json={"action": "attack"}, headers=header()
        )
        assert response.status_code == 404


def test_an_action_that_does_not_end_the_battle_saves_the_new_state(service):
    row = battle_row(hp=100_000)
    service.db_mock.get.side_effect = lambda table, row_id: row
    service.db_mock.advance_battle.side_effect = lambda bid, pid, turn, state: {
        **row,
        "turn": turn + 1,
        "state": state,
    }
    response = service.client.post(
        "/encounters/battles/4/actions", json={"action": "attack"}, headers=header()
    )
    assert response.status_code == 200
    assert response.json["turn"] == 1 and response.json["status"] == "open"
    args = service.db_mock.advance_battle.call_args.args
    assert args[:3] == (4, ALICE, 0), "the saved turn is the one the action was computed from"


def test_a_stale_action_is_a_409(service):
    row = battle_row(hp=100_000)
    service.db_mock.get.side_effect = lambda table, row_id: row
    service.db_mock.advance_battle.side_effect = DbError("stale", status_code=409)
    response = service.client.post(
        "/encounters/battles/4/actions", json={"action": "attack"}, headers=header()
    )
    assert response.status_code == 409


def test_the_winning_blow_saves_the_result_and_closes_the_battle_together(service, monkeypatch):
    monkeypatch.setattr(service, "REWARD_CHANCE", 1.0)  # the reward roll is not under test
    row = battle_row(hp=1)
    service.db_mock.get.side_effect = lambda table, row_id: row
    service.db_mock.record_encounter.return_value = {
        "encounter": {
            "id": 9,
            "template_id": 1,
            "team_id": 5,
            "wild_monster_id": 3,
            "outcome": "win",
            "details": {"xp_gained": 20},
        },
        "player": {"id": ALICE, "xp": 20, "level": 1, "monsters": []},
    }
    response = service.client.post(
        "/encounters/battles/4/actions", json={"action": "attack"}, headers=header()
    )
    assert response.status_code == 200
    assert response.json["status"] == "finished" and response.json["encounter_id"] == 9
    assert response.json["available_actions"] == []
    assert response.json["result"]["progress"] == {
        "xp_gained": 20,
        "xp": 20,
        "level": 1,
        "monsters": [],
    }
    service.db_mock.advance_battle.assert_not_called()
    encounter, reward_id = service.db_mock.record_encounter.call_args.args
    battle = service.db_mock.record_encounter.call_args.kwargs["battle"]
    assert encounter["outcome"] == "win" and reward_id == 3
    assert battle["id"] == 4 and battle["turn"] == 0


def test_a_finished_battle_accepts_no_more_actions(service):
    service.db_mock.get.side_effect = lambda table, row_id: battle_row(status="finished")
    response = service.client.post(
        "/encounters/battles/4/actions", json={"action": "attack"}, headers=header()
    )
    assert response.status_code == 409


@pytest.mark.parametrize(
    "body,status", [({"action": "dance"}, 400), ({"action": 3}, 400), ({}, 400)]
)
def test_a_bad_action_is_a_400(service, body, status):
    service.db_mock.get.side_effect = lambda table, row_id: battle_row()
    response = service.client.post("/encounters/battles/4/actions", json=body, headers=header())
    assert response.status_code == status


def test_capturing_a_monster_already_owned_is_a_409(service):
    row = battle_row()
    row["state"]["can_capture"] = False
    service.db_mock.get.side_effect = lambda table, row_id: row
    response = service.client.post(
        "/encounters/battles/4/actions", json={"action": "capture"}, headers=header()
    )
    assert response.status_code == 409


def test_every_battle_route_needs_a_token(service):
    for method, path in (
        ("post", "/encounters/battles"),
        ("get", "/encounters/battles/current"),
        ("get", "/encounters/battles/4"),
        ("post", "/encounters/battles/4/actions"),
    ):
        assert getattr(service.client, method)(path, json={}).status_code == 401


# ---------------------------------------------------------------------------------------- duels
def test_only_a_friend_can_be_challenged(service):
    service.friends.clear()
    response = service.client.post(
        "/encounters/duels", json={"friend_id": BOB, "team_id": 5}, headers=header()
    )
    assert response.status_code == 403
    service.db_mock.insert.assert_not_called()


def test_a_challenge_stores_a_trimmed_snapshot_of_the_team(service):
    service.db_mock.count.return_value = 0
    service.db_mock.insert.side_effect = lambda table, values: {**duel_row(), **values, "id": 8}
    response = service.client.post(
        "/encounters/duels", json={"friend_id": BOB.upper(), "team_id": 5}, headers=header()
    )
    assert response.status_code == 201 and response.json["status"] == "pending"
    assert response.json["opponent"] == {"player_id": BOB, "username": "bob"}
    values = service.db_mock.insert.call_args.args[1]
    assert values["challenger_id"] == ALICE and values["challenged_name"] == "bob"
    assert response.json["details"] is None, "the challenger's team stays hidden"


def test_too_many_pending_challenges_and_a_double_challenge_are_409(service):
    service.db_mock.count.return_value = 10
    body = {"friend_id": BOB, "team_id": 5}
    assert service.client.post("/encounters/duels", json=body, headers=header()).status_code == 409
    service.db_mock.count.return_value = 0
    service.db_mock.insert.side_effect = DbError(
        "conflict", status_code=409, constraint="duels_one_pending_per_pair_idx"
    )
    assert service.client.post("/encounters/duels", json=body, headers=header()).status_code == 409


@pytest.mark.parametrize("body", [{}, {"friend_id": BOB}, {"friend_id": 3, "team_id": 5}])
def test_a_bad_challenge_is_a_400(service, body):
    assert service.client.post("/encounters/duels", json=body, headers=header()).status_code == 400


def test_the_list_holds_sent_and_received_duels_newest_first(service):
    sent, received = duel_row(), {**duel_row(challenger=BOB, challenged=ALICE), "id": 9}
    service.db_mock.select.side_effect = lambda table, **where: (
        [sent] if "challenger_id" in where else [received]
    )
    response = service.client.get("/encounters/duels", headers=header())
    assert [d["id"] for d in response.json] == [9, 8]
    assert [d["role"] for d in response.json] == ["challenged", "challenger"]
    assert all(d["details"] is None for d in response.json)


def test_a_stranger_sees_a_404(service):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    headers = header(CARL, "carl")
    assert service.client.get("/encounters/duels/8", headers=headers).status_code == 404
    assert (
        service.client.patch(
            "/encounters/duels/8", json={"status": "accepted", "team_id": 5}, headers=headers
        ).status_code
        == 404
    )
    assert (
        service.client.patch("/encounters/duels/8", json=DECLINE, headers=headers).status_code
        == 404
    )


def test_the_friend_accepts_with_a_team_and_the_winner_is_named(service):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    service.db_mock.settle_duel.side_effect = lambda duel_id, actor, status, winner, details: {
        **duel_row(status="resolved", details=details, winner=winner),
        "resolved_at": "2026-12-01T10:05:00+00:00",
    }
    response = service.client.patch(
        "/encounters/duels/8", json={"status": "accepted", "team_id": 6}, headers=header(BOB, "bob")
    )
    assert response.status_code == 200
    assert response.json["status"] == "resolved"
    assert response.json["winner"] in {"you", "opponent"}
    assert response.json["details"]["teams"]["challenger"]
    args = service.db_mock.settle_duel.call_args.args
    assert args[:3] == (8, BOB, "resolved") and args[3] in {ALICE, BOB}


def test_the_challenger_cannot_accept_and_a_settled_duel_cannot_be_answered(service):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    assert (
        service.client.patch(
            "/encounters/duels/8", json={"status": "accepted", "team_id": 5}, headers=header()
        ).status_code
        == 403
    )
    service.db_mock.get.side_effect = lambda table, row_id: duel_row(status="resolved")
    assert (
        service.client.patch(
            "/encounters/duels/8",
            json={"status": "accepted", "team_id": 6},
            headers=header(BOB, "bob"),
        ).status_code
        == 409
    )
    service.db_mock.settle_duel.assert_not_called()


def test_a_race_on_the_settlement_is_a_409(service):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    service.db_mock.settle_duel.side_effect = DbError("late", status_code=409)
    response = service.client.patch(
        "/encounters/duels/8", json={"status": "accepted", "team_id": 6}, headers=header(BOB, "bob")
    )
    assert response.status_code == 409


def test_either_player_can_decline_a_pending_duel(service):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    service.db_mock.settle_duel.side_effect = lambda *a: duel_row(status="declined")
    for player, name in ((ALICE, "alice"), (BOB, "bob")):
        response = service.client.patch(
            "/encounters/duels/8", json=DECLINE, headers=header(player, name)
        )
        assert response.status_code == 200 and response.json["status"] == "declined"


def test_an_accept_needs_a_team_id(service):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    response = service.client.patch(
        "/encounters/duels/8", json={"status": "accepted"}, headers=header(BOB, "bob")
    )
    assert response.status_code == 400


def test_every_duel_route_needs_a_token(service):
    for method, path in (
        ("get", "/encounters/duels"),
        ("post", "/encounters/duels"),
        ("get", "/encounters/duels/8"),
        ("patch", "/encounters/duels/8"),
    ):
        assert getattr(service.client, method)(path, json={}).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"status": "maybe"},
        {"status": "declined", "team_id": 6},
        {"status": "accepted", "team_id": "6"},
    ],
)
def test_an_answer_needs_a_known_status_and_a_team_only_when_accepting(service, body):
    service.db_mock.get.side_effect = lambda table, row_id: duel_row()
    answer = service.client.patch("/encounters/duels/8", json=body, headers=header(BOB, "bob"))
    assert answer.status_code == 400
    service.db_mock.settle_duel.assert_not_called()
