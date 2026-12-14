"""Generate the OpenAPI file of each microservice from the gateway's one.

The public routes of a service are the gateway's routes with the same schemas, so they are copied
from `docs/openapi/gateway.yaml` (one source of truth, no drift); the service-to-service routes
(`/internal/...`) are described here. CI runs this script and fails if a committed file differs.

    python tools/build_service_openapi.py
"""

import copy
import pathlib

import yaml

DOCS = pathlib.Path(__file__).resolve().parents[1] / "docs" / "openapi"

SERVICES = {
    "auth": {
        "port": 5001,
        "prefix": "/auth",
        "title": "Auth service",
        "summary": "Registers accounts, checks passwords and issues the signed user tokens. It is "
        "the only holder of the token signing key and of the credentials.",
    },
    "players": {
        "port": 5002,
        "prefix": "/players",
        "title": "Players service",
        "summary": "Owns the player profile, the progress (experience, level) and the personal "
        "collection of monsters.",
    },
    "monsters": {
        "port": 5003,
        "prefix": "/monsters",
        "title": "Monsters service",
        "summary": "Serves the public catalogue and the generated artwork. It never writes.",
    },
    "teams": {
        "port": 5004,
        "prefix": "/teams",
        "title": "Teams service",
        "summary": "Owns the teams and applies the team rules (1-3 distinct monsters the player owns).",
    },
    "encounters": {
        "port": 5005,
        "prefix": "/encounters",
        "title": "Encounters service",
        "summary": "Resolves encounters and, in one transaction, stores the result, the reward and "
        "the experience.",
    },
    "history": {
        "port": 5006,
        "prefix": "/history",
        "title": "History service",
        "summary": "Read-only view of a player's past encounters.",
    },
}

SERVICE_TOKEN = {
    "type": "apiKey",
    "in": "header",
    "name": "X-Service-Token",
    "description": "A 60-second Ed25519-signed token naming the calling service (`iss`) and this "
    "service (`aud`), verified with the caller's public key. Only the listed callers are accepted.",
}
FORBIDDEN = {
    "description": "The service token is missing, invalid, expired, or from a caller that is not "
    "allowed here; or the owner's user token belongs to another player.",
    "content": {
        "application/json": {
            "schema": {"$ref": "#/components/schemas/Error"},
            "example": {"error": "Forbidden", "message": "invalid service identity"},
        }
    },
}

PLAYER_ID = {
    "name": "player_id",
    "in": "path",
    "required": True,
    "schema": {"type": "string", "format": "uuid"},
}

INTERNAL = {
    "players": {
        "/internal/players": {
            "post": {
                "tags": ["Service to service"],
                "operationId": "createPlayer",
                "summary": "Create the player and the starter monsters (auth service only)",
                "description": "Called by the auth service while it registers an account. "
                "Idempotent: the same `player_id` and `username` again answers `200` with the "
                "existing player, so a lost answer can be retried.",
                "security": [{"serviceToken": []}],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["player_id", "username"],
                                "properties": {
                                    "player_id": {"type": "string", "format": "uuid"},
                                    "username": {"type": "string", "example": "ash"},
                                    "first_monster_id": {
                                        "type": "integer",
                                        "minimum": 1,
                                        "description": "Optional starter chosen at registration "
                                        "(US-07); one of `/internal/starter-candidates`.",
                                    },
                                },
                            }
                        }
                    },
                },
                "responses": {
                    "201": {
                        "description": "Player and starter monsters created.",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/PlayerCreated"}
                            }
                        },
                    },
                    "200": {
                        "description": "The player already existed (retry); same body as `201`.",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/PlayerCreated"}
                            }
                        },
                    },
                    "400": {"$ref": "#/components/responses/BadRequest"},
                    "403": {"$ref": "#/components/responses/Forbidden"},
                    "409": {
                        "description": "The id is already used by a player with another name.",
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Error"}}
                        },
                    },
                },
            }
        },
        "/internal/players/{player_id}/monsters": {
            "get": {
                "tags": ["Service to service"],
                "operationId": "getCollectionOf",
                "summary": "A player's collection, for the teams and encounters services",
                "description": "Needs the service token AND the owner's own user token: a "
                "service can only read the data of a player whose token it holds.",
                "security": [{"serviceToken": [], "bearerAuth": []}],
                "parameters": [PLAYER_ID],
                "responses": {
                    "200": {
                        "description": "The collection.",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "array",
                                    "items": {"$ref": "#/components/schemas/CollectionEntry"},
                                }
                            }
                        },
                    },
                    "401": {"$ref": "#/components/responses/Unauthorized"},
                    "403": {"$ref": "#/components/responses/Forbidden"},
                },
            }
        },
        "/internal/starter-candidates": {
            "get": {
                "tags": ["Service to service"],
                "operationId": "listStarterCandidates",
                "summary": "The monsters a new player may pick first (auth service only)",
                "description": "The auth service checks the optional `first_monster_id` of a "
                "registration against this list before it creates the account (US-07).",
                "security": [{"serviceToken": []}],
                "responses": {
                    "200": {
                        "description": "Catalogue ids of the common monsters.",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["monster_ids"],
                                    "properties": {
                                        "monster_ids": {
                                            "type": "array",
                                            "items": {"type": "integer"},
                                        }
                                    },
                                },
                                "example": {"monster_ids": [1, 2, 3]},
                            }
                        },
                    },
                    "403": {"$ref": "#/components/responses/Forbidden"},
                },
            }
        },
        "/internal/players/{player_id}/friends": {
            "get": {
                "tags": ["Service to service"],
                "operationId": "getFriendsOf",
                "summary": "A player's accepted friends, for the encounters service (duels)",
                "description": "Needs the service token AND the owner's own user token: a duel "
                "can only be offered to an accepted friend (US-27).",
                "security": [{"serviceToken": [], "bearerAuth": []}],
                "parameters": [PLAYER_ID],
                "responses": {
                    "200": {
                        "description": "The accepted friends.",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "required": ["player_id", "username"],
                                        "properties": {
                                            "player_id": {"type": "string", "format": "uuid"},
                                            "username": {"type": "string"},
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "401": {"$ref": "#/components/responses/Unauthorized"},
                    "403": {"$ref": "#/components/responses/Forbidden"},
                },
            }
        },
        "/internal/players/{player_id}/faction": {
            "get": {
                "tags": ["Service to service"],
                "operationId": "getFactionOf",
                "summary": "A player's faction, for the reward draw of the encounters service",
                "description": "Needs the service token AND the owner's own user token. Monsters of "
                "the faction's element are twice as likely as the reward of a win (US-08).",
                "security": [{"serviceToken": [], "bearerAuth": []}],
                "parameters": [PLAYER_ID],
                "responses": {
                    "200": {
                        "description": "The faction, or null.",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["faction"],
                                    "properties": {
                                        "faction": {
                                            "type": "string",
                                            "nullable": True,
                                            "enum": [
                                                "fire",
                                                "water",
                                                "nature",
                                                "air",
                                                "earth",
                                                None,
                                            ],
                                        }
                                    },
                                }
                            }
                        },
                    },
                    "401": {"$ref": "#/components/responses/Unauthorized"},
                    "403": {"$ref": "#/components/responses/Forbidden"},
                },
            }
        },
    },
    "teams": {
        "/internal/teams/{team_id}": {
            "get": {
                "tags": ["Service to service"],
                "operationId": "getTeamOf",
                "summary": "A team and its owner, for the encounters service",
                "description": "Needs the service token AND the owner's user token.",
                "security": [{"serviceToken": [], "bearerAuth": []}],
                "parameters": [{"$ref": "#/components/parameters/TeamId"}],
                "responses": {
                    "200": {
                        "description": "The team plus the id of its owner.",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "allOf": [
                                        {"$ref": "#/components/schemas/Team"},
                                        {
                                            "type": "object",
                                            "required": ["player_id"],
                                            "properties": {
                                                "player_id": {"type": "string", "format": "uuid"}
                                            },
                                        },
                                    ]
                                }
                            }
                        },
                    },
                    "401": {"$ref": "#/components/responses/Unauthorized"},
                    "403": {"$ref": "#/components/responses/Forbidden"},
                    "404": {"$ref": "#/components/responses/NotFound"},
                },
            }
        }
    },
    "auth": {
        "/internal/revoked": {
            "get": {
                "tags": ["Service to service"],
                "operationId": "listRevokedTokens",
                "summary": "Ids of the revoked tokens that have not expired yet (gateway only)",
                "description": "The gateway reloads this list every few seconds and refuses the "
                "listed tokens; expired ones are harmless and are purged by the next logout.",
                "security": [{"serviceToken": []}],
                "responses": {
                    "200": {
                        "description": "The revoked token ids.",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["jtis"],
                                    "properties": {
                                        "jtis": {"type": "array", "items": {"type": "string"}}
                                    },
                                }
                            }
                        },
                    },
                    "403": {"$ref": "#/components/responses/Forbidden"},
                },
            }
        }
    },
}

EXTRA_SCHEMAS = {
    "PlayerCreated": {
        "type": "object",
        "required": ["player_id", "username", "starter_monsters"],
        "properties": {
            "player_id": {"type": "string", "format": "uuid"},
            "username": {"type": "string"},
            "starter_monsters": {
                "type": "array",
                "description": "Catalogue ids of the monsters the player received.",
                "items": {"type": "integer"},
            },
        },
    }
}


def references(node, found: set) -> None:
    """Collect the names of every `#/components/...` object a piece of the spec points to."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/"):
            found.add(ref[len("#/components/") :])
        for value in node.values():
            references(value, found)
    elif isinstance(node, list):
        for value in node:
            references(value, found)


def prune(spec: dict) -> dict:
    """Keep only the components the paths use, directly or through other components."""
    components = spec["components"]
    needed: set = set()
    references(spec["paths"], needed)
    queue = list(needed)
    while queue:
        kind, name = queue.pop().split("/", 1)
        for ref in _refs_of(components[kind][name]):
            if ref not in needed:
                needed.add(ref)
                queue.append(ref)
    kept: dict = {}
    for item in sorted(needed):
        kind, name = item.split("/", 1)
        kept.setdefault(kind, {})[name] = components[kind][name]
    kept["securitySchemes"] = components["securitySchemes"]
    return kept


def _refs_of(node) -> set:
    """The component references (`$ref`) found anywhere inside a schema node."""
    found: set = set()
    references(node, found)
    return found


def build(name: str, gateway: dict) -> dict:
    """The OpenAPI document of one service."""
    meta = SERVICES[name]
    paths = {
        path: copy.deepcopy(item)
        for path, item in gateway["paths"].items()
        if path.startswith(meta["prefix"])
    }
    paths.update(copy.deepcopy(INTERNAL.get(name, {})))
    components = copy.deepcopy(gateway["components"])
    components["securitySchemes"]["serviceToken"] = SERVICE_TOKEN
    components["responses"]["Forbidden"] = FORBIDDEN
    components["schemas"].update(copy.deepcopy(EXTRA_SCHEMAS))
    spec = {
        "openapi": "3.0.3",
        "info": {
            "title": f"{meta['title']} (internal)",
            "version": gateway["info"]["version"],
            "description": f"{meta['summary']}\n\nThis API is reachable only inside the Docker "
            "network: clients use the public API of the gateway, which forwards the request here "
            "with the same `Authorization` header. The service checks the user token itself "
            "(signature, expiry, issuer, audience), so it is safe even if reached directly.\n\n"
            "Errors always have the body `{\"error\", \"message\"}`. The full description of the "
            "game, errors, rate limits and caching is in the gateway's file.",
        },
        "servers": [
            {"url": f"https://{name}:{meta['port']}", "description": "Inside the Docker network"}
        ],
        "tags": [
            t
            for t in gateway["tags"]
            if any(
                t["name"] in op.get("tags", [])
                for i in paths.values()
                for op in i.values()
                if isinstance(op, dict)
            )
        ]
        + (
            [{"name": "Service to service", "description": "Routes used by other services only."}]
            if name in INTERNAL
            else []
        ),
        "security": [{"bearerAuth": []}],
        "paths": paths,
        "components": {"securitySchemes": {}},
    }
    spec["components"] = prune(spec | {"components": components})
    return spec


def main() -> None:
    """Write one `<service>.yaml` per microservice next to the gateway's file."""
    gateway = yaml.safe_load((DOCS / "gateway.yaml").read_text())
    for name in SERVICES:
        text = yaml.safe_dump(build(name, gateway), sort_keys=False, width=100, allow_unicode=True)
        (DOCS / f"{name}.yaml").write_text(text)


if __name__ == "__main__":
    main()
