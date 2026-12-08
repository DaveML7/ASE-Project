"""The registration flow: create the credential, then the player, and finish only when both exist.

The credential is written first as *pending*; a timeout after the players service committed
keeps the pending credential, so a retry with the same password reuses the same player id and
never leaves a half-created account behind.
"""

import uuid

import requests
from ase_common import JWT_TTL_SECONDS, DbError, created, error, issue_token
from password_hashing import hash_password, verify_password


def register_account(
    db, call_service, username: str, password: str, first_monster_id: int | None = None
):
    """Create an account in two steps (credential, then player) and finish only when both exist.

    :param db: db-manager client
    :param call_service: function used to call the players service
    :param first_monster_id: the starter monster the player chose (US-07), if any
    :return: a 201 with the token, 409 if the name is taken, 503 if the player could not be created
    """
    if first_monster_id is not None:  # refuse a bad choice before anything is written
        try:
            candidates = call_service("players", "GET", "/internal/starter-candidates")
            candidate_ids = candidates.json()["monster_ids"] if candidates.ok else None
        except requests.RequestException:
            candidate_ids = None
        if candidate_ids is None:
            return error(503, "could not check the starter monsters, retry")
        if first_monster_id not in candidate_ids:
            return error(400, f"first_monster_id must be one of {candidate_ids}")
    rows = db.select("credentials", username=username, limit=1)
    if rows:
        credential = rows[0]
        if credential["registration_complete"] or not verify_password(
            credential["password_hash"], password
        ):
            return error(409, "username already taken")
    else:
        try:
            credential = db.insert(
                "credentials",
                {
                    "player_id": str(uuid.uuid4()),
                    "username": username,
                    "password_hash": hash_password(password),
                    "registration_complete": False,
                },
            )
        except DbError as exc:
            if exc.conflicts_with("credentials_username_key"):
                return error(409, "username already taken")
            raise

    # A timeout may follow a commit. Keep the pending credential so a retry uses the same ID.
    player_id = str(credential["player_id"])
    try:
        response = call_service(
            "players",
            "POST",
            "/internal/players",
            json={
                "player_id": player_id,
                "username": username,
                **({"first_monster_id": first_monster_id} if first_monster_id else {}),
            },
        )
        player_created = response.status_code in {200, 201}
    except requests.RequestException:
        player_created = False
    if not player_created:
        return error(503, "could not create player, retry registration with the same credentials")
    db.update("credentials", credential["id"], {"registration_complete": True})

    response = created(
        {
            "player_id": player_id,
            "username": username,
            "access_token": issue_token(player_id, username),
            "token_type": "Bearer",
            "expires_in": JWT_TTL_SECONDS,
        },
        "/players/me",
    )
    response.headers["Pragma"] = "no-cache"  # RFC 6749 section 5.1: a token is never cached
    return response
