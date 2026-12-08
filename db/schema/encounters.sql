-- Schema and seed data of the encounters service's own PostgreSQL server (db-encounters).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- Wild monsters and players are on other servers: their ids are plain columns.

CREATE SCHEMA IF NOT EXISTS encounters_data;

CREATE TABLE encounters_data.encounter_templates (
    id              bigserial PRIMARY KEY,
    name            text NOT NULL,
    wild_monster_id bigint NOT NULL,
    difficulty      integer NOT NULL DEFAULT 1 CHECK (difficulty BETWEEN 1 AND 5),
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
    outcome         text NOT NULL CHECK (outcome IN ('win', 'loss')),
    details         jsonb NOT NULL DEFAULT '{}'::jsonb,
    resolution_id   uuid UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX encounters_player_created_idx ON encounters_data.encounters (player_id, created_at DESC, id DESC);

INSERT INTO encounters_data.encounter_templates (name, wild_monster_id, difficulty, description) VALUES
    ('Forest Ambush',   7,  1, 'A Sproutle blocks the trail through the woods.'),
    ('River Crossing',  4,  2, 'Something stirs beneath the shallows.'),
    ('Ashfall Ridge',   2,  3, 'A Flameox patrols the ridge above the vents.'),
    ('Skyline Duel',    11, 4, 'A Galecrow circles, looking for a challenger.'),
    ('Deep Trench',     6,  5, 'An Abyssmaw rises from the dark water.');
