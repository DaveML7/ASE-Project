"""Service-to-service identity: short-lived Ed25519 tokens verified with the caller's public key.

A service signs a 60-second token for the service it calls; the callee only accepts callers
whose public key the init job handed to it.
"""

import os
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import g, request

from .api_responses import error
from .key_store import peer_public_key, service_private_key
from .shared_store import shared_store
from .user_tokens import JWT_ALGORITHM, VERIFY_ERRORS

SERVICE_TOKEN_TTL = 60
SERVICE_HEADER = "X-Service-Token"


def service_token(audience: str) -> str:
    """Single-use token proving which service is calling `audience`.

    Every call signs a new token (an Ed25519 signature costs microseconds) with its own `jti`,
    valid for 60 s; the callee refuses a `jti` it has already seen, so a captured token cannot
    be replayed.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "iss": os.environ["SERVICE_NAME"],
        "aud": audience,
        "iat": now,
        "exp": now + timedelta(seconds=SERVICE_TOKEN_TTL),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, service_private_key(), algorithm=JWT_ALGORITHM)


class ReplayGuard:
    """Remembers the service tokens already used until they expire (in memory, per process)."""

    def __init__(self, clock=time.time):
        """Create an empty guard.

        :param clock: wall-time source, replaceable in tests
        """
        self._seen: OrderedDict[str, float] = OrderedDict()  # jti -> expiry, oldest expiry first
        self._lock = threading.Lock()
        self._clock = clock

    def first_use(self, jti: str, expires_at: float) -> bool:
        """True the first time a token id is presented, False for every later presentation.

        The local memory answers for this process; the shared store (when it answers) extends the
        check to every other process, so a replay is caught wherever it lands.
        """
        now = self._clock()
        with self._lock:
            while self._seen and next(iter(self._seen.values())) <= now:
                self._seen.popitem(last=False)
            if jti in self._seen:
                return False
            self._seen[jti] = expires_at
        store = shared_store()
        shared = store.first_use(jti, max(expires_at - now, 1.0)) if store is not None else None
        return shared is not False


_replay_guard = ReplayGuard()


def require_service(*allowed_callers: str):
    """Accept only the listed services, proven by a signature checked against the
    caller's PUBLIC key. The init job only hands out the public keys of allowed
    callers, so an unlisted service fails even if the code were changed."""

    def decorator(view):
        """Wrap one view with the service-identity check."""

        @wraps(view)
        def wrapper(*args, **kwargs):
            """Verify the service token against the caller's public key; 403 if it fails."""
            token = request.headers.get(SERVICE_HEADER, "")
            try:
                caller = jwt.decode(token, options={"verify_signature": False}).get("iss")
                if caller not in allowed_callers:
                    raise ValueError("caller not allowed")
                claims = jwt.decode(
                    token,
                    peer_public_key(caller),
                    algorithms=[JWT_ALGORITHM],
                    audience=os.environ["SERVICE_NAME"],
                    issuer=caller,
                    options={"require": ["exp", "iss", "aud", "jti"]},
                )
            except VERIFY_ERRORS:
                return error(403, "invalid service identity")
            if not _replay_guard.first_use(str(claims["jti"]), claims["exp"]):
                return error(403, "service token already used")
            g.caller = caller
            return view(*args, **kwargs)

        return wrapper

    return decorator
