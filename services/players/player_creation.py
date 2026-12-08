"""Creating a player with the starter monsters, idempotently (US-06, US-07).

The auth service may retry a registration (a lost answer, a restart): provisioning the same
identity twice must give the same result and never a second set of starters.
"""

from ase_common import DbError, error

STARTER_MONSTERS = 3
STARTER_RARITY = "common"  # the monsters a new player may choose as the first one (US-07)


def starter_candidates(db) -> list[int]:
    """The ids of the monsters a new player may pick as the first one: the common ones."""
    return [m["id"] for m in db.catalogue() if m["rarity"] == STARTER_RARITY]


def choose_starters(db, first_monster_id: int | None) -> list[dict] | None:
    """The three starter monsters: the chosen one first, then the default ones (lowest ids).

    :return: None if `first_monster_id` is not one of the starter candidates
    """
    catalogue = db.catalogue()
    if first_monster_id is None:
        return catalogue[:STARTER_MONSTERS]
    chosen = next(
        (m for m in catalogue if m["id"] == first_monster_id and m["rarity"] == STARTER_RARITY),
        None,
    )
    if chosen is None:
        return None
    others = [m for m in catalogue if m["id"] != chosen["id"]]
    return [chosen, *others[: STARTER_MONSTERS - 1]]


def _summary(player_id: str, username: str, starters: list[int]) -> dict:
    """The answer of a provisioning: ids and starter monsters."""
    return {"player_id": player_id, "username": username, "starter_monsters": starters}


def _already_provisioned(db, player_id: str, username: str):
    """The existing player's summary, or 409 if the id belongs to another name."""
    player = db.get("players", player_id)
    if player is None or player["username"] != username:
        return error(409, "player identity already in use")
    rows = db.select(
        "player_monsters", player_id=player_id, source="starter", limit=STARTER_MONSTERS
    )
    return _summary(player_id, username, [row["monster_id"] for row in rows])


def provision_player(db, player_id: str, username: str, first_monster_id: int | None = None):
    """The player and the starters in ONE transaction. Returns a Flask answer."""
    if db.get("players", player_id) is not None:
        return _already_provisioned(db, player_id, username)

    starters = choose_starters(db, first_monster_id)
    if starters is None:
        return error(400, "first_monster_id must be one of the starter candidates")
    operations = [
        {"op": "insert", "table": "players", "values": {"id": player_id, "username": username}}
    ]
    operations += [
        {
            "op": "insert",
            "table": "player_monsters",
            "values": {"player_id": player_id, "monster_id": monster["id"], "source": "starter"},
        }
        for monster in starters
    ]
    try:
        db.batch(operations)
    except DbError as exc:
        if exc.conflicts_with("players_pkey") or exc.conflicts_with("players_username_key"):
            return _already_provisioned(db, player_id, username)
        raise
    return _summary(player_id, username, [monster["id"] for monster in starters]), 201
