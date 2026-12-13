"""Live checks of US-26 through the gateway: friends are private to the two players."""

import os
import uuid

import pytest
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
GATEWAY = os.getenv("GATEWAY_URL", "").rstrip("/")
ACCEPT = {"status": "accepted"}
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not GATEWAY, reason="stack not running"),
]


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def register(http):
    name = f"fr_{uuid.uuid4().hex[:12]}"
    answer = http.post(
        f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"}
    )
    data = answer.json()
    return name, data["player_id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_two_requests_that_cross_make_friends_without_an_accept(http):
    (name_a, id_a, a), (name_b, id_b, b) = register(http), register(http)
    assert (
        http.post(f"{GATEWAY}/players/me/friends", headers=a, json={"username": name_b}).status_code
        == 201
    )
    crossing = http.post(f"{GATEWAY}/players/me/friends", headers=b, json={"username": name_a})
    assert crossing.status_code == 200 and crossing.json()["status"] == "friend"
    for headers, other in ((a, id_b), (b, id_a)):
        listed = http.get(f"{GATEWAY}/players/me/friends", headers=headers).json()
        assert [(r["player_id"], r["status"]) for r in listed] == [(other, "friend")]


def test_a_stranger_cannot_accept_or_remove_somebody_elses_friendship(http):
    (_, _, a), (name_b, _, b), (_, _, stranger) = register(http), register(http), register(http)
    friendship = http.post(
        f"{GATEWAY}/players/me/friends", headers=a, json={"username": name_b}
    ).json()
    path = f"{GATEWAY}/players/me/friends/{friendship['friendship_id']}"
    assert http.patch(path, headers=stranger, json=ACCEPT).status_code == 404
    assert http.delete(path, headers=stranger).status_code == 404
    assert http.get(f"{GATEWAY}/players/me/friends", headers=stranger).json() == []
    assert http.patch(path, headers=b, json=ACCEPT).status_code == 200


def test_the_friends_list_is_not_readable_by_another_service_without_the_owner_token(http):
    # the internal route is not forwarded by the gateway at all
    assert http.get(f"{GATEWAY}/players/internal/players/x/friends").status_code in (401, 404)
