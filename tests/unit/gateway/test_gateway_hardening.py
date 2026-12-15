"""Regression tests for the penetration-test findings on the API gateway."""

import importlib.util
import json
import pathlib

import pytest
import requests
from ase_common import decode_token, issue_token, use_revocations

SERVICE = pathlib.Path(__file__).parents[3] / "services" / "gateway" / "app.py"
PLAYER = "11111111-1111-1111-1111-111111111111"


class FakeResponse:
    status_code = 200
    content = b"{}"
    headers = {"Content-Type": "application/json"}

    def close(self):
        pass


class FakeSession:
    def __init__(self):
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return FakeResponse()


class FakeAuth:
    """Stands in for the auth service's /internal/revoked endpoint."""

    def __init__(self):
        self.jtis = []
        self.up = True

    def __call__(self, service, method, path, **kwargs):
        if not self.up:
            raise requests.ConnectionError("auth is down")
        assert (service, method, path) == ("auth", "GET", "/internal/revoked")
        response = FakeResponse()
        response.status_code = 200
        response.content = json.dumps({"jtis": self.jtis}).encode()
        response.json = lambda: {"jtis": self.jtis}
        return response


@pytest.fixture
def gateway(key_dir, monkeypatch):
    use_revocations(None)  # the gateway builds its own list, fetching from the (fake) auth service
    spec = importlib.util.spec_from_file_location("gateway_app", SERVICE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    session = FakeSession()
    monkeypatch.setattr(module, "peer_session", lambda: session)
    module.auth = FakeAuth()
    monkeypatch.setattr("ase_common.service_client.call_service", module.auth)
    module.session = session
    return module


@pytest.fixture
def auth_header():
    return {"Authorization": f"Bearer {issue_token(PLAYER, 'ash')}"}


@pytest.mark.parametrize(
    "path",
    [
        "players/../internal/players/x/monsters",
        "players/%2e%2e/internal/players/x/monsters",
        "players/..%2finternal/players/x/monsters",
        "teams/../internal/teams/1",
        "players/me/../../internal/players",
        "monsters/../health",
        "teams/1/../../auth/me",
        "teams//1",
        "teams/1;x",
        "teams/1%00",
        "players/internal/players",
        "history/1/extra",
    ],
)
def test_path_tricks_never_reach_a_service(gateway, auth_header, path):
    response = gateway.app.test_client().get(f"/api/v1/{path}", headers=auth_header)
    # 308 = Werkzeug merging duplicate slashes; the client is redirected, nothing is forwarded
    assert response.status_code in (404, 308)
    assert gateway.session.calls == []


def test_unknown_service_is_404(gateway, auth_header):
    assert (
        gateway.app.test_client()
        .get("/api/v1/db-manager/db/players", headers=auth_header)
        .status_code
        == 404
    )
    assert gateway.session.calls == []


def test_method_not_allowed_is_405_and_not_forwarded(gateway, auth_header):
    assert (
        gateway.app.test_client().delete("/api/v1/players/me", headers=auth_header).status_code
        == 405
    )
    assert gateway.session.calls == []


def test_no_service_credential_is_forwarded(gateway, auth_header):
    response = gateway.app.test_client().get("/api/v1/players/me", headers=auth_header)
    assert response.status_code == 200
    forwarded = gateway.session.calls[0]["headers"]
    assert set(forwarded) <= {
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Request-ID",
        "X-Forwarded-For",
    }
    assert forwarded["Authorization"] == auth_header["Authorization"]
    assert gateway.session.calls[0]["url"] == "https://players:5002/players/me"


def test_client_cannot_inject_internal_headers(gateway, auth_header):
    gateway.app.test_client().get(
        "/api/v1/players/me", headers={**auth_header, "X-Service-Token": "x", "X-Player-Id": "y"}
    )
    assert set(gateway.session.calls[0]["headers"]) <= {
        "Authorization",
        "Content-Type",
        "Accept",
        "X-Request-ID",
        "X-Forwarded-For",
    }


def test_protected_routes_need_a_token_but_the_catalogue_is_public(gateway):
    client = gateway.app.test_client()
    assert client.get("/api/v1/players/me").status_code == 401
    assert (
        client.get("/api/v1/players/me", headers={"Authorization": "Bearer nope"}).status_code
        == 401
    )
    assert client.get("/api/v1/monsters/3/image").status_code == 200
    assert (
        client.post("/api/v1/auth/login", json={"username": "a", "password": "b"}).status_code
        == 200
    )


def test_login_is_rate_limited_per_user(gateway):
    client = gateway.app.test_client()
    statuses = [
        client.post(
            "/api/v1/auth/login", json={"username": "victim", "password": f"guess{i}"}
        ).status_code
        for i in range(gateway.throttle.limits["login_user"] + 3)
    ]
    assert (
        statuses[: gateway.throttle.limits["login_user"]]
        == [200] * gateway.throttle.limits["login_user"]
    )
    assert statuses[-1] == 429
    blocked = client.post("/api/v1/auth/login", json={"username": "victim", "password": "x"})
    assert int(blocked.headers["Retry-After"]) >= 1
    # another account is not affected by the throttle on this one
    assert (
        client.post("/api/v1/auth/login", json={"username": "other", "password": "x"}).status_code
        == 200
    )


def test_encounters_are_rate_limited_per_player(gateway, auth_header):
    client = gateway.app.test_client()
    limit = gateway.throttle.limits["encounter"]
    codes = [
        client.post("/api/v1/encounters", json={}, headers=auth_header).status_code
        for _ in range(limit + 1)
    ]
    assert codes[-1] == 429 and codes[:limit] == [200] * limit


def test_responses_carry_security_headers(gateway):
    response = gateway.app.test_client().get("/health")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "max-age" in response.headers["Strict-Transport-Security"]
    assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")


def test_logout_revokes_the_token_immediately(gateway, auth_header):
    client = gateway.app.test_client()
    assert client.get("/api/v1/players/me", headers=auth_header).status_code == 200
    gateway.session.status = 204
    FakeResponse.status_code = 204
    try:
        assert client.post("/api/v1/auth/logout", headers=auth_header).status_code == 204
    finally:
        FakeResponse.status_code = 200
    revoked = client.get("/api/v1/players/me", headers=auth_header)
    assert revoked.status_code == 401 and "revoked" in revoked.json["message"]
    other = {"Authorization": f"Bearer {issue_token(PLAYER, 'ash')}"}
    assert (
        client.get("/api/v1/players/me", headers=other).status_code == 200
    )  # other tokens unaffected


def test_refresh_does_not_discard_a_local_logout(gateway, auth_header, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(FakeResponse, "status_code", 204)
        assert (
            gateway.app.test_client().post("/api/v1/auth/logout", headers=auth_header).status_code
            == 204
        )
    gateway.revocations.mark_stale()
    assert (
        gateway.app.test_client().get("/api/v1/players/me", headers=auth_header).status_code == 401
    )


def test_tokens_revoked_elsewhere_are_picked_up_from_the_auth_service(
    gateway, auth_header, monkeypatch
):
    client = gateway.app.test_client()
    gateway.auth.jtis = [decode_token(auth_header["Authorization"].split()[1])["jti"]]
    gateway.revocations.mark_stale()
    assert client.get("/api/v1/players/me", headers=auth_header).status_code == 401


def test_gateway_keeps_serving_with_the_last_list_when_auth_is_down(
    gateway, auth_header, monkeypatch
):
    client = gateway.app.test_client()
    assert client.get("/api/v1/players/me", headers=auth_header).status_code == 200
    gateway.auth.up = False
    gateway.revocations.mark_stale()
    assert client.get("/api/v1/players/me", headers=auth_header).status_code == 200


def test_gateway_does_not_accept_tokens_before_its_first_successful_refresh(gateway, auth_header):
    gateway.auth.up = False
    assert (
        gateway.app.test_client().get("/api/v1/players/me", headers=auth_header).status_code == 503
    )
    assert gateway.session.calls == []


def test_token_signed_with_a_different_key_is_refused(gateway):
    import jwt as pyjwt
    from cryptography.hazmat.primitives.asymmetric import ed25519

    forged = pyjwt.encode(
        {
            "sub": PLAYER,
            "exp": 4102444800,
            "jti": "j",
            "iss": "monster-tamers-auth",
            "aud": "monster-tamers-api",
        },
        ed25519.Ed25519PrivateKey.generate(),
        algorithm="EdDSA",
    )
    response = gateway.app.test_client().get(
        "/api/v1/players/me", headers={"Authorization": f"Bearer {forged}"}
    )
    assert response.status_code == 401 and gateway.session.calls == []


def test_the_upstream_cache_policy_is_preserved(gateway, auth_header):
    FakeResponse.headers = {
        "Content-Type": "image/svg+xml",
        "Cache-Control": "public, max-age=3600",
    }
    try:
        cached = gateway.app.test_client().get("/api/v1/monsters/1/image")
    finally:
        FakeResponse.headers = {"Content-Type": "application/json"}
    assert cached.headers["Cache-Control"] == "public, max-age=3600"
    private = gateway.app.test_client().get("/api/v1/players/me", headers=auth_header)
    assert private.headers["Cache-Control"] == "no-store"


def test_validators_travel_both_ways_so_clients_can_use_304(gateway):
    FakeResponse.headers = {
        "Content-Type": "application/json",
        "Cache-Control": "public, max-age=60",
        "ETag": '"abc"',
    }
    try:
        response = gateway.app.test_client().get(
            "/api/v1/monsters", headers={"If-None-Match": '"abc"'}
        )
    finally:
        FakeResponse.headers = {"Content-Type": "application/json"}
    assert gateway.session.calls[0]["headers"]["If-None-Match"] == '"abc"'
    assert response.headers["ETag"] == '"abc"'
    assert "ETag" in response.headers["Access-Control-Expose-Headers"]


def test_padding_or_case_does_not_open_a_fresh_login_counter(gateway):
    client = gateway.app.test_client()
    limit = gateway.throttle.limits["login_user"]
    variants = ["victim", " victim", "victim ", "\tVICTIM", "Victim\n"]
    codes = [
        client.post(
            "/api/v1/auth/login", json={"username": variants[i % len(variants)], "password": "x"}
        ).status_code
        for i in range(limit + 2)
    ]
    assert codes[:limit] == [200] * limit and codes[-1] == 429


def test_requests_arriving_during_the_first_revocation_load_wait_instead_of_failing():
    """Found with the load test: right after a start, parallel first requests got 503 while one
    thread was still loading the list. They must wait for it and succeed."""
    import threading
    import time

    from ase_common.revocation import RevocationList

    def slow_fetch():
        time.sleep(0.2)
        return []

    revocations = RevocationList(slow_fetch, refresh_seconds=5)
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(revocations.is_revoked("jti")))
        for _ in range(12)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [False] * 12


def test_a_failed_first_load_is_retried_within_a_second():
    from ase_common.revocation import RevocationList, RevocationUnavailable

    now = [0.0]
    calls = []

    def fetch():
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("auth is still starting")
        return ["revoked"]

    revocations = RevocationList(fetch, refresh_seconds=5, clock=lambda: now[0])
    with pytest.raises(RevocationUnavailable):
        revocations.is_revoked("x")
    now[0] = 1.5  # far less than the normal 5 s interval
    assert revocations.is_revoked("revoked") is True


def test_405_lists_the_allowed_methods_and_the_preflight_is_cacheable(gateway, auth_header):
    client = gateway.app.test_client()
    refused = client.delete("/api/v1/teams", headers=auth_header)
    assert refused.status_code == 405 and refused.headers["Allow"] == "GET, POST"
    preflight = client.options("/api/v1/teams")
    assert preflight.status_code == 204 and preflight.headers["Access-Control-Max-Age"] == "600"


def test_the_gateway_puts_its_prefix_on_the_location_of_a_created_resource(gateway, auth_header):
    FakeResponse.headers = {"Content-Type": "application/json", "Location": "/teams/7"}
    FakeResponse.status_code = 201
    try:
        response = gateway.app.test_client().post("/api/v1/teams", json={}, headers=auth_header)
    finally:
        FakeResponse.headers = {"Content-Type": "application/json"}
        FakeResponse.status_code = 200
    assert response.headers["Location"] == "/api/v1/teams/7"


def test_the_gateway_tells_services_the_client_address_and_keeps_retry_after(gateway, auth_header):
    FakeResponse.headers = {"Content-Type": "application/json", "Retry-After": "11"}
    FakeResponse.status_code = 503
    try:
        response = gateway.app.test_client().get(
            "/api/v1/players/me", headers={**auth_header, "X-Forwarded-For": "6.6.6.6"}
        )
    finally:
        FakeResponse.headers = {"Content-Type": "application/json"}
        FakeResponse.status_code = 200
    assert response.headers["Retry-After"] == "11"
    forwarded = gateway.session.calls[0]["headers"]["X-Forwarded-For"]
    assert forwarded != "6.6.6.6"  # set by the gateway from the connection, not by the client


def test_waiters_do_not_retry_a_failed_first_load_one_after_another():
    """Review finding: with auth down at start, each queued thread used to run its own slow fetch."""
    import threading
    import time

    from ase_common.revocation import RevocationList, RevocationUnavailable

    calls = []

    def slow_failing_fetch():
        calls.append(1)
        time.sleep(1.2)  # longer than the 1 s first-retry interval
        raise ConnectionError("auth is down")

    revocations = RevocationList(slow_failing_fetch, refresh_seconds=5)
    outcomes = []

    def ask():
        try:
            revocations.is_revoked("x")
        except RevocationUnavailable:
            outcomes.append("503")

    threads = [threading.Thread(target=ask) for _ in range(6)]
    started = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert outcomes == ["503"] * 6 and len(calls) == 1
    assert time.monotonic() - started < 3  # one slow fetch, not six in a row


def test_every_route_has_a_baseline_limit_per_player_and_per_anonymous_address(gateway):
    """OWASP API4: no route may be called without limit; the specific limits stay stricter."""
    from throttling import Throttle

    throttle = Throttle(limits={**gateway.throttle.limits, "player": 3, "public_ip": 2})
    assert [throttle.retry_after("teams", "GET", "", "1.1.1.1", "p1", None) for _ in range(4)][
        -1
    ] > 0
    assert throttle.retry_after("teams", "GET", "", "1.1.1.1", "p2", None) == 0  # per player
    codes = [throttle.retry_after("monsters", "GET", "", "9.9.9.9", "", None) for _ in range(3)]
    assert codes[:2] == [0, 0] and codes[2] > 0


def test_a_refreshed_token_is_dead_at_once_and_the_new_one_works(gateway, auth_header):
    client = gateway.app.test_client()
    assert client.get("/api/v1/players/me", headers=auth_header).status_code == 200
    assert client.post("/api/v1/auth/refresh", headers=auth_header).status_code == 200
    revoked = client.get("/api/v1/players/me", headers=auth_header)
    assert revoked.status_code == 401 and "revoked" in revoked.json["message"]


@pytest.mark.parametrize(
    ("method", "status"), [("get", 301), ("head", 301), ("post", 308), ("patch", 308)]
)
def test_a_trailing_slash_is_redirected_to_the_canonical_path(gateway, auth_header, method, status):
    """One spelling per route (no trailing slash): the redirect keeps the query and forwards nothing."""
    answer = getattr(gateway.app.test_client(), method)(
        "/api/v1/teams/7/?limit=3", headers=auth_header
    )
    assert answer.status_code == status
    assert answer.headers["Location"].endswith("/api/v1/teams/7?limit=3")
    assert gateway.session.calls == []


def test_the_collection_with_a_slash_is_redirected_too(gateway, auth_header):
    answer = gateway.app.test_client().get("/api/v1/monsters/")
    assert answer.status_code == 301 and answer.headers["Location"].endswith("/api/v1/monsters")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "teams/7/validation"),
        ("PATCH", "players/me/friends/4"),
        ("PATCH", "encounters/duels/8"),
    ],
)
def test_the_state_changes_are_resources_with_a_verb_not_actions_in_the_path(
    gateway, auth_header, method, path
):
    service, rest = path.split("/", 1)
    answer = gateway.app.test_client().open(
        f"/api/v1/{path}", method=method, headers=auth_header, json={"status": "accepted"}
    )
    assert answer.status_code == 200
    assert gateway.session.calls[-1]["url"].endswith(f"/{service}/{rest}")


@pytest.mark.parametrize(
    "old", ["teams/7/validate", "players/me/friends/4/accept", "encounters/duels/8/decline"]
)
def test_the_old_action_paths_are_gone(gateway, auth_header, old):
    assert gateway.app.test_client().post(f"/api/v1/{old}", headers=auth_header).status_code == 404
    assert gateway.session.calls == []


def test_every_answer_names_the_api_version_and_the_page_may_read_it(gateway):
    """The page compares `X-API-Version` with its own to spot images older than the files."""
    from ase_common.config import API_VERSION

    for response in (
        gateway.app.test_client().get("/health"),
        gateway.app.test_client().get("/api/v1/teams"),  # a 401 names it too
    ):
        assert response.headers["X-API-Version"] == API_VERSION
        assert "X-API-Version" in response.headers["Access-Control-Expose-Headers"]
    assert gateway.app.test_client().get("/health").get_json()["version"] == API_VERSION
