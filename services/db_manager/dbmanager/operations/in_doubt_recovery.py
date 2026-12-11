"""Finishing the two-phase commits that a crash interrupted (see `encounter_results.py`).

A transaction that was prepared on the players' server but never committed or rolled back holds
its locks for ever, so it is resolved here: the encounters' server is the record of the decision.
If the encounter row with the transaction's id exists, the transaction is committed, otherwise
it is rolled back. A transaction younger than `MIN_AGE` is skipped: its own request may still
be about to commit it (a request lasts a few seconds at most).
"""

import datetime
import logging
import os
import threading
import time

from dbmanager.operations import encounter_results
from dbmanager.storage.connections import checkout, transaction

log = logging.getLogger("db_manager.recovery")
MIN_AGE = float(os.getenv("RECOVERY_MIN_AGE_SECONDS", "30"))
INTERVAL = float(os.getenv("RECOVERY_INTERVAL_SECONDS", "30"))


def _decided(resolution_id: str) -> bool:
    """True if the encounter row of that transaction exists, i.e. the decision was 'commit'."""
    with transaction("encounters", "encounters") as cursor:
        cursor.execute(
            "SELECT 1 FROM encounters_data.encounters WHERE resolution_id = %s", [resolution_id]
        )
        return cursor.fetchone() is not None


def resolve_in_doubt(min_age: float = MIN_AGE) -> int:
    """Commit or roll back every old enough prepared transaction; return how many were handled."""
    handled = 0
    with checkout("players") as connection:
        connection.rollback()
        in_doubt = [
            x for x in connection.tpc_recover() if x.gtrid.startswith(encounter_results.GID_PREFIX)
        ]
        connection.rollback()  # tpc_recover leaves a transaction open
        now = datetime.datetime.now(datetime.timezone.utc)
        for xid in in_doubt:
            if (now - xid.prepared).total_seconds() < min_age:
                continue
            resolution_id = xid.gtrid.removeprefix(encounter_results.GID_PREFIX)
            try:
                if _decided(resolution_id):
                    connection.tpc_commit(xid)
                    log.warning("in-doubt encounter %s committed", resolution_id)
                else:
                    connection.tpc_rollback(xid)
                    log.warning("in-doubt encounter %s rolled back", resolution_id)
                handled += 1
            except Exception:  # noqa: BLE001 - another worker may have finished it first
                log.warning("in-doubt encounter %s not resolved now", resolution_id, exc_info=True)
                connection.rollback()
    return handled


def _loop() -> None:
    """Resolve in-doubt transactions for ever, every `INTERVAL` seconds."""
    while True:
        try:
            resolve_in_doubt()
        except Exception:  # noqa: BLE001 - a database that is down is retried at the next round
            log.warning("recovery round failed", exc_info=True)
        time.sleep(INTERVAL)


def start_recovery() -> None:
    """Start the background thread (one per worker; resolving twice is harmless)."""
    if INTERVAL > 0:
        threading.Thread(target=_loop, name="in-doubt-recovery", daemon=True).start()
