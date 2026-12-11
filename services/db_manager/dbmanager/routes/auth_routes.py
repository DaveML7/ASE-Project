"""Routes reserved for the auth service: housekeeping of the logged-out token list."""

from ase_common import require_service
from flask import Blueprint, g, jsonify

from dbmanager.operations import revocation_cleanup
from dbmanager.storage.connections import transaction

bp = Blueprint("auth_routes", __name__)


@bp.delete("/db/revoked_tokens/expired")
@require_service("auth")
def purge_revocations():
    """DELETE /db/revoked_tokens/expired: remove the revocations whose token has expired."""
    with transaction(g.caller, "auth") as cursor:
        return jsonify(deleted=revocation_cleanup.purge_expired_revocations(cursor))
