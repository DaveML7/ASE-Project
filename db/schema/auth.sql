-- Schema and seed data of the auth service's own PostgreSQL server (db-auth).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- Foreign ids are plain columns: the other services' data is on other servers.

CREATE SCHEMA IF NOT EXISTS auth_data;

-- password_hash holds an scrypt hash that the db-manager additionally encrypts
-- (AES-256-GCM, "enc:v1:..." values) before it reaches this table. player_id points into the
-- players service's server, so it cannot be a foreign key; the credential row is written
-- before the player row, and `registration_complete` says when the pair is complete.
CREATE TABLE auth_data.credentials (
    id            bigserial PRIMARY KEY,
    player_id     uuid NOT NULL UNIQUE,
    username      text NOT NULL UNIQUE CHECK (username = lower(username)),
    password_hash text NOT NULL,
    registration_complete boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- Logged-out (revoked) access tokens, kept until they would have expired anyway.
CREATE TABLE auth_data.revoked_tokens (
    id         bigserial PRIMARY KEY,
    jti        text NOT NULL UNIQUE,
    player_id  uuid NOT NULL,
    expires_at timestamptz NOT NULL
);

CREATE INDEX revoked_tokens_expires_idx ON auth_data.revoked_tokens (expires_at);
