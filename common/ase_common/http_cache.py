"""HTTP caching for data that rarely changes: Cache-Control plus a validator (ETag).

A browser (or any client) that already holds the answer sends `If-None-Match`; if nothing
changed it gets an empty `304 Not Modified` instead of the whole body.
"""

from functools import wraps

from flask import Response, jsonify, request


def cacheable_json(payload, max_age: int, *, public: bool):
    """JSON answer with `Cache-Control` and an `ETag`; `304` if `If-None-Match` still matches.

    :param max_age: seconds the client may reuse it
    :param public: True if shared caches may store it (no per-user data)
    """
    response = jsonify(payload)
    response.headers["Cache-Control"] = f"{'public' if public else 'private'}, max-age={max_age}"
    response.add_etag()
    return response.make_conditional(request)


def cacheable(max_age: int, *, public: bool):
    """Decorator: the view returns plain data; it is sent as JSON with `Cache-Control` and an
    `ETag`, and answered `304` when the client already holds the current version."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            result = view(*args, **kwargs)
            if isinstance(result, (tuple, Response)):  # a ready answer (an error): not cacheable
                return result
            return cacheable_json(result, max_age, public=public)

        return wrapper

    return decorator
