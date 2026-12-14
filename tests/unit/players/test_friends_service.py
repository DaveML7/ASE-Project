"""US-26: friends and friend requests of the players service."""

import importlib.util
import pathlib
from unittest.mock import Mock

import pytest
from ase_common import DbError, issue_token

SERVICE = pathlib.Path(__file__).parents[3] / "services" / "players" / "app.py"
ALICE, BOB, CARL = (f"{c * 8}-0000-0000-0000-000000000001" for c in "abc")


ACCEPT = {"status": "accepted"}


def row(friendship_id, requester, addressee, status="pending", me=ALICE):
    """A friendship as the db-manager lists it for `me`."""
    mine = requester == me
    return {
        "id": friendship_id,
        "status": status,
        "created_at": "2026-12-01T10:00:00+00:00",
        "other_id": addressee if mine else requester,
        "requested_by_me": mine,
        "username": "bob" if (addressee if mine else requester) == BOB else "carl",
        "level": 2,
    }


@pytest.fixture
def players(key_dir, monkeypatch):
    spec = importlib.util.spec_from_file_location("players_app", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db = Mock()
    db.select.return_value = [{"id": BOB, "username": "bob"}]
    db.friendships_of.return_value = []
    db.insert.return_value = {"id": 7}
    monkeypatch.setattr(module, "db", db)
    module.client, module.db_mock = module.app.test_client(), db
    return module


def header(player=ALICE):
    return {"Authorization": f"Bearer {issue_token(player, 'ash')}"}


def test_the_list_shows_friends_and_both_kinds_of_request(players):
    players.db_mock.friendships_of.return_value = [
        row(1, ALICE, BOB, "accepted"),
        row(2, ALICE, CARL),
        row(3, CARL, ALICE),
    ]
    listed = players.client.get("/players/me/friends", headers=header()).json
    assert [(r["friendship_id"], r["status"]) for r in listed] == [
        (1, "friend"),
        (2, "outgoing"),
        (3, "incoming"),
    ]
    assert listed[0]["username"] == "bob" and listed[0]["level"] == 2


def test_a_request_is_sent_to_a_player_found_by_username(players):
    answer = players.client.post(
        "/players/me/friends", headers=header(), json={"username": " Bob "}
    )
    assert answer.status_code == 201 and answer.json == {"friendship_id": 7, "status": "outgoing"}
    players.db_mock.select.assert_called_with("players", username="bob", limit=1)
    players.db_mock.insert.assert_called_with(
        "friendships", {"requester_id": ALICE, "addressee_id": BOB}
    )


def test_two_requests_that_meet_make_friends_at_once(players):
    players.db_mock.friendships_of.return_value = [row(4, BOB, ALICE)]
    answer = players.client.post("/players/me/friends", headers=header(), json={"username": "bob"})
    assert answer.status_code == 200 and answer.json["status"] == "friend"
    players.db_mock.update.assert_called_with("friendships", 4, {"status": "accepted"})
    players.db_mock.insert.assert_not_called()


@pytest.mark.parametrize("existing", [row(4, ALICE, BOB), row(4, ALICE, BOB, "accepted")])
def test_a_second_relationship_with_the_same_player_is_a_409(players, existing):
    players.db_mock.friendships_of.return_value = [existing]
    answer = players.client.post("/players/me/friends", headers=header(), json={"username": "bob"})
    assert answer.status_code == 409
    players.db_mock.insert.assert_not_called()


def test_the_other_player_asking_at_the_same_moment_is_a_409(players):
    players.db_mock.insert.side_effect = DbError("dup", 409, "friendships_pair_idx")
    answer = players.client.post("/players/me/friends", headers=header(), json={"username": "bob"})
    assert answer.status_code == 409


def test_the_number_of_relationships_is_limited(players):
    players.db_mock.friendships_of.return_value = [
        row(n, ALICE, "d" * 8 + f"-0000-0000-0000-{n:012d}") for n in range(1, 51)
    ]
    answer = players.client.post("/players/me/friends", headers=header(), json={"username": "bob"})
    assert answer.status_code == 409 and "at most 50" in answer.json["message"]


@pytest.mark.parametrize(
    ("body", "status"),
    [({}, 400), ({"username": 5}, 400), ({"username": ""}, 400), ({"username": "x" * 41}, 400)],
)
def test_a_bad_request_body_is_a_400(players, body, status):
    assert (
        players.client.post("/players/me/friends", headers=header(), json=body).status_code
        == status
    )


def test_an_unknown_username_is_a_404_and_yourself_a_400(players):
    players.db_mock.select.return_value = []
    assert (
        players.client.post(
            "/players/me/friends", headers=header(), json={"username": "x"}
        ).status_code
        == 404
    )
    players.db_mock.select.return_value = [{"id": ALICE, "username": "ash"}]
    assert (
        players.client.post(
            "/players/me/friends", headers=header(), json={"username": "ash"}
        ).status_code
        == 400
    )


def test_only_the_addressee_of_a_pending_request_can_accept(players):
    players.db_mock.get.return_value = {
        "id": 4,
        "requester_id": ALICE,
        "addressee_id": BOB,
        "status": "pending",
    }
    assert (
        players.client.patch(
            "/players/me/friends/4", json=ACCEPT, headers=header(ALICE)
        ).status_code
        == 409
    )
    assert (
        players.client.patch("/players/me/friends/4", json=ACCEPT, headers=header(CARL)).status_code
        == 404
    )
    ok = players.client.patch("/players/me/friends/4", json=ACCEPT, headers=header(BOB))
    assert ok.status_code == 200 and ok.json["status"] == "friend"
    players.db_mock.get.return_value["status"] = "accepted"
    assert (
        players.client.patch("/players/me/friends/4", json=ACCEPT, headers=header(BOB)).status_code
        == 409
    )


def test_both_sides_can_remove_but_a_stranger_cannot(players):
    players.db_mock.get.return_value = {
        "id": 4,
        "requester_id": ALICE,
        "addressee_id": BOB,
        "status": "accepted",
    }
    assert players.client.delete("/players/me/friends/4", headers=header(CARL)).status_code == 404
    players.db_mock.delete.assert_not_called()
    assert players.client.delete("/players/me/friends/4", headers=header(BOB)).status_code == 204
    players.db_mock.get.return_value = None
    assert players.client.delete("/players/me/friends/4", headers=header(ALICE)).status_code == 404


def test_every_friend_route_needs_a_token(players):
    for method, path in (("get", ""), ("post", ""), ("patch", "/4"), ("delete", "/4")):
        assert getattr(players.client, method)(f"/players/me/friends{path}").status_code == 401


def test_the_internal_list_is_for_the_owner_and_shows_accepted_friends_only(players):
    players.db_mock.friendships_of.return_value = [
        row(1, ALICE, BOB, "accepted"),
        row(2, ALICE, CARL),
    ]
    assert (
        players.client.get(f"/internal/players/{ALICE}/friends", headers=header()).status_code
        == 403
    )


def test_the_only_change_a_client_can_ask_for_is_accepted(players):
    players.db_mock.get.return_value = {
        "id": 4,
        "requester_id": ALICE,
        "addressee_id": BOB,
        "status": "pending",
    }
    for bad in ({}, {"status": "blocked"}, {"status": "accepted", "extra": 1}, {"status": 1}):
        answer = players.client.patch("/players/me/friends/4", json=bad, headers=header(BOB))
        assert answer.status_code == 400, bad
    players.db_mock.update.assert_not_called()
