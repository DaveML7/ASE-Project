"""How the gateway answers: the upstream answer rebuilt for the browser, the 429 and the CORS
headers. No routing and no authentication here (see `route_table` and `app`)."""

import os

from ase_common import error
from ase_common.config import API_VERSION
from flask import Response, jsonify

FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:8000")
API_PREFIX = "/api/v1"
METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
# What browser code may read from an answer (everything else stays hidden from scripts).
EXPOSED_HEADERS = ("Link", "ETag", "Location", "Retry-After", "X-API-Version")


def too_many(wait: int):
    """A 429 answer with `Retry-After`."""
    body, status = error(429, "too many requests, slow down")
    response = jsonify(body)
    response.status_code = status
    response.headers["Retry-After"] = str(wait)
    return response


def rebuild_answer(upstream, service: str, path: str) -> Response:
    """Rebuild the upstream answer, keeping only the headers the browser needs."""
    response = Response(
        upstream.content, upstream.status_code, content_type=upstream.headers.get("Content-Type")
    )
    # Services mark private data `no-store` and the public artwork cacheable: keep their choice.
    for header in ("Cache-Control", "Pragma", "ETag", "Retry-After"):
        if header in upstream.headers:
            response.headers[header] = upstream.headers[header]
    if "Location" in upstream.headers:  # services answer with their own path: add the API prefix
        response.headers["Location"] = f"{API_PREFIX}{upstream.headers['Location']}"
    if (service, path) == ("history", "") and "Link" in upstream.headers:
        response.headers["Link"] = upstream.headers["Link"]  # pagination: rel="next"
    return response


def add_cors_headers(response):
    """The frontend runs outside Docker, so it needs CORS on the gateway. Every answer also names
    the API version, so the page can tell when it talks to an older or newer server."""
    response.headers["X-API-Version"] = API_VERSION
    response.headers["Access-Control-Allow-Origin"] = FRONTEND_ORIGIN
    response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, If-None-Match"
    exposed = [h for h in EXPOSED_HEADERS if h in response.headers]
    if exposed:
        response.headers["Access-Control-Expose-Headers"] = ", ".join(exposed)
    response.headers["Access-Control-Allow-Methods"] = ", ".join(METHODS)
    response.headers["Vary"] = "Origin"
    return response
