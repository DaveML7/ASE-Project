# Monster Tamers

Backend of the ASE 2026/2027 project "Monster Tamer". Players register, collect monsters, build teams
of three and fight wild monsters or their friends. The backend is an API gateway, six services (auth,
players, monsters, teams, encounters, history), a db-manager and one PostgreSQL server per service, all
started with Docker Compose. A small web page, run in its own container, uses the same public API.

Contents: [Get started](#get-started) · [Frontend](#frontend) · [Using the API from a terminal](#using-the-api-from-a-terminal)
· [Tests](#tests) · [Logs](#logs) · [Troubleshooting](#troubleshooting) · [API overview](#api-overview)
· [Architecture](#architecture) · [Documentation](#documentation) · [Repository layout](#repository-layout)
· [Security](#security) · [Backlog](#backlog)

## Get started

You need Docker Engine 20.10 or newer with Compose v2 (`docker compose`, 2.12 or newer). Any Docker
Desktop from 2022 on is fine. The tests also need Python 3.12 or 3.13 and Node.js 20 or newer.
We ran the full test suite on Engine 20.10 + Compose 2.12, Engine 24 + Compose 2.20 and Engine 29 +
Compose 5.6.

From the project folder (no `.env` file or other configuration is needed):

```bash
docker compose up -d --build --wait                          # backend
docker compose -f frontend/docker-compose.yml up -d --build  # frontend, a separate container
```

Then open <http://localhost:8000>. The first time, also open <https://localhost:8443/health> and accept
the certificate (see [Frontend](#frontend) for why, and how to trust it permanently).

To stop:

```bash
docker compose -f frontend/docker-compose.yml down
docker compose down        # keeps the data; "down -v" also deletes the data and the generated keys
```

### What starts

`--wait` returns when every container is healthy. `docker compose ps` then lists fifteen containers:
`redis`, five databases (`db-auth`, `db-players`, `db-monsters`, `db-teams`, `db-encounters`), two
`db-manager` replicas, the six services and `gateway`. The one-shot `init` container has already exited.

```bash
curl -k https://localhost:8443/health
# {"status":"ok","version":"2026.12.15"}
```

On the first start `init` generates every password, key and TLS certificate into Docker volumes, so
nothing secret is in the repository or in an image ([docs/security.md](docs/security.md)). Each
database creates its tables from `db/schema/<owner>.sql`. Only the gateway is published, on port 8443.

Three settings can be changed through environment variables or a `.env` file, none of them secret:
`FRONTEND_ORIGIN` (the page allowed to call the gateway, default `http://localhost:8000`), `POSTGRES_DB`
(default `monster_tamers`) and `POSTGRES_USER` (default `monster`).

### Stop and reset

```bash
docker compose down            # stop, keep the data
docker compose down -v         # stop and delete the data and the generated keys
docker system prune -f         # optional: remove unused images and build cache
```

Do not delete only some of the volumes: the keys and the databases belong together. A checkout older
than the per-service databases cannot reuse its volumes; run `docker compose down -v` once (and
`docker volume rm monster-tamers_runtime` if that volume still exists). To migrate an existing database
instead, see [docs/db-manager-audit.md](docs/db-manager-audit.md#upgrade-an-existing-compose-deployment).

## Frontend

The page is static files served by nginx, with no game logic. It runs as a separate Compose project,
outside the backend network, and calls only the gateway at `https://localhost:8443`. The backend works
without it.

```bash
docker compose -f frontend/docker-compose.yml up -d --build
```

The same with plain Docker:

```bash
docker build -t monster-tamers-frontend frontend
docker run -d --name monster-tamers-frontend -p 8000:8080 --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true monster-tamers-frontend
```

Any static file server also works, for example `python3 -m http.server 8000 -d frontend`.

**The certificate.** The gateway uses a certificate signed by a CA that `init` creates on the first
start, so the browser does not know it. Open <https://localhost:8443/health> once and accept it;
otherwise the browser blocks the page's API calls, and the page says it cannot reach the server. To stop
the warning for good, trust the project CA on your own machine (a container cannot do this for you):

```powershell
.\scripts\trust-gateway-certificate.ps1            # Windows, Edge and Chrome
.\scripts\trust-gateway-certificate.ps1 -Remove    # undo
```

On macOS or Linux, copy it with `docker compose cp gateway:/run/app-config/ca.crt ca.crt` and import
`ca.crt` into the system or browser store. `docker compose down -v` creates a new CA, so repeat this
after it. Remove the CA when you no longer need it.

After signing in, the page has seven tabs:

- **Play**: choose a team and an opponent, then a turn-by-turn battle (attack, capture, flee) or a
  quick fight. The result shows why you won or lost, the XP gained, level-ups and any reward.
- **Teams**: create, edit, delete and check teams.
- **My monsters**: level, XP and a nickname for each monster.
- **Friends**: send, accept and decline friend requests, and challenge a friend to a duel.
- **History**: past encounters, 5 or 10 per page, with every move.
- **All monsters**: the catalogue.
- **Profile**: display name, avatar and faction.

A new account starts with a team of its three starter monsters, so it can play at once. An open battle is resumed after a reload. Levels, thresholds and team rules all come from the API.

## Using the API from a terminal

The page is optional: every feature is an HTTPS call to the gateway. The commands below are for bash
(Linux, macOS, Git Bash or WSL). In PowerShell write `curl.exe` instead of `curl`, and `$env:API` /
`$env:TOKEN` instead of `$API` / `$TOKEN`. `-k` accepts the self-signed certificate. The comments show
the expected answer; ids, tokens and dice rolls will differ.

```bash
API=https://localhost:8443/api/v1

# 1. register: you get a token valid for 30 minutes and three starter monsters
curl -ks -X POST $API/auth/register -H 'Content-Type: application/json' \
  -d '{"username":"ash","password":"pikachu123"}'
# {"player_id":"9919ff08-...","username":"ash","access_token":"eyJhbGciOiJFZERTQSIs...",
#  "token_type":"Bearer","expires_in":1800}

# log in and keep the token (OAuth2 password grant; a JSON body works too)
TOKEN=$(curl -ks -X POST $API/auth/login -d grant_type=password -d username=ash -d password=pikachu123 \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")

# 2. the catalogue is public; your collection needs the token
curl -ks $API/monsters | head -c 200
# [{"id":1,"name":"Cinderpup","element":"fire","hp":45,"attack":14,"defence":6,"rarity":"common",...
curl -ks -H "Authorization: Bearer $TOKEN" $API/players/me/monsters | head -c 200
# [{"player_monster_id":1,"monster_id":1,"name":"Cinderpup",...,"nickname":null,"level":1},...

# 3. a team of the three starters (ids 1, 2, 3 on a fresh database; use the ids from step 2)
curl -ks -X POST $API/teams -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"Starter squad","member_ids":[1,2,3]}'
# {"id":1,"name":"Starter squad","member_ids":[1,2,3],"max_size":3}

# 4. a quick encounter: the server rolls the dice and saves the result, the reward and the XP
curl -ks -X POST $API/encounters -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"team_id":1,"template_id":1}'
# {"id":1,"outcome":"win","wild_monster_id":7,
#  "details":{"template":"Forest Ambush","xp_gained":20,"difficulty":1,
#             "resolution":{"team_power":66,"element_advantage":1.0,"score":78.33,
#                           "threshold":39.5,"success":true},...},
#  "created_at":"2026-12-07T20:12:06+00:00","progress":{"xp_gained":20,"xp":20,"level":1}}

# 5. history and profile
curl -ks -H "Authorization: Bearer $TOKEN" $API/history
# [{"id":1,"template_id":1,"wild_monster_id":7,"outcome":"win","summary":{"template":"Forest Ambush",...},...}]
curl -ks -H "Authorization: Bearer $TOKEN" $API/players/me
# {"player_id":"...","username":"ash","avatar":"default","faction":null,"level":1,"xp":20,"monsters_owned":3}

# 6. without a token a protected route answers 401, in the same format as every error
curl -ks $API/players/me
# {"type":"about:blank","title":"Unauthorized","status":401,"detail":"missing bearer token",
#  "error":"Unauthorized","message":"missing bearer token"}

# 7. a turn-by-turn battle: open it, then send one action per request until "status" is "finished"
curl -ks -X POST $API/encounters/battles -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"team_id":1,"template_id":2}'
# {"id":1,"status":"open","turn":0,"template":{"name":"River Crossing","difficulty":2},...}
curl -ks -X POST $API/encounters/battles/1/actions -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"action":"attack"}'     # or "capture", "flee"
# {"id":1,"status":"open","turn":1,"wild_monster":{"hp":123,"max_hp":200,...},...}
# when finished, "result" holds the saved encounter: "outcome" is "win", "loss" or "fled".
# GET $API/encounters/battles/current returns the open battle, if any.

# 8. a second player, a friendship and a duel
curl -ks -X POST $API/auth/register -H 'Content-Type: application/json' \
  -d '{"username":"misty","password":"starmie123"}'
MISTY_TOKEN=<misty's access_token>
curl -ks -X POST $API/players/me/friends -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"username":"misty"}'
# {"friendship_id":1,"status":"outgoing"}
curl -ks -X PATCH $API/players/me/friends/1 -H "Authorization: Bearer $MISTY_TOKEN" \
  -H 'Content-Type: application/json' -d '{"status":"accepted"}'
# {"friendship_id":1,"status":"friend"}
curl -ks -H "Authorization: Bearer $MISTY_TOKEN" $API/players/me/monsters   # her monster ids
curl -ks -X POST $API/teams -H "Authorization: Bearer $MISTY_TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"Waves","member_ids":[<her three ids>]}'
curl -ks -H "Authorization: Bearer $MISTY_TOKEN" $API/players/me             # her player_id
curl -ks -X POST $API/encounters/duels -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"friend_id":"<misty player_id>","team_id":1}'
# {"id":1,"status":"pending","role":"challenger",...}
curl -ks -X PATCH $API/encounters/duels/1 -H "Authorization: Bearer $MISTY_TOKEN" \
  -H 'Content-Type: application/json' -d '{"status":"accepted","team_id":<her team id>}'
# {"id":1,"status":"resolved","winner":"you" or "opponent",...}   ({"status":"declined"} refuses)

# 9. profile, token renewal, logout
curl -ks -X PATCH $API/players/me -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"display_name":"Ash","avatar":"monster-3","faction":"water"}'
curl -ks -X POST $API/auth/refresh -H "Authorization: Bearer $TOKEN"          # new token, old one revoked
curl -ks -X POST $API/auth/logout -H "Authorization: Bearer <the new token>"  # 204, then the token gets 401
```

Reading an encounter: `team_power` is the sum of your monsters' attack, plus 10% per level. `score` is
that power times the element advantage and a random factor between 0.7 and 1.3. You win when `score`
reaches `threshold`, and get 10 XP plus 10 per difficulty point (and a new monster half of the time);
a loss gives 5 XP. The level is `1 + xp / 100`, and a monster stops at level 10. All the rules are in
[docs/game-rules.md](docs/game-rules.md).

A token lasts 30 minutes. `POST /auth/refresh` exchanges it for a new one, up to 8 hours after the
password was typed; after that, log in again. The web page refreshes the token by itself.

The same requests, with checks on every answer, are in the Postman/Bruno collections in `docs/postman/`.
Every route, with its body, answers and errors, is in [docs/openapi/gateway.yaml](docs/openapi/gateway.yaml).

## Tests

```bash
# tools (pinned versions) and the shared library
pip install -r requirements-dev.txt
pip install ./common
npm install --global newman@6.2.1

# style and unit tests, no Docker needed
ruff format . && ruff check .
pre-commit install           # optional: the same checks before every commit
python -m pytest -q
node --test tests/frontend/*.test.cjs

# start the stack with the test override: it also publishes each service on 127.0.0.1
# and raises the gateway rate limits so the suites can run one after another
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait

# live tests through the gateway (concurrency, persistence, isolation between players, ...)
GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest -q

# component tests: each service called directly on its own port
for c in auth players monsters teams encounters history; do
  newman run docs/postman/$c.postman_collection.json \
    -e docs/postman/component.postman_environment.json --insecure
done

# integration tests: the same requests through the gateway
for c in auth monsters; do
  newman run docs/postman/$c.postman_collection.json \
    -e docs/postman/integration.postman_environment.json --insecure
done
for c in players teams history; do
  newman run docs/postman/$c.postman_collection.json \
    -e docs/postman/integration.postman_environment.json --insecure --folder Setup --folder "Public API"
done
newman run docs/postman/encounters.postman_collection.json \
  -e docs/postman/integration.postman_environment.json --insecure \
  --folder Setup --folder "Public API" --folder "Interactive battles" --folder "Friendly duels"

# acceptance criteria of the user stories
newman run docs/postman/acceptance.postman_collection.json \
  -e docs/postman/integration.postman_environment.json --insecure

# performance (gateway only)
pip install -r tests/locust/requirements.txt
locust -f tests/locust/locustfile.py --host https://localhost:8443
```

Expected results:

| Command | Result |
| --- | --- |
| `python -m pytest -q` without the stack | 1064 passed, 155 skipped (those need the stack) |
| `GATEWAY_URL=... python -m pytest -q` with the stack | 1219 passed |
| `node --test tests/frontend/*.test.cjs` | `# pass 61`, `# fail 0` |
| every `newman run` | 0 in the "failed" column of the summary |
| `python tools/pentest/contract_audit.py` | `0 problem(s)`, after about 80 requests (it plays a battle, so the count varies) |

Every endpoint has a request with valid input and one with invalid input in `docs/postman/`. The
collections are generated by `python tests/api/build_collections.py`, and CI checks that they are up to
date.

**Bruno.** In the app use *Import collection → Postman collection*, choose a file in `docs/postman/` and
the matching environment, and turn off SSL verification (or trust `ca.crt`). From a terminal:

```bash
npm install --global @usebruno/cli@4.4.0
python tests/api/run_with_bruno.py component                 # each service on its own port
python tests/api/run_with_bruno.py integration               # through the gateway
python tests/api/run_with_bruno.py integration auth teams    # only some collections
```

**Rate limits.** Per minute, the gateway accepts 10 logins per account and 60 per address, 30
registrations per address, 30 encounters per player and 300 other requests per player. A player never
reaches them, but a load test from one address does, so raise them for Locust:
`RATE_LIMIT_REGISTER_PER_IP=100000 RATE_LIMIT_REQUESTS_PER_PLAYER=100000 docker compose up -d gateway`.
The counters are kept in Redis; restart `redis` and then `gateway` to clear them.

**Persistence by hand.** Play an encounter, run `docker compose restart`, log in again: level, XP,
collection and history are unchanged.

The `tools/pentest/` scripts go beyond the course tests: black-box attacks, fuzzers and concurrency
checks ([tools/pentest/README.md](tools/pentest/README.md)). Their results are in
[docs/audit-report.md](docs/audit-report.md) and the measurements in [docs/performance.md](docs/performance.md).

## Logs

```bash
docker compose logs -f                      # everything, live
docker compose logs gateway encounters      # some services
docker compose logs --since 5m db-manager   # the last five minutes
```

Every service writes one line per request:

```text
2026-12-12 08:16:51.203 INFO  encounters rid=a15618a7437e4651 http: GET /encounters -> 200 3.9ms player=fec4aaac
2026-12-12 08:16:52.480 INFO  auth       rid=0c1d9e0b52f94b11 auth.audit: login ok user=ash
2026-12-12 08:16:53.010 WARNING gateway  rid=77aa31e0c0de4a02 http: POST /api/v1/encounters -> 429 0.4ms
```

The columns are: time (UTC), level, service, request id, logger, message. 2xx and 3xx answers are
INFO, 4xx WARNING, 5xx ERROR; health checks are DEBUG. Login and game events (`auth.audit`,
`encounters.audit`) are `key=value` pairs, quoted when needed, so a username cannot forge a log line.
`LOG_LEVEL` changes the verbosity and `LOG_FORMAT=json` the format. At start-up each service also
prints a few `server:` lines from gunicorn.

Two start-up warnings are expected. Redis says `Memory overcommit must be enabled`: that is a kernel
setting of the host, and it matters only for saving to disk, which this Redis does not do. PostgreSQL
says `no usable system locales were found`: the Alpine image has none, and the databases use UTF-8
with C ordering.

The request id is passed from service to service, so one action can be followed everywhere:

```bash
docker compose logs --no-log-prefix gateway encounters teams players db-manager | grep rid=<id>
```

For a quick encounter (step 4 above) this shows: the gateway checking the token, the rate limit and the
route; `encounters` reading the team from `teams` and the monsters from `players`, both with the
player's own token; and the db-manager saving the encounter, the reward and the XP in one transaction
across the two databases.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `'compose' is not a docker command`, or only `docker-compose` exists | Compose v1, retired in 2023. Install Compose v2 (included in Docker Desktop; `docker-compose-plugin` on Linux) |
| `Additional property ... is not allowed` | Compose older than 2.12: update it |
| `Bind for 0.0.0.0:8443 failed: port is already allocated` | another program uses port 8443. Stop it, or change the left side of `"8443:8443"` in `docker-compose.yml` and `API_BASE` in `frontend/api.js` |
| a database stays *unhealthy*, or a service logs `password authentication failed` or cannot read a key | volumes from an older version or an interrupted first start: `docker compose down -v`, then start again |
| the page says the server is an older version, or an action answers `method not allowed` | Compose reused old images: `docker compose down -v`, `docker compose up -d --build --wait`, then reload the page with Ctrl+F5 |
| Redis cannot open `/run/app-config/redis_password` or `tls.crt` | the `init` image is older than the Redis support: `docker compose down -v`, `docker compose up -d --build --wait` |
| `exec ... no such file or directory` for `start-db` on Windows | the checkout has Windows line endings from before `.gitattributes`: `docker compose build --no-cache db-auth`, or clone again |
| `parent snapshot ... does not exist` during the build (Docker Desktop) | a damaged build cache: `docker builder prune -af`, restart Docker Desktop, build again |
| the build stops in `apt-get`, `apk` or `pip` | the build cannot reach Docker Hub, the Debian/Alpine mirrors or PyPI (proxy, VPN or firewall) |
| containers are killed or keep restarting | give Docker at least 4 GB of memory |
| many `friends`, `duels` and `OPTIONS` requests in the browser | the Friends tab reloads its lists every 15 s while it is visible; `OPTIONS` are CORS preflights, cached for 10 minutes unless DevTools disables the cache |

## API overview

All routes start with `https://localhost:8443/api/v1` and need a bearer token unless marked public.
Paths are plural nouns without a trailing slash (`/teams/` redirects to `/teams`). A change of state is
a `PATCH` on the resource, never a verb in the path. Every error is `application/problem+json`
(RFC 7807: `type`, `title`, `status`, `detail`), plus `error` and `message` with the same texts for the page.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/auth/register` | Create an account, returns a token (public) |
| POST | `/auth/login` | Log in, returns a token (public; OAuth2 password form or JSON) |
| GET | `/auth/me` | Who the token belongs to |
| POST | `/auth/refresh` | Exchange a valid token for a new one; the old one is revoked |
| POST | `/auth/logout` | Revoke the token |
| GET, PATCH | `/players/me` | Profile and progress / change display name, avatar, faction |
| GET | `/players/me/monsters` | Your collection |
| PATCH | `/players/me/monsters/{id}` | Give a monster a nickname |
| GET, POST | `/players/me/friends` | Friends and requests / send a request by username |
| PATCH, DELETE | `/players/me/friends/{id}` | Accept a request / remove, decline or cancel |
| GET | `/monsters`, `/monsters/{id}` | Catalogue and details (public) |
| GET | `/monsters/{id}/image` | Monster picture (public) |
| GET, POST | `/teams` | Your teams / create one |
| GET, PUT, DELETE | `/teams/{id}` | Read, change, delete a team |
| GET | `/teams/{id}/validation` | Check a team against the rules |
| GET, POST | `/encounters` | Your encounters / fight one at once |
| GET | `/encounters/{id}` | One encounter |
| POST | `/encounters/battles` | Open a turn-by-turn battle |
| GET | `/encounters/battles/current`, `/encounters/battles/{id}` | The open battle / one battle |
| POST | `/encounters/battles/{id}/actions` | `attack`, `capture` or `flee` |
| GET, POST | `/encounters/duels` | Duels sent and received / challenge a friend |
| GET, PATCH | `/encounters/duels/{id}` | One duel / accept (with a team) or decline |
| GET | `/history`, `/history/{id}` | Past encounters |

`GET https://localhost:8443/health` (public, outside `/api/v1`) returns the status and the API version.
The OpenAPI files are in [docs/openapi/](docs/openapi): `gateway.yaml` for the public API and one file
per internal service.

## Architecture

```
                        browser (frontend/, http://localhost:8000)
                                        |
                                        | HTTPS
                                        v
                                   +---------+
                                   | gateway |  :8443, the only published port
                                   +----+----+
              +-----------------+-------+--------+------------------+
              v                 v                v                  v
         +---------+      +---------+       +---------+       +----------+
         |  auth   |      | players |       | monsters|  ...  | history  |
         +----+----+      +----+----+       +----+----+       +----+-----+
              |                |                 |                 |
              +----------------+--------+--------+-----------------+
                                        v
                                 +---------------+
                                 |  db-manager   |  (two replicas)
                                 +-------+-------+
                                         v
                       one PostgreSQL server per data owner
```

| Component | Role |
| --- | --- |
| `gateway` | Checks the token, the rate limits and the route, then forwards the request. No game logic. |
| `auth` | Registration, login, token renewal and revocation. The only holder of the signing key. |
| `players` | Profile, level and XP, collection, starter monsters, nicknames, friends. |
| `monsters` | Public catalogue and monster pictures. |
| `teams` | Teams and the team rules. |
| `encounters` | Encounter templates, quick fights, turn-by-turn battles and duels. |
| `history` | Read-only list of past encounters. |
| `db-manager` | The only component that runs SQL: checks table and column names, uses parameterised queries, and saves an encounter's result in one transaction across two databases. |
| `db-auth` ... `db-encounters` | One PostgreSQL server per data owner, each with its own volume, certificate and passwords. |
| `redis` | Rate-limit counters and the ids of service tokens already used (to refuse replays), shared by every process. |
| `init` | Runs once and generates the secrets and certificates for each service. |

Calls between services use HTTPS with the project CA and carry a short-lived token signed with the
caller's own Ed25519 key. Design details are in [docs/architecture.md](docs/architecture.md).

## Documentation

| Question | Where |
| --- | --- |
| The final report (course template) | [docs/Monster_Tamers_Final_Report.pdf](docs/Monster_Tamers_Final_Report.pdf), source `docs/report/report.html` |
| Description of the whole system, in Italian | [docs/descrizione-sistema-it.md](docs/descrizione-sistema-it.md) |
| How each requirement is implemented | [docs/system-description.md](docs/system-description.md) |
| Does it meet every course requirement? | [docs/requirements-compliance.md](docs/requirements-compliance.md) |
| Which data each service owns, and why | [docs/architecture.md](docs/architecture.md) |
| Game rules | [docs/game-rules.md](docs/game-rules.md) |
| User stories, acceptance criteria and their tests | [docs/backlog.md](docs/backlog.md) |
| Endpoints with examples and errors | [docs/openapi/gateway.yaml](docs/openapi/gateway.yaml) |
| What each module and function does (generated) | [docs/module-reference.md](docs/module-reference.md) |
| Security measures and threat model | [docs/security.md](docs/security.md), [THREAT_MODEL.md](THREAT_MODEL.md) |
| Audit results and the db-manager review | [docs/audit-report.md](docs/audit-report.md), [docs/db-manager-audit.md](docs/db-manager-audit.md) |
| Performance | [docs/performance.md](docs/performance.md) |
| How AI was used and checked | [docs/ai-usage.md](docs/ai-usage.md) |
| Rules for changing the code | [AGENTS.md](AGENTS.md) |

## Repository layout

```
common/             shared library: Flask app factory, errors, JWT, secrets, db-manager client
services/<name>/    one folder per service, with its generated Dockerfile and requirements.txt
init/               the first-start job that generates secrets and certificates
db/                 database schemas (db/schema/), generated grants (db/access/), the PostgreSQL image
docker/             the shared gunicorn configuration
frontend/           the web page and its own Dockerfile and Compose file
scripts/            trust-gateway-certificate.ps1
docs/               OpenAPI, Postman collections, report, design and security notes, a copy of the CI
                    workflow (docs/github-actions/) and of the Locust file (docs/locust/)
docs/requirements/  the course text and backlog this project implements
tests/unit/         unit tests, one folder per component; project/ checks the deliverables
tests/integration/  tests against the running stack
tests/frontend/     Node tests of the page
tests/api/          generator of the Postman collections and the Bruno runner
tests/locust/       load test; tests/performance/ complexity tests
tools/              generators (OpenAPI, Dockerfiles, grants, backlog) and tools/pentest/
```

## Security

- Containers run as unprivileged users with no capabilities, `no-new-privileges` and a read-only
  filesystem.
- All traffic between containers is encrypted: HTTPS between services, TLS with hostname checks to
  PostgreSQL and Redis. The certificates come from the CA created by `init`.
- No secret is in the repository or in an image. Each container gets only its own keys, and a service
  refuses to start if one is missing.
- Passwords are stored as scrypt hashes, encrypted again with AES-256-GCM by the db-manager.
- Player tokens are EdDSA JWTs, valid 30 minutes, revocable, and checked again by each service. Every
  query is limited to the token's player.
- Each service can call only the services and tables it needs; the permissions are in
  `services/db_manager/dbmanager/access_policy.py`.
- The gateway forwards only the routes in its table, applies rate limits and accepts only TLS 1.3.
- CI runs Ruff, Bandit, pip-audit and Trivy on every image, then starts the stack and runs every
  test suite.

More in [docs/security.md](docs/security.md) and [THREAT_MODEL.md](THREAT_MODEL.md).

## Backlog

Every user story of the backlog is implemented, the optional ones included (US-04, US-07, US-08,
US-13, US-21, US-22, US-26, US-27). Each has Given/When/Then acceptance criteria and the tests that
check it: see [docs/backlog.md](docs/backlog.md) and `docs/Monster_Tamers_Backlog_completed.xlsx`.
