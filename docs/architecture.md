# Architecture and design decisions

Short rationale list to reuse in the final report. Keep it in sync when the design changes.

## Service boundaries

| Service | Owns | Backlog |
| --- | --- | --- |
| auth | credentials, tokens | US-01, US-02, US-05 |
| players | profile, level/XP, collection, friendships | US-03, US-04, US-06, US-07, US-09, US-12 (write side), US-13, US-26 |
| monsters | catalogue, artwork | US-10, US-11 |
| teams | teams and team rules | US-14, US-15, US-16 |
| encounters | encounters, resolution, rewards, open battles, duels | US-17..US-22, US-27 |
| history | read model of past encounters | US-23, US-24 |
| gateway | routing, token validation, CORS | US-28 |

History reads the `encounters` table written by the encounters service; it never
writes. Both list and detail queries filter by the signed-in player before data leaves
persistence. List pages sort by creation time and then ID, using the last encounter ID
as the cursor for older rows. Details use the stored snapshot, not the live team.

## Shared store, replicas and mutual TLS

* A Redis container (TLS, password, no persistence, not published) keeps the rate-limit counters and the used
  service-token ids; every component falls back to local memory if it is unreachable.
* The db-manager runs as two replicas behind one DNS name; a live test stops one of them.
* Internal services require a client certificate (`REQUIRE_CLIENT_CERT=1`) and present their own; the test
  override turns the requirement off for the published test ports, and the CI job `mtls` checks it on the shipped stack.

## Persistence: one PostgreSQL server per data owner, plus a db-manager

* The course material allows the "Endpoint-based interaction" architectural smell,
  which is exactly what a db-manager creates. One db-manager is the only application service that
  issues SQL; each data owner (auth, players, monsters, teams, encounters) has its own PostgreSQL server,
  with its own schema, role, volume, certificate and passwords.
* `db-manager` only accepts allowlisted tables/columns and parameterised values;
  callers cannot inject identifiers or statements.
* `POST /db/encounters/resolution` makes "encounter resolved + reward granted + XP updated" atomic
  (US-19, US-12, US-25): one transaction, the encounter written as the encounters role, the reward and
  the XP as the players role. `POST /db/batch` runs several generic operations in one transaction.
* Because the data lives on five servers, the db-manager keeps one connection pool per server and a
  transaction may touch only one of them. The only operation that spans two servers is an encounter's
  result (the encounter on the encounters server, the reward and the XP on the players server): it is a
  **two-phase commit**. Phase 1 applies reward and XP and runs `PREPARE TRANSACTION` on the players
  server; the decision is the insert of the encounter row (carrying the transaction id) on the encounters
  server; phase 2 is `COMMIT PREPARED`. If the db-manager dies in between, a background recovery
  (`in_doubt_recovery.py`) looks for the row: present means commit, absent means roll back. Only the
  players server enables prepared transactions.
* A lost server now takes down only the features that depend on its data (the other four keep their
  own), instead of all of them. The db-manager remains one component: its availability is the
  remaining shared dependency (documented in the threat model).

## Database image and volume

`db/Dockerfile` copies `db/schema/*.sql` (one file per data owner) and the generated `db/access/*.sql`
into one image (`DB_OWNER` selects which pair a container loads) instead of bind-mounting them:
a bind mount fails when the repository lives in a home directory the `postgres`
user cannot traverse. The service also sets `user: postgres` so the database
container is unprivileged; a fresh named volume inherits the image's directory
ownership, so first-run `initdb` works as uid 70. The image is pinned to a patched
PostgreSQL release and the unused `gosu` helper is removed.

`players.level` is a generated column (`LEAST(10, 1 + xp / 100)` for monsters): level and XP cannot drift apart
and no service can write the level.

## No cross-service foreign keys except inside one owner

There are no foreign keys between services at all: they live on different servers. The db-manager
checks every cross-service reference (`references.py`: a collection entry's monster exists in the
catalogue, a team's player exists, an encounter's wild monster exists) before a write, and the REFERENCES map of
`access_policy.py` says which ones. `credentials` has no FK to `players`: auth stores a pending credential before asking
players to create the profile. A retry with the same credentials reuses the player ID;
profile creation acknowledges a matching existing profile and does not duplicate starters.
Login is enabled only after auth marks registration complete.

`encounters.team_id` has no FK either: a team can be edited or deleted later while
history must survive. The resolved team is snapshotted in `encounters.details`.

## Authentication and authorisation

* Credentials (username/password) are exchanged for an EdDSA-signed JWT (`POST /auth/login`),
  following the OAuth2 password-grant shape used in the Access Security lab.
* The gateway validates the token before forwarding, and each service validates it
  again in depth. Tokens are short-lived (`JWT_TTL_SECONDS`, default 30 minutes).
* Service-to-service identity is asymmetric (Ed25519): each service signs a 60-second
  token with its own private key and the callee verifies it with the caller's public key,
  which the init job only hands to allowed callers. There is no shared secret.
* The db-manager maps the proven caller to a table/operation ACL: `monsters` can only read
  the catalogue, only `auth` touches credentials, and nobody can erase history.
  Profile updates only write avatar/faction; `encounters` can only write encounters, and the
  reward and XP of a result are applied by the db-manager with the *players* role. PostgreSQL requires verified TLS and an application login that does not own the schema.
* Internal endpoints (`/internal/*`) need the service token AND the end user's own JWT,
  whose subject must own the resource: a service cannot read data of a player whose token
  it does not hold.
* Logout stores the token id in `revoked_tokens`. Every component that verifies a user token (the
  gateway, players, teams, encounters, history) refuses revoked tokens: `require_jwt` consults a shared
  `RevocationList` (`ase_common/revocation.py`) that each service refreshes from auth's
  `/internal/revoked` every second; auth itself updates its list instantly on logout. If the list
  cannot be loaded the service fails closed (503). Auth reads all pages of active revocations; a
  locally acknowledged logout is kept until its token expires, independently of refreshes.
* Ownership is enforced server-side from the token subject: teams, encounters and
  history are filtered by `player_id`, never by a client-supplied id.
* Secrets and TLS keys are generated at first start and delivered per service
  (`init` job, one read-only volume per service); see [security.md](security.md).

## Atomic progress and concurrency

Team edits lock the team row and replace the name and slots in one transaction.
The persistence service also checks that all selected monsters belong to the team owner.

`encounters` resolves an encounter and sends it to `POST /db/encounters/resolution`. The
`db-manager` saves the encounter (as the encounters role) and the optional reward and XP increase (as
the players role, `SET LOCAL ROLE`) as **one unit** across the two servers, with the two-phase commit
described above. The amounts are
decided there (20 for a win, 5 for a loss, a reward only with a win), not by the caller. XP uses
an atomic increment (`xp = xp + n`), never read-modify-write. Two simultaneous wins may pick the same
unowned reward: the unique constraint rejects the second, which re-reads the
collection and retries (max 3 attempts). `tests/integration/test_progress_integrity.py`
fires 12 parallel encounters and checks XP, history and rewards.

## Testing strategy

* **Unit** (`pytest`): game rules, field encryption, secret loading, the provisioning
  job and the encounters handler with in-memory fakes.
* **Component** (Newman, `docs/postman/<service>.postman_collection.json`): each
  microservice is called directly on its own port (test override publishes them on
  loopback); one valid and one invalid request per endpoint.
* **Integration**: the *same* collections, base URL switched to the gateway, plus the
  end-to-end `acceptance` collection mapped to user-story ids.
* **Performance** (Locust): gateway only, core loop (`tests/locust`).
* The collections are generated from `tests/api/build_collections.py`; CI fails if the
  committed JSON drifts from the generator.

## Resilience, performance and robustness

Everything below lives once in `common/ase_common` and is used by every service.

| Concern | Mechanism | Where |
| --- | --- | --- |
| A dependency is slow or down | **Circuit breaker** per target (5 failures, then 503 + `Retry-After`, one trial call after 10 s), separate connect (2 s) and read (10 s) timeouts, bounded **retry** only for safe calls (connection errors, and GET on 502/503/504) | `resilience.py` (`guarded_request`) |
| Timeouts and overload are told apart | timeout is 504, open circuit 503, other upstream failures 502; the db-manager maps pool exhaustion to 503 | `error_handlers.py`, `dbmanager/routes/error_handlers.py` |
| Reads of rarely changing data | **Cache-aside** with TTL, refresh under a lock (no stampede) and **stale-if-error**: the catalogue is still served while the database layer is down | `DB.catalogue()` |
| Repeated work | service tokens are signed once per 40 s per audience; independent lookups (team + template) run concurrently on a bounded pool | `service_identity.py`, `concurrent_calls.py` |
| Memory growth | rate-limit table swept every window and hard-capped; caches hold a constant number of entries; gunicorn recycles workers (`max_requests` + jitter; off for the gateway, which keeps limiter state); containers have `mem_limit`, `pids_limit` and rotated logs | `rate_limiter.py`, `gunicorn.conf.py`, compose |
| Bad input | one `json_object()` (non-object body is a 400, never a 500), one `parse_limit()`, explicit type checks instead of `str()` coercion | `request_parsing.py` |
| Following one request | `X-Request-ID` is created at the edge, forwarded on every internal call, echoed in the response and printed in the access log of each service | `request_context.py`, `app_factory.py`, `resilience.py` |

Patterns in use: **application factory** (`create_app`), **decorator** (`require_jwt`,
`require_service`), **circuit breaker**, **retry with backoff**, **cache-aside with
stale-if-error**, **bulkhead** (per-service key material and per-caller database ACL),
**adapter/gateway** (`DB` client in front of the db-manager), **strategy** (injectable
random generator in the game rules), **pure domain functions** (team and encounter rules
are free of I/O and unit tested) and a single **route table** in the gateway.

Proof: `tests/unit/common/test_resilience.py`, `tests/unit/common/test_service_input_validation.py` and the live
`tests/integration/test_resilience_live.py`, which stops the db-manager and checks that
failures are fast and the system recovers on its own.

## Placeholder / deliberate shortcuts

* Monster artwork is an SVG rendered on demand instead of stored assets, so the
  repository stays asset-free.
* The roll and the reward come from the operating system's random source (`SystemRandom`), so they
  cannot be predicted; the price is that an encounter cannot be replayed (not required).
* Teams are limited to 3 monsters; raising the limit only changes
  `services/teams/team_rules.py` and the `team_slots.slot` constraint.

## Database isolation: one schema and one role per microservice

Every service owns a PostgreSQL schema (`auth_data`, `players_data`, `monsters_data`,
`teams_data`, `encounters_data`) and a `NOLOGIN` role (`svc_<service>`) that may only touch the
tables its access policy lists. The db-manager connects with a single login role
(`monster_tamers_app`, `INHERIT FALSE`) and runs every request under `SET LOCAL ROLE
svc_<caller>`, so a compromised service, or a bug in the db-manager's policy check, still hits a
PostgreSQL `permission denied`. The grants in `db/access/<owner>.sql` are generated from
`services/db_manager/dbmanager/access_policy.py` by `tools/build_db_access.py`; CI fails if a committed
file drifts from the generator. `tests/integration/test_db_isolation_live.py` proves the isolation
against the running database.

## Request cost

* the monster catalogue is cached per worker with an id index (`by_id` is O(1)) and served with
  `ETag`/`Cache-Control`, so unchanged lists answer `304` without a body;
* the frontend loads each dataset once, reloads only what an action changes (an encounter reloads
  progress and history, the collection only when a monster was won) and reuses data already on
  the page.

## Atomicity and limits live in the database

Anything that must be all-or-nothing is one transaction in the db-manager (team creation with its
members, replacing members, an encounter with its reward and XP). Limits that parallel requests
could race past are enforced by PostgreSQL itself: the per-player team limit is a trigger under a
per-player advisory lock; usernames are unique and lower-case by constraint.

## Data ownership

Every table has exactly one owner service, which is the only one that normally writes it. The
database enforces the rule: the owner's schema, a `NOLOGIN` role per service and generated grants
(`tools/build_db_access.py`), so a service cannot read or write what the policy does not list, even
with a bug in its code.

| Owner | Schema | Tables | Rights of other services |
| --- | --- | --- | --- |
| auth | `auth_data` | `credentials` (encrypted hash), `revoked_tokens` | none |
| players | `players_data` | `players`, `player_monsters` | none (a result's reward and XP are written with the players role, see below) |
| monsters | `monsters_data` | `monsters` | players and encounters: read |
| teams | `teams_data` | `teams`, `team_slots` | none |
| encounters | `encounters_data` | `encounter_templates`, `encounters` | history: read `encounters` |

The encounters service has **no right at all** on the players' tables. The result of an encounter,
its reward and the experience must still be saved **in one database transaction** (user story
US-25, "protected from tampering or loss"), so `POST /db/encounters/resolution` does it in one
transaction that switches role: the encounter row is written as `svc_encounters`, the reward and
the experience as `svc_players`. The players' side decides the amounts (experience depends only on
the outcome; only a win can carry a reward), and the database refuses anything the encounters role
tries on the players' tables. Since every data owner has its own PostgreSQL server, the encounter
row and the players' side live on two servers: the db-manager joins them with a two-phase commit and
recovers an interrupted one by itself (see "Persistence" above), so the result, the reward and the
experience are still saved all together or not at all.
