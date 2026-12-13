"""history: read-only view of a player's past encounters (US-23, US-24)."""

from ase_common import DB, create_app, error, is_row_id, parse_limit, require_jwt
from flask import g, jsonify, request

app = create_app("history")
db = DB()


def _object(value):
    """The value if it is a dict, else an empty dict."""
    return value if isinstance(value, dict) else {}


def _text(value):
    """The value if it is a string, else None."""
    return value if isinstance(value, str) else None


def _whole(value):
    """The value if it is a non-negative integer, else 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _public(encounter: dict, details: dict) -> dict:
    """The list view of an encounter: ids, outcome and a short summary of its snapshot."""
    team = details.get("team")
    names = (
        [_text(_object(member).get("name")) for member in team] if isinstance(team, list) else []
    )
    return {
        "id": encounter["id"],
        "template_id": encounter["template_id"],
        "wild_monster_id": encounter["wild_monster_id"],
        "outcome": encounter["outcome"],
        "summary": {
            "template": _text(details.get("template")),
            "wild_monster": _text(_object(details.get("wild_monster")).get("name")),
            "team": [name for name in names if name is not None],
            "reward": _text(_object(details.get("reward")).get("name")),
            "xp_gained": _whole(details.get("xp_gained")),
        },
        "created_at": encounter["created_at"],
    }


def _cursor(value: str) -> int | None:
    """The `before` query parameter as an encounter id, or None if it cannot be one."""
    if value.isascii() and value.isdigit() and len(value) <= 19 and is_row_id(int(value)):
        return int(value)
    return None


@app.get("/history")
@require_jwt
def list_history():
    """GET /history: The player's previous encounters, newest first.

    Keyset pagination; follow the `Link` header while it is present.

    :param limit: query parameter, Entries per page.
    :param before: query parameter, Cursor taken from the `Link` header of the previous page (an encounter id).
    :return: 200 OK: A page of entries.
        400, 401 (the usual JSON error: bad input, no token, rate limit)
    """
    limit = parse_limit(default=50, maximum=200)
    before = request.args.get("before")
    cursor = _cursor(before) if before is not None else None
    if before is not None and cursor is None:
        return error(400, "before must be a positive encounter ID")

    encounters = db.encounter_history(g.player_id, limit + 1, cursor)
    response = jsonify([_public(row, _object(row.get("details"))) for row in encounters[:limit]])
    if len(encounters) > limit:
        response.headers["Link"] = (
            f'<?limit={limit}&before={encounters[limit - 1]["id"]}>; rel="next"'
        )
    return response


@app.get("/history/<id:encounter_id>")
@require_jwt
def history_detail(encounter_id: int):
    """GET /history/<id:encounter_id>: One previous encounter with its details.

    :param encounter_id: path parameter, Id of one of the player's encounters.
    :return: 200 OK: The entry plus the stored snapshot.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
        401 (the usual JSON error: bad input, no token, rate limit)
    """
    encounters = db.select("encounters", player_id=g.player_id, id=encounter_id, limit=1)
    if not encounters:
        return error(404, "encounter not found")
    encounter = encounters[0]
    details = _object(encounter.get("details"))
    return jsonify({**_public(encounter, details), "details": details})
