"""Who gets what: the directories, the services and the key/secret distribution rules."""

import datetime
import os
from pathlib import Path


def root() -> Path:
    """Where the per-service volumes are mounted: `/runtime/<service>`, one volume each."""
    return Path(os.getenv("RUNTIME_DIR", "/runtime"))


def master() -> Path:
    """Never mounted by any service: the CA key and the master copy of every private key."""
    return root() / ".master"


DOMAIN_SERVICES = ["auth", "players", "monsters", "teams", "encounters", "history"]
# Every service that owns data has its own PostgreSQL server, `db-<service>`.
DB_OWNERS = ["auth", "players", "monsters", "teams", "encounters"]
DB_SERVERS = [f"db-{owner}" for owner in DB_OWNERS]
# The shared store (Redis) keeps what must be seen by every process: rate-limit counters and the
# service tokens already used. Every component that checks one of them gets its password.
SHARED_STORE_CLIENTS = ["gateway", *DOMAIN_SERVICES, "db-manager"]
TLS_SERVICES = ["gateway", *DOMAIN_SERVICES, "db-manager", *DB_SERVERS, "redis"]

# master secret name -> {service: file name in that service's directory} (least privilege):
# every server has its own administrator password and its own application password, which only
# that server and the db-manager receive.
SECRET_AUDIENCE = {
    "data_encryption_key": {"db-manager": "data_encryption_key"},
    "redis_password": {service: "redis_password" for service in ["redis", *SHARED_STORE_CLIENTS]},
}
for _owner in DB_OWNERS:
    SECRET_AUDIENCE[f"postgres_password_{_owner}"] = {f"db-{_owner}": "postgres_password"}
    SECRET_AUDIENCE[f"db_app_password_{_owner}"] = {
        f"db-{_owner}": "db_app_password",
        "db-manager": f"db_app_password_{_owner}",
    }

# Every service that calls another one signs with its own key (the db-manager only verifies).
CALLERS = ["gateway", *DOMAIN_SERVICES]
# callee -> the only services whose PUBLIC key it receives, i.e. who may call it
ALLOWED_CALLERS = {
    "db-manager": DOMAIN_SERVICES,
    "players": ["auth", "teams", "encounters"],
    "teams": ["encounters"],
    "auth": ["gateway", "players", "teams", "encounters", "history"],  # revocation list
}
# who verifies user tokens (the public key); monsters serves only public routes
JWT_VERIFIERS = ["gateway", "auth", "players", "teams", "encounters", "history"]

CA_YEARS = 10
LEAF_DAYS = 825
RENEW_BEFORE = datetime.timedelta(days=30)
