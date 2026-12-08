#!/bin/sh
# First start only: create this server's tables and seed data (the server of service $DB_OWNER).
set -eu
exec psql -X --no-password --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --set ON_ERROR_STOP=1 --single-transaction --file "/usr/local/share/schema/${DB_OWNER}.sql"
