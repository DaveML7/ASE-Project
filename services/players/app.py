"""players: profile, saved progress, the personal collection, the starter choice, monster training
and friends (US-03, US-06, US-07, US-09, US-13, US-26)."""

from uuid import UUID

from ase_common import (
    DB,
    DbError,
    collection_entry,
    create_app,
    created,
    error,
    is_row_id,
    owned_resource,
    require_jwt,
    require_service,
    with_json_body,
)
from flask import g, jsonify
from friend_list import MAX_RELATIONS, involves, public_relation
from player_creation import provision_player, starter_candidates

app = create_app("players")
db = DB()
MAX_NICKNAME = 30
# The database derives the level as 1 + xp / XP_PER_LEVEL (db/schema/players.sql); the profile
# also says where the next level starts, so no client has to know the rule.
XP_PER_LEVEL = 100


def _training_points(player: dict, owned: list[dict]) -> int:
    """Unspent training points: one per player level above 1, one spent per monster level above 1
    (the db-manager applies the same rule when it trains a monster, under a lock)."""
    return player["level"] - 1 - sum(entry["level"] - 1 for entry in owned)


def _profile_view(player: dict) -> dict:
    """The profile as every route returns it: identity, appearance, progress and training points."""
    owned = db.select("player_monsters", player_id=player["id"], order_by="id", limit=500)
    return {
        "player_id": player["id"],
        "username": player["username"],
        "avatar": player["avatar"],
        "faction": player["faction"],
        "level": player["level"],
        "xp": player["xp"],
        "monsters_owned": len(owned),
        "training_points": _training_points(player, owned),
        "level_start_xp": (player["level"] - 1) * XP_PER_LEVEL,
        "next_level_xp": player["level"] * XP_PER_LEVEL,
    }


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
    return jsonify(_profile_view(player))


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
    return jsonify(_profile_view(player))


@app.get("/players/me/monsters")
@require_jwt
def collection():
    """GET /players/me/monsters: the caller's collection with each monster's characteristics."""
    return jsonify(_collection(g.player_id))


# One of the caller's own monsters (404 for a missing one and for somebody else's).
my_monster = owned_resource(
    lambda monster_id: db.get("player_monsters", monster_id),
    not_found="monster not found",
    key="monster",
)


@app.patch("/players/me/monsters/<id:monster_id>")
@require_jwt
@with_json_body  # a malformed body is refused before the database is read
@my_monster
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
@my_monster
def train_monster(monster):
    """POST /players/me/monsters/<id>/train: spend a training point to raise the monster's level."""
    try:
        return jsonify(db.train_monster(g.player_id, monster["id"]))
    except DbError as exc:
        if exc.status_code == 409:
            return error(409, "no training points left, or the monster is at the maximum level")
        raise


@app.get("/players/me/friends")
@require_jwt
def friends():
    """GET /players/me/friends: friends, requests I sent and requests I received (US-26)."""
    return jsonify([public_relation(row) for row in db.friendships_of(g.player_id)])


@app.get("/internal/players/<player_id>/friends")
@require_service("encounters")
@require_jwt
def internal_friends(player_id: str):
    """GET /internal/players/<id>/friends: the accepted friends, read by the encounters service
    (owner token: a service cannot read anyone else's friends)."""
    if g.player_id != player_id:
        return error(403, "the token does not belong to that player")
    return jsonify(
        [
            {"player_id": str(row["other_id"]), "username": row["username"]}
            for row in db.friendships_of(player_id)
            if row["status"] == "accepted"
        ]
    )


@app.post("/players/me/friends")
@require_jwt
@with_json_body
def add_friend(body):
    """POST /players/me/friends: ask a player, by username, to be a friend. If that player already
    asked me, the two requests meet and we are friends at once."""
    username = body.get("username")
    if not isinstance(username, str) or not 1 <= len(username.strip()) <= 40:
        return error(400, "username must be a string of 1-40 characters")
    found = db.select("players", username=username.strip().lower(), limit=1)
    if not found:
        return error(404, "player not found")
    other = found[0]["id"]
    if other == g.player_id:
        return error(400, "you cannot add yourself")
    relations = db.friendships_of(g.player_id)
    existing = next((row for row in relations if str(row["other_id"]) == other), None)
    if existing is not None:
        if existing["status"] == "pending" and not existing["requested_by_me"]:
            db.update("friendships", existing["id"], {"status": "accepted"})
            return jsonify(friendship_id=existing["id"], status="friend")
        return error(409, "you already have a friendship or a request with that player")
    if len(relations) >= MAX_RELATIONS:
        return error(409, f"at most {MAX_RELATIONS} friends and open requests")
    try:
        row = db.insert("friendships", {"requester_id": g.player_id, "addressee_id": other})
    except DbError as exc:
        if exc.conflicts_with("friendships_pair_idx"):  # the other player asked at the same moment
            return error(409, "you already have a friendship or a request with that player")
        raise
    return created({"friendship_id": row["id"], "status": "outgoing"}, "/players/me/friends")


@app.post("/players/me/friends/<id:friendship_id>/accept")
@require_jwt
def accept_friend(friendship_id: int):
    """POST /players/me/friends/<id>/accept: accept a request somebody sent me."""
    row = db.get("friendships", friendship_id)
    if row is None or not involves(row, g.player_id):
        return error(404, "friend request not found")
    if str(row["addressee_id"]) != g.player_id or row["status"] != "pending":
        return error(409, "only a pending request sent to you can be accepted")
    db.update("friendships", friendship_id, {"status": "accepted"})
    return jsonify(friendship_id=friendship_id, status="friend")


@app.delete("/players/me/friends/<id:friendship_id>")
@require_jwt
def remove_friend(friendship_id: int):
    """DELETE /players/me/friends/<id>: remove a friend, decline a request or cancel mine."""
    row = db.get("friendships", friendship_id)
    if row is None or not involves(row, g.player_id):
        return error(404, "friendship not found")
    db.delete("friendships", friendship_id)
    return "", 204
