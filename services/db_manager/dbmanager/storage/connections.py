"""Connections: one thread-safe pool per PostgreSQL server, and one transaction per request run
as the caller's role.

Every service that owns data has its own server (`db-<service>`); a table is reached through the
pool of the server that holds it. The two-phase commit of an encounter's result (see
`encounter_results.py`) uses `checkout` to drive the players' server by hand.
"""

import os
from contextlib import contextmanager
from threading import Lock

from ase_common import read_secret
from psycopg2 import pool, sql
from psycopg2.extras import RealDictCursor

from dbmanager.access_policy import SERVERS, role_for

# One connection per request thread of this worker, all kept open: ThreadedConnectionPool closes
# every connection returned above `minconn`, so a smaller minimum would mean a new TLS
# connection to PostgreSQL for most requests under load.
POOL_SIZE = max(1, int(os.getenv("THREADS", "4")))

_pools: dict[str, pool.ThreadedConnectionPool] = {}
_lock = Lock()


def get_pool(server: str) -> pool.ThreadedConnectionPool:
    """The connection pool of one server (created on first use, TLS verified)."""
    if server not in SERVERS:
        raise ValueError(f"unknown database server: {server}")
    with _lock:
        if server not in _pools:
            # libpq reads PGPORT/PGDATABASE/PGUSER from the env; the host is the server's own
            # container and the password comes from the secrets volume, never from the env.
            _pools[server] = pool.ThreadedConnectionPool(
                POOL_SIZE,
                POOL_SIZE,
                host=f"db-{server}",
                password=read_secret(f"DB_APP_PASSWORD_{server.upper()}", min_length=16),
                sslmode="verify-full",
                sslrootcert="/run/app-config/ca.crt",
                connect_timeout=3,
                options="-c statement_timeout=5000 -c lock_timeout=3000",
            )
        return _pools[server]


def act_as(cursor, service: str) -> None:
    """Run the rest of the transaction with the privileges of `service`'s own role."""
    cursor.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role_for(service))))


@contextmanager
def checkout(server: str):
    """A pooled connection of one server, returned to the pool afterwards (the caller owns the
    transaction: used by the two-phase commit and by the recovery of in-doubt transactions)."""
    connection = get_pool(server).getconn()
    try:
        yield connection
    finally:
        get_pool(server).putconn(connection)


@contextmanager
def transaction(caller: str | None, server: str):
    """A transaction on `server` whose statements run with the privileges of `caller`'s role.

    The login role of the db-manager owns no table rights at all: every query executes
    after `SET LOCAL ROLE svc_<caller>` (reset automatically when the transaction ends), so
    the database itself refuses what that service may not touch, whatever the application
    code does. With no caller the transaction runs as the login role (health check only).
    """
    with checkout(server) as connection:
        try:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                if caller is not None:
                    act_as(cursor, caller)
                yield cursor
            connection.commit()
        except Exception:
            if not connection.closed:
                connection.rollback()
            raise
