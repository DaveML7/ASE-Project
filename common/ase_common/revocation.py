"""Logged-out tokens: every service that verifies a user JWT refuses them.

The list lives in the auth service's database. Each service (the gateway included) keeps a
copy that it refreshes every few seconds from the auth service (`/internal/revoked`), and the
auth service adds a token to its own set the moment a logout passes through. A token logged
out is therefore refused by every service within the refresh interval, also when a service
is called directly and not through the gateway, and the list survives a restart (it is
reloaded from the database).
"""

import logging
import os
import threading
import time
from collections.abc import Callable

log = logging.getLogger("ase.revocation")
FIRST_RETRY = 1.0  # seconds before retrying a first load that failed


class RevocationUnavailable(RuntimeError):
    """No revocation list has been loaded yet, so no token can be trusted."""


class RevocationList:
    """Token ids refused by this service: the auth service's list plus the logouts seen here."""

    def __init__(
        self,
        fetch: Callable[[], list[str]],
        refresh_seconds: float = 5.0,
        clock=time.monotonic,
        wall_clock=time.time,
    ):
        """Create a list that is not loaded yet.

        :param fetch: function returning the revoked token ids
        :param refresh_seconds: how often the list is reloaded
        :param clock: monotonic time source
        :param wall_clock: wall time source, used to expire local entries
        """
        self._fetch, self._every = fetch, refresh_seconds
        self._clock, self._wall = clock, wall_clock
        self._remote: frozenset[str] | None = None
        self._local: dict[str, int] = {}  # jti -> expiry, revoked here but maybe not yet remote
        self._synced = float("-inf")
        self._refreshing = threading.Lock()
        self._state = threading.Lock()

    def is_revoked(self, jti: str) -> bool:
        """True if the token id is revoked.

        :raises RevocationUnavailable: the list has never been loaded, so nothing can be trusted
        """
        self._refresh_if_due()
        remote = self._remote
        if remote is None:
            raise RevocationUnavailable("revocation state unavailable")
        with self._state:
            return jti in remote or jti in self._local

    def revoke_locally(self, jti: str, expires_at: int) -> None:
        """Refuse a token at once (a logout passed through this service) until it expires."""
        with self._state:
            self._local[jti] = expires_at

    def mark_stale(self) -> None:
        """Make the next check reload the list (used after a restart-like event and in tests)."""
        self._synced = float("-inf")

    def _refresh_if_due(self) -> None:
        """Reload at most every few seconds, in ONE thread; the others keep using the old
        list. Before the first successful load there is no old list: the other threads wait
        for that load (instead of answering 503) and a failed first load is retried soon."""
        if self._remote is not None:
            if self._clock() - self._synced < self._every:
                return
            if not self._refreshing.acquire(blocking=False):
                return
        else:
            self._refreshing.acquire()  # cold start: wait for the loader, do not fail at once
        try:
            interval = self._every if self._remote is not None else min(self._every, FIRST_RETRY)
            if self._clock() - self._synced < interval:
                return
            self._synced = self._clock()  # even on failure: do not hammer a failing service
            with self._state:
                now = self._wall()
                self._local = {j: e for j, e in self._local.items() if e > now}
            try:
                self._remote = frozenset(self._fetch())
            except Exception as exc:  # noqa: BLE001 - any failure keeps the previous list
                log.warning("revocation list unavailable: %s", exc)
                # Count the retry interval from the END of the failed attempt: the threads that
                # waited for this load must answer 503 now, not each retry a slow fetch in turn.
                self._synced = self._clock()
        finally:
            self._refreshing.release()


REVOCATION_TIMEOUT = (1.0, 2.0)  # the refresh runs on a request thread: never wait long for it


def fetch_from_auth_service() -> list[str]:
    """Ask the auth service for the ids of the revoked, still unexpired tokens."""
    from .service_client import call_service

    response = call_service("auth", "GET", "/internal/revoked", timeout=REVOCATION_TIMEOUT)
    if response.status_code != 200:
        raise RuntimeError(f"revocation list refused: {response.status_code}")
    jtis = response.json()["jtis"]
    if not isinstance(jtis, list) or not all(isinstance(jti, str) for jti in jtis):
        raise ValueError("invalid revocation list")
    return jtis


_shared: RevocationList | None = None
_shared_lock = threading.Lock()


def shared_revocations() -> RevocationList:
    """The process-wide list used by `require_jwt` (built on first use, fetching from auth)."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = RevocationList(
                fetch_from_auth_service, float(os.getenv("REVOKED_REFRESH_SECONDS", "5"))
            )
        return _shared


def use_revocations(revocations: RevocationList | None) -> RevocationList | None:
    """Replace the process-wide list (the auth service reads its own database; tests use fakes).

    :return: the previous list, so a caller can restore it
    """
    global _shared
    with _shared_lock:
        previous, _shared = _shared, revocations
        return previous
