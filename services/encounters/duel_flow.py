"""Friendly duels without any HTTP routing (US-27): challenge a friend, answer, decline, list.

A challenge saves the challenger's team (a snapshot), so the friend can answer later with a team
of their own: each player only ever reads their own data, with their own token. The duel is
settled once; it gives no experience and no reward.
"""

from ase_common import DbError, bearer_token, error
from duel_rules import MAX_PENDING_PER_PLAYER, resolve_duel
from encounter_inputs import load_members, load_team, member_snapshot

LIST_LIMIT = 50
NOT_PENDING = "the duel is no longer pending"


def duel_view(row: dict, me: str) -> dict:
    """A duel as `me` sees it. The challenger's team stays secret until the duel is settled."""
    challenger = str(row["challenger_id"]) == me
    other = ("challenged" if challenger else "challenger") + "_id"
    other_name = row["challenged_name" if challenger else "challenger_name"]
    winner = None
    if row["status"] == "resolved":
        winner = "you" if str(row["winner_id"]) == me else "opponent"
    return {
        "id": row["id"],
        "status": row["status"],
        "role": "challenger" if challenger else "challenged",
        "opponent": {"player_id": str(row[other]), "username": other_name},
        "winner": winner,
        "details": row["details"] if row["status"] == "resolved" else None,
        "created_at": row["created_at"],
        "resolved_at": row["resolved_at"],
    }


def list_duels(db, player_id: str) -> list[dict]:
    """The player's duels, newest first (the ones they started and the ones they received)."""
    rows = [
        *db.select("duels", challenger_id=player_id, order_by="-id", limit=LIST_LIMIT),
        *db.select("duels", challenged_id=player_id, order_by="-id", limit=LIST_LIMIT),
    ]
    rows.sort(key=lambda row: row["id"], reverse=True)
    return [duel_view(row, player_id) for row in rows[:LIST_LIMIT]]


def challenge(db, call_service, player_id: str, username: str, friend_id: str, team_id: int):
    """Challenge a friend with one of the caller's teams: `(view, None)` or `(None, failure)`."""
    token = bearer_token()
    friends = call_service(
        "players", "GET", f"/internal/players/{player_id}/friends", user_token=token
    )
    if friends.status_code != 200:
        return None, error(502, "could not read your friends")
    friend = next((f for f in friends.json() if f["player_id"] == friend_id), None)
    if friend is None:
        return None, error(403, "you can only challenge a friend")
    members, failure = _team_members(call_service, token, player_id, team_id)
    if failure is not None:
        return None, failure
    if db.count("duels", challenger_id=player_id, status="pending") >= MAX_PENDING_PER_PLAYER:
        return None, error(409, f"at most {MAX_PENDING_PER_PLAYER} pending challenges")
    try:
        row = db.insert(
            "duels",
            {
                "challenger_id": player_id,
                "challenged_id": friend_id,
                "challenger_name": username,
                "challenged_name": friend["username"],
                "challenger_team": member_snapshot(members),
            },
        )
    except DbError as exc:
        if exc.conflicts_with("duels_one_pending_per_pair_idx"):
            return None, error(409, "you already have a pending challenge to that friend")
        raise
    return duel_view(
        {**row, "details": None, "resolved_at": None, "winner_id": None}, player_id
    ), None


def answer(db, call_service, player_id: str, row: dict, team_id: int):
    """Accept a challenge with one of the caller's teams: the duel is fought and settled."""
    if str(row["challenged_id"]) != player_id:
        return None, error(403, "only the challenged player can accept")
    if row["status"] != "pending":
        return None, error(409, NOT_PENDING)
    token = bearer_token()
    members, failure = _team_members(call_service, token, player_id, team_id)
    if failure is not None:
        return None, failure
    result = resolve_duel(row["challenger_team"], member_snapshot(members))
    winner = row["challenger_id" if result["winner"] == "challenger" else "challenged_id"]
    return _settle(db, player_id, row, "resolved", str(winner), result)


def decline(db, player_id: str, row: dict):
    """Decline a challenge (the challenged player) or cancel it (the challenger)."""
    if row["status"] != "pending":
        return None, error(409, NOT_PENDING)
    return _settle(db, player_id, row, "declined")


def _team_members(call_service, token: str, player_id: str, team_id: int):
    """`(members, None)` of one of the caller's teams, or `(None, failure)`."""
    team, failure = load_team(call_service, token, player_id, team_id)
    if failure is not None:
        return None, failure
    _, members, failure = load_members(call_service, token, player_id, team)
    return members, failure


def _settle(db, player_id: str, row: dict, status: str, winner=None, details=None):
    """Settle a pending duel once; a duel someone else settled first is a 409."""
    try:
        settled = db.settle_duel(row["id"], player_id, status, winner, details)
    except DbError as exc:
        if exc.status_code == 409:
            return None, error(409, NOT_PENDING)
        raise
    return duel_view(settled, player_id), None
