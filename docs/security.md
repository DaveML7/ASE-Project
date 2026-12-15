# Security design and evidence

Maps every security requirement of the course to what the project does and how it is
checked. Reuse it in the final report.

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Containers run in user mode | Services and `init` run as uid 10001, PostgreSQL as `postgres` (uid 70), the frontend (nginx from Alpine) as uid 101. All app containers additionally have `cap_drop: ALL`, `no-new-privileges` and a read-only root filesystem. | `docker compose exec gateway id -u` → `10001`; `touch /x` fails; `CapEff: 0` |
| HTTPS/TLS everywhere, self-signed certificates | The `init` job creates a private CA and one ECDSA P-256 certificate per service, including PostgreSQL. HTTP clients verify the CA (`CA_CERT`); the PostgreSQL connection requires TLS 1.3 and libpq `verify-full`. | `tests/unit/init/test_init_provisioning.py` (chain, SAN) |
| Deny-by-default gateway | The gateway forwards only routes in an explicit table (service + method + exact path regex); `..`, encoded dots, extra segments and unknown services give 404, wrong methods 405. The gateway holds no secret and adds no credential to forwarded requests. | `tests/unit/gateway/test_gateway_hardening.py`, `tests/integration/test_gateway_attack_regressions_live.py` |
| Abuse limits | Sliding-window rate limits at the gateway (per minute): login 60 per client and 10 per client+account (no lockout of the victim, as OWASP advises), registration 30 per client, encounters 30 per player, and a baseline on every other route of 300 per player or 1200 per anonymous address (OWASP API4). Configurable with `RATE_LIMIT_*`, answered with `429` + `Retry-After`. | same tests |
| Inputs sanitised | Per-endpoint validation and length limits; `MAX_CONTENT_LENGTH` 64 KiB; SQL only through the db-manager allowlist + bound parameters; SVG text escaped. | Postman "invalid input" requests, login injection test |
| Sensitive data encrypted in the database | `credentials.password_hash` holds an scrypt hash that is **also** AES-256-GCM encrypted by the db-manager (`enc:v1:...`, column identity as associated data). The key exists only in the db-manager's directory. | `psql` on `credentials` shows `enc:v1:`; `tests/unit/db_manager/test_crypto.py` |
| OAuth2 + JWT, secure credentials | OAuth2 resource-owner password grant: `POST /auth/login` with the standard form `grant_type=password&username&password` (or the same fields as JSON) → EdDSA JWT; errors use the RFC 6749 codes (`invalid_request`, `unsupported_grant_type`, `invalid_grant`, the last one kept on 401 with `WWW-Authenticate` like every other authentication failure) (30 min, `iss`/`aud`/`jti`), `Authorization: Bearer`. Only the auth service holds the signing key; everyone else verifies with the public key. `POST /auth/refresh` renews it (the presented token is revoked in the same step, so it works once; at most 8 hours since the password was typed, claim `auth_time`). `POST /auth/logout` revokes the token (blocklist enforced at the gateway). Passwords: min. 8 chars, scrypt, constant-time compare, identical error and time for unknown user and wrong password. | Postman auth/acceptance collections, `test_hardening_helpers`, `test_gateway_hardening` |
| Service-to-service identity and least privilege | Ed25519 service tokens (60 s) verified with the caller's public key, distributed only to allowed callers; the db-manager applies a per-caller table/operation ACL; internal endpoints also need the owner's user token. No shared secret exists. | `test_service_identity`, `test_db_access_control`, `test_service_identity_live` |
| Static + dependency analysis, clean images | CI runs ruff, bandit and `pip-audit` (all dependencies, transitive ones pinned) and Trivy on every image (`--ignore-unfixed`, vulnerabilities + secrets, fails on HIGH/CRITICAL). | `.github/workflows/ci.yml` |

## Penetration test (own system, authorised)

Black-box probes against the running stack through the gateway. Findings and status:

| # | Finding | Severity | Status |
| --- | --- | --- | --- |
| 1 | `GET /api/v1/players/../internal/players/<victim>/monsters` returned any player's collection; `POST .../players/../internal/players` created arbitrary players; `/teams/../internal/teams/<id>` exposed any team. Cause: unvalidated path + the gateway attached the internal key to every forwarded request. | **Critical** | Fixed: route allowlist; the shared internal key was later removed altogether (asymmetric service identity), regression tests |
| 2 | Login took ~100 ms for an existing account and ~17 ms for an unknown one (user enumeration). | Medium | Fixed: a dummy scrypt hash is verified for unknown users |
| 3 | No throttling of login, registration or encounters (30 encounters took a new player to level 3 and 12 monsters in seconds). | Medium | Fixed: rate limits (see above) |
| 4 | `Server: gunicorn`, no HSTS/frame/CSP headers, TLS 1.2 accepted. | Low | Fixed: headers on every response, neutral `Server`, TLS 1.3 only, nginx CSP for the frontend |
| 5 | JWT had no issuer/audience check. | Low | Fixed: `iss`/`aud` claims are required and verified |
| 6 | Registration answers 409 for a taken username. | Info | Accepted: inherent to username-based sign-up; throttled |

Also checked, no issue found: SQL/identifier injection through the db-manager (allowlists +
bound parameters), `alg=none` and tampered/foreign-audience tokens, mass assignment on
`PATCH /players/me`, ownership of teams/encounters/history (IDOR), request size limits, CORS
(single configured origin), XSS (the frontend has no dynamic `innerHTML`).

**Account isolation.** Every route that touches player data takes the player from the verified token,
never from the request, and looks the resource up together with that player: another player's team,
monster, encounter, battle, duel, friendship or history entry answers 404 exactly like a missing one,
including when another player's team id is used to start an encounter, a battle or a duel (it used to
be a 403, which told a stranger that the team existed). `tests/integration/test_account_isolation_live.py`
plays every such route with a second account's token and also checks that the owner's data is unchanged
and that the stranger's lists hold nothing of the owner's.

## Secrets and keys: nothing in the repository, nothing in the images

There is **no** default password or key anywhere, and **no shared secret at all**. On first
start the `init` job (`init/init.py`) generates, into one Docker volume per service (`config_<service>`):

* separate random `postgres_password` (database bootstrap) and `db_app_password` (restricted login), and `data_encryption_key` (AES-256, 32 random bytes),
* an **Ed25519 key pair per calling service** (service identity) and one for user tokens,
* a private CA and a TLS certificate/key per service.

**Least privilege:** every service has its own volume and each container mounts only its own,
read-only, at `/run/app-config`; the CA key and the master copies are in `config_master`, which no
service mounts. (Separate named volumes rather than one volume with `subpath` mounts: the result
is the same, and it runs on any Docker Compose v2, not only on Docker Engine 26+.)

| Service | Sees |
| --- | --- |
| gateway | TLS, its service key, `jwt_public.pem` (verify only) |
| auth | TLS, its service key, `jwt_private.pem` (**only holder**), `jwt_public.pem`, `gateway.pub` |
| players | TLS, service key, `jwt_public.pem`, `auth.pub` `teams.pub` `encounters.pub` |
| teams | TLS, service key, `jwt_public.pem`, `encounters.pub` |
| monsters, history, encounters | TLS, service key (+ `jwt_public.pem` except monsters) |
| db-manager | TLS, `db_app_password`, `data_encryption_key` (**only application holder**), public keys of the 6 domain services |
| db | TLS, `postgres_password` (bootstrap), `db_app_password` (application role) |
| nobody | `.master/` (CA key and master copies of all private keys) |

A service can therefore **verify** but never **forge**: it has only the public keys of its
permitted callers and the user-token public key. A compromised service can:

* sign as itself only (it cannot impersonate another service or mint user tokens);
* call only the endpoints whose owner granted its public key;
* touch only the db tables and operations of its role (e.g. `monsters` reads the
  catalogue; only `auth` reaches credentials; XP (of the player and of the monsters that fought) changes only inside the resolution of an encounter, with the players role; history cannot be erased);
* reach a player's data on an internal endpoint only while holding that player's own token.

`/health` of every service answers only to the container's own loopback healthcheck (404
for other containers or hosts); the gateway's is public and returns just `{"status":"ok","version":"2026.12.15"}`.
The db-manager additionally has a loopback-only `/ready` probe that verifies it can query PostgreSQL.

Re-running `docker compose up` keeps all keys; `docker compose down -v` creates fresh
ones (and an empty database).

## Database isolation

Each microservice has its own PostgreSQL schema and its own NOLOGIN role; the db-manager switches
to the caller's role for every request (`SET LOCAL ROLE`), so cross-service reads and DDL are
refused by PostgreSQL itself, not only by application code. See `docs/architecture.md`.

## Atomic progress (US-25)

XP changes use `UPDATE … SET xp = xp + n` inside the same transaction that stores the
encounter and the reward; a monster's XP is matched on its owner too (`id = ANY(…) AND player_id = …`),
so an id that is not the player's changes nothing; the levels are generated columns. A unique constraint on
`(player_id, monster_id)` makes a duplicate reward impossible and the loser of a race
retries. Proven by `tests/integration/test_progress_integrity.py` (12 simultaneous
encounters) and by the unit tests of the encounters service.

## Image scanning notes

* Why `python:3.12-slim` (Debian) for the Python services: it is the maintained reference image and uses glibc, so the pinned
  `cryptography` and `psycopg2-binary` install from ready-made wheels. Alpine is used where it fits (frontend nginx, PostgreSQL,
  Redis). `python:alpine` (suggested by Docker Scout, fewer findings) uses musl and was not built or validated; the residual
  Debian packages with unfixed findings are removed from the images (see below and the report, section 10).

* CI fails on any HIGH/CRITICAL finding that has a fix (`--ignore-unfixed`, the course's requirement) and,
  in a second report-only step, lists every HIGH/CRITICAL including unfixed ones. Fixable findings are
  removed at build time by `apt-get upgrade` / `apk upgrade`. Debian packages with HIGH findings and *no*
  fixed version (perl, util-linux, ncurses, sqlite, the systemd client libraries, libacl as of 15 December
  2026) are never used by the containers, which run Python only, so every Debian image purges them in its
  last build step (`UNUSED_SYSTEM_PACKAGES` in `tools/build_service_images.py`, the same list in
  `init/Dockerfile`, kept equal by `test_every_debian_image_removes_the_unused_packages_with_unfixed_findings`).
  Result with Trivy, unfixed included: 0 HIGH and 0 CRITICAL without a fix on every image; Docker Scout on
  the final gateway image: 0 critical, 0 high, 6 medium, 20 low (the `python:3.12-slim` base: 6 high); inside a
  container only `bash` no longer works (`sh`, `ls`, `id` do). The base image's own `pip` (never used: the services'
  environments have none) is uninstalled too, which removes its medium findings. The medium and low findings
  left are in the core libraries every image needs (glibc, OpenSSL, libstdc++, PAM) and mostly have no fix yet;
  the requirement concerns critical and high only. To check an image yourself:
  `docker scout cves local://monster-tamers-gateway:latest --only-severity critical,high`, or
  `docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.57.1 image --severity HIGH,CRITICAL monster-tamers-gateway`.
* The PostgreSQL image is pinned to a patched release and the unused privilege-dropping
  helper `gosu` (a Go binary with known stdlib CVEs) is deleted because the container
  always runs as `postgres`.

## Known limitations (documented, not hidden)

* Revocation is enforced by every component that verifies a user token (gateway, players, teams,
  encounters, history), not only at the gateway. Each refreshes the list from auth every second, so a
  logout is effective everywhere within 1 s (at once in auth and the gateway). If auth is down a service
  keeps the last successful list; before its first successful load it answers `503` (fail closed).
* A compromised service can still do what its own role allows (for example `encounters`
  can record an encounter for any player, which gives that player 20 or 5 XP and possibly one reward). Rights are minimal but not zero; this is the one limit that
  no mechanism removes.
* Service tokens are single-use: a new 60 s token with its own `jti` is signed for every call and
  the callee refuses a second use (403 `service token already used`). Used ids are kept in the callee and in
  the shared store, so a replay is caught across processes.
* Internal services use mutual TLS: certificates carry the clientAuth usage, every internal service
  requires a client certificate signed by the CA (`REQUIRE_CLIENT_CERT=1`) and every caller presents its own.
  `docker-compose.test.yml` switches the requirement off, because the component tests reach the
  published service ports without a certificate. The CI job `mtls` starts the shipped Compose file instead,
  probes every service (`tools/pentest/mtls_probe.py`: no certificate refused, the gateway certificate accepted)
  and runs the integration collections, the acceptance collection and the gateway-only live tests on it.
* Rate-limit counters and used service-token ids live in a Redis container (TLS, password, no persistence,
  not published). If Redis is down the components fall back to local memory and log a warning; the counters
  survive a gateway restart, so restart Redis too when you reset them.
* The db-manager runs as two replicas behind one DNS name; a live test stops one and the game goes on.
* No permanent account lockout by design (it would let an attacker lock victims out).
* Sensitive-data encryption covers credentials; usernames, avatars and game data are not
  secret by design (the username is a public handle).

## Backup and recovery

For an existing volume that predates the restricted PostgreSQL login, follow the
[non-destructive upgrade](db-manager-audit.md#upgrade-an-existing-compose-deployment).

The five database volumes (one per data owner) and the keys that decrypt them (the `config_*`
volumes) are separate volumes and **must be backed up together** (the databases at the same moment, so
that an encounter is not in one backup and its reward in another). Losing the `config_*` volumes while
keeping the database volumes makes the stored credentials undecryptable (logins answer 500) and the
database passwords unknown.

```bash
# backup (stack stopped): one archive per volume of the project, all taken together
mkdir -p backup
for v in $(docker volume ls -q --filter label=com.docker.compose.project=monster-tamers); do
  docker run --rm -v "$v":/v -v "$PWD/backup":/b alpine tar czf "/b/$v.tgz" -C /v .
done
```

Restore each archive into a freshly created volume of the same name with the reverse `tar xzf`.
Never remove only some of the volumes.
