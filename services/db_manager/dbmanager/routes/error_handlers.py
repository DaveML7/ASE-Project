"""Database and encryption failures, translated to the same JSON errors as everywhere else."""

import psycopg2
from ase_common import error
from flask import jsonify
from psycopg2 import errorcodes, pool

from dbmanager.crypto.field_cipher import CryptoError

UNAVAILABLE_CODES = {
    errorcodes.LOCK_NOT_AVAILABLE,
    errorcodes.QUERY_CANCELED,
    errorcodes.DEADLOCK_DETECTED,
    errorcodes.SERIALIZATION_FAILURE,
}
CLIENT_TYPE_CODES = {errorcodes.DATATYPE_MISMATCH, errorcodes.UNDEFINED_FUNCTION}


def register_database_errors(app) -> None:
    """Map database and encryption failures to 400, 403, 409, 503 or 500 JSON answers."""

    @app.errorhandler(CryptoError)
    def crypto_error(exception: CryptoError):
        """A stored value that cannot be decrypted: 500 (the key or the data is wrong)."""
        app.logger.error("field encryption failure: %s", exception)
        return error(500, "stored data could not be decrypted")

    @app.errorhandler(psycopg2.Error)
    def database_error(exception: psycopg2.Error):
        """A PostgreSQL error: 400 bad value, 409 constraint, 403 privilege, 503 outage, else 500."""
        code = exception.pgcode or ""
        # 22xxx: bad value (text, range, date); 42804/42883: a value of the wrong type was
        # compared with or stored in a column. All of them are the caller's mistake.
        if code.startswith("22") or code in CLIENT_TYPE_CODES:
            return error(400, "invalid database value")
        if code.startswith("23"):
            constraint = exception.diag.constraint_name
            return jsonify(
                error="Conflict", message="database constraint violation", constraint=constraint
            ), 409
        if code == errorcodes.INSUFFICIENT_PRIVILEGE:
            app.logger.error("the database refused a statement: %s", exception.diag.message_primary)
            return error(403, "the database refused this operation for the calling service")
        app.logger.warning("database operation failed: %s (%s)", type(exception).__name__, code)
        if (
            isinstance(
                exception, (psycopg2.OperationalError, psycopg2.InterfaceError, pool.PoolError)
            )
            or code in UNAVAILABLE_CODES
        ):
            return error(503, "database unavailable")
        return error(500, "database operation failed")
