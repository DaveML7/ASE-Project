"""Friends (US-26): the list of a player's friendships with the other player's name, in ONE query."""

from psycopg2 import sql

from dbmanager.storage.sql_builder import table_ref

MAX_RELATIONS = 200


def friends_of(cursor, player_id: str) -> list[dict]:
    """Every friendship of a player (pending or accepted), oldest first.

    Each row: `id`, `status`, `created_at`, `other_id`, `username` and `level` of the other player,
    and `requested_by_me`. Two index lookups (requester, addressee) joined to the players.
    """
    cursor.execute(
        sql.SQL(
            """
            SELECT f.id, f.status, f.created_at, f.addressee_id AS other_id,
                   true AS requested_by_me, p.username, p.level
            FROM {friendships} AS f JOIN {players} AS p ON p.id = f.addressee_id
            WHERE f.requester_id = %(me)s
            UNION ALL
            SELECT f.id, f.status, f.created_at, f.requester_id AS other_id,
                   false AS requested_by_me, p.username, p.level
            FROM {friendships} AS f JOIN {players} AS p ON p.id = f.requester_id
            WHERE f.addressee_id = %(me)s
            ORDER BY id LIMIT %(limit)s
            """
        ).format(friendships=table_ref("friendships"), players=table_ref("players")),
        {"me": player_id, "limit": MAX_RELATIONS},
    )
    return [dict(row) for row in cursor.fetchall()]
