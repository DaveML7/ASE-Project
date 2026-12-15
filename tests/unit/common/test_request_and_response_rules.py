"""Rules every service applies to requests and responses: NUL, JSON depth, ids, error pages, dates,
status-specific headers."""

import pytest  # noqa: F401


def test_nul_characters_and_broken_json_are_client_errors():
    """Penetration-test finding: a NUL in a login name reached PostgreSQL and became a 502."""
    from ase_common import create_app, json_object
    from flask import jsonify

    app = create_app("probe", required_keys=())

    @app.post("/probe")
    def probe():
        return jsonify(json_object())

    client = app.test_client()
    assert client.post("/probe", json={"a": "x\u0000y"}).status_code == 400
    assert client.post("/probe?q=a%00b", json={}).status_code == 400
    assert (
        client.post("/probe", data="{not json", content_type="application/json").status_code == 400
    )
    # a body in another format is a 415 (RFC 9110), whatever it contains
    answer = client.post("/probe", data="{not json", content_type="text/plain")
    assert answer.status_code == 415 and answer.json["error"] == "Unsupported Media Type"
    assert client.post("/probe", data='{"a": 1}', content_type="text/plain").status_code == 415
    assert client.post("/probe").json == {}
    assert client.post("/probe", json={"ok": 1}).json == {"ok": 1}
    assert client.post("/probe", json=[1]).status_code == 400


def test_ids_outside_the_database_range_are_a_404_not_a_server_error():
    """Fuzzing finding: /teams/0 and /encounters/0 reached PostgreSQL and became a 502."""
    from ase_common import create_app, is_row_id
    from flask import jsonify

    app = create_app("probe2", required_keys=())

    @app.get("/thing/<id:thing_id>")
    def thing(thing_id: int):
        return jsonify(thing_id)

    client = app.test_client()
    assert client.get("/thing/7").json == 7
    for bad in ("0", "-1", "9223372036854775808", "99999999999999999999999", "abc", "1.5"):
        assert client.get(f"/thing/{bad}").status_code == 404, bad
    assert client.get("/thing/9223372036854775807").status_code == 200
    assert is_row_id(1) and not is_row_id(0) and not is_row_id(True) and not is_row_id("1")
    assert not is_row_id(2**63)


def test_errors_raised_by_gunicorn_itself_are_json():
    """Fuzzing finding: an over-long URI got gunicorn's HTML error page."""
    import importlib.util
    import json
    import pathlib

    path = pathlib.Path(__file__).parents[3] / "docker" / "gunicorn.conf.py"
    spec = importlib.util.spec_from_file_location("gunicorn_conf", path)
    conf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conf)

    class Sock:
        sent = b""

        def sendall(self, data):
            self.sent += data

    sock = Sock()
    conf._json_error(sock, 414, "URI Too Long", "Request Line is too large (5079 > 4094) <x>")
    head, _, body = sock.sent.partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 414 URI Too Long")
    assert b"Content-Type: application/json" in head
    assert json.loads(body)["error"] == "URI Too Long"
    assert b"5079" not in body and b"<x>" not in body  # the parser's text is not echoed


def test_deeply_nested_json_is_a_400_not_a_500():
    """Review finding: json.loads raises RecursionError (not ValueError) on deep nesting."""
    from ase_common import create_app, json_object
    from flask import jsonify

    app = create_app("probe3", required_keys=())

    @app.post("/probe")
    def probe():
        return jsonify(json_object())

    client = app.test_client()
    for depth in (20_000, 60_000):
        response = client.post("/probe", data=b"[" * depth, content_type="application/json")
        assert response.status_code == 400, depth
    assert client.post("/probe", json={"a": [[[1]]]}).json == {"a": [[[1]]]}


def test_only_a_real_nul_escape_is_refused():
    from ase_common import create_app, json_object
    from flask import jsonify

    app = create_app("probe4", required_keys=())

    @app.post("/probe")
    def probe():
        return jsonify(json_object())

    client = app.test_client()
    escaped_backslash = b'{"a": "x\\\\u0000y"}'  # backslash + "u0000": no NUL in the value
    assert client.post("/probe", data=escaped_backslash, content_type="application/json").json
    for body in (b'{"a": "\\u0000"}', b'{"a": "\\\\\\u0000"}', b'{"a": "\\U0000"}'):
        assert client.post("/probe", data=body, content_type="application/json").status_code == 400


def test_db_manager_outcomes_are_not_reported_as_outages():
    """A vanished row or a database conflict keeps its meaning; only real failures are 502."""
    from ase_common import DbError, create_app

    app = create_app("probe5", required_keys=())

    @app.get("/raise/<int:status>")
    def boom(status: int):
        raise DbError("x", status)

    client = app.test_client()
    assert client.get("/raise/404").status_code == 404
    assert client.get("/raise/409").status_code == 409
    assert client.get("/raise/400").status_code == 502
    assert client.get("/raise/503").status_code == 502


def test_every_401_carries_the_bearer_challenge():
    """RFC 6750 section 3: a 401 tells the client which authentication scheme to use."""
    from ase_common import create_app, error

    app = create_app("probe6", required_keys=())

    @app.get("/no")
    def no():
        return error(401, "missing bearer token")

    @app.get("/yes")
    def yes():
        return {"ok": True}

    client = app.test_client()
    assert client.get("/no").headers["WWW-Authenticate"].startswith("Bearer")
    assert "WWW-Authenticate" not in client.get("/yes").headers


def test_timestamps_are_iso_8601_and_204_has_no_content_type():
    """Contract audit: jsonify wrote datetimes as HTTP-dates; a 204 carried text/html."""
    from datetime import date, datetime, timezone

    from ase_common import create_app, created
    from flask import jsonify

    app = create_app("probe7", required_keys=())

    @app.get("/when")
    def when():
        return jsonify(
            at=datetime(2026, 12, 3, 11, 56, 11, tzinfo=timezone.utc), day=date(2026, 1, 2)
        )

    @app.delete("/gone")
    def gone():
        return "", 204

    @app.post("/new")
    def new():
        return created({"id": 7}, "/things/7")

    client = app.test_client()
    assert client.get("/when").json == {"at": "2026-12-03T11:56:11+00:00", "day": "2026-01-02"}
    assert "Content-Type" not in client.delete("/gone").headers
    response = client.post("/new")
    assert response.status_code == 201 and response.headers["Location"] == "/things/7"


def test_an_oversized_body_is_refused_and_drained_from_the_connection():
    """Attack-script finding: the unread rest of a refused body broke the next request on the
    same keep-alive connection. The 413 now reads the rest of the body first."""
    import io

    from ase_common import create_app

    app = create_app("probe11", required_keys=())

    @app.post("/echo")
    def echo():
        return {"ok": True}

    body = io.BytesIO(b"x" * 200_000)
    response = app.test_client().post(
        "/echo",
        input_stream=body,
        content_type="application/json",
        headers={"Content-Length": "200000"},
    )
    assert response.status_code == 413 and response.json["error"] == "Request Entity Too Large"
    assert body.read() == b"", "the whole body was consumed"


def test_every_error_is_a_problem_details_body_with_the_legacy_fields():
    """RFC 7807 members plus `error`/`message`, served as application/problem+json."""
    from ase_common import error

    body, status = error(404, "team not found")
    assert status == 404
    assert body == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "team not found",
        "error": "Not Found",
        "message": "team not found",
    }


def test_an_error_answer_has_the_problem_json_media_type():
    """A 4xx from a view, an abort and a wrong method all leave as application/problem+json."""
    from ase_common import create_app, error

    app = create_app("probe", required_keys=())

    @app.get("/boom")
    def boom():
        """Answer with a client error."""
        return error(409, "no")

    client = app.test_client()
    for response in (client.get("/boom"), client.get("/missing"), client.post("/boom")):
        assert response.mimetype == "application/problem+json", response.status_code
        assert response.get_json()["status"] == response.status_code
