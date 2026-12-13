"""Live check of the token renewal: a refresh gives a working token and kills the one it used."""

import os
import uuid

import pytest
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
GATEWAY = os.getenv("GATEWAY_URL", "").rstrip("/")
pytestmark = [pytest.mark.integration, pytest.mark.skipif(not GATEWAY, reason="stack not running")]


@pytest.fixture(scope="module")
def http():
    session = requests.Session()
    session.trust_env = False
    session.verify = False
    return session


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_a_refresh_replaces_the_token_and_the_old_one_works_once(http):
    name = f"rf_{uuid.uuid4().hex[:12]}"
    first = http.post(f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"})
    old = first.json()["access_token"]

    renewed = http.post(f"{GATEWAY}/auth/refresh", headers=bearer(old))
    assert renewed.status_code == 200, renewed.text
    new = renewed.json()["access_token"]
    assert new != old and renewed.json()["expires_in"] > 0
    assert "no-store" in renewed.headers["Cache-Control"]

    assert http.get(f"{GATEWAY}/auth/me", headers=bearer(new)).json()["username"] == name
    for url, method in (("/players/me", "get"), ("/auth/refresh", "post")):
        answer = getattr(http, method)(f"{GATEWAY}{url}", headers=bearer(old))
        assert answer.status_code == 401, f"the used token still works on {url}"
    # and the new one can be renewed again, and logged out
    again = http.post(f"{GATEWAY}/auth/refresh", headers=bearer(new))
    assert again.status_code == 200
    assert (
        http.post(
            f"{GATEWAY}/auth/logout", headers=bearer(again.json()["access_token"])
        ).status_code
        == 204
    )


def test_two_renewals_at_the_same_moment_give_only_one_token(http):
    from concurrent.futures import ThreadPoolExecutor

    name = f"rf_{uuid.uuid4().hex[:12]}"
    token = http.post(
        f"{GATEWAY}/auth/register", json={"username": name, "password": "Passw0rd!x"}
    ).json()["access_token"]
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda _: http.post(f"{GATEWAY}/auth/refresh", headers=bearer(token)).status_code,
                range(8),
            )
        )
    assert codes.count(200) == 1, codes
