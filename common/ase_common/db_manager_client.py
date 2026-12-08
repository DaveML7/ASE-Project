"""Client for the db-manager: the only way a service reaches the database.

`DbError` is in `db_errors` and the cached catalogue in `catalogue`; both are re-exported."""

from .catalogue import Catalogue
from .config import SERVICE_URLS
from .db_errors import DbError
from .resilience import guarded_request, pooled_session
from .service_identity import SERVICE_HEADER, service_token


class DB:
    """CRUD client for the db-manager. Table/column names are checked there."""

    def __init__(self, base_url: str | None = None):
        """Create the client with its pooled session and monster cache.

        :param base_url: db-manager address (defaults to the configured one)
        """
        self.base = (base_url or SERVICE_URLS["db-manager"]).rstrip("/")
        self.http = pooled_session()
        self._monsters = Catalogue(lambda: self.select("monsters", order_by="id", limit=500))

    def _call(self, method, path, allow_404=False, **kwargs):
        """Send one request to the db-manager.

        :param allow_404: return None instead of raising when the row does not exist
        :raises DbError: for any other 4xx/5xx answer
        :return: the decoded JSON body, or None for an empty answer
        """
        response = guarded_request(
            self.http,
            "db-manager",
            method,
            f"{self.base}{path}",
            headers={SERVICE_HEADER: service_token("db-manager")},
            **kwargs,
        )
        if response.status_code == 404 and allow_404:
            return None
        if response.status_code >= 400:
            constraint = None
            if response.status_code == 409:
                try:
                    body = response.json()
                    if isinstance(body, dict):
                        constraint = body.get("constraint")
                except ValueError:
                    pass
            raise DbError(
                f"{method} {path} -> {response.status_code}",
                status_code=response.status_code,
                constraint=constraint,
            )
        return response.json() if response.content else None

    def insert(self, table: str, values: dict) -> dict:
        """Insert one row and return it as stored."""
        return self._call("POST", f"/db/{table}", json=values)

    @staticmethod
    def _filters(filters: dict) -> dict:
        """`col=value` -> equality; `col__gt=v` -> greater than; `col__in=[...]` -> membership."""
        params = {}
        for column, value in filters.items():
            if column.endswith("__gt"):
                params[f"gt.{column.removesuffix('__gt')}"] = value
            elif column.endswith("__in"):
                params[f"in.{column.removesuffix('__in')}"] = ",".join(str(item) for item in value)
            else:
                params[f"eq.{column}"] = value
        return params

    def select(self, table: str, order_by: str | None = None, limit: int = 200, **filters):
        """Rows of a table matching the filters.

        :param filters: `col=v` equality, `col__gt=v` greater than, `col__in=[...]` membership
        :param order_by: column name, prefixed with `-` for descending
        :param limit: maximum number of rows (the db-manager caps it)
        """
        params = self._filters(filters)
        params["limit"] = limit
        if order_by:
            params["order_by"] = order_by
        return self._call("GET", f"/db/{table}", params=params)

    def encounter_history(self, player_id: str, limit: int, before: int | None) -> list[dict]:
        """A page of a player's encounters, newest first, older than the `before` cursor."""
        return self._call(
            "GET",
            "/db/encounters/history",
            params={"player_id": player_id, "limit": limit, "before": before},
        )

    def count(self, table: str, **filters) -> int:
        """Number of rows matching the filters (same filter syntax as `select`)."""
        return self._call("GET", f"/db/{table}/count", params=self._filters(filters))["count"]

    def catalogue(self) -> list[dict]:
        """All monsters (cached)."""
        return self._monsters.all()

    def catalogue_by_id(self) -> dict[int, dict]:
        """The same catalogue indexed by id (cached, O(1) lookups)."""
        return self._monsters.by_id()

    def get(self, table: str, row_id):
        """One row by id, or None if it does not exist."""
        return self._call("GET", f"/db/{table}/{row_id}", allow_404=True)

    def update(self, table: str, row_id, values: dict) -> dict:
        """Change the updatable columns of one row and return it."""
        return self._call("PATCH", f"/db/{table}/{row_id}", json=values)

    def delete(self, table: str, row_id) -> None:
        """Delete one row by id."""
        self._call("DELETE", f"/db/{table}/{row_id}")

    def replace_team_slots(
        self, team_id: int, member_ids: list[int], name: str | None = None
    ) -> dict:
        """Rename a team and replace its members in one transaction.

        The db-manager checks that the team's owner owns every monster.
        """
        return self._call(
            "PUT", f"/db/teams/{team_id}/slots", json={"member_ids": member_ids, "name": name}
        )

    def team_with_members(self, team_id: int) -> dict | None:
        """A team row plus its `member_ids` (one database query), or None if it does not exist."""
        return self._call("GET", f"/db/teams/{team_id}/with-slots", allow_404=True)

    def create_team(self, player_id: str, name: str, member_ids: list[int]) -> dict:
        """Create a team with its members atomically (limit enforced by the database)."""
        return self._call(
            "POST",
            "/db/teams/with-slots",
            json={"player_id": player_id, "name": name, "member_ids": member_ids},
        )

    def purge_expired_revocations(self) -> int:
        """Remove revoked-token entries that have expired (auth service only)."""
        return self._call("DELETE", "/db/revoked_tokens/expired")["deleted"]

    def record_encounter(
        self, encounter: dict, reward_monster_id: int | None, battle: dict | None = None
    ) -> dict:
        """Save an encounter and apply its result to the player in one transaction.

        `battle` (`{"id", "turn", "state"}`) is the interactive battle this result ends: it is
        closed in the same transaction. Returns `{"encounter": row, "player": {"id", "xp", "level"}}`.
        """
        body = {"encounter": encounter, "reward_monster_id": reward_monster_id}
        if battle is not None:
            body["battle"] = battle
        return self._call("POST", "/db/encounters/resolution", json=body)

    def open_battle(self, battle: dict) -> dict:
        """Open an interactive battle (409 if the player already has one open)."""
        return self._call("POST", "/db/battles/open", json={"battle": battle})

    def advance_battle(self, battle_id: int, player_id: str, turn: int, state: dict) -> dict:
        """Save the state after an action, if the battle is still at `turn` (else a 409)."""
        return self._call(
            "POST",
            f"/db/battles/{battle_id}/advance",
            json={"player_id": player_id, "turn": turn, "state": state},
        )

    def settle_duel(
        self,
        duel_id: int,
        actor_id: str,
        status: str,
        winner_id: str | None = None,
        details: dict | None = None,
    ) -> dict:
        """Resolve or decline a pending duel (a duel that is not pending is a 409)."""
        return self._call(
            "POST",
            f"/db/duels/{duel_id}/settle",
            json={
                "actor_id": actor_id,
                "status": status,
                "winner_id": winner_id,
                "details": details,
            },
        )

    def train_monster(self, player_id: str, player_monster_id: int) -> dict:
        """Spend one of the player's training points to raise a monster by one level."""
        return self._call(
            "POST", f"/db/player_monsters/{player_monster_id}/train", json={"player_id": player_id}
        )

    def friendships_of(self, player_id: str) -> list[dict]:
        """A player's friendships (pending and accepted) with the other player's name and level."""
        return self._call("GET", f"/db/players/{player_id}/friends")

    def batch(self, operations: list[dict]) -> list:
        """Run several operations in a single database transaction."""
        return self._call("POST", "/db/batch", json={"operations": operations})
