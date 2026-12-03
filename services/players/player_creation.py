"""Creating a player with the starter monsters, idempotently (US-06).

The auth service may retry a registration (a lost answer, a restart): provisioning the same
identity twice must give the same result and never a second set of starters.
"""

from ase_common import DbError, error

STARTER_MONSTERS = 3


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


def provision_player(db, player_id: str, username: str):
    """The player and the starters in ONE transaction. Returns a Flask answer."""
    if db.get("players", player_id) is not None:
        return _already_provisioned(db, player_id, username)

    starters = db.catalogue()[:STARTER_MONSTERS]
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
