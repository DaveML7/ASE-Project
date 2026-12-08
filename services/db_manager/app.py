"""db-manager: the only service allowed to touch PostgreSQL.

It exposes generic CRUD plus a transactional batch endpoint. Callers never send SQL. Each
call is authorised against `dbmanager.access_policy`, validated, turned into SQL by `dbmanager.sql_builder`
and executed with the PostgreSQL role of the calling service on the server of the table
(`dbmanager.connections`): every service that owns data has its own PostgreSQL server.
"""

from ase_common import create_app, loopback_only
from dbmanager.access_policy import SERVERS
from dbmanager.auth_routes import bp as auth_bp
from dbmanager.batch_routes import bp as batch_bp
from dbmanager.connections import transaction
from dbmanager.encounter_routes import bp as encounter_bp
from dbmanager.error_handlers import register_database_errors
from dbmanager.in_doubt_recovery import start_recovery
from dbmanager.player_routes import bp as player_bp
from dbmanager.table_routes import bp as generic_bp
from dbmanager.team_routes import bp as team_bp

app = create_app(
    "db-manager",
    required_secrets=(*(f"DB_APP_PASSWORD_{s.upper()}" for s in SERVERS), "DATA_ENCRYPTION_KEY"),
    required_keys=(),  # it only verifies callers; it signs nothing and never sees user tokens
)
register_database_errors(app)
for blueprint in (generic_bp, team_bp, encounter_bp, auth_bp, player_bp, batch_bp):
    app.register_blueprint(blueprint)


start_recovery()  # finish the two-phase commits a crash interrupted


@app.get("/ready")
@loopback_only
def ready():
    """Container healthcheck: only for the container itself, and it proves the database works."""
    for server in SERVERS:  # every server must answer
        with transaction(None, server) as cursor:
            cursor.execute("SELECT 1")
    return {"status": "ok"}
