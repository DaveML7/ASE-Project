"""players: profile, saved progress, the personal collection (monsters level up on their own by
fighting), the starter choice and friends (US-03, US-06, US-07, US-09, US-13, US-26)."""

from uuid import UUID

from ase_common import (
    DB,
    DbError,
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
from player_views import (  # noqa: F401 - XP_PER_LEVEL is read by tests
    XP_PER_LEVEL,
    collection_of,
    profile_view,
)
from profile_update import profile_changes

app = create_app("players")
db = DB()
MAX_NICKNAME = 30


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
    return jsonify(collection_of(db, player_id))


@app.get("/players/me")
@require_jwt
def profile():
    """GET /players/me: Profile and progress of the signed-in player.

    :return: 200 OK: The profile.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    player = db.get("players", g.player_id)
    if player is None:
        return error(404, "player profile not found")
    return jsonify(profile_view(db, player))


@app.patch("/players/me")
@require_jwt
@with_json_body
def update_profile(body):
    """PATCH /players/me: Change the display name, the avatar and the faction.

    Only those three can be changed (the username is the login and stays fixed); any other field is
    ignored. `display_name` and `faction` accept `null` to clear them. The faction is one of the five
    elements and makes monsters of that element likelier as the reward of a win. Level and experience
    are changed only by encounters.

    :param body: JSON object; optional: display_name, avatar, faction
    :return: 200 OK: The updated profile.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        400, 401 (the usual JSON error: bad input, no token, rate limit)
    """
    changes, problem = profile_changes(body)
    if problem:
        return error(400, problem)
    player = db.update("players", g.player_id, changes)
    if player is None:
        return error(404, "player profile not found")
    return jsonify(profile_view(db, player))


@app.get("/internal/players/<player_id>/faction")
@require_service("encounters")
@require_jwt
def internal_faction(player_id: str):
    """GET /internal/players/<id>/faction: the faction of the player (owner token), for the reward draw."""
    if g.player_id != player_id:
        return error(403, "the token does not belong to that player")
    player = db.get("players", player_id)
    return jsonify(faction=player["faction"] if player else None)


@app.get("/players/me/monsters")
@require_jwt
def collection():
    """GET /players/me/monsters: The monsters the player owns.

    Each entry is a catalogue monster plus the player's own data (nickname, level and
    experience).

    :return: 200 OK: The collection, oldest first.
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    return jsonify(collection_of(db, g.player_id))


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
    """PATCH /players/me/monsters/<id:monster_id>: Give one of the player's monsters a nickname (US-13).

    Only `nickname` can be changed (1-30 characters, no control characters); `null` removes it.
    A monster of another player is a 404, like one that does not exist.

    :param player_monster_id: path parameter, Id of one of the monsters in the player's collection (`player_monster_id`).
    :param body: JSON object; required: nickname
    :return: 200 OK: The monster with its new nickname.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        400, 401 (the usual JSON error: bad input, no token, rate limit)
    """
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


@app.get("/players/me/friends")
@require_jwt
def friends():
    """GET /players/me/friends: Friends and friend requests of the player (US-26).

    Every relationship of the player, oldest first: `friend` (accepted), `outgoing` (a request
    the player sent) and `incoming` (a request to accept or decline).

    :return: 200 OK: The relationships.
        401 (the usual JSON error: bad input, no token, rate limit)
    """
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
    """POST /players/me/friends: Ask a player to be a friend (US-26).

    The player is named by username. If that player has already asked the caller, the two
    requests meet and they become friends at once (answer `200`, status `friend`). A player has
    at most 50 friends and open requests.

    :param body: JSON object; required: username
    :return: 201 Created: The request was sent.
        200 OK: The other player had already asked: you are friends now.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        400, 401 (the usual JSON error: bad input, no token, rate limit)
    """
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


@app.patch("/players/me/friends/<id:friendship_id>")
@require_jwt
@with_json_body
def answer_friend_request(body, friendship_id: int):
    """PATCH /players/me/friends/<id:friendship_id>: Accept a friend request somebody sent to the player (US-26).

    The only change a client can ask for is `{"status": "accepted"}`; declining is `DELETE`.

    :param friendship_id: path parameter, Id of a friendship or friend request of the player.
    :param body: JSON object; required: status ("accepted")
    :return: 200 OK: You are friends now.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        409 Conflict: The request is valid but the current state of the resource refuses it.
        400, 401 (the usual JSON error: bad input, no token, rate limit)
    """
    if body.get("status") != "accepted" or set(body) != {"status"}:
        return error(400, 'the only change allowed is {"status": "accepted"}')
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
    """DELETE /players/me/friends/<id:friendship_id>: Remove a friend, decline a request or cancel one the player sent (US-26).

    :param friendship_id: path parameter, Id of a friendship or friend request of the player.
    :return: 204 No Content: Removed.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    row = db.get("friendships", friendship_id)
    if row is None or not involves(row, g.player_id):
        return error(404, "friendship not found")
    db.delete("friendships", friendship_id)
    return "", 204
