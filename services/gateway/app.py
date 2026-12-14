"""gateway: the only endpoint clients talk to.

Validates the JWT, refuses revoked tokens, rate-limits abusive clients, forwards ONLY the
documented routes over HTTPS and returns the upstream response unchanged. No business logic.

* deny by default: see `route_table`;
* the player id comes from the verified token, never from the client;
* tokens are verified with the PUBLIC key only (the gateway cannot mint them);
* the gateway holds no database or internal secret; its only service identity is the right
  to ask the auth service for the revocation list.
"""

import os

import jwt
from ase_common import (
    SERVICE_URLS,
    RevocationUnavailable,
    create_app,
    decode_token,
    error,
    guarded_request,
    peer_session,
    shared_revocations,
)
from flask import redirect, request
from responses import METHODS, add_cors_headers, rebuild_answer, too_many
from route_table import allowed_methods, is_public, match
from throttling import Throttle

app = create_app("gateway", public_health=True)

UPSTREAM_TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT", "15"))
CONNECT_TIMEOUT = float(os.getenv("HTTP_CONNECT_TIMEOUT", "2"))
FORWARDED_HEADERS = ("Authorization", "Content-Type", "Accept", "If-None-Match")


revocations = shared_revocations()
throttle = Throttle()


def _authenticate() -> tuple[dict | None, tuple | None]:
    """Verify the bearer token and its revocation state: (claims, None) or (None, error)."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None, error(401, "missing bearer token")
    try:
        claims = decode_token(header.removeprefix("Bearer ").strip())
    except (jwt.PyJWTError, ValueError):
        return None, error(401, "invalid or expired token")
    try:
        if revocations.is_revoked(claims["jti"]):
            return None, error(401, "token has been revoked")
    except RevocationUnavailable:
        return None, error(503, "revocation state unavailable")
    return claims, None


def _login_fields():
    """The fields of a login, JSON or OAuth2 form, so the per-account limit sees the username."""
    if request.mimetype == "application/x-www-form-urlencoded":
        return request.form.to_dict()
    return request.get_json(silent=True)


@app.route("/api/v1/<service>/", defaults={"path": ""}, methods=METHODS, strict_slashes=False)
@app.route("/api/v1/<service>/<path:path>", methods=METHODS, strict_slashes=False)
def proxy(service: str, path: str):
    """Forward a documented route: authenticate, rate-limit, call the owning service."""
    if request.method == "OPTIONS":
        return "", 204, {"Access-Control-Max-Age": "600"}  # let the browser reuse the preflight

    if request.path.endswith("/"):  # one canonical spelling: no trailing slash (Lab 3)
        target = request.path.rstrip("/") + (
            f"?{request.query_string.decode()}" if request.query_string else ""
        )
        return redirect(target, 301 if request.method in {"GET", "HEAD"} else 308)

    found, allowed = match(service, request.method, path)
    if not found:
        return error(404, "unknown API route")
    if not allowed:
        body, status = error(405, "method not allowed")
        return body, status, {"Allow": ", ".join(allowed_methods(service, path))}

    claims = None
    if not is_public(service, request.method, path):
        claims, failure = _authenticate()
        if failure:
            return failure

    wait = throttle.retry_after(
        service,
        request.method,
        path,
        request.remote_addr or "unknown",
        claims["sub"] if claims else "",
        _login_fields() if (service, path) == ("auth", "login") else None,
    )
    if wait:
        return too_many(wait)

    # Only public routes of the services are reachable, and they verify the forwarded bearer
    # token themselves; the gateway adds no credential of its own.
    upstream = guarded_request(
        peer_session(),
        service,
        request.method,
        f"{SERVICE_URLS[service].rstrip('/')}/{service}/{path}".rstrip("/"),
        timeout=(CONNECT_TIMEOUT, UPSTREAM_TIMEOUT),
        params=request.args,
        data=request.get_data(),
        headers={
            **{n: request.headers[n] for n in FORWARDED_HEADERS if n in request.headers},
            # set here, never taken from the client: services use it only for their audit log
            "X-Forwarded-For": request.remote_addr or "unknown",
        },
        allow_redirects=False,
    )
    # the token a logout or a refresh used is dead from now on, without waiting for the list
    if (service, request.method, path) in (("auth", "POST", "logout"), ("auth", "POST", "refresh")):
        if upstream.status_code in (200, 204):
            revocations.revoke_locally(claims["jti"], claims["exp"])
    return rebuild_answer(upstream, service, path)


app.after_request(add_cors_headers)
