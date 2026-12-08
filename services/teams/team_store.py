"""Reading teams and asking the players service what a player owns (no HTTP routes here)."""

from ase_common import bearer_token, call_service
from team_rules import TEAM_MAX_SIZE, TEAMS_PER_PLAYER

NAME_MAX = 40


class TeamStore:
    """Reads teams and their members through the db client."""

    def __init__(self, get_db):
        """Create the store.

        :param get_db: function returning the db client (looked up at call time)
        """
        self._get_db = get_db  # resolved at call time (the module-level client can be swapped)

    @property
    def db(self):
        """The current db client."""
        return self._get_db()

    def load(self, team_id: int) -> dict | None:
        """A team row with its `member_ids` (one database call), or None."""
        return self.db.team_with_members(team_id)

    def of_player(self, player_id: str) -> list[dict]:
        """The player's team rows, oldest first."""
        return self.db.select("teams", player_id=player_id, order_by="id", limit=TEAMS_PER_PLAYER)

    def payloads(self, teams: list[dict]) -> list[dict]:
        """Payloads for several teams with ONE slot query (no N+1), in O(teams + slots)."""
        if not teams:
            return []
        slots = self.db.select(
            "team_slots", team_id__in=[team["id"] for team in teams], order_by="slot", limit=500
        )
        members: dict[int, list[int]] = {team["id"]: [] for team in teams}
        for slot in slots:
            members[slot["team_id"]].append(slot["player_monster_id"])
        return [
            {
                "id": team["id"],
                "name": team["name"],
                "member_ids": members[team["id"]],
                "max_size": TEAM_MAX_SIZE,
            }
            for team in teams
        ]

    def payload(self, team: dict) -> dict:
        """The client view of one team (no query when the members came with the team)."""
        if "member_ids" in team:
            return {
                "id": team["id"],
                "name": team["name"],
                "member_ids": list(team["member_ids"]),
                "max_size": TEAM_MAX_SIZE,
            }
        return self.payloads([team])[0]


def owned_monster_ids(player_id: str) -> set[int]:
    """The player's own monster ids, asked to the players service with the player's token."""
    response = call_service(
        "players", "GET", f"/internal/players/{player_id}/monsters", user_token=bearer_token()
    )
    response.raise_for_status()
    return {entry["player_monster_id"] for entry in response.json()}


def member_ids_from(body: dict) -> list[int] | None:
    """The `member_ids` of a request body if it is a list of integers, else None."""
    member_ids = body.get("member_ids")
    if not isinstance(member_ids, list) or not all(
        isinstance(member, int) and not isinstance(member, bool) for member in member_ids
    ):
        return None
    return member_ids


def name_from(body: dict, default: str | None) -> tuple[str | None, bool]:
    """Return (name, valid). A missing name takes the default; a present one must be a
    non-blank string of at most NAME_MAX characters (longer is refused, not cut)."""
    if body.get("name") is None:
        return default, True
    name = body["name"]
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > NAME_MAX:
        return None, False
    return name.strip(), True
