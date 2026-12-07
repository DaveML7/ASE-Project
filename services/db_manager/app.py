"""db-manager: the only service allowed to touch PostgreSQL.

It exposes generic CRUD plus a transactional batch endpoint. Callers never send SQL. Each
call is authorised against `dbmanager.access_policy`, validated, turned into SQL by `dbmanager.sql_builder`
and executed with the PostgreSQL role of the calling service (`dbmanager.connections`).
"""

from ase_common import create_app, loopback_only
from dbmanager.auth_routes import bp as auth_bp
from dbmanager.batch_routes import bp as batch_bp
from dbmanager.connections import transaction
from dbmanager.encounter_routes import bp as encounter_bp
from dbmanager.error_handlers import register_database_errors
from dbmanager.table_routes import bp as generic_bp
from dbmanager.team_routes import bp as team_bp

app = create_app(
    "db-manager",
    required_secrets=("POSTGRES_PASSWORD", "DATA_ENCRYPTION_KEY"),
    required_keys=(),  # it only verifies callers; it signs nothing and never sees user tokens
)
register_database_errors(app)
for blueprint in (generic_bp, team_bp, encounter_bp, auth_bp, batch_bp):
    app.register_blueprint(blueprint)


@app.get("/ready")
@loopback_only
def ready():
    """Container healthcheck: only for the container itself, and it proves the database works."""
    with transaction() as cursor:
        cursor.execute("SELECT 1")
    return {"status": "ok"}
