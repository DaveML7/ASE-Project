"""Flask application factory shared by every microservice."""

from datetime import date, datetime

from flask import Flask
from flask.json.provider import DefaultJSONProvider

from .config import API_VERSION
from .error_handlers import register_error_handlers
from .key_store import jwt_private_key, jwt_public_key, service_private_key
from .logging_setup import configure_logging, install_request_logging
from .request_context import assign_request_id
from .request_parsing import reject_nul_bytes
from .secret_files import read_secret
from .security_headers import apply_security_headers
from .url_converters import RowIdConverter
from .view_decorators import loopback_only


class SafeJSONProvider(DefaultJSONProvider):
    """JSON nested deeper than the interpreter can parse is just invalid JSON (a 400 via
    `get_json(silent=True)`), not a RecursionError that becomes a 500."""

    sort_keys = False

    @staticmethod
    def default(value):
        """Dates and times travel as ISO 8601 (RFC 3339), not as an HTTP-date."""
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        return DefaultJSONProvider.default(value)

    def loads(self, s, **kwargs):
        """Parse JSON; nesting too deep for the interpreter is invalid JSON (ValueError)."""
        try:
            return super().loads(s, **kwargs)
        except RecursionError as exc:
            raise ValueError("JSON nested too deeply") from exc


KEY_LOADERS = {
    "service": service_private_key,
    "jwt_public": jwt_public_key,
    "jwt_private": jwt_private_key,
}


def create_app(
    name: str,
    required_secrets: tuple[str, ...] = (),
    required_keys: tuple[str, ...] = ("service", "jwt_public"),
    public_health: bool = False,
) -> Flask:
    """Build a service app. Fails fast if a required secret or key is missing.

    `/health` answers only to the container's own healthcheck (loopback) unless
    `public_health` is set (the gateway): other containers cannot probe services.
    """
    for secret in required_secrets:
        read_secret(secret)
    for key in required_keys:
        KEY_LOADERS[key]()

    configure_logging(name)
    app = Flask(name)
    app.json = SafeJSONProvider(app)
    app.url_map.converters["id"] = RowIdConverter
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

    def health():
        """Liveness probe used by the container healthcheck; it also names the API version."""
        return {"status": "ok", "version": API_VERSION}

    app.get("/health")(health if public_health else loopback_only(health))

    register_error_handlers(app)
    app.before_request(assign_request_id)
    install_request_logging(app)
    app.before_request(reject_nul_bytes)
    app.after_request(apply_security_headers)
    return app
