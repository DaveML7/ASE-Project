"""The reusable decorators: retry on a database conflict, HTTP caching, loopback-only probes."""

import pytest
from ase_common import DbError, cacheable, create_app, loopback_only, retry_on_conflict


def test_retry_on_conflict_calls_again_only_for_the_named_constraint():
    calls = []

    @retry_on_conflict("reward_key", attempts=3)
    def work():
        calls.append(1)
        if len(calls) < 3:
            raise DbError("conflict", 409, "reward_key")
        return "done"

    assert work() == "done" and len(calls) == 3


def test_retry_on_conflict_gives_up_after_the_last_attempt():
    calls = []

    @retry_on_conflict("reward_key", attempts=2)
    def work():
        calls.append(1)
        raise DbError("conflict", 409, "reward_key")

    with pytest.raises(DbError):
        work()
    assert len(calls) == 2


def test_retry_on_conflict_does_not_hide_other_errors():
    calls = []

    @retry_on_conflict("reward_key", attempts=3)
    def work():
        calls.append(1)
        raise DbError("another constraint", 409, "other_key")

    with pytest.raises(DbError):
        work()
    assert len(calls) == 1


def test_cacheable_sends_validators_and_answers_304():
    app = create_app("probe8", required_keys=())

    @app.get("/list")
    @cacheable(60, public=True)
    def listing():
        return [1, 2, 3]

    client = app.test_client()
    first = client.get("/list")
    assert first.json == [1, 2, 3]
    assert first.headers["Cache-Control"] == "public, max-age=60" and first.headers["ETag"]
    again = client.get("/list", headers={"If-None-Match": first.headers["ETag"]})
    assert again.status_code == 304 and not again.data


def test_loopback_only_hides_a_probe_from_other_hosts():
    app = create_app("probe9", required_keys=())

    @app.get("/ready")
    @loopback_only
    def ready():
        return {"ok": True}

    client = app.test_client()
    assert client.get("/ready", environ_overrides={"REMOTE_ADDR": "127.0.0.1"}).status_code == 200
    assert client.get("/ready", environ_overrides={"REMOTE_ADDR": "172.18.0.5"}).status_code == 404
    assert client.get("/health", environ_overrides={"REMOTE_ADDR": "172.18.0.5"}).status_code == 404


def test_retry_on_conflict_rejects_a_pointless_attempt_count():
    with pytest.raises(ValueError):
        retry_on_conflict("x", attempts=0)


def test_cacheable_lets_a_ready_error_answer_through_untouched():
    from ase_common import error

    app = create_app("probe10", required_keys=())

    @app.get("/gone")
    @cacheable(60, public=True)
    def gone():
        return error(404, "no such thing")

    response = app.test_client().get("/gone")
    assert response.status_code == 404 and response.json["message"] == "no such thing"
    assert "ETag" not in response.headers
