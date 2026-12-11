# Monster Tamers

Backend for the ASE 2026/2027 "Monster Tamer" project: a microservice game backend
(an API gateway, six domain services, a db-manager and PostgreSQL) plus a minimal browser client.

## Get started

Prerequisites: Docker Engine 20.10 or newer with Docker Compose v2 (the `docker compose`
command, 2.12 or newer), e.g. any Docker Desktop from 2022 on (Windows, macOS, Linux); for the
tests Python 3.12+ and Node.js 20+. The whole test suite has been run on Engine 20.10.24 +
Compose 2.12.2, Engine 24.0.9 + Compose 2.20.2 and Engine 29 + Compose 5.6, with BuildKit and
with the classic builder. Check yours with `docker version` and `docker compose version`.

```bash
git clone <repository-url>
cd ASE-Project

# Build and start the whole backend. No configuration or .env file is needed.
docker compose up
```

When every container is *healthy* (`docker compose ps` shows thirteen: `db-auth`, `db-players`,
`db-monsters`, `db-teams`, `db-encounters`, `db-manager`, `auth`, `players`, `monsters`, `teams`,
`encounters`, `history`, `gateway`; `init` has finished and exited) the backend is ready. In another terminal:

```bash
curl -k https://localhost:8443/health
# {"status":"ok"}
```

What `docker compose up` does:

1. builds every image and runs the one-shot `init` job, which generates the secrets and
   the TLS certificates into a Docker volume (nothing secret is in the repository or in
   an image - see [docs/security.md](docs/security.md));
2. starts one PostgreSQL server per data owner (`db-auth`, `db-players`, `db-monsters`, `db-teams`,
   `db-encounters`), each creating its own database from `db/schema/<owner>.sql` on the first start;
3. publishes **only** the API gateway on `https://localhost:8443`.

> **Upgrading from an older checkout?** This version gives every data-owning service its own
> PostgreSQL server (and volume) and keeps the generated secrets in one volume per service
> (`config_<service>`) instead of the single `runtime` volume, so volumes created by an older
> version cannot be reused. Once, before `docker compose up`:
>
> ```bash
> docker compose down -v
> docker volume rm monster-tamers_runtime   # the old secrets volume, if it is still there
> ```

`docker compose down` stops everything and keeps your data; `docker compose down -v`
also deletes the database **and** the generated secrets (a clean slate). To upgrade an
existing database from before the per-service servers, see the
[upgrade note](docs/db-manager-audit.md#upgrade-an-existing-compose-deployment).

### Run the main tests

With the stack running (the test override also publishes each microservice on loopback, for the
component tests). The full list, with what a green run looks like, is in [Tests](#tests).

```bash
pip install -r requirements-dev.txt && pip install ./common     # install the test tools (pinned)
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait
python -m pytest -q                                             # unit tests
GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest -q   # + live integration tests
npm install --global newman@6.2.1
newman run docs/postman/acceptance.postman_collection.json \
  -e docs/postman/integration.postman_environment.json --insecure   # acceptance criteria
pip install -r tests/locust/requirements.txt
locust -f tests/locust/locustfile.py --host https://localhost:8443  # performance (gateway only)
```

### If it does not start

| What you see | Cause and fix |
| --- | --- |
| `docker: 'compose' is not a docker command`, or only `docker-compose` (with a dash) exists | Compose v1, retired in 2023. Install the Compose v2 plugin (it comes with Docker Desktop; on Linux the `docker-compose-plugin` package) |
| `Additional property ... is not allowed` while reading the file | Compose older than 2.12: update Docker Desktop or the plugin |
| `Bind for 0.0.0.0:8443 failed: port is already allocated` | another program uses port 8443: stop it, or change the left side of `"8443:8443"` in `docker-compose.yml` (and `API_BASE` in `frontend/api.js`) |
| A database stays *unhealthy*, or a service logs `password authentication failed` / `could not read` a key | volumes left by an older version or an interrupted first start: `docker compose down -v`, then `docker compose up` (the secrets are generated again) |
| `exec ... no such file or directory` for `start-db` on Windows | a checkout made before `.gitattributes` existed has Windows line endings: the image now removes them, so rebuild with `docker compose build --no-cache db-auth`; or clone again |
| The build stops on `apt-get` / `apk` / `pip` | no internet access from the build (proxy, VPN or firewall): Docker must be able to reach Docker Hub, the Debian/Alpine mirrors and PyPI |
| Containers are killed or restart in a loop on a small machine | give Docker at least 4 GB of memory (Docker Desktop: Settings, Resources); the stack has 13 containers |

### Minimal API walkthrough

Every step shows what you should see (values such as ids, tokens and the dice roll differ).

```bash
API=https://localhost:8443/api/v1

# 1. register -> a JWT (valid 30 minutes) and the 3 starter monsters
curl -ks -X POST $API/auth/register -H 'Content-Type: application/json' \
  -d '{"username":"ash","password":"pikachu123"}'
# {"player_id":"9919ff08-...","username":"ash","access_token":"eyJhbGciOiJFZERTQSIs...",
#  "token_type":"Bearer","expires_in":1800}
TOKEN=<paste the access_token>

# 2. the catalogue is public; your own collection needs the token
curl -ks $API/monsters | head -c 200
# [{"id":1,"name":"Cinderpup","element":"fire","hp":45,"attack":14,"defence":6,"rarity":"common",...
curl -ks -H "Authorization: Bearer $TOKEN" $API/players/me/monsters | head -c 200
# [{"player_monster_id":1,"monster_id":1,"name":"Cinderpup",...,"nickname":null,"level":1},...

# 3. a team from the three starter monsters (ids 1, 2, 3 on a fresh database; use your own ids)
curl -ks -X POST $API/teams -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"Starter squad","member_ids":[1,2,3]}'
# {"id":1,"name":"Starter squad","member_ids":[1,2,3],"max_size":3}      <- "id" is the team_id

# 4. an encounter: the server rolls the dice and saves the result, the reward and the XP
curl -ks -X POST $API/encounters -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"team_id":1,"template_id":1}'
# {"id":1,"outcome":"win","wild_monster_id":7,
#  "details":{"template":"Forest Ambush","xp_gained":20,"difficulty":1,
#             "resolution":{"team_power":66,"element_advantage":1.0,"score":78.33,
#                           "threshold":39.5,"success":true},
#             "team":[...your three monsters...],"wild_monster":{...}},
#  "created_at":"2026-12-07T20:12:06+00:00",
#  "progress":{"xp_gained":20,"xp":20,"level":1}}      (half of the wins also bring a "reward")

# 5. history (a summary per encounter) and profile (the progress is saved)
curl -ks -H "Authorization: Bearer $TOKEN" $API/history
# [{"id":1,"template_id":1,"wild_monster_id":7,"outcome":"loss","summary":{"template":"Forest Ambush",
#   "wild_monster":"Sproutle","team":["Cinderpup","Flameox","Pyrelisk"],"reward":null},"created_at":"..."}]
curl -ks -H "Authorization: Bearer $TOKEN" $API/players/me
# {"player_id":"...","username":"ash","avatar":"default","faction":null,"level":1,"xp":5,"monsters_owned":3}

# 6. without a token every protected route answers 401 in the same JSON shape as every error
curl -ks $API/players/me
# {"error":"Unauthorized","message":"missing bearer token"}
```

**How to read an encounter.** `team_power` is the sum of attack x level of your monsters;
`threshold` is how much the wild monster demands; `score` is the power times the element advantage
and a random factor between 0.85 and 1.15. You win when `score >= threshold` (+10 XP plus 10 per difficulty
point, so 20 to 60, and with 50% chance a new monster; otherwise +5 XP). The full rules are in [docs/game-rules.md](docs/game-rules.md).
The level is `1 + xp / 100`. Run step 4 a few times: wins and losses both happen, and `progress`
grows each time.

A token expires after 30 minutes: log in again with `POST /auth/login`.

### What happens inside one request

Each request gets an id (`rid=...`) that every service writes to its log, so one action can be
followed through the whole system:

```bash
docker compose logs --no-log-prefix gateway encounters teams players db-manager | grep rid=<id>
```

Starting an encounter (step 4) goes through these hops, all over HTTPS with a signed service token:

1. **gateway** checks the JWT, the rate limit and the route, then forwards to `encounters`;
2. **encounters** asks `teams` for the team and `players` for your collection (both need *your*
   token, so a service cannot read another player's data), then resolves the fight;
3. **encounters** sends the result to the **db-manager**, which in *one* database transaction writes
   the encounter (with the encounters role) and then the reward and the XP (with the players role);
4. the answer travels back, and the encounter is now in `history` and in `progress`.

Useful commands to look around:

```bash
docker compose ps                        # one line per container, all "healthy"
docker compose logs -f gateway           # access log of the only public service
docker compose logs db-manager | tail    # every database request, with the id of the API call
docker compose restart && curl ...       # the progress is still there (it lives in PostgreSQL)
```

## Frontend (separate Docker container)

The frontend is a minimal static client with no business logic. It runs as its **own
container, outside the backend's Docker network**, and talks only to the gateway over
HTTPS on `localhost:8443`. The backend works without it.

```bash
docker build -t monster-tamers-frontend frontend
docker run -d --name monster-tamers-frontend -p 8000:8080 \
  --read-only --tmpfs /tmp --cap-drop ALL monster-tamers-frontend
```

Open <http://localhost:8000>. Before the first use open <https://localhost:8443/health>
once and accept the self-signed certificate, otherwise the browser blocks the API calls
(the page says so if it cannot reach the gateway).
Stop it with `docker rm -f monster-tamers-frontend`.
Without Docker any static file server works the same way, for example
`python3 -m http.server 8000 -d frontend` (the gateway already allows the origin `http://localhost:8000`).

What the page offers: log in or create an account (choosing the first monster); build teams
from your own monsters, edit or delete them and ask the server whether a team follows the rules;
see each opponent's difficulty and wild monster before starting; start an encounter and read the
battle report (team, score, threshold, XP, reward); spend training points (one per player level) to
raise a monster's level; browse the history 5 or 10 encounters at a time with Newer/Older and open
the full record of any past encounter. The page holds no game rule: levels, thresholds and team
validity all come from the API. Mistakes are explained where they happen: under
the field (username rules, password length, a taken username), in the form (wrong credentials,
a team the rules refuse) or in the notice at the top (no connection, too many requests).

## Tests

```bash
# 1. unit tests (game rules, encryption, secrets, provisioning, encounters handler)
pip install -r requirements-dev.txt
pip install ./common
ruff format . && ruff check .      # CI fails on unformatted code
python -m pytest -q

# 2. start the stack with the test override (publishes each microservice on loopback)
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait

# 3. component tests: every microservice on its own port (Newman runs the Postman
#    collections; they also import into Bruno via "Import collection > Postman")
npm install --global newman@6.2.1
for c in auth players monsters teams encounters history; do
  newman run docs/postman/$c.postman_collection.json \
    -e docs/postman/component.postman_environment.json --insecure
done

# 4. integration tests: the same requests through the API gateway + acceptance criteria
#    (the test override raises the gateway rate limits so the suites can run back to back)
for c in auth monsters; do
  newman run docs/postman/$c.postman_collection.json -e docs/postman/integration.postman_environment.json --insecure
done
for c in players teams history; do
  newman run docs/postman/$c.postman_collection.json -e docs/postman/integration.postman_environment.json \
    --insecure --folder Setup --folder "Public API"
done
newman run docs/postman/encounters.postman_collection.json -e docs/postman/integration.postman_environment.json \
  --insecure --folder Setup --folder "Public API" --folder "Interactive battles" --folder "Friendly duels"
newman run docs/postman/acceptance.postman_collection.json -e docs/postman/integration.postman_environment.json --insecure
GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest tests/integration -q   # concurrency, persistence, pen-test regressions, service identity (needs docker compose)

# 5. performance tests against the gateway (Locust)
pip install -r tests/locust/requirements.txt
locust -f tests/locust/locustfile.py --host https://localhost:8443
```

Every endpoint has one valid-input and one invalid-input request in `docs/postman/`.
The collections are generated by `python tests/api/build_collections.py`.

**What a green run looks like**

| Command | Expected result |
| --- | --- |
| `python -m pytest -q` (no stack) | about 915 passed, about 110 skipped (the skipped ones need the stack) |
| `GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest -q` (stack running) | about 1020 passed, none skipped |
| `newman run ...` | `failed` column `0` in the "assertions" row of the summary table |
| `node --test tests/frontend/*.test.cjs` | `# pass 29`, `# fail 0` |
| `python tools/pentest/contract_audit.py` | `77 requests checked, 0 problem(s)` |

Beyond the course tests there are audit scripts (`tools/pentest/`, see its README): black-box attacks,
fuzzers that send thousands of malformed requests, and concurrency checks. The results and what
they found are in [docs/audit-report.md](docs/audit-report.md); speed and complexity are in
[docs/performance.md](docs/performance.md).

Manual persistence check (US-03/US-25): play an encounter, run `docker compose restart`,
log in again - level, XP, collection and history are unchanged.

## Architecture

```
                        browser (frontend/, http://localhost:8000)
                                        |
                                        | HTTPS (self-signed CA)
                                        v
                                   +---------+
                                   | gateway |  :8443  JWT validation, CORS, routing
                                   +----+----+  (only published port)
              +-----------------+-------+--------+------------------+
              v                 v                v                  v
         +---------+      +---------+       +---------+       +----------+
         |  auth   |      | players |       | monsters|  ...  | history  |
         |  :5001  |      |  :5002  |       |  :5003  |       |  :5006   |
         +----+----+      +----+----+       +----+----+       +----+-----+
              |                |                 |                 |
              +----------------+--------+--------+-----------------+
                                        v
                                 +---------------+
                                 |  db-manager   |  :5010  allowlisted CRUD + transactions
                                 +-------+-------+
                                         v
                                   +----------+
                                   | postgres |  :5432 (internal only)
                                   +----------+
```

* `gateway` – single HTTPS entry point; validates the JWT and forwards requests. No business logic.
* `auth` – registration, login, logout/revocation, EdDSA JWT issuing (the only holder of the signing key), password hashing.
* `players` – profile, level/XP, personal collection, starter monsters (US-07: the player may pick the first one), monster nicknames and training (US-13), friends (US-26).
* `monsters` – public catalogue and generated SVG artwork.
* `teams` – team creation/modification and the team rules.
* `encounters` – encounter templates, the one-request fight, interactive battles (attack, capture, flee: US-21/22) and friendly duels (US-27); it writes only its own data (the db-manager applies the reward and the XP to the player, with a two-phase commit across the two servers).
* `history` – read-only view of past encounters.
* `db-manager` – the only component that talks SQL; validates table/column names and
  offers a transactional batch endpoint and the transaction that saves an encounter's result. Domain services never touch PostgreSQL directly.
* `db-auth`, `db-players`, `db-monsters`, `db-teams`, `db-encounters` – one PostgreSQL server per data owner (same image,
  `DB_OWNER` picks `db/schema/<owner>.sql`); each has its own volume, certificate and passwords.
* `init` – one-shot job that provisions secrets and TLS certificates per service.

Service-to-service calls carry a short-lived Ed25519 service token (no shared secret) and use HTTPS, verifying the
project CA. More design notes: [docs/architecture.md](docs/architecture.md).

## API overview

All routes are behind `https://localhost:8443/api/v1`. Bearer token required unless marked public.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/auth/register` | Create account, returns JWT (public) |
| POST | `/auth/login` | Log in, returns JWT (public) |
| GET | `/players/me` | Profile and progress |
| PATCH | `/players/me` | Update avatar/faction |
| GET | `/players/me/monsters` | Personal collection |
| PATCH | `/players/me/monsters/{id}` | Give a monster a nickname (US-13) |
| POST | `/players/me/monsters/{id}/train` | Spend a training point to raise a monster one level (US-13) |
| GET, POST | `/players/me/friends` | Friends and requests / ask a player by username (US-26) |
| POST, DELETE | `/players/me/friends/{id}/accept`, `/players/me/friends/{id}` | Accept a request / remove, decline or cancel (US-26) |
| GET | `/monsters`, `/monsters/{id}` | Catalogue and details (public) |
| GET | `/monsters/{id}/image` | Monster artwork (public) |
| GET, POST | `/teams` | List / create teams |
| GET, PUT, DELETE | `/teams/{id}` | Read / modify / delete a team |
| POST | `/teams/{id}/validate` | Validate a stored team |
| GET, POST | `/encounters` | Encounter list / start and resolve |
| GET | `/encounters/{id}` | Encounter details |
| POST | `/encounters/battles` | Open an interactive battle (US-21/22) |
| GET | `/encounters/battles/current`, `/encounters/battles/{id}` | Resume / read a battle |
| POST | `/encounters/battles/{id}/actions` | `attack`, `capture` or `flee` |
| GET, POST | `/encounters/duels` | Duels sent and received / challenge a friend (US-27) |
| GET | `/encounters/duels/{id}` | One duel |
| POST | `/encounters/duels/{id}/accept`, `/encounters/duels/{id}/decline` | Fight a challenge with a team / decline or cancel |
| GET | `/history`, `/history/{id}` | Encounter history |

Full specifications: [docs/openapi/](docs/openapi) (`gateway.yaml` for the public API,
one file per internal microservice).

## Where to read what

| Question | Document |
| --- | --- |
| (Italiano) What does the project ask, how was each delivery met, which problems were solved? | [docs/descrizione-sistema-it.md](docs/descrizione-sistema-it.md), PDF: [docs/Monster_Tamers_Descrizione_Completa.pdf](docs/Monster_Tamers_Descrizione_Completa.pdf) |
| What is the whole system, and how is each specification implemented? | [docs/system-description.md](docs/system-description.md) |
| What does each module and function do? | [docs/module-reference.md](docs/module-reference.md) (generated from the docstrings) |
| How is it built, who owns which data? | [docs/architecture.md](docs/architecture.md) |
| What are the game rules? | [docs/game-rules.md](docs/game-rules.md) |
| Does it meet every requirement of the course? | [docs/requirements-compliance.md](docs/requirements-compliance.md) |
| What are the endpoints, with examples and errors? | [docs/openapi/gateway.yaml](docs/openapi/gateway.yaml) |
| How is it protected, and what could still go wrong? | [docs/security.md](docs/security.md), [THREAT_MODEL.md](THREAT_MODEL.md) |
| What did the audits find and fix? | [docs/audit-report.md](docs/audit-report.md) |
| Is it fast? | [docs/performance.md](docs/performance.md) |
| Which user stories are done, and how are they tested? | [docs/backlog.md](docs/backlog.md) |

## Repository layout

```
common/            shared Flask factory, JWT helpers, secret loading, db-manager client
services/          one folder per microservice (app.py + its modules); the db-manager's package
                    dbmanager/ is split into routes/, operations/, storage/ and crypto/
init/              first-start job: secrets and TLS certificates, one directory per service
services/<name>/Dockerfile  one image per microservice (multi-stage, own requirements.txt, generated by
                    tools/build_service_images.py); docker/gunicorn.conf.py is the shared server config
db/                one schema file per data owner (`db/schema/`), generated grants (`db/access/`), one postgres image
frontend/          static client with its own Dockerfile (runs outside the backend network)
docs/              OpenAPI, Postman collections, backlog, security and design notes, report material,
                    copies of the CI workflow (docs/github-actions/) and of the Locust file (docs/locust/)
docs/requirements/ the course PDF and backlog spreadsheet this project implements
tests/unit/        unit tests, one folder per component (gateway, auth, players, ..., db_manager,
                    common, init) and project/ for the checks on the deliverables and the code
tests/frontend/    the frontend's Node tests (fake DOM)
tests/integration/ tests against the running stack; tests/performance/ complexity tests
tests/api/         generator of the Postman collections; tests/locust/ load tests
tools/             generators (OpenAPI, images, database grants, backlog) and tools/pentest/ audit scripts
```

## Security

* All containers run unprivileged (services uid 10001, postgres uid 70, frontend uid 101),
  with no capabilities, `no-new-privileges` and a read-only filesystem.
* HTTP hops use HTTPS; PostgreSQL uses native TLS with hostname and CA verification.
  Certificates come from a project-local CA generated at first start.
* No secret exists in the repository or in an image; each container receives only its
  own secrets and keys (see [docs/security.md](docs/security.md)). Services refuse to
  start with a missing or placeholder secret.
* Passwords are scrypt hashes, additionally encrypted at rest (AES-256-GCM) by the
  db-manager; no credential is returned by a public API.
* User JWTs are EdDSA-signed (private key only in `auth`), live 30 minutes, can be revoked
  with `POST /auth/logout` and are re-validated by each service; every resource lookup is
  scoped to the token subject.
* Service identity is asymmetric: a service holds its own private key and only the public
  keys of the services allowed to call it; the db-manager grants each caller only the
  tables and operations of its role; internal endpoints also require the owner's user token.
* The gateway forwards only an explicit route table (no path tricks, no internal
  endpoints), rate-limits login/registration/encounters and speaks TLS 1.3 only.
* Inputs are validated and length-limited per endpoint; `db-manager` rejects unknown
  tables/columns and only uses parameterised statements.
* CI runs ruff, bandit, pip-audit (all dependencies pinned) and Trivy on every image,
  then builds the stack and runs the component, integration, acceptance, concurrency
  and performance tests.

## Project backlog status

All mandatory (red and yellow) user stories are implemented with Given/When/Then
acceptance criteria, dependencies and the tests that prove them: see
[docs/backlog.md](docs/backlog.md) (spreadsheet copy:
`docs/Monster_Tamers_Backlog_completed.xlsx`). Optional US-04 and US-08 are partially
implemented (avatar and faction); US-07, US-13, US-21, US-22, US-26 and US-27 are implemented too, so every story of the backlog is done.
