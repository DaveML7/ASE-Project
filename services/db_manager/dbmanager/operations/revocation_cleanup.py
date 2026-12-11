"""Housekeeping of the logged-out token list, run in the caller's transaction."""

from psycopg2 import sql

from dbmanager.storage.sql_builder import table_ref


def purge_expired_revocations(cursor) -> int:
    """Delete revoked-token entries whose token has expired anyway (they can never be
    presented again), so the table does not grow for ever. Returns how many were removed."""
    cursor.execute(
        sql.SQL("DELETE FROM {} WHERE expires_at < now()").format(table_ref("revoked_tokens"))
    )
    return cursor.rowcount
