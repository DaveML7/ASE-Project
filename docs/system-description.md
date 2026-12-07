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
game logic. The client is optional: everything can be done with `curl` (see the README walkthrough).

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
                             | PostgreSQL |  five schemas, one per owner service
                             +------------+
```

| Component | Job | Public? |
| --- | --- | --- |
| `gateway` | Forwards only the routes of an explicit table; checks the token, the revocation list and the rate limits; no business logic | yes, port 8443 |
| `auth` | Registration, login, logout, password hashing, issuing user tokens (the only holder of the signing key) | no |
| `players` | Profile, level and experience, the personal collection, the starter monsters | no |
| `monsters` | The public catalogue and generated SVG artwork | no |
| `teams` | Creating, changing, deleting and validating teams | no |
| `encounters` | Encounter templates and the resolution of a fight | no |
| `history` | Read-only view of past encounters | no |
| `db-manager` | Authorises, validates and executes every database request | no |
| `PostgreSQL` | The data, with TLS and a restricted application login | no |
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
5. It sends the result to the **db-manager** (`POST /db/encounters/resolution`). In **one transaction** the
   db-manager writes the encounter with the encounters role, then the reward and the experience with the
   players role. The amounts (20 or 5 XP, a reward only on a win) are decided there.
6. The answer goes back with the outcome, the details and the new progress. The request id is in the log of
   every service it crossed, so `grep rid=<id>` over the logs shows the whole path.

## 4. The specifications and how they are implemented

### 4.1 Functional requirements: the user stories

All red and yellow (mandatory) stories are done; the Given/When/Then criteria and the tests that prove
each are in [backlog.md](backlog.md).

| Story | What the player can do | Implemented by |
| --- | --- | --- |
| US-01 Create an account | `POST /auth/register`: 3-20 letters, digits or `_`; password 8-128 characters | `services/auth/app.py`, `account_registration.py`; the username is lower-cased and unique by database constraint |
| US-02 Log in | `POST /auth/login` returns a 30-minute token (OAuth2 password-grant shape) | `services/auth/app.py`, `common/ase_common/user_tokens.py` |
| US-03 Progress kept | Level, experience, collection, teams and history live in PostgreSQL; a restart or a new login changes nothing | `players_data` schema, volume `db_data`; `tests/integration/test_progress_integrity.py` |
| US-05 Account data protected | scrypt password hash, additionally encrypted with AES-256-GCM in the column; no credential leaves any API | `services/auth/password_hashing.py`, `dbmanager/column_encryption.py`, `field_cipher.py` |
| US-06 Starter monsters | Three starters on registration, with a retry that never duplicates them | `services/players/player_creation.py` |
| US-09 My monsters | `GET /players/me/monsters`, each with its characteristics and level | `services/players/app.py` |
| US-10, US-11 Catalogue, image | `GET /monsters`, `/monsters/{id}`, `/monsters/{id}/image`; public, cached, with `ETag` and `304` | `services/monsters/app.py`, `common/ase_common/http_cache.py`, `catalogue.py` |
| US-12 Earned monster added | A winning encounter may add a monster the player does not own; no duplicates (unique constraint) | `encounter_rules.pick_reward`, `dbmanager/encounter_results.py` |
| US-14, US-15, US-16 Teams | Create (1-3 monsters, all owned, no repeats, at most 20 teams), replace members, delete, and `POST /teams/{id}/validate` | `services/teams/team_rules.py` (pure rules), `team_store.py`, `dbmanager/team_operations.py` |
| US-17 Available encounters | `GET /encounters`: templates with their wild monster | `services/encounters/app.py` |
| US-18, US-19 Start and resolve | `POST /encounters`: the server computes the result; the client cannot send an outcome | `encounter_rules.py` (rules), `encounter_resolution.py` (flow) |
| US-20 Result details | The stored snapshot: team, wild monster, score against threshold, XP, reward | `GET /encounters/{id}` |
| US-23, US-24 History | `GET /history` (keyset pages, newest first, `Link` header) and `GET /history/{id}` | `services/history/app.py`, `dbmanager/encounter_history.py` |
| US-25 Protected from tampering or loss | One transaction for result, reward and XP; atomic `xp = xp + n`; limits enforced by the database; the client cannot choose an outcome | `dbmanager/encounter_results.py`, `db/init.sql`; `tests/integration/`, `concurrency_races.py` |
| US-28 Simple interface | A static page: sign in, collection, teams, encounters, battle report, history | `frontend/` |
| US-04, US-08 (optional) | Avatar and faction via `PATCH /players/me` (the username is the login identifier and is immutable) | `services/players/app.py` |

Not implemented (optional): US-07, 13, 21, 22, 26, 27.

### 4.2 The game rules ([game-rules.md](game-rules.md))

* A team has 1-3 distinct monsters of the player. Power is `sum(attack x level)`.
* The threshold is `(defence x 3 + hp) x (1 + (difficulty - 1) x 0.15)`.
* Element advantage (fire > nature > water > fire; air and earth beat each other) adds up to 15%.
* `score = power x (1 + 0.15 x advantage) x uniform(0.85, 1.15)`; the player wins when `score >= threshold`.
* A win gives 20 XP and a 50% chance of a new monster (weighted by rarity); a loss gives 5 XP.
* The level is `1 + xp / 100`, a generated database column: no service can write it.
* The rules are pure functions (no I/O), unit-tested, and use the operating system's random source.

### 4.3 Technical requirements of the course

| Requirement | How it is implemented |
| --- | --- |
| Microservices, one `docker compose up` | `docker-compose.yml`: gateway, six domain services, db-manager, PostgreSQL, the init job. No configuration file needed |
| REST over HTTPS | Flask services over TLS 1.3; a private CA and one certificate per service are generated by `init`; certificates are always verified (`verify=False` is forbidden and tested) |
| Per-service data store | One PostgreSQL schema and one `NOLOGIN` role per service; the db-manager runs each request as the caller's role (`SET LOCAL ROLE`), so the database itself refuses what the policy does not list |
| OAuth2 / JWT (Access Security lab) | Password grant at `/auth/login`; EdDSA tokens with `iss`, `aud`, `exp`, `jti`; logout revokes the token at once (list checked by the gateway); 401 for a bad token, 403 for a foreign resource |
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
| Final report (PDF) | Not in the repository: it needs the course template |

## 5. The data

Five schemas, one owner each (`db/init.sql`; grants generated from `access_policy.py`):

| Schema | Tables | Notes |
| --- | --- | --- |
| `auth_data` | `credentials`, `revoked_tokens` | encrypted hash; a credential is pending until the profile exists; revocations expire with the token and are purged |
| `players_data` | `players`, `player_monsters` | `level` is generated from `xp`; unique `(player_id, monster_id)` prevents duplicates |
| `monsters_data` | `monsters` | the seed catalogue |
| `teams_data` | `teams`, `team_slots` | a trigger under a per-player advisory lock enforces the 20-team limit even under concurrency |
| `encounters_data` | `encounter_templates`, `encounters` | the encounter stores a JSON snapshot of the team and the opponent, so history survives later edits |

Indexes cover the hot queries (history by player and time, teams by player); live tests read the
query plans to prove they are used.

**Ownership.** A service writes only its own tables. The one effect across schemas, an encounter's
reward and experience, is applied by a db-manager transaction that runs it with the players' role, so the
owner's rules decide the amounts and the encounters role has no right on the players' tables.

## 6. Security, layer by layer

1. **Edge.** Deny-by-default route table; TLS 1.3 only; rate limits per minute (login 60 per address and
   10 per address and account, registration 30, encounters 30 per player, 300 per player and 1200 per
   anonymous address in general); body size limit; CORS limited to the frontend origin; uniform JSON errors
   that never carry a stack trace or a SQL detail.
2. **Identity.** Short-lived EdDSA user tokens, revocable; asymmetric service tokens; the owner's own token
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
| Unit | Rules, validation, SQL building, policy, crypto, handlers with in-memory fakes | `tests/unit/`, tests next to the services | `python -m pytest -q` |
| Frontend | The page logic with a fake DOM | `tests/unit/*.cjs` | `node --test` |
| Component | One valid and one invalid request per endpoint, on each service | `docs/postman/` | Newman |
| Integration | The same requests through the gateway, the acceptance collection, concurrency, persistence, database isolation, query plans, request cost | `tests/integration/` | pytest with the stack up |
| Complexity | Cost per operation does not grow with the data | `tests/performance/` | pytest |
| Load | Core loop through the gateway | `tests/locust/` | Locust |
| Audit | Black-box attacks, fuzzers (gateway and db-manager), race conditions, business-logic abuse, contract audit | `tools/pentest/` | scripts, see [audit-report.md](audit-report.md) |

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

In the db-manager, the routes are split by who may call them: `table_routes.py` (generic CRUD),
`batch_routes.py`, `team_routes.py` (teams), `encounter_routes.py` (encounters and history) and
`auth_routes.py` (auth), each with its own operations module (`team_operations.py`,
`encounter_results.py`, `encounter_history.py`, `revocation_cleanup.py`).

Repository layout:

```
common/ase_common/   shared library (one module per concern)
services/<name>/     one service: app.py (routes) + rules + flow + Dockerfile (generated)
services/db_manager/dbmanager/   the persistence package
init/                the first-start job (provisioning/ has one module per kind of material)
db/                  schema, generated grants, the database image
docker/              the one gunicorn configuration
frontend/            static client (own Dockerfile)
docs/                OpenAPI, Postman, backlog, design and security notes
tests/               unit, integration, complexity, load, collection generator
tools/               generators (OpenAPI, images, grants, backlog, module reference) and audit scripts
```

Generated files (never edited by hand): `docs/openapi/<service>.yaml`, `services/*/Dockerfile` and
`requirements.txt`, `db/app-access.sql`, `docs/postman/*.json`, `docs/backlog.md` and its spreadsheet,
and [module-reference.md](module-reference.md).

## 10. Known limits and choices

* One PostgreSQL **server** is shared (separate schemas and roles); a server per service would make the
  encounter result a distributed transaction. This is a deliberate choice, recorded in
  [architecture.md](architecture.md).
* Revocation is checked at the gateway; services behind it rely on the signature and the 30-minute expiry.
* Rate-limit counters live in the gateway process (one process, no shared store).
* The final report PDF and the optional stories 07, 13, 21, 22, 26 and 27 are not done.
