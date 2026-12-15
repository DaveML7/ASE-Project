"""Every environment-driven setting of the shared library, in one place."""

import os

CA_CERT = os.getenv("CA_CERT", "/run/app-config/ca.crt")
# The service's own certificate, shown to the services it calls (mutual TLS)
CLIENT_CERT = os.getenv("CLIENT_CERT", "/run/app-config/tls.crt")
CLIENT_KEY = os.getenv("CLIENT_KEY", "/run/app-config/tls.key")

# Outgoing calls: a short connect timeout and a separate read timeout.
CONNECT_TIMEOUT = float(os.getenv("HTTP_CONNECT_TIMEOUT", "3"))
READ_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "10"))
HTTP_TIMEOUT = (CONNECT_TIMEOUT, READ_TIMEOUT)

# Circuit breaker.
BREAKER_FAILURES = int(os.getenv("BREAKER_FAILURES", "5"))
BREAKER_RESET = float(os.getenv("BREAKER_RESET_SECONDS", "10"))

# Reference-data cache.
# The catalogue is seed data that no endpoint changes: refresh it every few minutes, not per call.
CATALOGUE_TTL = float(os.getenv("CATALOGUE_TTL_SECONDS", "300"))
CATALOGUE_RETRY = 5.0  # seconds before trying again after a failed refresh

# User tokens.
JWT_TTL_SECONDS = int(os.getenv("JWT_TTL_SECONDS", "1800"))
# A token can be renewed (POST /auth/refresh) while the player is active, but never beyond this
# time since the password was typed: after it the player logs in again (8 hours by default).
JWT_MAX_SESSION_SECONDS = int(os.getenv("JWT_MAX_SESSION_SECONDS", "28800"))

SERVICE_URLS = {
    "auth": os.getenv("AUTH_URL", "https://auth:5001"),
    "players": os.getenv("PLAYERS_URL", "https://players:5002"),
    "monsters": os.getenv("MONSTERS_URL", "https://monsters:5003"),
    "teams": os.getenv("TEAMS_URL", "https://teams:5004"),
    "encounters": os.getenv("ENCOUNTERS_URL", "https://encounters:5005"),
    "history": os.getenv("HISTORY_URL", "https://history:5006"),
    "db-manager": os.getenv("DB_MANAGER_URL", "https://db-manager:5010"),
}

# The version of the API and of the web page made for it, answered by `/health`. The page carries the
# same value (`API_VERSION` in frontend/api.js) and warns when the server it talks to is another one,
# for example images built from an older checkout. Raise both together when the API changes.
API_VERSION = "2026.12.15"
