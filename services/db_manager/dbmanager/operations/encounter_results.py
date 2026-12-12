"""Saving the result of an encounter: the one place where an encounter touches a player's data.

The encounter row lives on the encounters service's PostgreSQL server, the reward monster and
the experience on the players service's server. They must change together or not at all, and
two servers cannot share a transaction, so this module runs a two-phase commit (X/Open XA style,
PostgreSQL `PREPARE TRANSACTION`):

1. phase 1, the players' server: apply the player's part (reward, experience) as the PLAYERS
   role and `PREPARE TRANSACTION` it under a fresh id. The server has now promised it can commit
   and keeps the transaction, locks included, whatever happens to this process;
2. the decision: insert the encounter row, carrying that id (`resolution_id`), on the
   encounters' server in an ordinary transaction. Its commit IS the decision "commit";
3. phase 2: `COMMIT PREPARED` on the players' server.

If this process dies in between, `in_doubt_recovery.py` finds the prepared transaction and
looks the id up on the encounters' server: row there, commit; no row, roll back. Whatever
happens, either both effects exist or neither.

The rules about what a player gains are decided here, on the players' side, not sent by the
caller: the player and every monster of the team that fought earn the same experience, which
depends on the outcome and on the difficulty of the encounter template (read here from the
encounters' server), and only a win can carry a reward.
"""

import logging
import uuid

from flask import abort
from psycopg2 import InterfaceError, OperationalError
from psycopg2.extras import RealDictCursor

from dbmanager.operations import battle_operations
from dbmanager.storage import references, repository
from dbmanager.storage.connections import act_as, checkout, transaction

log = logging.getLogger("db_manager.two_phase")
XP_BY_OUTCOME = {
    "win": 10,  # plus XP_PER_DIFFICULTY for each difficulty point: 20 (difficulty 1) to 110 (10)
    "loss": 5,
    "fled": 0,
}  # the level is derived from the XP by the database
XP_PER_DIFFICULTY = 10  # a harder encounter is worth more, so farming the easiest one does not pay
GID_PREFIX = "encounter:"  # marks the prepared transactions that belong to this module


def _apply_to_player(
    connection, values: dict, reward_monster_id: int | None, xp: int, member_ids: list[int]
) -> dict:
    """Phase 1 work: the reward and the experience of the player and of the monsters that fought,
    as the players role, in the open transaction. The monsters are matched on the owner too, so
    an id that is not the player's changes nothing."""
    with connection.cursor(cursor_factory=RealDictCursor) as cursor:
        act_as(cursor, "players")  # from here on the database applies the players' own rights
        if reward_monster_id is not None:
            repository.insert(
                cursor,
                "player_monsters",
                {
                    "player_id": values["player_id"],
                    "monster_id": reward_monster_id,
                    "source": "reward",
                },
            )
        player = repository.increment(cursor, "players", values["player_id"], "xp", xp)
        if player is None:
            abort(404, f"no row {values['player_id']} in players")
        player["monsters"] = repository.increment_owned(
            cursor, "player_monsters", member_ids, values["player_id"], "xp", xp
        )
        # A prepared transaction belongs to the role that prepares it, and only that role (or a
        # superuser) may finish it: go back to the login role so recovery can.
        cursor.execute("RESET ROLE")
    return player


def experience(outcome: str, difficulty: int) -> int:
    """The XP an outcome is worth: a win grows with the difficulty, a loss does not.

    >>> experience("win", 1), experience("win", 5), experience("loss", 5), experience("fled", 3)
    (20, 60, 5, 0)
    """
    bonus = XP_PER_DIFFICULTY * difficulty if outcome == "win" else 0
    return XP_BY_OUTCOME[outcome] + bonus


def template_difficulty(template_id: int) -> int:
    """The difficulty of an encounter template, read from the encounters' own server (the
    caller does not say how much a result is worth)."""
    with transaction("encounters", "encounters") as cursor:
        template = repository.select_one(cursor, "encounter_templates", template_id)
    if template is None:
        abort(404, "encounter template not found")
    return template["difficulty"]


def record_encounter(
    values: dict,
    reward_monster_id: int | None,
    battle: dict | None = None,
    member_ids: list[int] | None = None,
) -> dict:
    """Save an encounter and apply its consequences to the player; return both rows.

    :param values: the encounter row (player, team, template, wild monster, outcome, details)
    :param reward_monster_id: the monster won, only allowed when the outcome is a win
    :param member_ids: the player's monsters that fought: each earns the same experience as the player
    :param battle: `{"id", "turn", "state"}` of the interactive battle this result ends (it is
        closed in the same transaction as the encounter row, so a battle that is not open or has
        moved on makes the whole result fail and nothing is applied)
    :return: `{"encounter": row, "player": {"id", "xp", "level", "monsters": [{"id", "xp", "level"}]}}`
    """
    outcome = values["outcome"]
    if outcome not in XP_BY_OUTCOME:
        abort(400, "outcome must be 'win', 'loss' or 'fled'")
    if reward_monster_id is not None and outcome != "win":
        abort(400, "only a win can carry a reward")
    references.check_references("encounters", values)
    if reward_monster_id is not None:
        references.check_references("player_monsters", {"monster_id": reward_monster_id})
    xp = experience(outcome, template_difficulty(values["template_id"]))
    resolution_id = str(uuid.uuid4())

    with checkout("players") as players:
        players.tpc_begin(players.xid(0, GID_PREFIX + resolution_id, "db-manager"))
        try:
            player = _apply_to_player(players, values, reward_monster_id, xp, member_ids or [])
            players.tpc_prepare()  # phase 1: the players' server promises it can commit
        except BaseException:
            players.tpc_rollback()
            raise
        try:  # the decision: the encounter row, on the encounters' server
            row = {**values, "details": {**values["details"], "xp_gained": xp}}
            with transaction("encounters", "encounters") as cursor:
                encounter = repository.insert(
                    cursor, "encounters", {**row, "resolution_id": resolution_id}
                )
                if battle is not None:
                    battle_operations.close_battle(
                        cursor,
                        battle["id"],
                        values["player_id"],
                        battle["turn"],
                        battle["state"],
                        encounter["id"],
                    )
        except (OperationalError, InterfaceError):
            # Unknown whether the row was committed: leave the prepared transaction to the
            # recovery, which looks at the encounters' server and decides.
            log.exception("encounter %s: outcome unknown, left to the recovery", resolution_id)
            players.close()
            raise
        except BaseException:
            players.tpc_rollback()  # the encounter was definitely not saved
            raise
        try:
            players.tpc_commit()  # phase 2
        except Exception:  # noqa: BLE001 - the decision is taken: the recovery will finish it
            log.exception(
                "encounter %s: commit of the player part left to the recovery", resolution_id
            )
            players.close()
    return {"encounter": encounter, "player": player}
