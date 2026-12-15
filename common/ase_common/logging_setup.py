"""One log format for every service, so the output of the whole system reads as a single story.

Every line carries the time (UTC), the level, the service, the request id that ties the line to
the other services' lines of the same user request, the logger and the message::

    2026-12-12 08:01:02.114 INFO  gateway    rid=a1b2c3d4e5f60718 http: POST /api/v1/encounters -> 201 38.2ms player=7f3a9c21
    2026-12-12 08:01:02.109 INFO  encounters rid=a1b2c3d4e5f60718 encounters.audit: encounter resolved outcome=win ...

Request lines are written once per request by `log_request`; the business events (login, result of
an encounter, battle finished) use `log_event`, which prints `key=value` pairs that are easy to
read and to grep. Set `LOG_LEVEL` (default INFO) and `LOG_FORMAT=json` for one JSON object per line.
No password, token or key is ever logged.
"""

import json
import logging
import os
import re
import time

from flask import g, has_request_context, request

from .request_context import current_request_id

LINE_FORMAT = (
    "%(asctime)s %(levelname)-5s %(service)-10s rid=%(request_id)-16s %(logger)s: %(message)s"
)
# gunicorn writes its start-up and worker messages, INFO ones included, on a logger it calls
# `gunicorn.error`: shown as `server`, so a normal start does not read like an error.
LOGGER_LABELS = {"gunicorn.error": "server"}
QUIET_PATHS = {"/health", "/ready"}  # probes every few seconds: kept out of the INFO output
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")
SAFE_VALUE = re.compile(r"[\w.:/@+<>-]+")

_service = os.getenv("SERVICE_NAME", "-")


def set_service(name: str) -> None:
    """Name the service that writes the lines (shown in every one of them)."""
    global _service
    _service = name


class ServiceFormatter(logging.Formatter):
    """Time in UTC with milliseconds, fixed-width columns, optional JSON (`LOG_FORMAT=json`)."""

    converter = time.gmtime

    def __init__(self, *args, **kwargs):
        """Build the formatter for the configured format."""
        super().__init__(LINE_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
        self.as_json = os.getenv("LOG_FORMAT", "text").lower() == "json"

    def formatTime(self, record, datefmt=None):
        """UTC time with the milliseconds (`2026-12-12 08:01:02.114`)."""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", self.converter(record.created))
        return f"{stamp}.{int(record.msecs):03d}"

    def format(self, record: logging.LogRecord) -> str:
        """The line for one record, with the traceback (if any) right under it."""
        record.service = _service
        record.request_id = current_request_id() if has_request_context() else "-"
        record.logger = LOGGER_LABELS.get(record.name, record.name)
        if self.as_json:
            return json.dumps(
                {
                    "time": self.formatTime(record),
                    "level": record.levelname,
                    "service": record.service,
                    "request_id": record.request_id,
                    "logger": record.logger,
                    "message": record.getMessage(),
                    **(
                        {"exception": self.formatException(record.exc_info)}
                        if record.exc_info
                        else {}
                    ),
                }
            )
        return super().format(record)


def logging_config(level: str | None = None) -> dict:
    """The `dictConfig` of the format above; gunicorn's own messages use it too."""
    level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"service": {"()": "ase_common.logging_setup.ServiceFormatter"}},
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "service",
                "stream": "ext://sys.stdout",
            }
        },
        "root": {"level": level, "handlers": ["console"]},
        "loggers": {
            "gunicorn.error": {"level": level, "handlers": ["console"], "propagate": False},
            "gunicorn.access": {"level": "WARNING", "handlers": [], "propagate": False},
            "werkzeug": {"level": "WARNING"},
        },
    }


def configure_logging(service: str) -> None:
    """Set the service name and the format on the root logger (idempotent)."""
    import logging.config

    set_service(service)
    logging.config.dictConfig(logging_config())


def _escape(match: re.Match) -> str:
    """A control character as `\\x0a`, so it cannot end the log line."""
    return f"\\x{ord(match.group()):02x}"


def _value(value) -> str:
    """One `key=value` value: bare when it is a simple word, quoted otherwise."""
    text = str(value)
    return text if SAFE_VALUE.fullmatch(text) else json.dumps(text, ensure_ascii=False)[:200]


def log_event(logger: logging.Logger, message: str, level: int = logging.INFO, **fields) -> None:
    """A business event: `message key=value key=value` (None values are left out)."""
    pairs = " ".join(f"{key}={_value(value)}" for key, value in fields.items() if value is not None)
    logger.log(level, f"{message} {pairs}".rstrip())


request_log = logging.getLogger("http")


def start_request_timer() -> None:
    """Remember when the request began (for the duration shown in its line)."""
    g.started_at = time.perf_counter()


def log_request(response):
    """One line per answered request: method, path, status, duration and who asked.

    2xx and 3xx are INFO, a client mistake (4xx) is WARNING, a server failure (5xx) is ERROR.
    The probes (`/health`, `/ready`) are DEBUG: they run every few seconds.
    """
    path = request.path
    # The query too, as the access log did. The path is URL-decoded: control characters (a newline
    # in it would start a fake log line) are written escaped.
    target = CONTROL_CHARS.sub(_escape, request.full_path.rstrip("?"))
    started = getattr(g, "started_at", None)
    millis = (time.perf_counter() - started) * 1000 if started else 0.0
    if path in QUIET_PATHS:
        level = logging.DEBUG
    elif response.status_code >= 500:
        level = logging.ERROR
    elif response.status_code >= 400:
        level = logging.WARNING
    else:
        level = logging.INFO
    player = getattr(g, "player_id", None)
    suffix = f" player={str(player)[:8]}" if player else ""
    request_log.log(
        level, f"{request.method} {target} -> {response.status_code} {millis:.1f}ms{suffix}"
    )
    return response


def install_request_logging(app) -> None:
    """Time and log every request of the app."""
    app.before_request(start_request_timer)
    app.after_request(log_request)


__all__ = [
    "ServiceFormatter",
    "configure_logging",
    "install_request_logging",
    "log_event",
    "logging_config",
    "set_service",
]
