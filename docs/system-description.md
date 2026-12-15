# The Monster Tamers system, described

This document describes the whole system: what it does, the specifications it implements and how each
one is implemented, how the parts fit together, and how it is organised. Every module and function is
listed in [module-reference.md](module-reference.md) (generated from the code); the evidence for each
requirement is in [requirements-compliance.md](requirements-compliance.md).

## 1. What the system is

Monster Tamers is the backend of a monster-collecting game. A player registers, receives three starter
monsters, builds a team of up to three, and sends it into encounters against wild monsters. The server
decides the outcome with the game rules, grants experience and, sometimes, a new monster, and keeps the
history. The progress is saved: signing in again, or restarting the whole system, changes nothing.

It is built as microservices behind one public entry point, with a small browser client that holds no
game logic. The client is optional: everything can be done with `curl` (see "Using the API from a terminal" in the README).

## 2. Architecture at a glance

```
 browser (frontend container, http://localhost:8000)           curl / Newman / Locust
            \                                                      /
             \------------- HTTPS, TLS 1.3, token in header --------/
                                       |
                                 +-----v-----+
                                 |  gateway  |  :8443, the only published port
                                 +-----+-----+  route table, JWT check, rate limit, CORS
        +---------+----------+---------+----------+-----------+
        v         v          v         v          v           v
     +------+ +--------+ +--------+ +-------+ +----------+ +---------+
     | auth | |players | |monsters| | teams | |encounters| | history |
     +--+---+ +---+----+ +---+----+ +---+---+ +----+-----+ +----+----+
        |         |          |          |          |            |
        +---------+----------+----+-----+----------+------------+
                                   v     (HTTPS + signed service token)
                             +------------+
                             | db-manager |  the only component that speaks SQL
                             +-----+------+
                                   v     (verified TLS, one role per caller)
                             +------------+
                             | PostgreSQL |  five servers, one per owner service
                             +------------+
```

| Component | Job | Public? |
| --- | --- | --- |
| `gateway` | Forwards only the routes of an explicit table; checks the token, the revocation list and the rate limits; no business logic | yes, port 8443 |
| `auth` | Registration, login, logout, password hashing, issuing user tokens (the only holder of the signing key) | no |
| `players` | Profile, level and experience, the personal collection, the starter monsters (and the choice of the first), nicknames, monster experience, friends | no |
| `monsters` | The public catalogue and generated SVG artwork | no |
| `teams` | Creating, changing, deleting and validating teams | no |
| `encounters` | Encounter templates, the resolution of a fight, interactive battles and friendly duels | no |
| `history` | Read-only view of past encounters | no |
| `db-manager` | Authorises, validates and executes every database request | no |
| `db-auth`, `db-players`, `db-monsters`, `db-teams`, `db-encounters` | One PostgreSQL server per data owner, each with TLS, its own volume and passwords and a restricted application login | no |
| `init` | One-shot job: creates secrets, key pairs, a CA and a certificate per service | no |

Everything except the gateway lives on a Docker network with no published ports (the test override
publishes them on loopback only, for the component tests). The frontend runs in its own container
outside that network and talks only to the gateway.

## 3. How a request travels

Following `POST /encounters` (the most complete one):

1. The **gateway** matches `(service, method, path)` against the route table (anything else is 404 or
   405), verifies the EdDSA token (signature, expiry, issuer, audience), refuses it if it is in the
   revocation list, applies the per-player rate limit, adds a request id and forwards the call over HTTPS.
2. **encounters** validates the body again (the service never trusts the gateway), then fetches the team
   from `teams` and the template from the database at the same time.
3. It asks `players` for the collection. Both internal calls carry a 60-second service token signed with
   the caller's own key **and** the player's own token, so a service cannot read the data of a player who
   is not the one asking.
4. It resolves the fight with the pure functions of `encounter_rules.py` and picks a reward (a monster the
   player does not own yet, with a probability).
5. It sends the result to the **db-manager** (`POST /db/encounters/resolution`). The result lives on two
   servers, so the db-manager runs a **two-phase commit**: the reward and the experience are applied with the
   players role and *prepared* on the players server; the encounter row (the decision) is written on the
   encounters server; then the prepared transaction is committed. A background recovery finishes any
   transaction left in doubt by a crash. The amounts (20 or 5 XP, nothing for a flight, a reward only on a win)
   are decided there.
6. The answer goes back with the outcome, the details and the new progress. The request id is in the log of
   every service it crossed, so `grep rid=<id>` over the logs shows the whole path.

## 4. The specifications and how they are implemented

### 4.1 Functional requirements: the user stories

All stories, mandatory (red and yellow) and optional (green), are done; the Given/When/Then criteria and the tests that prove
each are in [backlog.md](backlog.md).

| Story | What the player can do | Implemented by |
| --- | --- | --- |
| US-01 Create an account | `POST /auth/register`: 3-20 letters, digits or `_`; password 8-128 characters | `services/auth/app.py`, `account_registration.py`; the username is lower-cased and unique by database constraint |
| US-02 Log in | `POST /auth/login` returns a 30-minute token (OAuth2 password-grant shape) | `services/auth/app.py`, `common/ase_common/user_tokens.py` |
| US-03 Progress kept | Level, experience, collection, teams and history live in PostgreSQL; a restart or a new login changes nothing | `players_data` schema on the `db-players` server, volume `db_players_data`; `tests/integration/test_progress_integrity.py` |
| US-05 Account data protected | scrypt password hash, additionally encrypted with AES-256-GCM in the column; no credential leaves any API | `services/auth/password_hashing.py`, `dbmanager/crypto/column_encryption.py`, `field_cipher.py` |
| US-06 Starter monsters | Three starters on registration, with a retry that never duplicates them | `services/players/player_creation.py` |
| US-09 My monsters | `GET /players/me/monsters`, each with its characteristics and level | `services/players/app.py` |
| US-10, US-11 Catalogue, image | `GET /monsters`, `/monsters/{id}`, `/monsters/{id}/image`; public, cached, with `ETag` and `304` | `services/monsters/app.py`, `common/ase_common/http_cache.py`, `catalogue.py` |
| US-12 Earned monster added | A winning encounter may add a monster the player does not own; no duplicates (unique constraint) | `encounter_rules.pick_reward`, `dbmanager/operations/encounter_results.py` |
| US-14, US-15, US-16 Teams | Create (1-3 monsters, all owned, no repeats, at most 20 teams), replace members, delete, and `GET /teams/{id}/validation` | `services/teams/team_rules.py` (pure rules), `team_store.py`, `dbmanager/operations/team_operations.py` |
| US-17 Available encounters | `GET /encounters`: templates with their wild monster | `services/encounters/app.py` |
| US-18, US-19 Start and resolve | `POST /encounters`: the server computes the result; the client cannot send an outcome | `encounter_rules.py` (rules), `encounter_resolution.py` (flow) |
| US-20 Result details | The stored snapshot: team, wild monster, score against threshold, XP, reward | `GET /encounters/{id}` |
| US-23, US-24 History | `GET /history` (keyset pages, newest first, `Link` header) and `GET /history/{id}` | `services/history/app.py`, `dbmanager/operations/encounter_history.py` |
| US-25 Protected from tampering or loss | One transaction for result, reward and XP; atomic `xp = xp + n`; limits enforced by the database; the client cannot choose an outcome | `dbmanager/operations/encounter_results.py`, `db/schema/*.sql`; `tests/integration/`, `concurrency_races.py` |
| US-28 Simple interface | A static page with seven tabs (Play, Teams, My monsters with nicknames, Friends with duels, History, All monsters, Profile): Play (opponents with their wild monster, interactive battles with attack, capture and flee, quick fights, a report with the reason of the result, the moves, the XP of the player and of each monster), Teams (create, edit, check against the rules, delete, use in Play), My monsters (level and experience), History (pages of 5 or 10 with the details and moves of each encounter) and All monsters; sign in and registration with first monster choice and errors under the fields | `frontend/` |
| US-04, US-08 (optional) | Avatar, display name and faction via `PATCH /players/me`; the faction (fire, water, nature, air, earth) doubles the weight of its element in reward drops (the username is the login identifier and is immutable) | `services/players/app.py` |
| US-07 (optional) Choose the first monster | `first_monster_id` at registration, one of the common monsters; the two others are the default starters | `services/players/player_creation.py` (`choose_starters`), `services/auth/account_registration.py` |
| US-13 (optional) Improve or customize | `PATCH /players/me/monsters/{id}` (nickname); monsters level up on their own: the monsters of the team earn the XP of every encounter (`xp`, `level` in the collection and in `progress.monsters`) | `services/players/app.py`, `dbmanager/operations/encounter_results.py` |
| US-21, US-22 (optional) Leave an encounter, choose actions | `POST /encounters/battles`, then `POST /encounters/battles/{id}/actions` with `attack`, `capture` or `flee`; the state is saved after every action | `services/encounters/battle_rules.py` (rules), `battle_flow.py` (flow), `dbmanager/operations/battle_operations.py` |
| US-26 (optional) Friends | `/players/me/friends`: ask by username, accept (`PATCH` with `accepted`), remove, cancel; visible only to the two sides | `services/players/friend_list.py`, `dbmanager/operations/friend_operations.py` |
| US-27 (optional) Challenge a friend | `POST /encounters/duels`, then `PATCH /encounters/duels/{id}` with `accepted` or `declined`; the challenger's team stays hidden until the answer; no XP | `services/encounters/duel_rules.py`, `duel_flow.py`, `dbmanager/operations/duel_operations.py` |

### 4.2 The game rules ([game-rules.md](game-rules.md))

* A team has 1-3 distinct monsters of the player. Power is `sum(attack x (1 + 0.10 x (level - 1)))`.
* The threshold is `(defence x 3 + hp) x F[difficulty]`, with `F` a calibrated table with ten entries (difficulty 1..10).
* Element advantage (fire > nature > water > fire; air and earth beat each other) adds up to 15%.
* `score = power x (1 + 0.15 x advantage) x uniform(0.7, 1.3)`; the player wins when `score >= threshold`.
* A win gives 10 XP plus 10 per difficulty point (20 to 110, so farming the easiest encounter does not
  pay) and a 50% chance of a new monster (weighted by rarity); a loss gives 5 XP; fleeing from an
  interactive battle gives nothing.
* An interactive battle is played turn by turn (attack, capture, flee) against the wild monster's hit points;
  its hit points and attack are scaled per difficulty (`WILD_SCALE`): a battle takes 4-6 turns and the hard templates need a strong team;
  a duel between friends compares two team scores and gives no XP. Both are in [game-rules.md](game-rules.md).
* The level is `min(10, 1 + xp / 100)`, a generated database column: no service can write it.
* The rules are pure functions (no I/O), unit-tested, and use the operating system's random source.

### 4.3 Technical requirements of the course

| Requirement | How it is implemented |
| --- | --- |
| Microservices, one `docker compose up` | `docker-compose.yml`: gateway, six domain services, db-manager, five PostgreSQL servers, the init job. No configuration file needed |
| REST over HTTPS | Flask services over TLS 1.3; a private CA and one certificate per service are generated by `init`; certificates are always verified (`verify=False` is forbidden and tested) |
| Per-service data store | One PostgreSQL **server** per data owner, each with its own schema, `NOLOGIN` role, volume and passwords; the db-manager runs each request as the caller's role (`SET LOCAL ROLE`), so the database itself refuses what the policy does not list; no foreign key crosses a server, so the db-manager checks cross-service references before it writes |
| OAuth2 / JWT (Access Security lab) | Password grant at `/auth/login`; EdDSA tokens with `iss`, `aud`, `exp`, `jti`; logout revokes the token (the revocation list is checked by the gateway and by every service that verifies a user token); 401 for a bad token, 403 for a foreign resource |
| Service-to-service identity | Ed25519 keys per service, 60-second signed tokens, public keys handed only to allowed callers; no shared secret |
| Input validation, sensitive data encrypted | Validation in every service (types, sizes, characters); the db-manager accepts only allow-listed tables and columns with bound parameters; AES-256-GCM columns; scrypt hashes |
| Containers in user mode | Non-root users, `cap_drop: ALL`, read-only filesystem, `no-new-privileges`, memory and process limits |
| Frontend outside Compose, no logic | `frontend/` has its own Dockerfile and `docker run`; it only calls the gateway and shows what it returns |
| OpenAPI of the public and the internal APIs | `docs/openapi/gateway.yaml` by hand (schemas, examples, errors); the six service files are generated from it; `db-manager.yaml` by hand; a contract audit checks real answers against the schemas |
| Postman/Bruno collections | `docs/postman/`: one valid and one invalid request per endpoint, for each service, run on the service itself and again through the gateway; an acceptance collection maps to user stories |
| Locust, gateway only | `tests/locust/locustfile.py`; results in [performance.md](performance.md) |
| Static analysis and dependency scans | Ruff, bandit, pip-audit (exact pins), Trivy on every image, Dependabot, all in CI |
| Backlog completed | [backlog.md](backlog.md) and the spreadsheet, generated from one data table |
| GitHub Actions workflow copy | `docs/github-actions/ci.yml`, identical to `.github/workflows/ci.yml` (tested) |
| Final report (PDF) | `docs/Monster_Tamers_Final_Report.pdf` (source `docs/report/`); member details and the Docker Scout screenshot are filled in by the group |

## 5. The data

Five servers, one schema and one owner each (`db/schema/<owner>.sql`; grants generated from `access_policy.py` into `db/access/<owner>.sql`):

| Schema | Tables | Notes |
| --- | --- | --- |
| `auth_data` | `credentials`, `revoked_tokens` | encrypted hash; a credential is pending until the profile exists; revocations expire with the token and are purged |
| `players_data` | `players`, `player_monsters`, `friendships` | `level` is generated from `xp`; unique `(player_id, monster_id)` prevents duplicates; one friendship per pair |
| `monsters_data` | `monsters` | the seed catalogue |
| `teams_data` | `teams`, `team_slots` | a trigger under a per-player advisory lock enforces the 20-team limit even under concurrency |
| `encounters_data` | `encounter_templates`, `encounters`, `battles`, `duels` | the encounter stores a JSON snapshot of the team and the opponent, so history survives later edits; a battle holds its state as JSON and a `turn` counter; a duel holds the challenger's team snapshot |

Indexes cover the hot queries (history by player and time, teams by player); live tests read the
query plans to prove they are used.

**Ownership.** A service writes only its own tables. The one effect across servers, an encounter's
reward and experience, is applied by the db-manager with the players' role (and committed in two phases
with the encounter row), so the owner's rules decide the amounts and the encounters role has no right on the
players' tables. References that used to be foreign keys (a monster of a collection, the player of a team) are
checked by the db-manager (`references.py`) before it writes.

## 6. Security, layer by layer

1. **Edge.** Deny-by-default route table; TLS 1.3 only; rate limits per minute (login 60 per address and
   10 per address and account, registration 30, encounters 30 per player, 300 per player and 1200 per
   anonymous address in general); body size limit; CORS limited to the frontend origin; uniform JSON errors
   that never carry a stack trace or a SQL detail.
2. **Identity.** Short-lived EdDSA user tokens, revocable in every service that verifies them; asymmetric service tokens; the owner's own token
   is required on internal endpoints that touch player data.
3. **Data.** Scrypt plus AES-256-GCM for credentials; parameterised SQL only; one database role per service.
4. **Runtime.** Unprivileged, read-only containers with limits; each container mounts only its own keys.
5. **Supply chain.** Exact pins everywhere, per-service images with only the dependencies they use,
   pip-audit, Trivy, Dependabot; no secret in the repository or in an image.

The threats, the controls and what is still open are in [THREAT_MODEL.md](../THREAT_MODEL.md) and
[security.md](security.md). A compromised service can still do what its own role allows (for example the
encounters service can record an encounter for any player, worth 20 or 5 XP).

## 7. Resilience and performance

* **Resilience** (`common/ase_common/resilience.py`): a circuit breaker per target, separate connect and
  read timeouts, bounded retry only for safe calls; timeout is 504, open circuit 503, other upstream
  failures 502. The catalogue is served from a cache even while the database layer is down.
* **Concurrency:** gthread workers, a connection pool sized to the threads, independent lookups run in
  parallel, password hashing takes turns so memory stays bounded.
* **Cost:** keyset pagination, one query for a team and its members, `ETag`/`304`, indexes proved by query
  plans. Complexity tests check that the hot paths do not grow with the data.
* **Measured** (one 4-core machine, everything on it): 100 virtual users, no failures, median 18 ms, an
  encounter 35 ms median. See [performance.md](performance.md).

## 8. How it is tested

| Level | What | Where | Run by |
| --- | --- | --- | --- |
| Unit | Rules, validation, SQL building, policy, crypto, handlers with in-memory fakes | `tests/unit/<component>/` | `python -m pytest -q` |
| Specification | Every endpoint against its OpenAPI entry with mocked dependencies: no hidden or missing route, 401/403 without credentials, 400 for a malformed body before any database call, never a 500 when the database or a peer is down or finds nothing, documented rate limits equal to the configured ones, Postman and Locust coverage | `tests/unit/project/test_specification.py` | `python -m pytest -q` |
| Code quality | No copied block of 6+ lines, a docstring on every module, class and function, size limits, pure rule modules, no SQL outside the db-manager | `tests/unit/project/test_code_quality.py` | `python -m pytest -q` |
| Frontend | The page logic with a fake DOM | `tests/frontend/*.test.cjs` | `node --test` |
| Component | One valid and one invalid request per endpoint, on each service | `docs/postman/` | Newman |
| Integration | The same requests through the gateway, the acceptance collection, account isolation (every route with a second account's token), malformed requests to the internal routes, concurrency, persistence, database isolation, query plans, request cost | `tests/integration/` | pytest with the stack up |
| Complexity | Cost per operation does not grow with the data | `tests/performance/` | pytest |
| Load | Core loop through the gateway | `tests/locust/` | Locust |
| Audit | Black-box attacks, fuzzers (gateway and db-manager), race conditions, business-logic abuse, contract audit | `tools/pentest/` | scripts, see [audit-report.md](audit-report.md) |

Measured line coverage of the product code (services, `ase_common`, `init`): 85% from the unit tests
alone, 96% with the live tests, Newman and the audit scripts (measured inside the running containers).
What is left are mostly branches for a database or a peer that fails at one precise moment.

CI (`.github/workflows/ci.yml`) runs all of it and also regenerates every generated file and fails on any
difference, so documentation, grants, images, collections and the module reference cannot drift.

## 9. How the code is organised

**One module, one reason to change.** Modules are small (the largest is about 160 lines) and named for
what they are for. The layers inside a service are the same everywhere:

| Layer | Example | Rule |
| --- | --- | --- |
| Routes | `services/encounters/app.py` | Parse, call, answer; no rules and no SQL |
| Rules | `encounter_rules.py`, `team_rules.py` | Pure functions, no I/O, unit-tested |
| Flow | `encounter_resolution.py`, `team_store.py` | Orchestrates calls to other services and the database client |
| Shared | `common/ase_common/*` | One module per cross-cutting concern; repeated route boilerplate is a decorator |
| Persistence | `services/db_manager/dbmanager/*` | Policy, validation, SQL building, execution and routes are separate modules |

The db-manager package is split in four sub-packages next to `access_policy.py` (the one place where
permissions live): `routes/` (one blueprint per caller: `table_routes.py` generic CRUD, `batch_routes.py`,
`team_routes.py`, `player_routes.py`, `encounter_routes.py`, `auth_routes.py`, and the error handlers),
`operations/` (multi-step work in one transaction: teams, friends, battles, duels, the two-phase
encounter result and its recovery, history pages, revocation cleanup), `storage/` (connection pools, generic
row access, SQL building, validation, references) and `crypto/` (the encrypted columns).

Repository layout:

```
common/ase_common/   shared library (one module per concern)
services/<name>/     one service: app.py (routes) + rules + flow + Dockerfile (generated)
services/db_manager/dbmanager/   the persistence package: access_policy.py + routes/ operations/ storage/ crypto/
init/                the first-start job (provisioning/ has one module per kind of material)
db/                  schema, generated grants, the database image
docker/              the one gunicorn configuration
frontend/            static client (own Dockerfile)
docs/                OpenAPI, Postman, backlog, design and security notes
tests/unit/<component>/  unit tests, one folder per service (+ common, init, project checks)
tests/frontend/      the frontend's Node tests; tests/integration/ live tests; tests/locust/ load tests
tests/api/           the generator of the Postman collections; tests/performance/ complexity tests
tools/               generators (OpenAPI, images, grants, backlog, module reference) and audit scripts
```

Generated files (never edited by hand): `docs/openapi/<service>.yaml`, `services/*/Dockerfile` and
`requirements.txt`, `db/access/<owner>.sql`, `docs/postman/*.json`, `docs/backlog.md` and its spreadsheet,
and [module-reference.md](module-reference.md).

### Client-side assumptions

The rules live in the backend; the client (`frontend/`) only shows what the API answers. What it does assume:

* **One origin.** Every call goes to the gateway (`API_BASE` in `frontend/api.js`, `https://localhost:8443/api/v1`).
  The browser must have accepted the self-signed certificate once; the page says so when it cannot connect.
* **The token.** The access token from `/auth/login` or `/auth/register` is kept in `sessionStorage` (this tab
  only) and sent as `Authorization: Bearer`. The token lives 30 minutes from the login (`JWT_TTL_SECONDS`; no requirement fixes its length) and is renewed with `POST /auth/refresh` while the player is active (the page does it when under 5 minutes are left; the old token is revoked, and a login ends after 8 hours, `JWT_MAX_SESSION_SECONDS`). A 401 clears it, hides the game screens at once and shows the login form with a message saying the progress is saved; *Log out* revokes it on
  the server first. The client never reads what is inside the token.
* **Combining answers.** A monster's card puts together its details (`/players/me/monsters` or `/monsters`) and
  its picture (`/monsters/{id}/image`, loaded by the browser as an image). The opponent preview shows a
  template from `/encounters`, which already carries the wild monster. After an encounter the client reloads the profile and the history instead of
  computing new XP, levels or the collection itself.
* **The page does not reach the limits by itself.** After a quick fight or a battle starts, both start buttons rest for
  2.2 seconds (27 starts a minute at most, under the server's 30), so a player who mashes the button sends one request.
* **The page shows the waiting times.** The login lasts 30 minutes and is renewed while the player is active: only an idle
  page shows, in the last two minutes, a banner with a countdown and a *Stay signed in* button. After a `429` or `503` with `Retry-After` a banner counts the wait down
  and the action buttons do not send requests until it is over. The history is loaded only when its tab opens.
* **Form checks are only a convenience.** Lengths and required fields are checked in the page to show the
  mistake under the field; the server checks everything again and its problem-details answer (`detail`, also `message`) is what
  the page shows (with the field it names, or the `Retry-After` delay on a 429).
* **Nothing is decided in the page.** Team validity comes from `GET /teams/{id}/validation`, levels and the XP
  needed for the next level from `/players/me`, the result of an encounter from `POST /encounters`; the
  history is paged with the server's cursor (`before`), 5 or 10 entries at a time.

## 10. Known limits and choices

* There is no known functional gap: every story of the backlog is implemented. Open points are operational.
* The db-manager runs as two replicas; the shared Redis is a single container, but both users of it fall back to local memory if it is down.
* A revoked token is refused everywhere within 1 second (at once in the gateway and in auth).
* A compromised service can still do what its own database role allows.
* The component-test stack runs with mutual TLS off; the CI job `mtls` runs the gateway suites on the shipped stack, which enforces it (see docs/security.md).
* The final report is `docs/Monster_Tamers_Final_Report.pdf`; the group completes the member table and the Docker Scout screenshot.
