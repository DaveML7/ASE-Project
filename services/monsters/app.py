"""monsters: the public catalogue and generated artwork (US-10, US-11).

`escape` (B406) is only used to escape text written into the SVG output; no XML
is ever parsed.
"""

from xml.sax.saxutils import escape  # nosec B406

from ase_common import DB, cacheable, create_app, monster_public, parse_limit
from flask import Response, abort

app = create_app("monsters", required_keys=("service",))  # public routes only: no user-token key
db = DB()

MAX_LIMIT = 200
CATALOGUE_MAX_AGE = 60  # seconds a client may reuse the list without asking again
IMAGE_CACHE = "public, max-age=3600"  # artwork never changes for a given monster

ELEMENT_COLOURS = {
    "fire": "#e2571e",
    "water": "#1e7de2",
    "nature": "#2f9e44",
    "air": "#8f7ae0",
    "earth": "#8a6d3b",
}


def _find(monster_id: int) -> dict:
    """Look a monster up in the cached catalogue index (O(1), no database round trip)."""
    row = db.catalogue_by_id().get(monster_id)
    if row is None:
        abort(404, f"monster {monster_id} does not exist")
    return row


@app.get("/monsters")
@cacheable(CATALOGUE_MAX_AGE, public=True)
def catalogue():
    """GET /monsters: The monster catalogue.

    Public. Cacheable for a minute and revalidated with an `ETag`.

    :param limit: query parameter, Maximum number of monsters.
    :param If-None-Match: header parameter, The `ETag` of the copy the client already holds.
    :return: 200 OK: The catalogue.
        304 : Not modified; use the copy you already have.
        400 (the usual JSON error: bad input, no token, rate limit)
    """
    limit = parse_limit(default=100, maximum=MAX_LIMIT)
    return [monster_public(monster) for monster in db.catalogue()[:limit]]


@app.get("/monsters/<id:monster_id>")
@cacheable(CATALOGUE_MAX_AGE, public=True)
def monster(monster_id: int):
    """GET /monsters/<id:monster_id>: One monster's characteristics.

    :param monster_id: path parameter, Catalogue id of the monster.
    :param If-None-Match: header parameter, The `ETag` of the copy the client already holds.
    :return: 200 OK: The monster.
        304 : Not modified.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
    """
    return monster_public(_find(monster_id))


@app.get("/monsters/<id:monster_id>/image")
def monster_image(monster_id: int):
    """GET /monsters/<id:monster_id>/image: The monster's picture.

    A deterministic SVG (colour of the element, initial and name). Cached for an hour.

    :param monster_id: path parameter, Catalogue id of the monster.
    :return: 200 OK: The image.
        404 Not Found: The resource does not exist or belongs to another player (the two
            cases are indistinguishable on purpose).
    """
    row = _find(monster_id)
    colour = ELEMENT_COLOURS.get(row["element"], "#555555")
    name = escape(row["name"])
    initial = name[:1] or "?"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">'
        f'<rect width="256" height="256" rx="24" fill="{colour}"/>'
        '<circle cx="128" cy="112" r="58" fill="#ffffff" fill-opacity="0.9"/>'
        f'<text x="128" y="132" font-family="sans-serif" font-size="48" text-anchor="middle" '
        f'fill="{colour}">{initial}</text>'
        '<text x="128" y="212" font-family="sans-serif" font-size="22" text-anchor="middle" '
        f'fill="#ffffff">{name}</text>'
        "</svg>"
    )
    response = Response(svg, mimetype="image/svg+xml")
    response.headers["Cache-Control"] = IMAGE_CACHE
    return response
