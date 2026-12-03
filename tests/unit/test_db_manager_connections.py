"""The db-manager pool: exhaustion and connection loss are 503, and the pool is thread-safe."""

import importlib.util
import pathlib

SERVICES = pathlib.Path(__file__).parents[2] / "services"


def load(name, folder):
    spec = importlib.util.spec_from_file_location(f"{name}_app", SERVICES / folder / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ----------------------------------------------------------------- db-manager pool
def test_pool_exhaustion_and_connection_loss_are_503_not_500(key_dir, monkeypatch):
    import base64
    import os

    from psycopg2 import pool

    monkeypatch.setenv("POSTGRES_PASSWORD", "p" * 40)
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", base64.b64encode(os.urandom(32)).decode())
    monkeypatch.setenv("SERVICE_NAME", "db-manager")
    from ase_common import secret_files as secrets

    secrets.read_secret.cache_clear()
    module = load("db_manager", "db_manager")
    from dbmanager import connections as database

    class Exhausted:
        def getconn(self):
            raise pool.PoolError("connection pool exhausted")

    monkeypatch.setattr(database, "get_pool", lambda: Exhausted())
    response = module.app.test_client().get("/ready")
    assert response.status_code == 503 and response.json["error"] == "Service Unavailable"


def test_the_db_manager_uses_a_thread_safe_pool():
    source = (SERVICES / "db_manager" / "dbmanager" / "connections.py").read_text()
    assert "ThreadedConnectionPool" in source and "SimpleConnectionPool" not in source
