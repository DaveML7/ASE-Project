-- Schema and seed data of the players service's own PostgreSQL server (db-players).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- monster_id points into the monsters service's server: checked by the db-manager.

CREATE SCHEMA IF NOT EXISTS players_data;

CREATE TABLE players_data.players (
    id          uuid PRIMARY KEY,
    username    text NOT NULL UNIQUE CHECK (username = lower(username)),
    display_name text CHECK (display_name IS NULL OR char_length(display_name) BETWEEN 1 AND 30),
    avatar      text NOT NULL DEFAULT 'default',
    faction     text CHECK (faction IN ('fire', 'water', 'nature', 'air', 'earth')),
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
    -- A monster earns experience when it fights in a team; its level is derived like the player's
    -- (no service can write it). MONSTER_XP_PER_LEVEL in ase_common/monster_serializer.py says the same.
    xp         integer NOT NULL DEFAULT 0 CHECK (xp >= 0),
    level      integer GENERATED ALWAYS AS (LEAST(10, 1 + xp / 100)) STORED,
    source     text NOT NULL DEFAULT 'starter',
    acquired_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (player_id, monster_id)
);
-- player_monsters(player_id) lookups use the UNIQUE (player_id, monster_id) index.

-- Friends (US-26): a request is `pending` until the addressee accepts it. A pair of players has at
-- most one row, whoever asked first (the unique index ignores the direction).
CREATE TABLE players_data.friendships (
    id           bigserial PRIMARY KEY,
    requester_id uuid NOT NULL REFERENCES players_data.players(id) ON DELETE CASCADE,
    addressee_id uuid NOT NULL REFERENCES players_data.players(id) ON DELETE CASCADE,
    status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK (requester_id <> addressee_id)
);

CREATE UNIQUE INDEX friendships_pair_idx ON players_data.friendships
    (least(requester_id, addressee_id), greatest(requester_id, addressee_id));
CREATE INDEX friendships_requester_idx ON players_data.friendships (requester_id);
CREATE INDEX friendships_addressee_idx ON players_data.friendships (addressee_id);
