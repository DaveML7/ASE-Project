"""Friends (US-26): how the friendships of a player are presented, and the limit on them.

A friendship is a request (`pending`) until the other player accepts it. Seen from one player a
row is a `friend` (accepted), an `outgoing` request (asked by me) or an `incoming` one.
"""

MAX_RELATIONS = 50  # friends plus open requests of one player


def status_for_me(row: dict) -> str:
    """`friend`, `outgoing` or `incoming`, from the point of view of the player who asked."""
    if row["status"] == "accepted":
        return "friend"
    return "outgoing" if row["requested_by_me"] else "incoming"


def public_relation(row: dict) -> dict:
    """One friendship as a client sees it."""
    return {
        "friendship_id": row["id"],
        "player_id": str(row["other_id"]),
        "username": row["username"],
        "level": row["level"],
        "status": status_for_me(row),
        "since": row["created_at"],
    }


def involves(friendship: dict, player_id: str) -> bool:
    """True if the player is one of the two sides of the friendship row."""
    return player_id in {str(friendship["requester_id"]), str(friendship["addressee_id"])}
