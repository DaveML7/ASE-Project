-- Schema and seed data of the encounters service's own PostgreSQL server (db-encounters).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- Wild monsters and players are on other servers: their ids are plain columns.

CREATE SCHEMA IF NOT EXISTS encounters_data;

CREATE TABLE encounters_data.encounter_templates (
    id              bigserial PRIMARY KEY,
    name            text NOT NULL,
    wild_monster_id bigint NOT NULL,
    difficulty      integer NOT NULL DEFAULT 1 CHECK (difficulty BETWEEN 1 AND 10),
    description     text NOT NULL DEFAULT ''
);

-- No FK on team_id: a team may be edited or deleted later, history must survive.
-- The resolved team is snapshotted inside details.
-- resolution_id names the two-phase commit that wrote the row: this row IS the commit decision
-- of that transaction (see services/db_manager/dbmanager/encounter_results.py).
CREATE TABLE encounters_data.encounters (
    id              bigserial PRIMARY KEY,
    player_id       uuid NOT NULL,
    team_id         bigint NOT NULL,
    template_id     bigint NOT NULL,
    wild_monster_id bigint NOT NULL,
    outcome         text NOT NULL CHECK (outcome IN ('win', 'loss', 'fled')),
    details         jsonb NOT NULL DEFAULT '{}'::jsonb,
    resolution_id   uuid UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- Interactive battles (US-21, US-22): an open encounter that the player plays action by action.
-- `turn` is a version number: an action is saved only if the turn is still the one it was
-- computed from, so two parallel actions cannot both apply. The result of a finished battle is
-- an ordinary row of `encounters` (encounter_id), written together with the player's reward.
CREATE TABLE encounters_data.battles (
    id              bigserial PRIMARY KEY,
    player_id       uuid NOT NULL,
    team_id         bigint NOT NULL,
    template_id     bigint NOT NULL,
    wild_monster_id bigint NOT NULL,
    status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'finished', 'abandoned')),
    turn            integer NOT NULL DEFAULT 0,
    state           jsonb NOT NULL,
    encounter_id    bigint REFERENCES encounters_data.encounters(id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

-- A player has at most one open battle.
CREATE UNIQUE INDEX battles_one_open_per_player_idx ON encounters_data.battles (player_id) WHERE status = 'open';
CREATE INDEX battles_player_idx ON encounters_data.battles (player_id, id DESC);

-- Friendly duels (US-27): the challenger's team is saved when the challenge is made, so the friend
-- can answer later with a team of their own and nobody ever reads the other's data. A duel gives
-- no experience and no reward (it cannot be farmed between two friends).
CREATE TABLE encounters_data.duels (
    id              bigserial PRIMARY KEY,
    challenger_id   uuid NOT NULL,
    challenged_id   uuid NOT NULL,
    challenger_name text NOT NULL,
    challenged_name text NOT NULL,
    challenger_team jsonb NOT NULL,
    status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'resolved', 'declined')),
    winner_id       uuid,
    details         jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    resolved_at     timestamptz,
    CHECK (challenger_id <> challenged_id)
);

CREATE UNIQUE INDEX duels_one_pending_per_pair_idx ON encounters_data.duels (challenger_id, challenged_id) WHERE status = 'pending';
CREATE INDEX duels_challenger_idx ON encounters_data.duels (challenger_id, id DESC);
CREATE INDEX duels_challenged_idx ON encounters_data.duels (challenged_id, id DESC);

CREATE INDEX encounters_player_created_idx ON encounters_data.encounters (player_id, created_at DESC, id DESC);

-- Ten templates, one per difficulty: the wild monster is stronger at every step and the rules
-- (docs/game-rules.md, "Balance") scale the fight with the difficulty.
INSERT INTO encounters_data.encounter_templates (name, wild_monster_id, difficulty, description) VALUES
    ('Forest Ambush',     7,  1, 'A Sproutle blocks the trail through the woods.'),
    ('River Crossing',    4,  2, 'Something stirs beneath the shallows.'),
    ('Quarry Wall',      12,  3, 'A Terrabeetle guards the quarry with its armoured shell.'),
    ('Ashfall Ridge',     2,  4, 'A Flameox patrols the ridge above the vents.'),
    ('Skyline Duel',     11,  5, 'A Galecrow circles, looking for a challenger.'),
    ('Tidal Gate',        5,  6, 'A Tidefin holds the flooded gate between two reefs.'),
    ('Thorn Grove',       8,  7, 'A Thornback shakes the canopy of the old grove.'),
    ('Stonehide Cliffs', 13,  8, 'A Stonehide blocks the pass and will not be moved.'),
    ('Verdant Heart',     9,  9, 'A Verdantaur rises where the forest is oldest.'),
    ('Deep Trench',       6, 10, 'An Abyssmaw rises from the dark water.');
