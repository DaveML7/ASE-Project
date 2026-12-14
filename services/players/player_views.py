"""How the players service shows a player and the collection: the profile with the progress to the
next level, and the owned monsters joined with the catalogue. Shared by the routes in `app.py`."""

from ase_common import collection_entry

# The database derives the level as 1 + xp / XP_PER_LEVEL (db/schema/players.sql); the profile
# also says where the next level starts, so no client has to know the rule.
XP_PER_LEVEL = 100


def profile_view(db, player: dict) -> dict:
    """The profile as every route returns it: identity, appearance and progress."""
    owned = db.count("player_monsters", player_id=player["id"])  # a number, not 500 rows
    return {
        "player_id": player["id"],
        "username": player["username"],
        "display_name": player["display_name"],
        "avatar": player["avatar"],
        "faction": player["faction"],
        "level": player["level"],
        "xp": player["xp"],
        "monsters_owned": owned,
        "level_start_xp": (player["level"] - 1) * XP_PER_LEVEL,
        "next_level_xp": player["level"] * XP_PER_LEVEL,
    }


def collection_of(db, player_id: str) -> list[dict]:
    """Player monsters joined with the (cached) catalogue."""
    owned = db.select("player_monsters", player_id=player_id, order_by="id", limit=500)
    if not owned:
        return []
    catalogue = db.catalogue_by_id()  # cached index: no O(catalogue) dict rebuilt per request
    return [
        collection_entry(entry, catalogue[entry["monster_id"]])
        for entry in owned
        if entry["monster_id"] in catalogue
    ]
