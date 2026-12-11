"""The transactional batch endpoint: several generic operations, validated and authorised first,
executed afterwards in a single database transaction (so all on the same server: a batch that
spans two services' data would need the two-phase commit and is refused)."""

from ase_common import require_service
from flask import Blueprint, abort, g, jsonify, request

from dbmanager.access_policy import CALLERS, TABLES, authorize, server_for
from dbmanager.storage import references, repository, validation
from dbmanager.storage.connections import transaction

bp = Blueprint("batch", __name__)


@bp.post("/db/batch")
@require_service(*CALLERS)
def batch():
    """Up to 50 operations in ONE transaction: validated and authorised first, run second."""
    body = validation.require_object(request.get_json(silent=True), "body")
    operations = body.get("operations")
    if not isinstance(operations, list) or not 0 < len(operations) <= 50:
        abort(400, "operations must be a non-empty list of at most 50 entries")

    plan = []
    for operation in operations:
        validation.require_object(operation, "operation")
        name, table = operation.get("op"), operation.get("table")
        if not isinstance(name, str) or name not in HANDLERS or not isinstance(table, str):
            abort(400, "operation requires a supported op and a table name")
        authorize(g.caller, table, name)
        plan.append((name, table, _arguments(name, table, operation)))

    servers = {server_for(table) for _, table, _ in plan}
    if len(servers) != 1:
        abort(400, "a batch may only touch the tables of one service")
    for name, table, args in plan:
        if name == "insert":
            references.check_references(table, args[0])

    results = []
    with transaction(g.caller, servers.pop()) as cursor:
        for name, table, args in plan:
            result = HANDLERS[name](cursor, table, *args)
            if result is None or result is False:  # update/increment: None; delete: False
                abort(404, f"no row {args[0]} in {table}")
            results.append(result)
    return jsonify(results), 201


HANDLERS = {
    "insert": repository.insert,
    "update": repository.update,
    "increment": repository.increment,
    "delete": repository.delete,
    "select": repository.select,
}


def _arguments(name: str, table: str, operation: dict) -> tuple:
    """The validated arguments a batch operation passes to its repository handler."""
    spec = TABLES[table]
    if name == "insert":
        return (validation.write_values(table, spec, operation.get("values"), spec.writable),)
    if name == "select":
        return (validation.parse_query(table, spec, operation.get("filters", {})),)
    args = (validation.row_id(table, operation.get("id")),)
    if name == "update":
        return args + (
            validation.write_values(table, spec, operation.get("values"), spec.updatable),
        )
    if name == "increment":
        return args + validation.increment_args(
            table, spec, operation.get("column"), operation.get("by")
        )
    return args
