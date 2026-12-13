"""User tokens: EdDSA JWTs issued by the auth service and verified with the public key."""

import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import g, request

from .api_responses import error
from .config import JWT_TTL_SECONDS
from .key_store import KeyError_, jwt_private_key, jwt_public_key
from .revocation import RevocationUnavailable, shared_revocations

JWT_ALGORITHM = "EdDSA"
JWT_ISSUER = "monster-tamers-auth"
JWT_AUDIENCE = "monster-tamers-api"
VERIFY_ERRORS = (jwt.PyJWTError, KeyError_, ValueError, TypeError)


def issue_token(player_id: str, username: str, auth_time: int | None = None) -> str:
    """Sign a user token (EdDSA, with iss, aud, jti, iat, exp and auth_time) for a player.

    :param auth_time: when the password was typed (epoch seconds); a renewed token keeps the
        one of the token it replaces, so that renewing cannot go on for ever. Default: now.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": player_id,
        "username": username,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "jti": uuid.uuid4().hex,  # lets a token be revoked individually (logout)
        "iat": now,
        "auth_time": int(now.timestamp()) if auth_time is None else auth_time,
        "exp": now + timedelta(seconds=JWT_TTL_SECONDS),
    }
    return jwt.encode(payload, jwt_private_key(), algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    """Verify a user token and return its claims.

    :raises jwt.PyJWTError: bad signature, expired, wrong issuer or audience, or a missing claim
    """
    return jwt.decode(
        token,
        jwt_public_key(),
        algorithms=[JWT_ALGORITHM],
        audience=JWT_AUDIENCE,
        issuer=JWT_ISSUER,
        options={"require": ["exp", "sub", "iss", "aud", "jti"]},
    )


def bearer_token() -> str:
    """The token of the `Authorization: Bearer` header, or an empty string."""
    header = request.headers.get("Authorization", "")
    return header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else ""


def require_jwt(view):
    """Reject requests without a valid, non-revoked bearer token; expose g.player_id."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        """401 without a valid, unexpired, non-revoked token; otherwise set `g` and call the view."""
        if not bearer_token():
            return error(401, "missing bearer token")
        try:
            payload = decode_token(bearer_token())
        except VERIFY_ERRORS:
            return error(401, "invalid or expired token")
        try:
            if shared_revocations().is_revoked(payload["jti"]):
                return error(401, "token has been revoked")
        except RevocationUnavailable:
            return error(503, "revocation state unavailable")
        g.player_id = payload["sub"]
        g.username = payload.get("username")
        g.token_id = payload["jti"]
        g.token_exp = payload["exp"]
        g.token_auth_time = payload.get("auth_time", payload["iat"])
        return view(*args, **kwargs)

    return wrapper
