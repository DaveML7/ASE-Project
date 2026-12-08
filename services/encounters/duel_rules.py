"""The rules of a friendly duel (US-27). Pure functions.

Two teams fight once, no hit points: each side gets a score and the higher score wins.

    score = team power x (1 + 15% x advantage) x a roll in 0.85..1.15

The team power is the sum of attack x level of the members (the same as for a wild encounter).
The advantage is the share of a team's members whose element beats the element of at least one
member of the other team. A duel gives no experience and no reward.
"""

import random

from encounter_rules import ELEMENT_BONUS, ELEMENT_STRONG_AGAINST, ROLL_RANGE, team_power

MEMBER_FIELDS = (
    "player_monster_id",
    "monster_id",
    "name",
    "element",
    "level",
    "attack",
    "defence",
    "hp",
)
MAX_PENDING_PER_PLAYER = 10
_RNG = random.SystemRandom()


def team_snapshot(members: list[dict]) -> list[dict]:
    """The members of a team as stored with a duel (what the fight needs, nothing else)."""
    return [{key: member[key] for key in MEMBER_FIELDS} for member in members]


def advantage(team: list[dict], opponents: list[dict]) -> float:
    """The share of `team` whose element beats an element on the other side."""
    if not team:
        return 0.0
    targets = {member["element"] for member in opponents}
    strong = sum(1 for member in team if ELEMENT_STRONG_AGAINST.get(member["element"]) in targets)
    return strong / len(team)


def score(team: list[dict], opponents: list[dict], rng) -> float:
    """One team's score against the other."""
    return (
        team_power(team)
        * (1 + ELEMENT_BONUS * advantage(team, opponents))
        * rng.uniform(*ROLL_RANGE)
    )


def resolve_duel(challenger: list[dict], challenged: list[dict], rng=None) -> dict:
    """Who wins: `{"winner": "challenger" | "challenged", scores, teams}`."""
    rng = rng or _RNG
    scores = {
        "challenger": round(score(challenger, challenged, rng), 2),
        "challenged": round(score(challenged, challenger, rng), 2),
    }
    winner = "challenger" if scores["challenger"] >= scores["challenged"] else "challenged"
    return {
        "winner": winner,
        "scores": scores,
        "teams": {"challenger": challenger, "challenged": challenged},
    }
