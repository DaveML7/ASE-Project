"""The only routes the gateway forwards: deny by default.

A request is forwarded only if (service, method, path) matches this table, so path tricks
(``..``, encoded dots, extra segments) can never reach another endpoint, in particular the
``/internal/*`` routes. Routes are grouped per service once, so a lookup only scans the
handful of routes of one service.
"""

import re
from collections import defaultdict

ID = r"[0-9]{1,18}"

# (service, allowed methods, regex that the WHOLE remaining path must match)
ROUTE_TABLE = [
    ("auth", {"POST"}, r"register|login"),
    ("auth", {"GET"}, r"me"),
    ("auth", {"POST"}, r"logout"),
    ("players", {"GET", "PATCH"}, r"me"),
    ("players", {"GET"}, r"me/monsters"),
    ("players", {"PATCH"}, rf"me/monsters/{ID}"),
    ("players", {"POST"}, rf"me/monsters/{ID}/train"),
    ("players", {"GET", "POST"}, r"me/friends"),
    ("players", {"POST"}, rf"me/friends/{ID}/accept"),
    ("players", {"DELETE"}, rf"me/friends/{ID}"),
    ("monsters", {"GET"}, rf"|{ID}|{ID}/image"),
    ("teams", {"GET", "POST"}, r""),
    ("teams", {"GET", "PUT", "DELETE"}, ID),
    ("teams", {"POST"}, rf"{ID}/validate"),
    ("encounters", {"GET", "POST"}, r""),
    ("encounters", {"GET"}, ID),
    ("encounters", {"POST"}, r"battles"),
    ("encounters", {"GET"}, r"battles/current"),
    ("encounters", {"GET"}, rf"battles/{ID}"),
    ("encounters", {"POST"}, rf"battles/{ID}/actions"),
    ("encounters", {"GET", "POST"}, r"duels"),
    ("encounters", {"GET"}, rf"duels/{ID}"),
    ("encounters", {"POST"}, rf"duels/{ID}/accept"),
    ("encounters", {"POST"}, rf"duels/{ID}/decline"),
    ("history", {"GET"}, rf"|{ID}"),
]

PUBLIC = {("auth", "register"), ("auth", "login")}  # everything else needs a token...
PUBLIC_GET_SERVICES = {"monsters"}  # ...except the read-only catalogue

_BY_SERVICE: dict[str, list] = defaultdict(list)
for _service, _methods, _pattern in ROUTE_TABLE:
    _BY_SERVICE[_service].append((_methods, re.compile(_pattern)))


def match(service: str, method: str, path: str) -> tuple[bool, bool]:
    """Return (found, allowed): the path exists, and the method is allowed on it."""
    found = False
    for methods, pattern in _BY_SERVICE.get(service, ()):
        if pattern.fullmatch(path):
            found = True
            if method in methods:
                return True, True
    return found, False


def allowed_methods(service: str, path: str) -> list[str]:
    """The methods the table allows on a path (for the `Allow` header of a 405)."""
    methods: set[str] = set()
    for allowed, pattern in _BY_SERVICE.get(service, ()):
        if pattern.fullmatch(path):
            methods |= allowed
    return sorted(methods)


def is_public(service: str, method: str, path: str) -> bool:
    """True for the routes that need no token (register, login, the catalogue)."""
    return (service, path) in PUBLIC or (service in PUBLIC_GET_SERVICES and method == "GET")
