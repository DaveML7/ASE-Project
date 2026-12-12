"""auth: registration, login and JWT issuing (US-01, US-02)."""

import logging
import re
import uuid
from datetime import datetime, timezone

from account_registration import register_account
from ase_common import (
    DB,
    JWT_TTL_SECONDS,
    DbError,
    RevocationList,
    call_service,
    create_app,
    error,
    is_row_id,
    issue_token,
    json_object,
    log_event,
    require_jwt,
    require_service,
    use_revocations,
)
from flask import abort, g, jsonify, request
from password_hashing import hash_password, verify_password
from werkzeug.exceptions import BadRequest

audit = logging.getLogger("auth.audit")
app = create_app("auth", required_keys=("service", "jwt_public", "jwt_private"))
db = DB()

# Verified when the username does not exist, so a login costs the same whether or
# not the account exists (no timing oracle for user enumeration).
DUMMY_HASH = hash_password(uuid.uuid4().hex)

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,20}$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128  # scrypt cost must not depend on attacker-sized input


FORM = "application/x-www-form-urlencoded"


def _request_fields() -> dict:
    """The request body as a dict: the OAuth2 form (RFC 6749 section 4.3.2) or a JSON object."""
    if request.mimetype == FORM:
        return request.form.to_dict()  # a repeated field keeps its first value
    return json_object()


def _credentials_body(body: dict | None = None):
    """The (username, password) of the request: strings only, name trimmed and lower-cased."""
    body = _request_fields() if body is None else body
    username, password = body.get("username", ""), body.get("password", "")
    if not isinstance(username, str) or not isinstance(password, str):
        abort(400, "username and password must be strings")
    # One canonical spelling: "Ash" and "ash" are the same account (no look-alike accounts).
    username = username.strip()
    # only ASCII is folded: lower() would also map look-alikes such as the Kelvin sign to "k"
    return (username.lower() if username.isascii() else username), password


# RFC 6749 section 5.1: an answer carrying a token is never cached (Cache-Control: no-store is
# set for every answer by the shared security headers).
TOKEN_RESPONSE_HEADERS = {"Pragma": "no-cache"}
ADDRESS_PATTERN = re.compile(r"[0-9a-fA-F:.]{1,45}")


def _loggable(username: str) -> str:
    """A name that is safe to write in a log line: a valid username, or a placeholder (an
    attacker-chosen name could contain a newline and forge further log lines)."""
    return username if USERNAME_PATTERN.fullmatch(username) else "<invalid>"


def _client_address() -> str:
    """The player's address as the gateway saw it (`X-Forwarded-For`, which the gateway sets
    itself and which only the gateway can reach us with), else the direct peer."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded if ADDRESS_PATTERN.fullmatch(forwarded) else str(request.remote_addr)


@app.post("/auth/register")
def register():
    """POST /auth/register: validate the credentials and create the account."""
    body = _request_fields()
    username, password = _credentials_body(body)
    if not USERNAME_PATTERN.match(username):
        return error(
            400,
            "username must be 3-20 characters: letters, digits or underscore",
        )
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        return error(
            400,
            f"password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters",
        )
    first = body.get("first_monster_id")
    if isinstance(first, str) and request.mimetype == FORM:  # form values are text
        if first == "":
            first = None  # an optional field left empty
        elif first.isascii() and first.isdecimal() and len(first) < 10:
            first = int(first)  # only 0-9: "²" or "①" stay text and are refused below
    if first is not None and not is_row_id(first):
        return error(400, "first_monster_id must be a positive integer")
    return register_account(db, call_service, username, password, first)


def _oauth_error(status: int, code: str, message: str):
    """An error of the token endpoint: the RFC 6749 (section 5.2) code in `error`, the
    explanation in `message` and, for OAuth2 clients, also in `error_description`."""
    body, status = error(status, message)
    return {**body, "error": code, "error_description": message}, status


@app.post("/auth/login")
def login():
    """POST /auth/login: the OAuth2 token endpoint (resource owner password credentials grant).

    Takes the standard form (`grant_type=password&username=...&password=...`) or the same
    fields as JSON, where `grant_type` may be left out. An unknown user gets the same answer,
    and costs the same hash check, as a wrong password.
    """
    try:
        body = _request_fields()
        grant = body.get("grant_type")
        if grant is None and request.mimetype == FORM:
            return _oauth_error(400, "invalid_request", "grant_type is required")
        if grant is not None and not isinstance(grant, str):
            return _oauth_error(400, "invalid_request", "grant_type must be a string")
        if grant is not None and grant != "password":
            return _oauth_error(400, "unsupported_grant_type", "grant_type must be 'password'")
        username, password = _credentials_body(body)
    except BadRequest as exc:  # a malformed body or a non-string field: invalid_request too
        return _oauth_error(400, "invalid_request", exc.description)
    if not username or not password:
        return _oauth_error(400, "invalid_request", "username and password are required")
    # A name that cannot exist (wrong shape, oversized, NUL) never reaches the database; it
    # still pays for one hash check below, so the answer and the cost stay the same.
    rows = (
        db.select("credentials", username=username, registration_complete=True, limit=1)
        if USERNAME_PATTERN.match(username)
        else []
    )
    stored = rows[0]["password_hash"] if rows else DUMMY_HASH
    # An oversized password is checked against the dummy hash: same cost, always refused.
    password_ok = verify_password(stored, password[: MAX_PASSWORD_LENGTH + 1])
    password_ok = password_ok and len(password) <= MAX_PASSWORD_LENGTH
    if not rows or not password_ok:
        # Audit trail (STRIDE "repudiation"): who failed, from where, never the password.
        log_event(
            audit,
            "login failed",
            logging.WARNING,
            user=_loggable(username),
            ip=_client_address(),
        )
        # RFC 6749 names this `invalid_grant`; the status stays 401 with `WWW-Authenticate`,
        # the answer every client of this API already handles (docs/security.md).
        return _oauth_error(401, "invalid_grant", "invalid username or password")
    log_event(audit, "login ok", user=username, ip=_client_address())
    return (
        {
            "access_token": issue_token(str(rows[0]["player_id"]), username),
            "token_type": "Bearer",
            "expires_in": JWT_TTL_SECONDS,
        },
        200,
        TOKEN_RESPONSE_HEADERS,
    )


@app.get("/auth/me")
@require_jwt
def me():
    """GET /auth/me: who the presented token belongs to."""
    return jsonify(player_id=g.player_id, username=g.username)


@app.post("/auth/logout")
@require_jwt
def logout():
    """Revoke the presented token: it stops working at the gateway immediately."""
    expires = datetime.fromtimestamp(g.token_exp, tz=timezone.utc).isoformat()
    try:
        db.insert(
            "revoked_tokens", {"jti": g.token_id, "player_id": g.player_id, "expires_at": expires}
        )
    except DbError as exc:
        if not exc.conflicts_with("revoked_tokens_jti_key"):
            raise
    revocations.revoke_locally(g.token_id, g.token_exp)
    log_event(audit, "logout", user=g.username)
    try:  # housekeeping only: a failure here must never fail the logout itself
        db.purge_expired_revocations()
    except Exception:
        app.logger.warning("could not purge expired revocations", exc_info=True)
    return "", 204


def _revoked_ids() -> list[str]:
    """Ids of revoked tokens that have not expired yet (expired ones are harmless)."""
    now = datetime.now(timezone.utc).isoformat()
    jtis, last_id = [], 0
    while True:
        rows = db.select(
            "revoked_tokens", order_by="id", limit=500, expires_at__gt=now, id__gt=last_id
        )
        jtis.extend(row["jti"] for row in rows)
        if len(rows) < 500:
            return jtis
        last_id = rows[-1]["id"]


@app.get("/internal/revoked")
@require_service("gateway", "players", "teams", "encounters", "history")
def revoked_tokens():
    """The revocation list, for every service that verifies user tokens."""
    return jsonify(jtis=_revoked_ids())


# The auth service reads the list from its own database instead of calling itself.
revocations = RevocationList(_revoked_ids)
use_revocations(revocations)
