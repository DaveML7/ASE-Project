"""Builds the SQL text. Pure functions: (sql, parameters) in, nothing executed here.

Identifiers (schema, table, column) are only ever composed with `psycopg2.sql.Identifier`
after the policy and validation modules accepted them; every value is a bound parameter.
"""

from psycopg2 import sql

from dbmanager.access_policy import TABLES
from dbmanager.storage.validation import Query


def table_ref(table: str) -> sql.Identifier:
    """The schema-qualified identifier of a table (unknown names are refused)."""
    return sql.Identifier(TABLES[table].schema, table)


def _columns(columns) -> sql.Composable:
    """A comma-separated list of quoted column identifiers."""
    return sql.SQL(", ").join(sql.Identifier(column) for column in columns)


def _where(filters) -> tuple[sql.Composable, list]:
    """The WHERE clause and its parameters for a list of filters."""
    if not filters:
        return sql.SQL(""), []
    parts, params = [], []
    for item in filters:
        column = sql.Identifier(item.column)
        if item.op == "in":
            parts.append(sql.SQL("{} = ANY(%s)").format(column))
        else:
            parts.append(
                sql.SQL("{} {} %s").format(column, sql.SQL("=" if item.op == "eq" else ">"))
            )
        params.append(item.value)
    return sql.SQL(" WHERE ") + sql.SQL(" AND ").join(parts), params


def insert(table: str, columns) -> sql.Composable:
    """INSERT ... RETURNING * for the given columns."""
    return sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
        table_ref(table), _columns(columns), sql.SQL(", ").join(sql.Placeholder() * len(columns))
    )


def select(table: str, query: Query) -> tuple[sql.Composable, list]:
    """SELECT with filters, ordering and LIMIT; returns (statement, parameters)."""
    where, params = _where(query.filters)
    text = sql.SQL("SELECT * FROM {}{} ORDER BY {} {} LIMIT %s").format(
        table_ref(table),
        where,
        sql.Identifier(query.order_column),
        sql.SQL("DESC" if query.descending else "ASC"),
    )
    return text, [*params, query.limit]


def count(table: str, filters) -> tuple[sql.Composable, list]:
    """SELECT count(*) with filters; returns (statement, parameters)."""
    where, params = _where(filters)
    return sql.SQL("SELECT count(*) AS n FROM {}{}").format(table_ref(table), where), params


def select_one(table: str) -> sql.Composable:
    """SELECT one row by id."""
    return sql.SQL("SELECT * FROM {} WHERE id = %s").format(table_ref(table))


def update(table: str, columns) -> sql.Composable:
    """UPDATE the given columns of one row by id, RETURNING *."""
    assignments = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in columns)
    return sql.SQL("UPDATE {} SET {} WHERE id = %s RETURNING *").format(
        table_ref(table), assignments
    )


def increment(table: str, column: str, returned) -> sql.Composable:
    """UPDATE col = col + %s for one row by id, RETURNING the allowed columns."""
    return sql.SQL("UPDATE {t} SET {c} = {c} + %s WHERE id = %s RETURNING {r}").format(
        t=table_ref(table), c=sql.Identifier(column), r=_columns(returned)
    )


def increment_owned(table: str, column: str, returned) -> sql.Composable:
    """UPDATE col = col + %s for the rows with the given ids that belong to one player."""
    return sql.SQL(
        "UPDATE {t} SET {c} = {c} + %s WHERE id = ANY(%s) AND player_id = %s RETURNING {r}"
    ).format(t=table_ref(table), c=sql.Identifier(column), r=_columns(returned))


def delete(table: str) -> sql.Composable:
    """DELETE one row by id."""
    return sql.SQL("DELETE FROM {} WHERE id = %s").format(table_ref(table))
