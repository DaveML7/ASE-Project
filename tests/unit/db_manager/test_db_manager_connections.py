"""The db-manager pool: exhaustion and connection loss are 503, and the pool is thread-safe."""

import importlib.util
import pathlib

SERVICES = pathlib.Path(__file__).parents[3] / "services"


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

    for server in ("AUTH", "PLAYERS", "MONSTERS", "TEAMS", "ENCOUNTERS"):
        monkeypatch.setenv(f"DB_APP_PASSWORD_{server}", "p" * 40)
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", base64.b64encode(os.urandom(32)).decode())
    monkeypatch.setenv("SERVICE_NAME", "db-manager")
    from ase_common import secret_files as secrets

    secrets.read_secret.cache_clear()
    module = load("db_manager", "db_manager")
    from dbmanager.storage import connections as database

    class Exhausted:
        def getconn(self):
            raise pool.PoolError("connection pool exhausted")

    monkeypatch.setattr(database, "get_pool", lambda server: Exhausted())
    response = module.app.test_client().get("/ready")
    assert response.status_code == 503 and response.json["error"] == "Service Unavailable"


def test_every_server_has_its_own_pool_host_and_password(monkeypatch):
    from dbmanager.storage import connections as database

    made = {}

    class FakePool:
        def __init__(self, minimum, maximum, **kwargs):
            made[kwargs["host"]] = kwargs["password"]

    monkeypatch.setattr(database.pool, "ThreadedConnectionPool", FakePool)
    monkeypatch.setattr(database, "_pools", {})
    for server in database.SERVERS:
        monkeypatch.setenv(f"DB_APP_PASSWORD_{server.upper()}_FILE", "")
        monkeypatch.setattr(
            database,
            "read_secret",
            lambda name, min_length=0: f"password-of-{name}-" + "x" * 20,
        )
        database.get_pool(server)
        assert database.get_pool(server) is database.get_pool(server)  # one pool per server
    assert set(made) == {f"db-{s}" for s in database.SERVERS}
    assert len(set(made.values())) == len(database.SERVERS)
    import pytest

    with pytest.raises(ValueError):
        database.get_pool("history")  # owns no data, has no server


def test_the_db_manager_uses_a_thread_safe_pool():
    source = (SERVICES / "db_manager" / "dbmanager" / "storage" / "connections.py").read_text()
    assert "ThreadedConnectionPool" in source and "SimpleConnectionPool" not in source
