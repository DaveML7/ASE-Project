"""The read model of the history: a page of one player's encounters, in one query."""

from psycopg2 import sql

from dbmanager.storage.sql_builder import table_ref


def encounter_history(cursor, player_id: str, before: int | None, limit: int) -> list[dict]:
    """A page of a player's encounters, newest first, after the cursor `before`.

    Only the fields the list shows are read out of the JSON snapshot (the detail endpoint
    reads the whole thing): a row is a few hundred bytes instead of a few kilobytes.
    """
    encounters = table_ref("encounters")
    cursor.execute(
        sql.SQL(
            """
            SELECT id, template_id, wild_monster_id, outcome, created_at,
                   jsonb_build_object(
                       'template', details->'template',
                       'wild_monster', jsonb_build_object('name', details->'wild_monster'->'name'),
                       'reward', jsonb_build_object('name', details->'reward'->'name'),
                       'xp_gained', details->'xp_gained',
                       'team', CASE WHEN jsonb_typeof(details->'team') = 'array' THEN (
                           SELECT coalesce(jsonb_agg(jsonb_build_object('name', member->'name')),
                                           '[]'::jsonb)
                           FROM jsonb_array_elements(details->'team') AS member
                       ) ELSE '[]'::jsonb END
                   ) AS details
            FROM {encounters}
            WHERE player_id = %s AND (%s::bigint IS NULL OR (created_at, id) < (
                SELECT created_at, id FROM {encounters} WHERE id = %s AND player_id = %s
            ))
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """
        ).format(encounters=encounters),
        [player_id, before, before, player_id, limit],
    )
    return cursor.fetchall()
