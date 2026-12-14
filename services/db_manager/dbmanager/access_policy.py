"""Who owns which data and who may do what. Pure data: no Flask, no SQL, no I/O.

This module is the single source for both the application checks (`authorize`) and the
database grants (`tools/build_db_access.py` generates db/access/<service>.sql from it), so the
two cannot drift apart.

Data is split per microservice, physically: every service that owns data has its OWN PostgreSQL
server (`db-<service>`, one schema `<service>_data` in it) and every calling service runs its
queries with its own role (`svc_<caller>`) on the server of the table it touches. A rule that
spans two servers (an id that points into another service's data, the result of an encounter) is
enforced by the db-manager, not by a foreign key (see `references.py` and `encounter_results.py`).
"""

from dataclasses import dataclass

from flask import abort


@dataclass(frozen=True)
class Table:
    """One table as the db-manager knows it: owner schema and the columns of each operation."""

    schema: str  # owner service's schema
    writable: frozenset  # columns accepted on INSERT
    system: frozenset = frozenset()  # columns the db-manager sets itself, never a caller
    updatable: frozenset = frozenset()  # columns accepted on PATCH
    encrypted: frozenset = frozenset()  # stored AES-256-GCM encrypted, never filterable
    incrementable: frozenset = frozenset()  # columns changed with `col = col + n`
    returned_on_increment: tuple = ()  # columns an increment may read back
    extra_filters: frozenset = frozenset()  # filterable columns beyond writable + id
    integer_filters: frozenset = frozenset()  # columns that accept `in.` filters

    @property
    def server(self) -> str:
        """The service whose PostgreSQL server holds the table (its schema is `<service>_data`)."""
        return self.schema.removesuffix("_data")

    @property
    def filterable(self) -> frozenset:
        """Columns a caller may filter or order by (the encrypted ones never)."""
        return (self.writable | {"id"} | self.extra_filters) - self.encrypted


def _t(schema, writable, **kwargs):
    """Shorthand to declare a Table with its column sets."""
    kwargs = {k: frozenset(v) if isinstance(v, (set, list)) else v for k, v in kwargs.items()}
    return Table(schema, frozenset(writable), **kwargs)


TABLES: dict[str, Table] = {
    "credentials": _t(
        "auth_data",
        {"player_id", "username", "password_hash", "registration_complete"},
        updatable={"registration_complete"},
        encrypted={"password_hash"},
        extra_filters={"created_at"},
        integer_filters={"id"},
    ),
    "revoked_tokens": _t("auth_data", {"jti", "player_id", "expires_at"}, integer_filters={"id"}),
    "players": _t(
        "players_data",
        {"id", "username", "display_name", "avatar", "faction"},
        updatable={"display_name", "avatar", "faction"},
        incrementable={"xp"},
        returned_on_increment=("id", "xp", "level"),
        extra_filters={"created_at", "level", "xp"},
        integer_filters={"level", "xp"},
    ),
    "player_monsters": _t(
        "players_data",
        {"player_id", "monster_id", "nickname", "source"},
        updatable={"nickname"},
        incrementable={"xp"},
        returned_on_increment=("id", "player_id", "xp", "level"),
        extra_filters={"acquired_at", "level", "xp"},
        integer_filters={"id", "monster_id", "level", "xp"},
    ),
    "battles": _t(
        "encounters_data",
        {"player_id", "team_id", "template_id", "wild_monster_id", "state"},
        updatable={"status", "turn", "state", "encounter_id", "updated_at"},
        extra_filters={"status", "turn", "encounter_id", "created_at", "updated_at"},
        integer_filters={"id", "team_id", "template_id", "wild_monster_id", "encounter_id"},
    ),
    "duels": _t(
        "encounters_data",
        {"challenger_id", "challenged_id", "challenger_name", "challenged_name", "challenger_team"},
        updatable={"status", "winner_id", "details", "resolved_at"},
        extra_filters={"status", "winner_id", "created_at", "resolved_at"},
        integer_filters={"id"},
    ),
    "friendships": _t(
        "players_data",
        {"requester_id", "addressee_id"},
        updatable={"status"},
        extra_filters={"status", "created_at"},
        integer_filters={"id"},
    ),
    "monsters": _t(
        "monsters_data",
        {"name", "element", "hp", "attack", "defence", "rarity", "description"},
        integer_filters={"id", "hp", "attack", "defence"},
    ),
    "teams": _t(
        "teams_data",
        {"player_id", "name"},
        updatable={"name"},
        extra_filters={"created_at"},
        integer_filters={"id"},
    ),
    "team_slots": _t(
        "teams_data",
        {"team_id", "slot", "player_monster_id"},
        integer_filters={"id", "team_id", "slot", "player_monster_id"},
    ),
    "encounter_templates": _t(
        "encounters_data",
        {"name", "wild_monster_id", "difficulty", "description"},
        integer_filters={"id", "wild_monster_id", "difficulty"},
    ),
    "encounters": _t(
        "encounters_data",
        {"player_id", "team_id", "template_id", "wild_monster_id", "outcome", "details"},
        system={"resolution_id"},  # ties the row to the two-phase commit that wrote it
        extra_filters={"created_at"},
        integer_filters={"id", "team_id", "template_id", "wild_monster_id"},
    ),
}

CALLERS = ("auth", "players", "monsters", "teams", "encounters", "history")

# What each service may ask the db-manager to do through the generic endpoints.
ACCESS: dict[str, dict[str, set[str]]] = {
    "auth": {
        "credentials": {"select", "insert", "update"},
        "revoked_tokens": {"select", "insert"},
    },
    "players": {
        "players": {"select", "insert", "update"},
        "player_monsters": {"select", "insert", "update"},
        "friendships": {"select", "insert", "update", "delete"},
        "monsters": {"select"},
    },
    "monsters": {"monsters": {"select"}},
    "teams": {
        "teams": {"select", "insert", "update", "delete"},
        "team_slots": {"select"},
    },
    "encounters": {
        "encounter_templates": {"select"},
        "monsters": {"select"},
        "encounters": {"select"},
        "battles": {"select"},
        "duels": {"select", "insert"},
    },
    "history": {"encounters": {"select"}},
}

# Extra rights used only by the domain endpoints (never by the generic ones): replacing the
# slots of a team inside one transaction, which also checks that the monsters are owned.
DEDICATED_RIGHTS: dict[str, dict[str, set[str]]] = {
    "teams": {"team_slots": {"insert", "delete"}, "player_monsters": {"select"}},
    # Applying an encounter's result (reward, experience): the encounters service has no right
    # on these tables; its request runs the player's part as the players role.
    # `players` increments the experience when an encounter ends, and so do the player's monsters
    # that fought in it (encounter_results.py): nothing else can change an experience.
    "players": {"players": {"increment"}, "player_monsters": {"increment"}},
    # Written only by the encounter routes: a battle is opened, advanced and closed there (the
    # turn check makes parallel actions safe), a duel is settled there; neither is a generic write.
    "encounters": {
        "encounters": {"insert"},
        "battles": {"insert", "update"},
        "duels": {"update"},
    },
    "auth": {
        "revoked_tokens": {"delete"}
    },  # purge of expired entries only (see revocation_cleanup.py)
}

# Ids that point into another service's data. No foreign key can span two servers, so the
# db-manager checks, before it writes, that the target exists (see `references.py`):
# table -> {column: referenced table}.
REFERENCES: dict[str, dict[str, str]] = {
    "player_monsters": {"monster_id": "monsters"},
    "teams": {"player_id": "players"},
    "encounters": {"wild_monster_id": "monsters"},
}

SERVERS = tuple(sorted({spec.server for spec in TABLES.values()}))

ACTIONS = {"select", "insert", "update", "increment", "delete"}


def role_for(caller: str) -> str:
    """The PostgreSQL role a caller's statements run as."""
    return f"svc_{caller}"


def server_for(table: str) -> str:
    """The service (and so the PostgreSQL server `db-<service>`) that owns a table."""
    return TABLES[table].server


def authorize(caller: str, table, action) -> None:
    """Abort with 403 unless `caller` may perform `action` on `table`."""
    if (
        not isinstance(table, str)
        or not isinstance(action, str)
        or action not in ACCESS.get(caller, {}).get(table, set())
    ):
        abort(403, f"{caller} may not {action} {table}")


def table_spec(table: str) -> Table:
    """The declaration of a table, or a 404 for an unknown table name."""
    spec = TABLES.get(table)
    if spec is None:
        abort(403, f"unknown table '{table}'")
    return spec
