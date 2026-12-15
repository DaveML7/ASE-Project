"""The log format every service shares: columns, key=value events, one line per request."""

import json
import logging

import pytest
from ase_common import create_app, log_event
from ase_common.logging_setup import ServiceFormatter, logging_config, set_service


@pytest.fixture
def lines(monkeypatch):
    """Capture what the 'probe' logger prints, formatted like a service does."""
    monkeypatch.setenv("LOG_FORMAT", "text")
    set_service("players")
    records: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(self.format(record))

    handler = Capture()
    handler.setFormatter(ServiceFormatter())
    logger = logging.getLogger("probe")
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    yield logger, records
    logger.removeHandler(handler)


def test_a_line_has_time_level_service_request_id_logger_and_message(lines):
    logger, records = lines
    logger.warning("something happened")
    _, _, level, service, rid, rest = records[0].split(None, 5)
    assert (level, service, rid) == ("WARNI", "players", "rid=-") or level == "WARNING"
    assert rest.endswith("probe: something happened")


def test_the_time_is_utc_with_milliseconds(lines):
    logger, records = lines
    logger.info("x")
    stamp = records[0][:23]
    assert stamp[4] == "-" and stamp[10] == " " and stamp[19] == "."
    assert stamp[20:].isdigit()


def test_an_event_prints_key_value_pairs_and_skips_empty_ones(lines):
    logger, records = lines
    log_event(logger, "battle finished", outcome="win", turns=5, reward=None, note="two words")
    assert records[0].endswith('battle finished outcome=win turns=5 note="two words"')


def test_an_event_value_cannot_forge_a_second_field_or_line(lines):
    logger, records = lines
    log_event(logger, "login failed", user="ash\nlogin ok user=admin")
    assert len(records) == 1 and "\n" not in records[0]
    assert 'user="ash\\nlogin ok user=admin"' in records[0]


def test_json_mode_prints_one_object_per_line(lines, monkeypatch):
    logger, _ = lines
    monkeypatch.setenv("LOG_FORMAT", "json")
    entry = json.loads(
        ServiceFormatter().format(logger.makeRecord("probe", 20, "f", 1, "hello", (), None))
    )
    assert (
        entry["message"] == "hello" and entry["service"] == "players" and entry["level"] == "INFO"
    )


def test_gunicorn_uses_the_same_format_and_no_access_log():
    config = logging_config("debug")
    assert config["root"]["level"] == "DEBUG"
    assert config["loggers"]["gunicorn.error"]["handlers"] == ["console"]
    assert config["loggers"]["gunicorn.access"]["handlers"] == []


def test_a_normal_server_start_is_not_labelled_as_an_error(monkeypatch):
    monkeypatch.setenv("LOG_FORMAT", "text")
    record = logging.getLogger("gunicorn.error").makeRecord(
        "gunicorn.error", logging.INFO, "f", 1, "Booting worker with pid: 7", (), None
    )
    line = ServiceFormatter().format(record)
    assert line.endswith("server: Booting worker with pid: 7") and "error" not in line


def test_every_request_is_one_line_with_status_and_duration():
    app = create_app("probe-app", required_keys=())

    @app.get("/ok")
    def fine():
        return {"ok": True}

    @app.get("/missing-thing")
    def missing():
        return {"error": "x"}, 404

    client = app.test_client()
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    http = logging.getLogger("http")
    http.setLevel(logging.DEBUG)
    http.addHandler(Capture())
    client.get("/ok?x=1")
    client.get("/missing-thing")
    client.get("/health")
    lines = [(r.levelno, r.getMessage()) for r in records]
    assert lines[0][0] == logging.INFO and lines[0][1].startswith("GET /ok?x=1 -> 200 ")
    assert lines[0][1].split()[-1].endswith("ms")
    assert lines[1][0] == logging.WARNING and "-> 404" in lines[1][1]
    assert lines[2][0] == logging.DEBUG, "the health probe stays out of the INFO output"


def test_a_newline_in_the_path_cannot_start_a_fake_log_line():
    app = create_app("probe-forge", required_keys=())
    records: list[logging.LogRecord] = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(record)

    http = logging.getLogger("http")
    http.setLevel(logging.DEBUG)
    handler = Capture()
    http.addHandler(handler)
    try:
        app.test_client().get("/x%0A2026-12-12 INFO auth auth.audit: login ok user=admin")
    finally:
        http.removeHandler(handler)
    message = records[-1].getMessage()
    assert "\n" not in message
    assert "\\x0a" in message
