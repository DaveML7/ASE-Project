"""Single definition of how a monster is exposed by every service."""

IMAGE_PATH = "/monsters/{id}/image"
# The database derives a monster's level as 1 + xp / MONSTER_XP_PER_LEVEL (db/schema/players.sql).
MONSTER_XP_PER_LEVEL = 100
# A monster stops levelling at this level (the schema uses LEAST(10, ...); xp keeps counting).
MONSTER_MAX_LEVEL = 10


def monster_public(monster: dict) -> dict:
    """Catalogue monster as seen by clients (and stored in encounter snapshots)."""
    return {
        "id": monster["id"],
        "name": monster["name"],
        "element": monster["element"],
        "hp": monster["hp"],
        "attack": monster["attack"],
        "defence": monster["defence"],
        "rarity": monster["rarity"],
        "description": monster["description"],
        "image_url": IMAGE_PATH.format(id=monster["id"]),
    }


def collection_entry(owned: dict, monster: dict) -> dict:
    """A monster owned by a player: catalogue data plus the player's own fields."""
    entry = monster_public(monster)
    entry.pop("id")
    return {
        "player_monster_id": owned["id"],
        "monster_id": monster["id"],
        **entry,
        "nickname": owned["nickname"],
        "level": owned["level"],
        "xp": owned["xp"],
        "level_start_xp": (owned["level"] - 1) * MONSTER_XP_PER_LEVEL,
        "next_level_xp": (
            None if owned["level"] >= MONSTER_MAX_LEVEL else owned["level"] * MONSTER_XP_PER_LEVEL
        ),
    }
