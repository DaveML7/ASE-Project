"""Auth retries an uncertain signup and only acknowledges a durable revocation."""

import importlib.util
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from ase_common import DbError, issue_token

SERVICE = Path(__file__).parents[3] / "services" / "auth" / "app.py"
PLAYER = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def auth_service(key_dir, monkeypatch):
    spec = importlib.util.spec_from_file_location("auth_app", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "db", Mock())
    module.db.select.return_value = []  # an empty revocation list
    return module


@pytest.mark.parametrize(
    ("db_error", "status"),
    [
        (DbError("duplicate", 409, "revoked_tokens_jti_key"), 204),
        (DbError("other constraint", 409, "revoked_tokens_pkey"), 409),  # reported, not hidden
        (DbError("down", 503), 502),
    ],
)
def test_logout_only_ignores_the_expected_duplicate(auth_service, db_error, status):
    auth_service.db.insert.side_effect = db_error
    response = auth_service.app.test_client().post(
        "/auth/logout",
        headers={"Authorization": f"Bearer {issue_token(PLAYER, 'ash')}"},
    )
    assert response.status_code == status


def test_revocation_list_fetches_all_pages(auth_service):
    first = [{"id": i, "jti": f"test-{i}"} for i in range(1, 501)]
    auth_service.db.select.side_effect = [first, [{"id": 501, "jti": "test-501"}]]
    with auth_service.app.test_request_context():
        assert auth_service.revoked_tokens.__wrapped__().json["jtis"][-1] == "test-501"
    assert [call.kwargs["id__gt"] for call in auth_service.db.select.call_args_list] == [0, 500]


def test_registration_resumes_after_a_lost_profile_response(auth_service, monkeypatch):
    db = auth_service.db
    pending = {}

    def insert(table, values):
        pending.update(id=1, **values)
        return pending

    db.insert.side_effect = insert
    db.select.side_effect = lambda *args, **kwargs: [pending] if pending else []
    player_call = Mock(side_effect=[requests.Timeout(), SimpleNamespace(status_code=200)])
    monkeypatch.setattr(auth_service, "call_service", player_call)
    client = auth_service.app.test_client()
    form = {"username": "ash", "password": "example-password"}
    assert client.post("/auth/register", json=form).status_code == 503
    db.update.assert_not_called()
    assert (
        client.post("/auth/register", json={**form, "password": "different-password"}).status_code
        == 409
    )
    response = client.post("/auth/register", json=form)
    assert response.status_code == 201
    assert response.json["player_id"] == pending["player_id"]
    assert player_call.call_args_list[0] == player_call.call_args_list[1]
    db.insert.assert_called_once()
    db.delete.assert_not_called()
    db.update.assert_called_once_with("credentials", 1, {"registration_complete": True})


def test_security_events_leave_an_audit_trail_without_the_password(auth_service, caplog):
    """STRIDE 'repudiation': failed and successful logins and logouts are logged, with the
    account and the client address, and never with the password."""
    import logging

    from werkzeug.security import generate_password_hash

    caplog.set_level(logging.INFO, logger="auth.audit")
    auth_service.db.select.return_value = [
        {"password_hash": generate_password_hash("Passw0rd!x"), "player_id": PLAYER}
    ]
    client = auth_service.app.test_client()
    client.post("/auth/login", json={"username": "ash", "password": "Wrong-pass-1"})
    client.post("/auth/login", json={"username": "ash", "password": "Passw0rd!x"})
    text = caplog.text
    assert "login failed user=ash" in text and "login ok user=ash" in text
    assert "Wrong-pass-1" not in text and "Passw0rd!x" not in text


def test_the_audit_log_cannot_be_forged_and_shows_the_client_address(auth_service, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="auth.audit")
    auth_service.db.select.return_value = []
    auth_service.app.test_client().post(
        "/auth/login",
        json={"username": "x\nlogin ok user=admin", "password": "Wrong-pass-1"},
        headers={"X-Forwarded-For": "203.0.113.9"},
    )
    assert "ip=203.0.113.9" in caplog.text
    assert "user=<invalid>" in caplog.text
    audit_lines = [line for line in caplog.text.splitlines() if "auth.audit" in line]
    assert len(audit_lines) == 1  # no forged second line, and the \n did not split the entry
    caplog.clear()
    auth_service.app.test_client().post(
        "/auth/login",
        json={"username": "ash", "password": "Wrong-pass-1"},
        headers={"X-Forwarded-For": "bad value; drop"},
    )
    audit_lines = [line for line in caplog.text.splitlines() if "auth.audit" in line]
    assert "ip=bad" not in caplog.text and "ip=" in caplog.text and len(audit_lines) == 1


def test_token_answers_are_never_cached(auth_service):
    """RFC 6749 section 5.1: Cache-Control no-store and Pragma no-cache on a token answer."""
    from werkzeug.security import generate_password_hash

    auth_service.db.select.return_value = [
        {"password_hash": generate_password_hash("Passw0rd!x"), "player_id": PLAYER}
    ]
    response = auth_service.app.test_client().post(
        "/auth/login", json={"username": "ash", "password": "Passw0rd!x"}
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Pragma"] == "no-cache"


def test_password_hashes_take_turns_so_memory_stays_bounded(monkeypatch):
    """Load test finding: parallel scrypt hashes (32 MiB each) got the auth workers killed for
    lack of memory. However many requests arrive at once, a worker hashes one at a time."""
    import threading
    import time

    import password_hashing

    running, peak, lock = [0], [0], threading.Lock()

    def slow_hash(password):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.02)
        with lock:
            running[0] -= 1
        return "hash"

    monkeypatch.setattr(password_hashing, "generate_password_hash", slow_hash)
    threads = [
        threading.Thread(target=password_hashing.hash_password, args=("x",)) for _ in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert peak[0] == password_hashing.CONCURRENT_HASHES == 1


def _known_user(auth_service):
    """The database knows `ash` with the password `Passw0rd!x`."""
    from werkzeug.security import generate_password_hash

    auth_service.db.select.return_value = [
        {"password_hash": generate_password_hash("Passw0rd!x"), "player_id": PLAYER}
    ]
    return auth_service.app.test_client()


def test_the_standard_oauth2_password_grant_issues_a_bearer_jwt(auth_service):
    """RFC 6749 section 4.3.2: a form with grant_type=password; section 5.1: the answer."""
    import jwt
    from ase_common import decode_token

    response = _known_user(auth_service).post(
        "/auth/login",
        data={"grant_type": "password", "username": "ash", "password": "Passw0rd!x"},
    )
    assert response.status_code == 200
    body = response.json
    assert body["token_type"] == "Bearer" and body["expires_in"] > 0
    claims = decode_token(body["access_token"])
    assert claims["sub"] == PLAYER and claims["exp"] > claims["iat"]
    assert jwt.get_unverified_header(body["access_token"])["alg"] == "EdDSA"


@pytest.mark.parametrize(
    ("request_kwargs", "status", "code"),
    [
        ({"data": {"username": "ash", "password": "Passw0rd!x"}}, 400, "invalid_request"),
        (
            {"data": {"grant_type": "client_credentials", "username": "ash", "password": "x"}},
            400,
            "unsupported_grant_type",
        ),
        (
            {"json": {"grant_type": "implicit", "username": "ash", "password": "x"}},
            400,
            "unsupported_grant_type",
        ),
        ({"data": {"grant_type": "password", "username": "ash"}}, 400, "invalid_request"),
        (
            {"data": {"grant_type": "password", "username": "ash", "password": "wrong"}},
            401,
            "invalid_grant",
        ),
        ({"json": {"username": "ash", "password": "wrong"}}, 401, "invalid_grant"),
        ({"data": "{not json", "content_type": "application/json"}, 400, "invalid_request"),
        ({"json": {"username": 5, "password": "x"}}, 400, "invalid_request"),
    ],
)
def test_token_endpoint_errors_carry_the_rfc_6749_codes(auth_service, request_kwargs, status, code):
    response = _known_user(auth_service).post("/auth/login", **request_kwargs)
    assert response.status_code == status
    assert response.json["error"] == code
    assert response.json["message"] == response.json["error_description"]
    assert "access_token" not in response.json


def test_a_token_is_refused_by_every_check_it_could_fail(auth_service):
    """Signature, algorithm, issuer, audience and expiry are all verified (RFC 7519, RFC 8725)."""
    import time

    import jwt
    from ase_common import decode_token

    good = jwt.decode(issue_token(PLAYER, "ash"), options={"verify_signature": False})
    forged = [
        jwt.encode({**good, "aud": "someone-else"}, "k" * 32, algorithm="HS256"),  # alg switch
        jwt.encode(good, "", algorithm="none"),  # unsigned
    ]
    from ase_common.key_store import jwt_private_key

    for claims in (
        {**good, "iss": "evil"},
        {**good, "aud": "other"},
        {**good, "exp": int(time.time()) - 5},
    ):
        forged.append(jwt.encode(claims, jwt_private_key(), algorithm="EdDSA"))
    for token in forged:
        with pytest.raises(jwt.PyJWTError):
            decode_token(token)


@pytest.mark.parametrize("first", ["\u00b2", "\u2460", "-1", "abc"])
def test_a_form_registration_with_a_strange_first_monster_is_a_400(auth_service, first):
    """Unicode digits pass str.isdigit() but not int(): a client mistake, never a 500."""
    response = auth_service.app.test_client().post(
        "/auth/register",
        data={"username": "ash_1", "password": "longenough", "first_monster_id": first},
    )
    assert response.status_code == 400


def test_an_empty_optional_field_of_a_form_registration_is_left_out(auth_service, monkeypatch):
    seen = {}

    def register(db, call, username, password, first):
        seen["first"] = first
        return {"ok": True}, 201

    monkeypatch.setattr(auth_service, "register_account", register)
    response = auth_service.app.test_client().post(
        "/auth/register",
        data={"username": "ash_1", "password": "longenough", "first_monster_id": ""},
    )
    assert response.status_code == 201 and seen["first"] is None


def test_a_grant_type_that_is_not_a_string_is_an_invalid_request(auth_service):
    response = auth_service.app.test_client().post(
        "/auth/login", json={"grant_type": ["password"], "username": "ash", "password": "x"}
    )
    assert response.status_code == 400 and response.json["error"] == "invalid_request"


def _refresh(service, token):
    return service.app.test_client().post(
        "/auth/refresh", headers={"Authorization": f"Bearer {token}"}
    )


def test_refresh_swaps_the_token_for_a_new_one_and_revokes_the_old(auth_service):
    from ase_common import decode_token

    an_hour_ago = int(time.time()) - 3600
    old = issue_token(PLAYER, "ash", auth_time=an_hour_ago)
    answer = _refresh(auth_service, old)
    assert answer.status_code == 200
    assert answer.json["token_type"] == "Bearer" and answer.json["expires_in"] > 0
    assert answer.headers["Pragma"] == "no-cache"
    claims = decode_token(answer.json["access_token"])
    assert claims["sub"] == PLAYER and claims["jti"] != decode_token(old)["jti"]
    assert claims["auth_time"] == an_hour_ago  # renewing does not restart the clock
    auth_service.db.insert.assert_called_once()  # the old token is in the revocation list


def test_a_token_that_was_already_used_cannot_be_renewed_again(auth_service):
    auth_service.db.insert.side_effect = DbError("duplicate", 409, "revoked_tokens_jti_key")
    answer = _refresh(auth_service, issue_token(PLAYER, "ash"))
    assert answer.status_code == 401 and "revoked" in answer.json["message"]


def test_a_login_older_than_the_maximum_session_cannot_be_renewed(auth_service):
    too_old = issue_token(PLAYER, "ash", auth_time=1)  # 1970
    answer = _refresh(auth_service, too_old)
    assert answer.status_code == 401 and "log in again" in answer.json["message"]
    auth_service.db.insert.assert_not_called()


def test_refresh_needs_a_token(auth_service):
    assert auth_service.app.test_client().post("/auth/refresh").status_code == 401
