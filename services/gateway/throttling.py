"""Abuse limits per minute: a baseline on every route (OWASP API4: no unrestricted resource
consumption) and stricter limits on the routes worth abusing (login, registration, encounters)."""

import os
import re

from ase_common import RateLimiter

LIMITS = {
    "login_ip": int(os.getenv("RATE_LIMIT_LOGIN_PER_IP", "60")),
    "login_user": int(os.getenv("RATE_LIMIT_LOGIN_PER_USER", "10")),
    "register": int(os.getenv("RATE_LIMIT_REGISTER_PER_IP", "30")),
    "encounter": int(os.getenv("RATE_LIMIT_ENCOUNTERS_PER_PLAYER", "30")),
    # baseline for every other route: per signed-in player, or per address when anonymous
    "player": int(os.getenv("RATE_LIMIT_REQUESTS_PER_PLAYER", "300")),
    "public_ip": int(os.getenv("RATE_LIMIT_PUBLIC_PER_IP", "1200")),
}


def _starts_an_encounter(service: str, method: str, path: str) -> bool:
    """True for the requests that begin an encounter: the instant one, a battle, a duel
    challenge and the answer to one (the actions inside a battle count against the baseline)."""
    if service != "encounters":
        return False
    if method == "PATCH":  # answering a duel (a decline is counted too: it is rare and cheap)
        return re.fullmatch(r"duels/[0-9]+", path) is not None
    return method == "POST" and path in {"", "battles", "duels"}


def canonical_username(body) -> str:
    """The account a login targets, spelled as the auth service spells it (trimmed, ASCII
    lower-case): padding or case changes cannot open a fresh counter for the same account."""
    name = body.get("username") if isinstance(body, dict) else None
    if not isinstance(name, str):
        return ""
    name = name.strip()[:64]
    return name.lower() if name.isascii() else name


class Throttle:
    """Login is limited per client, and per client+account so one client cannot spend its
    whole budget on a single account (the account is NOT locked for other clients: nobody can
    lock a victim out). Registration is limited per client, encounters per player, and every
    other request counts against a generous baseline per player (or per address if anonymous)."""

    def __init__(self, limiter: RateLimiter | None = None, limits: dict | None = None):
        """Create the throttle.

        :param limiter: counter store (a fresh one by default)
        :param limits: requests per minute for each rule (the configured ones by default)
        """
        self.limiter = limiter or RateLimiter()
        self.limits = limits or LIMITS

    def _checks(self, service: str, method: str, path: str, client: str, player_id: str, body):
        """The (counter key, limit) pairs that apply to this request."""
        route = (service, method, path)
        if route == ("auth", "POST", "login"):
            return [
                (f"login:ip:{client}", self.limits["login_ip"]),
                (f"login:user:{client}:{canonical_username(body)}", self.limits["login_user"]),
            ]
        if route == ("auth", "POST", "register"):
            return [(f"register:{client}", self.limits["register"])]
        checks = []
        if _starts_an_encounter(*route):
            checks.append((f"encounter:{player_id}", self.limits["encounter"]))
        if player_id:
            checks.append((f"api:player:{player_id}", self.limits["player"]))
        else:
            checks.append((f"api:ip:{client}", self.limits["public_ip"]))
        return checks

    def retry_after(self, service, method, path, client, player_id, body) -> int:
        """0 if the request may go on, else the seconds to wait."""
        for key, limit in self._checks(service, method, path, client, player_id, body):
            wait = self.limiter.check(key, limit)
            if wait:
                return int(wait) + 1
        return 0
