"""players: profile, saved progress, the personal collection and the starter choice (US-03, US-06,
US-07, US-09)."""

from uuid import UUID

from ase_common import (
    DB,
    DbError,
    collection_entry,
    create_app,
    error,
    is_row_id,
    owned_resource,
    require_jwt,
    require_service,
    with_json_body,
)
from flask import g, jsonify
from player_creation import provision_player, starter_candidates

app = create_app("players")
db = DB()
MAX_NICKNAME = 30


def _training_points(player: dict, owned: list[dict]) -> int:
    """Unspent training points: one per player level above 1, one spent per monster level above 1
    (the db-manager applies the same rule when it trains a monster, under a lock)."""
    return player["level"] - 1 - sum(entry["level"] - 1 for entry in owned)


def _collection(player_id: str) -> list[dict]:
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


@app.post("/internal/players")
@require_service("auth")
@with_json_body
def create_player(body):
    """POST /internal/players (auth only): create the player and the starter monsters."""
    if not isinstance(body.get("username"), str) or not body["username"].strip():
        return error(400, "player_id and username are required")
    try:
        player_id = str(UUID(str(body.get("player_id"))))
    except ValueError:
        return error(400, "player_id must be a UUID")
    username = body["username"].strip()
    first = body.get("first_monster_id")
    if first is not None and not is_row_id(first):
        return error(400, "first_monster_id must be a positive integer")

    return provision_player(db, player_id, username, first)


@app.get("/internal/starter-candidates")
@require_service("auth")
def internal_starter_candidates():
    """GET /internal/starter-candidates (auth only): the monsters a new player may pick first."""
    return jsonify(monster_ids=starter_candidates(db))


@app.get("/internal/players/<player_id>/monsters")
@require_service("teams", "encounters")
@require_jwt
def internal_collection(player_id: str):
    """GET /internal/players/<id>/monsters: a collection read by another service (owner token)."""
    # The caller must hold the OWNER's own token: a service cannot read anyone else's data.
    if g.player_id != player_id:
        return error(403, "the token does not belong to that player")
    return jsonify(_collection(player_id))


@app.get("/players/me")
@require_jwt
def profile():
    """GET /players/me: profile and progress of the caller."""
    player = db.get("players", g.player_id)
    if player is None:
        return error(404, "player profile not found")
    owned = db.select("player_monsters", player_id=g.player_id, order_by="id", limit=500)
    return jsonify(
        player_id=player["id"],
        username=player["username"],
        avatar=player["avatar"],
        faction=player["faction"],
        level=player["level"],
        xp=player["xp"],
        monsters_owned=len(owned),
        training_points=_training_points(player, owned),
    )


@app.patch("/players/me")
@require_jwt
@with_json_body
def update_profile(body):
    """PATCH /players/me: change the avatar and the faction."""
    changes = {}
    if "avatar" in body:
        avatar = body["avatar"]
        if not isinstance(avatar, str) or not 1 <= len(avatar.strip()) <= 40:
            return error(400, "avatar must be a string of 1-40 characters")
        changes["avatar"] = avatar.strip()
    if "faction" in body:
        faction = body["faction"]  # null clears it
        if faction is not None and (not isinstance(faction, str) or len(faction.strip()) > 40):
            return error(400, "faction must be null or a string of at most 40 characters")
        changes["faction"] = (faction or "").strip() or None
    if not changes:
        return error(400, "nothing to update")
    player = db.update("players", g.player_id, changes)
    if player is None:
        return error(404, "player profile not found")
    return jsonify(
        player_id=player["id"],
        username=player["username"],
        avatar=player["avatar"],
        faction=player["faction"],
        level=player["level"],
        xp=player["xp"],
    )


@app.get("/players/me/monsters")
@require_jwt
def collection():
    """GET /players/me/monsters: the caller's collection with each monster's characteristics."""
    return jsonify(_collection(g.player_id))


@app.patch("/players/me/monsters/<id:monster_id>")
@require_jwt
@owned_resource(
    lambda monster_id: db.get("player_monsters", monster_id),
    not_found="monster not found",
    key="monster",
)
@with_json_body
def customize_monster(body, monster):
    """PATCH /players/me/monsters/<id>: give one of the caller's monsters a nickname (US-13)."""
    if set(body) != {"nickname"}:
        return error(400, "only 'nickname' can be changed")
    nickname = body["nickname"]  # null removes it
    if nickname is not None:
        if not isinstance(nickname, str) or not 1 <= len(nickname.strip()) <= MAX_NICKNAME:
            return error(400, f"nickname must be null or a string of 1-{MAX_NICKNAME} characters")
        if any(ord(char) < 32 or ord(char) == 127 for char in nickname):
            return error(400, "nickname must not contain control characters")
        nickname = nickname.strip()
    updated = db.update("player_monsters", monster["id"], {"nickname": nickname})
    return jsonify(player_monster_id=updated["id"], nickname=updated["nickname"])


@app.post("/players/me/monsters/<id:monster_id>/train")
@require_jwt
@owned_resource(
    lambda monster_id: db.get("player_monsters", monster_id),
    not_found="monster not found",
    key="monster",
)
def train_monster(monster):
    """POST /players/me/monsters/<id>/train: spend a training point to raise the monster's level."""
    try:
        return jsonify(db.train_monster(g.player_id, monster["id"]))
    except DbError as exc:
        if exc.status_code == 409:
            return error(409, "no training points left, or the monster is at the maximum level")
        raise
