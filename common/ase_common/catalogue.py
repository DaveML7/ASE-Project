"""The monster catalogue, cached in memory: reference data that changes rarely."""

import logging
import threading
import time

import requests

from .config import CATALOGUE_RETRY, CATALOGUE_TTL
from .db_errors import DbError
from .resilience import CircuitOpen

log = logging.getLogger("ase.db")


class Catalogue:
    """The monster catalogue as a list and as an id index, cached for a short time.

    The index makes `by_id` O(1) instead of scanning the list on every request. Refreshing
    happens under a lock (one refresh, not one per thread) and, if the refresh fails, the
    last good copy keeps being served (stale-if-error): the catalogue changes rarely, so a
    database blip must not take the public catalogue down.
    """

    def __init__(self, load):
        """Create an empty cache.

        :param load: zero-argument function that reads the whole catalogue from the database
        """
        self._load = load
        self._lock = threading.Lock()
        self._cached: tuple[float, list[dict], dict[int, dict]] | None = None

    def _fresh(self, now: float):
        """The cached snapshot if it is younger than the TTL, else None."""
        cached = self._cached
        return cached if cached is not None and now - cached[0] <= CATALOGUE_TTL else None

    def _snapshot(self) -> tuple[list[dict], dict[int, dict]]:
        """Current (list, index by id); reloads under a lock.

        If the reload fails the stale copy is served instead.
        """
        now = time.monotonic()
        fresh = self._fresh(now)
        if fresh is not None:
            return fresh[1], fresh[2]
        with self._lock:
            now = time.monotonic()
            fresh = self._fresh(now)
            if fresh is not None:
                return fresh[1], fresh[2]
            stale = self._cached
            try:
                rows = self._load()
            except (DbError, requests.RequestException, CircuitOpen):
                if stale is None:
                    raise
                log.warning("catalogue refresh failed, serving the cached copy")
                self._cached = (now - CATALOGUE_TTL + CATALOGUE_RETRY, stale[1], stale[2])
                return stale[1], stale[2]
            self._cached = (now, rows, {row["id"]: row for row in rows})
            return rows, self._cached[2]

    def all(self) -> list[dict]:
        """All monsters, ordered as loaded."""
        return self._snapshot()[0]

    def by_id(self) -> dict[int, dict]:
        """All monsters indexed by id (O(1) lookup)."""
        return self._snapshot()[1]
