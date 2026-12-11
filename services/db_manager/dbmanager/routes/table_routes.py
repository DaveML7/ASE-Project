"""Generic table routes of the db-manager: select, count, insert, update, delete.

Each handler: authorise, validate, run one operation. The multi-statement operations are in the
team, encounter and auth route modules (one transaction each) and in `batch_routes` (several
generic operations in one transaction)."""

from functools import wraps

from ase_common import require_service
from flask import Blueprint, abort, g, jsonify, request

from dbmanager.access_policy import CALLERS, authorize, server_for, table_spec
from dbmanager.storage import references, repository, validation
from dbmanager.storage.connections import transaction

bp = Blueprint("db", __name__)


def db_endpoint(action: str):
    """Only known services, and only for the table/operation their role allows."""

    def decorator(view):
        """Wrap one table route with the service check and the table/action authorisation."""

        @require_service(*CALLERS)
        @wraps(view)
        def wrapper(table, *args, **kwargs):
            """403 unless the calling service's role may do `action` on `table`, else run the view."""
            authorize(g.caller, table, action)
            return view(table, *args, **kwargs)

        return wrapper

    return decorator


@bp.get("/db/<table>")
@db_endpoint("select")
def select(table: str):
    """GET /db/<table>: rows matching the filters in the query string."""
    query = validation.parse_query(table, table_spec(table), request.args.to_dict())
    with transaction(g.caller, server_for(table)) as cursor:
        return jsonify(repository.select(cursor, table, query))


@bp.get("/db/<table>/count")
@db_endpoint("select")
def count(table: str):
    """GET /db/<table>/count: number of matching rows."""
    filters = validation.parse_filters(table, table_spec(table), request.args.to_dict())
    with transaction(g.caller, server_for(table)) as cursor:
        return jsonify(count=repository.count(cursor, table, filters))


@bp.get("/db/<table>/<row_id>")
@db_endpoint("select")
def select_one(table: str, row_id: str):
    """GET /db/<table>/<id>: one row, or 404."""
    row_id = validation.row_id(table, row_id)
    with transaction(g.caller, server_for(table)) as cursor:
        row = repository.select_one(cursor, table, row_id)
    if row is None:
        abort(404, f"no row {row_id} in {table}")
    return jsonify(row)


@bp.post("/db/<table>")
@db_endpoint("insert")
def insert(table: str):
    """POST /db/<table>: insert one row."""
    spec = table_spec(table)
    values = validation.write_values(table, spec, request.get_json(silent=True), spec.writable)
    references.check_references(table, values)
    with transaction(g.caller, server_for(table)) as cursor:
        row = repository.insert(cursor, table, values)
    return jsonify(row), 201


@bp.patch("/db/<table>/<row_id>")
@db_endpoint("update")
def update(table: str, row_id: str):
    """PATCH /db/<table>/<id>: change the updatable columns of one row."""
    spec = table_spec(table)
    row_id = validation.row_id(table, row_id)
    values = validation.write_values(table, spec, request.get_json(silent=True), spec.updatable)
    with transaction(g.caller, server_for(table)) as cursor:
        row = repository.update(cursor, table, row_id, values)
    if row is None:
        abort(404, f"no row {row_id} in {table}")
    return jsonify(row)


@bp.delete("/db/<table>/<row_id>")
@db_endpoint("delete")
def delete(table: str, row_id: str):
    """DELETE /db/<table>/<id>: remove one row, or 404."""
    row_id = validation.row_id(table, row_id)
    with transaction(g.caller, server_for(table)) as cursor:
        deleted = repository.delete(cursor, table, row_id)
    if not deleted:
        abort(404, f"no row {row_id} in {table}")
    return "", 204
