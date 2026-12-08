-- Schema and seed data of the monsters service's own PostgreSQL server (db-monsters).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- The catalogue: read-only for every other service.

CREATE SCHEMA IF NOT EXISTS monsters_data;

CREATE TABLE monsters_data.monsters (
    id          bigserial PRIMARY KEY,
    name        text NOT NULL,
    element     text NOT NULL CHECK (element IN ('fire', 'water', 'nature', 'air', 'earth')),
    hp          integer NOT NULL CHECK (hp > 0),
    attack      integer NOT NULL CHECK (attack > 0),
    defence     integer NOT NULL CHECK (defence >= 0),
    rarity      text NOT NULL DEFAULT 'common' CHECK (rarity IN ('common', 'rare', 'epic', 'legendary')),
    description text NOT NULL DEFAULT ''
);

INSERT INTO monsters_data.monsters (name, element, hp, attack, defence, rarity, description) VALUES
    ('Cinderpup',   'fire',   45, 14, 6,  'common',    'A young ember hound that sparks when excited.'),
    ('Flameox',     'fire',   78, 22, 11, 'rare',      'Its horns glow hot enough to melt stone.'),
    ('Pyrelisk',    'fire',   95, 30, 14, 'epic',      'A serpent of living magma.'),
    ('Dewlet',      'water',  50, 12, 9,  'common',    'A droplet spirit that follows rivers.'),
    ('Tidefin',     'water',  82, 20, 15, 'rare',      'Rides the surf of coastal storms.'),
    ('Abyssmaw',    'water',  110, 28, 18, 'legendary', 'Guardian of the deepest trench.'),
    ('Sproutle',    'nature', 55, 13, 8,  'common',    'A walking sapling with a stubborn streak.'),
    ('Thornback',   'nature', 88, 21, 17, 'rare',      'Its bark hides a lattice of thorns.'),
    ('Verdantaur',  'nature', 120, 26, 20, 'epic',     'An ancient grove given four legs.'),
    ('Zephyrling',  'air',    40, 16, 5,  'common',    'Rides gusts and steals hats.'),
    ('Galecrow',    'air',    80, 24, 10, 'rare',      'Dives faster than its shadow.'),
    ('Terrabeetle', 'earth',  90, 17, 24, 'common',    'Armoured, patient and immovable.'),
    ('Stonehide',   'earth',  105, 19, 30, 'rare',     'Sleeps like a boulder, hits like an avalanche.');

