"""One shape for every error response: {"error": <reason phrase>, "message": ...}."""

PHRASES = {
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    413: "Payload Too Large",
    415: "Unsupported Media Type",
    422: "Unprocessable Entity",
    429: "Too Many Requests",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}


def error(status: int, message: str, **extra):
    """Return a (body, status) pair ready to be returned from a Flask view."""
    return {"error": PHRASES[status], "message": message, **extra}, status


def created(payload, location: str):
    """A 201 answer with the `Location` of the new resource (the gateway adds its API prefix)."""
    from flask import jsonify

    response = jsonify(payload)
    response.status_code = 201
    response.headers["Location"] = location
    return response
