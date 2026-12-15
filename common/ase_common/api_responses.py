"""One shape for every error response, close to RFC 7807 (problem details).

`type` ("about:blank": the status code says it all), `title` (the reason phrase), `status` and `detail`
are the RFC 7807 members; `error` and `message` carry the same two texts for the clients written
before (the web page reads `message`). Served as `application/problem+json`."""

from flask import jsonify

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


def problem(status: int, title: str, message: str, **extra) -> dict:
    """The body of an error answer: the RFC 7807 members plus `error` and `message`."""
    return {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": message,
        "error": title,
        "message": message,
        **extra,
    }


def error(status: int, message: str, **extra):
    """Return a (body, status) pair ready to be returned from a Flask view."""
    return problem(status, PHRASES[status], message, **extra), status


def created(payload, location: str):
    """A 201 answer with the `Location` of the new resource (the gateway adds the API prefix)."""
    response = jsonify(payload)
    response.status_code = 201
    response.headers["Location"] = location
    return response
