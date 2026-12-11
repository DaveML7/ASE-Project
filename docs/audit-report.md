# Audit report (black box, white box, fuzzing, concurrency)

Target: the full stack of branch `Alessio`, run with `docker compose` plus the test override.
Scripts: `tools/pentest/`. Scope: this project only.

## Method and results

| Technique | What was done | Result |
| --- | --- | --- |
| Black box | ~160 probes through the gateway: forged/tampered/alg-confusion JWTs, IDOR on teams/history/encounters, mass assignment, SQL/template injection strings, oversized and malformed bodies, CORS, TLS 1.1/1.2, header spoofing, method tampering, brute force and flooding | all handled (4xx/429), no stack traces |
| Direct access | every microservice port and the db-manager called without a service identity, with a forged service token and with a user token | refused (401/403/404) |
| Fuzzing | ~1100 mutated requests (types, huge ints, unicode, deep nesting, NUL, broken JSON, path and query tricks) on every writable endpoint | **0 server errors**, every error is `{"error","message"}` JSON, no internal detail leaked |
| Concurrency | 24 parallel encounters on one account; parallel team edits/deletes; 10 parallel registrations of one name | history rows == accepted encounters, XP == sum of results, exactly one account created |
| White box | bandit, pip-audit (both requirement files), search for dangerous calls (eval/exec/pickle/shell/verify=False), f-string SQL, secrets in the tree, compose and runtime hardening (`docker inspect`) | no finding |
| Isolation | per-service PostgreSQL roles tried against other services' tables, DDL and DROP | `permission denied` (`tests/integration/test_db_isolation_live.py`) |
| Load / memory | Locust 40 users, 45 s: 1031 requests, 0 failures; container memory flat | ok |
| Regression | 307 pytest, 13 Newman runs (0 failed assertions) | ok |

## Findings fixed during the audit

| # | Finding | Impact | Fix |
| --- | --- | --- | --- |
| 1 | A NUL character in a login name reached PostgreSQL and became a 500 in db-manager / **502** at the gateway | error-based probing, noisy failures | every service rejects NUL (raw, `\u0000`, `%00`) with 400 (`reject_nul_bytes`); login checks the username shape before any query |
| 2 | A 5000-character login name made the db-manager request line too large: **502** | same | username shape check (cheap, still one hash check, same 401 answer) |
| 3 | Broken JSON was silently read as an empty body (login answered 401, others "missing field") | confusing contract | `json_object` answers **400** "not valid JSON" |
| 4 | Ids `0`, negative or above 2^63-1 (`/teams/0`, `/encounters/0`, `team_id` in the body) reached the database and returned **502** | a client error looked like an outage | `<id:...>` URL converter (404) and `is_row_id` validation (400) |
| 5 | Team names longer than 40 characters were cut in silence | surprising contract | now a 400 |
| 6 | The database container ran with a writable root filesystem and all capabilities | weaker container hardening | `read_only: true`, `cap_drop: [ALL]`, tmpfs for the socket directory |
| 7 | CI failed on the image scan: libxml2 CVE-2026-86144 (HIGH) in the db image | requirement "no HIGH/CRITICAL" | `apk upgrade` in `db/Dockerfile` |

## Second round (white-box threat model, protocol and logic abuse)

New scripts: `dbmanager_fuzz.py` (a *compromised* service talks to the db-manager with its real key:
8640 mutated requests on every table and operation it may use, plus every right it must NOT
have), `business_logic_abuse.py` (look-alike usernames, raw HTTP smuggling and oversize cases, concurrency on
limits).

| # | Finding | Impact | Fix |
| --- | --- | --- | --- |
| 8 | Inserting a value of the wrong type (a number for a uuid, a boolean for a timestamp...) made the db-manager answer **500** (PostgreSQL 42804/42883) | a client mistake looked like a server fault | mapped to 400 `invalid database value` like the other 22xxx data errors |
| 9 | Errors produced by gunicorn itself (URI > 4 KB, headers too large, broken HTTP, bad Content-Length) were **HTML pages** on every service and on the gateway | inconsistent contract, leaks the server's wording | `docker/gunicorn.conf.py` answers them in the API's JSON shape without echoing the parser text |
| 10 | `Ash` and `ash` were two different accounts | look-alike / impersonation accounts | usernames have one canonical (lower-case ASCII) spelling, enforced in the auth service and by a `CHECK (username = lower(username))` in both tables; look-alikes such as the Kelvin sign are not folded |
| 11 | The per-player team limit was checked then inserted: 40 parallel requests created **21** teams and one stayed invisible | limit bypass under concurrency | a database trigger enforces the limit under a per-player advisory lock; team creation is now ONE transaction (`POST /db/teams/with-slots`), so the compensating delete is gone and no half-created team can exist |
| 12 | Revoked-token rows were never deleted | the table (and the gateway's list) grew for ever | expired rows are purged on logout (`DELETE /db/revoked_tokens/expired`, auth only) and indexed by `expires_at` |

Re-run results: 8640 db-manager requests with **0 server errors** and no forbidden right granted;
HTTP smuggling probes (CL+TE, duplicate/negative Content-Length) refused with 400 and no second
response; 8 rounds of 40 parallel team creations always stop at exactly 20.

A concurrent registration with the *same* password is an idempotent retry of the pending
registration: every 201 carries the same player id (one account). A different password never
gets in.

## Behaviour that is intentional

* `/health` of the services answers only to the container itself (404 from the host).
* A team created without a name is called "Team".
* Rate limiting answers 429 with `Retry-After`; the limits are per account and per address.

## Residual risk

* Rate limiting state lives in the single gateway process (documented in `docs/security.md`).
* The scans cover the code and the images at the time of the run; new CVEs appear daily, so keep the CI scan.

## Final round (checked against OWASP and the RFCs)

References read for this round: OWASP Authentication and Credential Stuffing cheat sheets (throttle,
do not lock the victim out), OWASP API Security Top 10 2023 API4 (a limit on every route, stricter
on sensitive ones), OWASP Error Handling cheat sheet (generic answers, details only in the server
log), RFC 6749 section 5.1 (token answers carry `Cache-Control: no-store` and `Pragma: no-cache`).

| # | Finding | Fix |
| --- | --- | --- |
| 13 | Only login, registration and encounters were rate limited (API4) | baseline on every route: 300/min per player, 1200/min per anonymous address; verified with Locust (100 players from one address, 60 s, 3380 requests, 0 failures) |
| 14 | Token answers lacked `Pragma: no-cache` (RFC 6749 5.1) and the gateway would have dropped it | added in auth, forwarded by the gateway, checked by `contract_audit.py` |
| 15 | A local Trivy scan found libzstd1 (CVE-2026-124851) next to zlib1g: the Dockerfiles upgraded one package by name | `apt-get upgrade` of every installed package in the service and init images |
| 16 | History: older entries were unreachable (no cursor), entries with the same timestamp had no stable order, and one malformed snapshot could break the whole page | cursor paging (`before`, `Link: rel="next"`) ordered by `created_at DESC, id DESC`; the summary tolerates malformed snapshots; the detail is looked up by id **and** player |
| 17 | Using another player's team id to start an encounter, a battle or a duel answered 403, which told a stranger that the team existed | 404 like a missing team; `tests/integration/test_account_isolation_live.py` tries every route with a second account's token |
| 18 | Every win was worth 20 XP: repeating the easiest encounter was the fastest way to level up (game balance) | a win is worth 10 XP plus 10 per difficulty point, read by the db-manager from the template |

Battery run on a stack rebuilt from scratch: Ruff, bandit and pip-audit clean; 996 pytest (891 without the stack); 13 Newman
runs with 0 failed assertions; contract audit 77/77; gateway fuzz (1128 requests) and db-manager
fuzz (11179 requests) with 0 server errors; black-box 158/158; business-logic and race scripts clean.
Error answers are generic (`unexpected error`, `persistence layer unavailable`); stack traces,
SQL and upstream addresses go only to the server log.
