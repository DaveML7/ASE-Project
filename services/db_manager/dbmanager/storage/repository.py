"""Runs the built SQL on a cursor and applies encryption. One small function per operation."""

from psycopg2.extras import Json

from dbmanager.access_policy import TABLES
from dbmanager.crypto.column_encryption import protect, reveal
from dbmanager.storage import sql_builder as q
from dbmanager.storage.validation import Query


def _value(value):
    """A value ready for a query parameter (dicts and lists become JSON)."""
    return Json(value) if isinstance(value, (dict, list)) else value


def insert(cursor, table: str, values: dict) -> dict:
    """INSERT one row (sensitive columns encrypted) and return it as stored."""
    values = protect(table, values)
    cursor.execute(q.insert(table, list(values)), [_value(v) for v in values.values()])
    return reveal(table, dict(cursor.fetchone()))


def select(cursor, table: str, query: Query) -> list[dict]:
    """SELECT the rows matching a parsed query, sensitive columns decrypted."""
    text, params = q.select(table, query)
    cursor.execute(text, params)
    return [reveal(table, dict(row)) for row in cursor.fetchall()]


def count(cursor, table: str, filters) -> int:
    """Number of rows matching the filters."""
    text, params = q.count(table, filters)
    cursor.execute(text, params)
    return cursor.fetchone()["n"]


def select_one(cursor, table: str, row_id) -> dict | None:
    """One row by id, or None."""
    cursor.execute(q.select_one(table), [row_id])
    row = cursor.fetchone()
    return reveal(table, dict(row)) if row else None


def update(cursor, table: str, row_id, values: dict) -> dict | None:
    """UPDATE one row by id and return it, or None if it does not exist."""
    cursor.execute(q.update(table, list(values)), [*(_value(v) for v in values.values()), row_id])
    row = cursor.fetchone()
    return reveal(table, dict(row)) if row else None


def increment(cursor, table: str, row_id, column: str, by: int) -> dict | None:
    """Atomically add `by` to a numeric column; the allowed columns, or None if no such row."""
    returned = TABLES[table].returned_on_increment
    cursor.execute(q.increment(table, column, returned), [by, row_id])
    row = cursor.fetchone()
    return dict(row) if row else None


def increment_owned(cursor, table: str, row_ids, owner_id, column: str, by: int) -> list[dict]:
    """Atomically add `by` to a numeric column of the rows `row_ids` that belong to `owner_id`
    (ids of somebody else's rows match nothing); the allowed columns of every row changed."""
    if column not in TABLES[table].incrementable:
        raise ValueError(f"{table}.{column} cannot be incremented")
    returned = TABLES[table].returned_on_increment
    cursor.execute(q.increment_owned(table, column, returned), [by, list(row_ids), owner_id])
    return [dict(row) for row in cursor.fetchall()]


def delete(cursor, table: str, row_id) -> bool:
    """DELETE one row by id; True if it existed."""
    cursor.execute(q.delete(table), [row_id])
    return cursor.rowcount > 0
