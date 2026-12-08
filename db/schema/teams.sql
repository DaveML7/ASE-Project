-- Schema and seed data of the teams service's own PostgreSQL server (db-teams).
-- Executed once, on the first start of that server's container (docker compose down -v resets).
-- player_id and player_monster_id point into the players service's server: checked by the db-manager.

CREATE SCHEMA IF NOT EXISTS teams_data;

CREATE TABLE teams_data.teams (
    id         bigserial PRIMARY KEY,
    player_id  uuid NOT NULL,  -- no foreign key: the players live on another server
    name       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- A player owns at most 20 teams (the same number as TEAMS_PER_PLAYER in the teams service).
-- Enforced here, under a per-player lock, so that parallel requests cannot go past it.
CREATE FUNCTION teams_data.enforce_team_limit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.player_id::text, 0));
    IF (SELECT count(*) FROM teams_data.teams WHERE player_id = NEW.player_id) >= 20 THEN
        RAISE EXCEPTION 'team limit reached' USING ERRCODE = '23514', CONSTRAINT = 'teams_per_player_limit';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER teams_per_player_limit BEFORE INSERT ON teams_data.teams
    FOR EACH ROW EXECUTE FUNCTION teams_data.enforce_team_limit();

CREATE TABLE teams_data.team_slots (
    id                bigserial PRIMARY KEY,
    team_id           bigint NOT NULL REFERENCES teams_data.teams(id) ON DELETE CASCADE,
    slot              integer NOT NULL CHECK (slot BETWEEN 1 AND 3),
    player_monster_id bigint NOT NULL,  -- owned by the team's player: checked by the db-manager
    UNIQUE (team_id, slot),
    UNIQUE (team_id, player_monster_id)
);

CREATE INDEX teams_player_idx ON teams_data.teams (player_id);
