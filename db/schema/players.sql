-- Schema and seed data of the players service's own PostgreSQL server (db-players).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- monster_id points into the monsters service's server: checked by the db-manager.

CREATE SCHEMA IF NOT EXISTS players_data;

CREATE TABLE players_data.players (
    id          uuid PRIMARY KEY,
    username    text NOT NULL UNIQUE CHECK (username = lower(username)),
    avatar      text NOT NULL DEFAULT 'default',
    faction     text,
    xp          integer NOT NULL DEFAULT 0 CHECK (xp >= 0),
    -- Derived, never written by services: level and xp cannot drift apart.
    level       integer GENERATED ALWAYS AS (1 + xp / 100) STORED,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE players_data.player_monsters (
    id         bigserial PRIMARY KEY,
    player_id  uuid NOT NULL REFERENCES players_data.players(id) ON DELETE CASCADE,
    monster_id bigint NOT NULL,  -- no foreign key: the monsters live on another server
    nickname   text,
    level      integer NOT NULL DEFAULT 1 CHECK (level BETWEEN 1 AND 100),
    source     text NOT NULL DEFAULT 'starter',
    acquired_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (player_id, monster_id)
);
-- player_monsters(player_id) lookups use the UNIQUE (player_id, monster_id) index.
