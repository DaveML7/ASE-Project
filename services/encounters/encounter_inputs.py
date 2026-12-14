"""What every way of fighting needs first: the player's team, the template with its wild monster,
and the team members with their stats. Each lookup returns `(value, failure)`, where `failure` is
an error answer ready to send (never an exception for a client mistake)."""

from ase_common import error

# What a fight needs of a team member, and what is stored of it (encounter snapshot, duel team).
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


def progress_view(encounter: dict, player: dict, members: list[dict]) -> dict:
    """What a saved result gave: the player's XP and level, and each fighting monster's new XP
    and level (`level_before` lets a client show a level-up)."""
    levels = {member["player_monster_id"]: member["level"] for member in members}
    return {
        "xp_gained": encounter["details"]["xp_gained"],
        "xp": player["xp"],
        "level": player["level"],
        "monsters": [
            {
                "player_monster_id": monster["id"],
                "level_before": levels.get(monster["id"], monster["level"]),
                "level": monster["level"],
                "xp": monster["xp"],
            }
            for monster in player.get("monsters", [])
        ],
    }


def member_snapshot(members: list[dict]) -> list[dict]:
    """The members of a team as stored with a result: the fields a fight uses, nothing else."""
    return [{key: member[key] for key in MEMBER_FIELDS} for member in members]


def load_team(call_service, token: str, player_id: str, team_id: int):
    """The caller's team (read from the teams service with the caller's own token). Another
    player's team is a 404 like a missing one, so a team id does not tell whether it exists."""
    response = call_service("teams", "GET", f"/internal/teams/{team_id}", user_token=token)
    if response.status_code in (403, 404):
        return None, error(404, "team not found")
    if response.status_code == 401:  # the token expired on its way here
        return None, error(401, "invalid or expired token")
    response.raise_for_status()
    team = response.json()
    if team["player_id"] != player_id:
        return None, error(404, "team not found")
    return team, None


def load_template(db, template_id: int):
    """`(template, wild monster)` of an encounter template."""
    template = db.get("encounter_templates", template_id)
    if template is None:
        return None, None, error(404, "encounter template not found")
    wild = db.catalogue_by_id().get(template["wild_monster_id"])
    if wild is None:
        return None, None, error(404, "wild monster not found")
    return template, wild, None


def load_members(call_service, token: str, player_id: str, team: dict):
    """`(collection, members)`: the player's whole collection and the team's monsters in slot
    order. A team with a monster the player no longer owns is refused (422)."""
    response = call_service(
        "players", "GET", f"/internal/players/{player_id}/monsters", user_token=token
    )
    if response.status_code != 200:
        return None, None, error(502, "could not read your collection")
    collection = response.json()
    by_player_monster = {entry["player_monster_id"]: entry for entry in collection}
    if not team["member_ids"] or any(m not in by_player_monster for m in team["member_ids"]):
        return (
            None,
            None,
            error(422, "team has no usable monsters or contains monsters you do not own"),
        )
    return collection, [by_player_monster[member_id] for member_id in team["member_ids"]], None


def player_faction(call_service, token: str, player_id: str) -> str | None:
    """The faction of the player, which tilts the reward draw. A reward must never fail because
    of it: when the players service cannot answer, the draw simply has no affinity."""
    try:
        response = call_service(
            "players", "GET", f"/internal/players/{player_id}/faction", user_token=token
        )
        body = response.json() if response.status_code == 200 else None
    except Exception:  # noqa: BLE001 - a bonus, never a reason to refuse the result
        return None
    faction = body.get("faction") if isinstance(body, dict) else None
    return faction if isinstance(faction, str) else None
