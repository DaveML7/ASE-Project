"""Decorators that remove the boilerplate every endpoint used to repeat."""

from functools import wraps

from flask import abort, g, request

from .request_parsing import json_object


def with_json_body(view):
    """Give the view the request body as a JSON object (`body=`); anything else is a 400."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        """Call the view with the parsed JSON body."""
        return view(*args, body=json_object(), **kwargs)

    return wrapper


def owned_resource(loader, *, not_found: str, key: str):
    """Load a resource by the id in the URL and only continue if the caller owns it.

    `loader(resource_id)` returns the row or None. A row that is missing or belongs to
    another player is the same 404, so ids cannot be probed. The row is passed to the
    view as `key=`. Must sit below `@require_jwt`.
    """
    from .api_responses import error

    def decorator(view):
        """Wrap one view with the ownership check."""

        @wraps(view)
        def wrapper(*args, **kwargs):
            """Load the resource; 404 unless the caller owns it, else call the view with it."""
            resource_id = kwargs.pop(f"{key}_id")
            row = loader(resource_id)
            if row is None or str(row["player_id"]) != str(g.player_id):
                return error(404, not_found)
            return view(*args, **{key: row}, **kwargs)

        return wrapper

    return decorator


LOOPBACK_ADDRESSES = frozenset({"127.0.0.1", "::1"})


def loopback_only(view):
    """Answer 404 unless the caller is the container itself: health probes must not be a
    way for other containers (or anyone on the network) to explore a service."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        """404 for any caller outside the container, else call the view."""
        if request.remote_addr not in LOOPBACK_ADDRESSES:
            abort(404, "not found")
        return view(*args, **kwargs)

    return wrapper
