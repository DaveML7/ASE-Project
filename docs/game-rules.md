# Game rules

The rules below are the ones the scaffold implements. Change them here first, then
in the matching pure functions, then in the unit tests.

## Collection

* A new player receives 3 starter monsters (`source='starter'`): by default the ones with the lowest
  catalogue ids. With `first_monster_id` at registration (US-07) the player picks the first one among the
  common monsters (`GET /internal/starter-candidates` is the list the players service accepts); the other
  two are the default starters. Anything else is a 400 and no account is created.
* Winning an encounter awards one monster the player does not own yet with probability
  50% (`REWARD_CHANCE`), picked with rarity weights: common 6, rare 3, epic 1.5, legendary 0.5 (`pick_reward`).
* If the player owns every catalogue monster, a win awards nothing (no duplicates).

## Monster characteristics

Every monster has `element`, `hp`, `attack`, `defence` and `rarity`, and an image at
`/monsters/{id}/image`. Element is one of fire, water, nature, air, earth.

## Nicknames and monster experience (US-13)

* A monster can have a nickname of 1-30 printable characters (`PATCH /players/me/monsters/{id}`; `null`
  removes it). Nothing else of a monster can be edited.
* Monsters level up by themselves; there is nothing to spend or to press. Every monster of the team that
  fought in an encounter earns the same XP as the player (a win 10 + 10 per difficulty point, a loss 5),
  and a monster's level is `1 + xp / 100`, derived by the database like the player's level, so no service
  can write it. A monster at the bench earns nothing. The collection shows `xp`, `level_start_xp` and
  `next_level_xp` of every monster, and the encounter result lists, for each monster of the team, its
  `level_before`, its new `level` and its `xp`. The XP is applied in the same two-phase transaction as the
  player's XP and the reward, to the player's own monsters only, so a lost connection never leaves a fight
  half counted. The level counts in the team's power (`attack x level`): a team grows by fighting.

## Teams

* Between 1 and 3 monsters (`TEAM_MAX_SIZE`), all from the player's collection.
* At most 20 teams per player (`TEAMS_PER_PLAYER`); a 21st is refused with 409 until one is
  deleted. A team name, when given, must be a non-blank string (max. 40 characters).
* The same monster cannot appear twice in a team.
* Validation is a pure function (`services/teams/team_rules.py`) reused by create,
  update and `POST /teams/{id}/validate`.

## Encounters

1. The player picks an encounter template and one of their teams.
2. The service fetches the team (teams service) and the collection (players service);
   it never trusts client-side monster data.
3. Resolution:
   * `team_power = sum(attack * level)` over the team members.
   * `threshold = (wild.defence * 3 + wild.hp) * (0.5 + (difficulty - 1) * 0.2)`: x0.5 at difficulty 1,
     x0.7, x0.9, x1.1 and x1.3 at difficulty 5. A team of the three starter monsters
     wins the first two templates; Ashfall Ridge needs them at level 2 (about 100 XP each), Skyline Duel
     level 2-3, Deep Trench level 4 or stronger monsters. A team of one monster is too weak for any of
     them (the web page selects three monsters when a team is created).
   * Element advantage: the share of team members whose element beats the wild
     element (fire beats nature, nature beats water, water beats fire; air and earth beat each other) gives
     `+15%` score per full share.
   * `score = team_power * (1 + 0.15 * advantage) * uniform(0.85, 1.15)`.
   * Win if `score >= threshold`.
   The random numbers (roll and reward) come from the operating system (`SystemRandom`),
   so earlier results cannot be used to predict later ones. A team containing a monster
   the player no longer owns is refused (422) instead of fighting with fewer members.
4. Outcomes: `win` (+10 XP plus 10 per difficulty point: 20 at difficulty 1, 60 at difficulty 5; possible
   reward), `loss` (+5 XP, no reward) or, only in an interactive battle,
   `fled` (no XP, no reward).
5. Level is `1 + xp / 100` (integer division), computed by the database as a generated
   column: no service can write it, so level and XP cannot disagree.
6. Encounter row, reward and XP increase are written in one transaction by the db-manager
   (the encounter with the encounters role, the reward and the XP with the players role; the
   amounts are decided there, not by the encounters service: the difficulty that sets the XP of a
   win is read by the db-manager from the template on the encounters' server). The XP is changed with an atomic
   `xp = xp + n` (never read-modify-write), so concurrent encounters cannot overwrite each
   other. If two simultaneous wins pick the same reward, the unique constraint rejects the
   second and the service retries (up to 3 attempts, re-reading the collection) before
   answering 409 (retryable). Both
   outcomes are always possible: a weak team can only win on a lucky roll, a very
   strong team can only lose on an unlucky one, and mid-strength teams vary.

## Interactive battles (US-21, US-22)

`POST /encounters` stays the one-request fight above. `POST /encounters/battles` instead opens a battle that
the player plays action by action (`POST /encounters/battles/{id}/actions`: `attack`, `capture` or `flee`).
Each action is followed by the wild monster's counter-attack, unless it ended the battle.

* Hit points: the catalogue value raised 10% per level; the wild monster starts at its catalogue hit points raised
  100% per difficulty step above 1 (x5 at difficulty 5).
* `attack`: the standing members hit together. Damage = sum of (attack raised 10% per level) x
  (1 + 15% x share of the team strong against the wild element) x a roll in 0.85-1.15, minus half the wild
  defence, at least 1. When the wild monster reaches 0 hp the battle is a win.
* `capture`: works with a chance by rarity (common 50%, rare 35%, epic 20%, legendary 10%), multiplied by
  1.5 at 0 hp down to 0.5 at full hp, between 5% and 95%. A captured monster ends the battle as a win and is
  the reward. A monster the player already owns cannot be captured (409).
* `flee`: works half of the time and ends the battle as `fled` (no XP, no reward); otherwise the wild
  monster strikes.
* The wild monster hits the first standing member: attack x (1 + 25% per difficulty step above 1) x a roll,
  minus half the member's defence, at least 1. A member at 0 hp is out; with every member out the battle is a
  loss. On a win without capture the usual reward chance applies.
* A player has at most one open battle (`GET /encounters/battles/current` resumes it); one nobody has played
  for 30 minutes is abandoned. The state is saved after every action with a `turn` counter: two parallel
  actions cannot both apply (the second is a 409), and the final result, the reward, the XP and the closing of
  the battle happen together, so a battle can end only once.

## Friends and duels (US-26, US-27)

* A player asks another by username; the other accepts or declines, and either side can remove a friend or
  cancel a request. If both ask each other the two requests meet and they are friends at once. At most 50
  friends and open requests per player; asking twice or oneself is refused.
* A friend can be challenged with one of the challenger's teams (`POST /encounters/duels`); a non-friend is a
  403. At most 10 pending challenges per player and one per friend. The challenger's team is stored as a
  snapshot and stays hidden until the duel is settled.
* The friend accepts with one of their own teams and the duel is fought once: each team scores
  `team power x (1 + 15% x advantage) x a roll in 0.85-1.15` (advantage: the share of the team whose element
  beats an element of the other team); the higher score wins (a tie goes to the challenger). Both players then
  see the winner and both teams. A duel gives no XP and no reward. Either player can decline or cancel a
  pending duel; a settled one is a 409; a stranger gets 404.

## Lifecycle and contingencies

* A one-request encounter is created and resolved in the same request; an interactive battle is the only
  "open" state, and it is closed by its result or abandoned after 30 minutes.
* If the teams or players service is unreachable, the encounter request fails with
  502 and nothing is persisted (no partial reward, no XP change). The result itself crosses two database
  servers with a two-phase commit, so a crash between them leaves it either complete or absent.
* Deleting a team does not touch history: the team snapshot lives in the result.
