"""Every service answers malformed input with a 4xx, never a 500 traceback."""

import importlib.util
import pathlib

import pytest
from ase_common import issue_token

SERVICES = pathlib.Path(__file__).parents[3] / "services"
PLAYER = "11111111-1111-1111-1111-111111111111"
BAD_BODIES = ["[1]", '"text"', "42", "true", "null"]


def load(name, folder):
    spec = importlib.util.spec_from_file_location(f"{name}_app", SERVICES / folder / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def auth_header():
    return {"Authorization": f"Bearer {issue_token(PLAYER, 'ash')}"}


class AuthDb:
    def __init__(self):
        self.selects = []

    def select(self, table, **filters):
        self.selects.append(filters)
        return []

    def insert(self, table, values):
        return {"id": 1, "player_id": values["player_id"]}


@pytest.fixture
def auth(key_dir):
    module = load("auth", "auth")
    module.db = AuthDb()
    return module


@pytest.mark.parametrize("path", ["/auth/register", "/auth/login"])
@pytest.mark.parametrize("body", ["[1]", '"text"', "42", "true"])
def test_auth_rejects_bodies_that_are_not_objects(auth, path, body):
    response = auth.app.test_client().post(path, data=body, content_type="application/json")
    assert response.status_code == 400, response.json


@pytest.mark.parametrize(
    "credentials",
    [
        {"username": ["x"], "password": "longenough1"},
        {"username": "valid_user", "password": ["longenough1"]},
        {"username": {"a": 1}, "password": {"b": 2}},
        {"username": 123456, "password": 12345678},
    ],
)
def test_credentials_must_be_strings_not_their_python_representation(auth, credentials):
    for path in ("/auth/register", "/auth/login"):
        assert auth.app.test_client().post(path, json=credentials).status_code == 400


def test_passwords_have_a_maximum_length(auth):
    long_password = "x" * (auth.MAX_PASSWORD_LENGTH + 1)
    client = auth.app.test_client()
    register = client.post(
        "/auth/register", json={"username": "valid_user", "password": long_password}
    )
    assert register.status_code == 400
    login = client.post("/auth/login", json={"username": "valid_user", "password": long_password})
    assert login.status_code == 401, "refused like any wrong password, without a long scrypt run"


def test_an_unknown_user_costs_a_hash_check_like_a_known_one(auth, monkeypatch):
    calls = []
    monkeypatch.setattr(
        auth, "verify_password", lambda stored, password: calls.append(stored) or False
    )
    auth.app.test_client().post("/auth/login", json={"username": "nobody", "password": "whatever1"})
    assert calls == [auth.DUMMY_HASH]


class PlayersDb:
    def __init__(self):
        self.updated = None

    def count(self, table, **filters):
        return 0  # an empty collection: the profile answer counts the monsters

    def update(self, table, row_id, values):
        self.updated = values
        return {
            "id": row_id,
            "username": "ash",
            "display_name": values.get("display_name"),
            "avatar": values.get("avatar", "x"),
            "faction": values.get("faction"),
            "level": 1,
            "xp": 0,
        }


@pytest.fixture
def players(key_dir):
    module = load("players", "players")
    module.db = PlayersDb()
    return module


@pytest.mark.parametrize("body", BAD_BODIES[:4])
def test_players_rejects_bodies_that_are_not_objects(players, body):
    response = players.app.test_client().patch(
        "/players/me", data=body, content_type="application/json", headers=auth_header()
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        {"avatar": ["a"]},
        {"avatar": {"a": 1}},
        {"avatar": 7},
        {"avatar": None},
        {"avatar": "  "},
        {"avatar": "x" * 41},
        {"faction": ["f"]},
        {"faction": 5},
        {"faction": "f" * 41},
        {"faction": "Embers"},
        {"faction": "  "},
        {"faction": ""},
        {"display_name": ["n"]},
        {"display_name": 5},
        {"display_name": "  "},
        {"display_name": "n" * 31},
        {"display_name": "two\nlines"},
        {},
    ],
)
def test_players_validates_the_type_of_every_field(players, body):
    response = players.app.test_client().patch("/players/me", json=body, headers=auth_header())
    assert response.status_code == 400
    assert players.db.updated is None


def test_a_null_faction_clears_it_instead_of_storing_the_text_none(players):
    response = players.app.test_client().patch(
        "/players/me", json={"faction": None}, headers=auth_header()
    )
    assert response.status_code == 200 and players.db.updated == {"faction": None}
    assert response.json["faction"] is None


def test_values_are_trimmed_and_a_faction_is_one_of_the_elements(players):
    response = players.app.test_client().patch(
        "/players/me",
        json={"avatar": "  wizard ", "display_name": "  Ash ", "faction": "earth"},
        headers=auth_header(),
    )
    assert response.status_code == 200
    assert players.db.updated == {"avatar": "wizard", "display_name": "Ash", "faction": "earth"}
    assert response.json["display_name"] == "Ash"


def test_a_null_display_name_clears_it(players):
    response = players.app.test_client().patch(
        "/players/me", json={"display_name": None}, headers=auth_header()
    )
    assert response.status_code == 200 and players.db.updated == {"display_name": None}


# ----------------------------------------------------------------- teams, encounters, history
class TeamsDb:
    def get(self, table, row_id):
        return {"id": row_id, "player_id": PLAYER, "name": "t"}

    def team_with_members(self, team_id):
        return {"id": team_id, "player_id": PLAYER, "name": "t", "member_ids": []}

    def select(self, *args, **kwargs):
        return []


@pytest.fixture
def teams(key_dir):
    module = load("teams", "teams")
    module.db = TeamsDb()
    return module


@pytest.fixture
def encounters(key_dir):
    return load("encounters", "encounters")


@pytest.mark.parametrize("body", BAD_BODIES[:4])
def test_teams_and_encounters_reject_bodies_that_are_not_objects(teams, encounters, body):
    for module, method, path in ((teams, "post", "/teams"), (encounters, "post", "/encounters")):
        response = getattr(module.app.test_client(), method)(
            path, data=body, content_type="application/json", headers=auth_header()
        )
        assert response.status_code == 400, (path, response.json)
    update = teams.app.test_client().put(
        "/teams/1", data=body, content_type="application/json", headers=auth_header()
    )
    assert update.status_code in (400, 404)


@pytest.mark.parametrize("limit", ["0", "-1", "abc"])
def test_history_rejects_a_bad_limit_like_every_other_service(key_dir, limit):
    history = load("history", "history")
    assert (
        history.app.test_client().get(f"/history?limit={limit}", headers=auth_header()).status_code
        == 400
    )


def test_usernames_have_one_canonical_spelling(monkeypatch, key_dir):
    import importlib.util
    import pathlib

    path = pathlib.Path(__file__).parents[3] / "services" / "auth" / "app.py"
    spec = importlib.util.spec_from_file_location("auth_app_case", path)
    auth = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(auth)
    with auth.app.test_request_context(
        "/auth/login", method="POST", json={"username": "  AsH_01 ", "password": "x"}
    ):
        assert auth._credentials_body() == ("ash_01", "x")
    with auth.app.test_request_context(
        "/auth/login", method="POST", json={"username": "\u212aevin", "password": "x"}
    ):
        name, _ = auth._credentials_body()
        assert not auth.USERNAME_PATTERN.match(name)  # the Kelvin sign is not folded to "k"
