"""Error handlers: every failure leaves a service as the same JSON shape."""

import requests
from flask import jsonify, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from .api_responses import error, problem
from .db_errors import DbError
from .resilience import CircuitOpen

CLIENT_OUTCOMES = {404: "not found", 409: "the request conflicts with the current state"}


# How much of an oversized body is read and thrown away so the connection can be reused.
DRAIN_LIMIT = 8 * 1024 * 1024


def _drain_request_body(limit: int = DRAIN_LIMIT) -> None:
    """Read and discard what is left of the request body (up to `limit` bytes).

    A body refused for its size is not read by Flask; left in the socket, its bytes were parsed
    as the next request on the same keep-alive connection, and that request failed. Reading the
    rest keeps the connection usable for a well-behaved client.
    """
    stream = request.environ.get("wsgi.input")
    remaining = limit
    while stream is not None and remaining > 0:
        chunk = stream.read(min(65536, remaining))
        if not chunk:
            break
        remaining -= len(chunk)


def register_error_handlers(app) -> None:
    """Make every failure leave the app as a problem-details JSON with the right status."""

    @app.after_request
    def problem_media_type(response):
        """Serve the error bodies of this API as `application/problem+json` (RFC 7807)."""
        if response.status_code >= 400 and response.is_json:
            body = response.get_json(silent=True)
            if isinstance(body, dict) and body.get("type") == "about:blank" and "detail" in body:
                response.mimetype = "application/problem+json"
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(exc: RequestEntityTooLarge):
        """413 for a body above the size limit, after draining it from the connection."""
        _drain_request_body()
        return jsonify(problem(413, exc.name, "the request body is too large")), 413

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException):
        """Any HTTP error raised by Flask or `abort`: its own status and description."""
        return jsonify(problem(exc.code, exc.name, exc.description)), exc.code

    @app.errorhandler(DbError)
    def db_error(exc: DbError):
        # A row that vanished or a conflict found by the database is the request's outcome,
        # not an outage: report it as such (a 502 would also count against the circuit).
        """A db-manager failure: 404/409 stay the request's outcome, anything else is a 502."""
        if exc.status_code in CLIENT_OUTCOMES:
            app.logger.info("db-manager answered %s", exc)
            return error(exc.status_code, CLIENT_OUTCOMES[exc.status_code])
        app.logger.error("db-manager call failed: %s", exc)
        return error(502, "persistence layer unavailable")

    @app.errorhandler(CircuitOpen)
    def circuit_open(exc: CircuitOpen):
        """A dependency's circuit is open: 503 with `Retry-After`, without calling it."""
        app.logger.warning("%s", exc)
        body, status = error(503, "a dependency is temporarily unavailable, retry shortly")
        response = jsonify(body)
        response.status_code = status
        response.headers["Retry-After"] = str(int(exc.retry_after) + 1)
        return response

    @app.errorhandler(requests.Timeout)
    def upstream_timeout(exc: requests.Timeout):
        """A peer service did not answer in time: 504."""
        app.logger.error("upstream call timed out: %s", exc)
        return error(504, "upstream service timed out")

    @app.errorhandler(requests.RequestException)
    def upstream_error(exc: requests.RequestException):
        """A peer service could not be reached: 502."""
        app.logger.error("upstream call failed: %s", exc)
        return error(502, "upstream service unavailable")

    @app.errorhandler(Exception)
    def unexpected(exc: Exception):
        """A bug: logged with its traceback, answered as a generic 500 that leaks nothing."""
        app.logger.exception("unhandled error")
        return error(500, "unexpected error")
