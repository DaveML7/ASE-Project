"""players: profile, saved progress and the personal collection (US-03, US-06, US-09)."""

from uuid import UUID

from ase_common import (
    DB,
    collection_entry,
    create_app,
    error,
    require_jwt,
    require_service,
    with_json_body,
)
from flask import g, jsonify
from player_creation import provision_player

app = create_app("players")
db = DB()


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

    return provision_player(db, player_id, username)


@app.get("/internal/players/<player_id>/monsters")
@require_service("teams", "encounters")
@require_jwt
def internal_collection(player_id: str):
    """GET /internal/players/<id>/monsters: a collection read for another service, with the owner's token."""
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
    return jsonify(
        player_id=player["id"],
        username=player["username"],
        avatar=player["avatar"],
        faction=player["faction"],
        level=player["level"],
        xp=player["xp"],
        monsters_owned=db.count("player_monsters", player_id=g.player_id),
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
