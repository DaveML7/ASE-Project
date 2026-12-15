# Module reference

Every module of the project with its purpose and each function, class, method and route. Generated from the docstrings by `tools/build_module_reference.py`: do not edit by hand.
A route is shown as `METHOD /path`. Names starting with `_` are internal to their module.

## Shared library `ase_common`

`common/ase_common/` - Code every service needs, installed as a package into each image. Each module has one job: configuration, secrets, tokens, errors, caching, resilience, the db-manager client.

#### `common/ase_common/__init__.py`

Shared library of the Monster Tamers microservices.

#### `common/ase_common/api_responses.py`

One shape for every error response, close to RFC 7807 (problem details).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `problem(status, title, message, **extra)` | The body of an error answer: the RFC 7807 members plus `error` and `message`. |
| function | `error(status, message, **extra)` | Return a (body, status) pair ready to be returned from a Flask view. |
| function | `created(payload, location)` | A 201 answer with the `Location` of the new resource (the gateway adds the API prefix). |

#### `common/ase_common/app_factory.py`

Flask application factory shared by every microservice.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `SafeJSONProvider` | JSON nested deeper than the interpreter can parse is just invalid JSON (a 400 via `get_json(silent=True)`), not a RecursionError that becomes a 500. |
| method | `SafeJSONProvider.default(value)` | Dates and times travel as ISO 8601 (RFC 3339), not as an HTTP-date. |
| method | `SafeJSONProvider.loads(s, **kwargs)` | Parse JSON; nesting too deep for the interpreter is invalid JSON (ValueError). |
| function | `create_app(name, required_secrets, required_keys, public_health)` | Build a service app. Fails fast if a required secret or key is missing. |

#### `common/ase_common/catalogue.py`

The monster catalogue, cached in memory: reference data that changes rarely.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `Catalogue` | The monster catalogue as a list and as an id index, cached for a short time. |
| method | `Catalogue.__init__(load)` | Create an empty cache. |
| method | `Catalogue._fresh(now)` | The cached snapshot if it is younger than the TTL, else None. |
| method | `Catalogue._snapshot()` | Current (list, index by id); reloads under a lock. |
| method | `Catalogue.all()` | All monsters, ordered as loaded. |
| method | `Catalogue.by_id()` | All monsters indexed by id (O(1) lookup). |

#### `common/ase_common/concurrent_calls.py`

Run independent blocking calls (HTTP to peer services, database reads) concurrently.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_pool()` | The shared, lazily created thread pool. |
| function | `run_concurrently(*calls)` | Call every zero-argument callable at the same time and return the results in order. |

#### `common/ase_common/config.py`

Every environment-driven setting of the shared library, in one place.

#### `common/ase_common/db_errors.py`

The one exception a failed persistence operation raises, and the retry decorator built on it.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `DbError` | The db-manager rejected or failed a persistence operation. |
| method | `DbError.__init__(message, status_code, constraint)` | Build the error. |
| method | `DbError.conflicts_with(constraint)` | True if this is a 409 caused by the named constraint. |
| function | `retry_on_conflict(constraint, attempts)` | Decorator: call the function again (up to `attempts` calls in total) when the database reports a conflict on `constraint`; any other error, or the last conflict, propagates. |

#### `common/ase_common/db_manager_client.py`

Client for the db-manager: the only way a service reaches the database.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `DB` | CRUD client for the db-manager. Table/column names are checked there. |
| method | `DB.__init__(base_url)` | Create the client with its pooled session and monster cache. |
| method | `DB._call(method, path, allow_404, **kwargs)` | Send one request to the db-manager. |
| method | `DB.insert(table, values)` | Insert one row and return it as stored. |
| method | `DB._filters(filters)` | `col=value` -> equality; `col__gt=v` -> greater than; `col__in=[...]` -> membership. |
| method | `DB.select(table, order_by, limit, **filters)` | Rows of a table matching the filters. |
| method | `DB.encounter_history(player_id, limit, before)` | A page of a player's encounters, newest first, older than the `before` cursor. |
| method | `DB.count(table, **filters)` | Number of rows matching the filters (same filter syntax as `select`). |
| method | `DB.catalogue()` | All monsters (cached). |
| method | `DB.catalogue_by_id()` | The same catalogue indexed by id (cached, O(1) lookups). |
| method | `DB.get(table, row_id)` | One row by id, or None if it does not exist. |
| method | `DB.update(table, row_id, values)` | Change the updatable columns of one row and return it. |
| method | `DB.delete(table, row_id)` | Delete one row by id. |
| method | `DB.replace_team_slots(team_id, member_ids, name)` | Rename a team and replace its members in one transaction. |
| method | `DB.team_with_members(team_id)` | A team row plus its `member_ids` (one database query), or None if it does not exist. |
| method | `DB.create_team(player_id, name, member_ids)` | Create a team with its members atomically (limit enforced by the database). |
| method | `DB.purge_expired_revocations()` | Remove revoked-token entries that have expired (auth service only). |
| method | `DB.record_encounter(encounter, reward_monster_id, battle, member_ids)` | Save an encounter and apply its result to the player in one transaction. |
| method | `DB.open_battle(battle)` | Open an interactive battle (409 if the player already has one open). |
| method | `DB.advance_battle(battle_id, player_id, turn, state)` | Save the state after an action, if the battle is still at `turn` (else a 409). |
| method | `DB.settle_duel(duel_id, actor_id, status, winner_id, details)` | Resolve or decline a pending duel (a duel that is not pending is a 409). |
| method | `DB.friendships_of(player_id)` | A player's friendships (pending and accepted) with the other player's name and level. |
| method | `DB.batch(operations)` | Run several operations in a single database transaction. |

#### `common/ase_common/error_handlers.py`

Error handlers: every failure leaves a service as the same JSON shape.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_drain_request_body(limit)` | Read and discard what is left of the request body (up to `limit` bytes). |
| function | `register_error_handlers(app)` | Make every failure leave the app as a problem-details JSON with the right status. |

#### `common/ase_common/http_cache.py`

HTTP caching for data that rarely changes: Cache-Control plus a validator (ETag).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `cacheable_json(payload, max_age, public)` | JSON answer with `Cache-Control` and an `ETag`; `304` if `If-None-Match` still matches. |
| function | `cacheable(max_age, public)` | Decorator: the view returns plain data; it is sent as JSON with `Cache-Control` and an `ETag`, and answered `304` when the client already holds the current version. |

#### `common/ase_common/key_store.py`

Asymmetric keys delivered by the init job into /run/app-config.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `KeyError_` | A required key file is missing or unreadable. |
| function | `config_dir()` | Directory the init job mounts with this service's keys and secrets. |
| function | `_read(name)` | Bytes of a key file; a missing file is a KeyError_. |
| function | `_load_private(name)` | A private key loaded once from its PEM file. |
| function | `_load_public(name)` | A public key loaded once from its PEM file. |
| function | `service_private_key()` | This service's Ed25519 key, used to sign its service tokens. |
| function | `jwt_private_key()` | The key that signs user tokens (only the auth service has it). |
| function | `jwt_public_key()` | The key that verifies user tokens (every service has it). |
| function | `peer_public_key(caller)` | Public key of an allowed caller; raises KeyError_ if init did not grant it. |
| function | `clear_cache()` | Forget every loaded key (after the files changed, and in tests). |

#### `common/ase_common/logging_setup.py`

One log format for every service, so the output of the whole system reads as a single story.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `set_service(name)` | Name the service that writes the lines (shown in every one of them). |
| class | `ServiceFormatter` | Time in UTC with milliseconds, fixed-width columns, optional JSON (`LOG_FORMAT=json`). |
| method | `ServiceFormatter.__init__(*args, **kwargs)` | Build the formatter for the configured format. |
| method | `ServiceFormatter.formatTime(record, datefmt)` | UTC time with the milliseconds (`2026-12-12 08:01:02.114`). |
| method | `ServiceFormatter.format(record)` | The line for one record, with the traceback (if any) right under it. |
| function | `logging_config(level)` | The `dictConfig` of the format above; gunicorn's own messages use it too. |
| function | `configure_logging(service)` | Set the service name and the format on the root logger (idempotent). |
| function | `_escape(match)` | A control character as `\x0a`, so it cannot end the log line. |
| function | `_value(value)` | One `key=value` value: bare when it is a simple word, quoted otherwise. |
| function | `log_event(logger, message, level, **fields)` | A business event: `message key=value key=value` (None values are left out). |
| function | `start_request_timer()` | Remember when the request began (for the duration shown in its line). |
| function | `log_request(response)` | One line per answered request: method, path, status, duration and who asked. |
| function | `install_request_logging(app)` | Time and log every request of the app. |

#### `common/ase_common/monster_serializer.py`

Single definition of how a monster is exposed by every service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `monster_public(monster)` | Catalogue monster as seen by clients (and stored in encounter snapshots). |
| function | `collection_entry(owned, monster)` | A monster owned by a player: catalogue data plus the player's own fields. |

#### `common/ase_common/rate_limiter.py`

Sliding-window rate limiter.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `RateLimiter` | Sliding-window counter per key, in memory and bounded. |
| method | `RateLimiter.__init__(clock, shared)` | Create an empty limiter. |
| method | `RateLimiter.check(key, limit, window)` | Record a hit. Return 0 if allowed, else the seconds until a slot frees up. |
| method | `RateLimiter._sweep(now, window)` | Drop the keys with no recent hit; if still full, drop the oldest half. |

#### `common/ase_common/request_context.py`

The request id that ties one user request to the log lines of every service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `assign_request_id()` | Keep a well-formed id from the caller (gateway) or create one. |
| function | `current_request_id()` | The id of the request being handled, or `-` outside a request. |
| function | `context_headers()` | Headers that follow the current user request through every outgoing call. |

#### `common/ase_common/request_parsing.py`

Reading and validating what a client sent: the same rules and the same answers everywhere.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `reject_nul_bytes()` | PostgreSQL text cannot hold a NUL character: refuse it at the edge of every service (raw byte, JSON \u0000 escape or %00 in the query) so it is a 400, never a 500. |
| function | `json_object()` | The request body as a dict. A missing body is {}; anything that is not a JSON object (array, string, number) is a client error, never a server crash. |
| function | `parse_limit(default, maximum, name)` | Read the `limit` query parameter: an integer from 1 to `maximum` (larger values are capped). Anything else is a 400, the same answer in every service. |

#### `common/ase_common/resilience.py`

Outgoing-call resilience: circuit breaker, bounded retry and one guarded request.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `CircuitOpen` | The target failed repeatedly: the call was refused without being attempted. |
| method | `CircuitOpen.__init__(target, retry_after)` | Build the refusal. |
| class | `CircuitBreaker` | closed -> (N consecutive failures) -> open -> (after `reset_after`) -> half-open. |
| method | `CircuitBreaker.__init__(target, failures, reset_after, clock)` | Create a closed circuit. |
| method | `CircuitBreaker.before_call()` | Let the call through, or raise CircuitOpen while the circuit is open. |
| method | `CircuitBreaker.success()` | Record a good answer: the circuit closes and the failure count restarts. |
| method | `CircuitBreaker.failure()` | Record a failed call; enough failures (or a failed trial) open the circuit. |
| method | `CircuitBreaker.is_open()` | True while calls are being refused. |
| function | `breaker_for(target)` | The one breaker of a target service (created on first use). |
| function | `pooled_session()` | HTTPS session that verifies the project CA, keeps connections alive and retries. |
| function | `guarded_request(session, target, method, url, timeout, **kwargs)` | One outgoing call: circuit breaker, timeouts, failure accounting and a bounded retry. |

#### `common/ase_common/revocation.py`

Logged-out tokens: every service that verifies a user JWT refuses them.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `RevocationUnavailable` | No revocation list has been loaded yet, so no token can be trusted. |
| class | `RevocationList` | Token ids refused by this service: the auth service's list plus the logouts seen here. |
| method | `RevocationList.__init__(fetch, refresh_seconds, clock, wall_clock)` | Create a list that is not loaded yet. |
| method | `RevocationList.is_revoked(jti)` | True if the token id is revoked. |
| method | `RevocationList.revoke_locally(jti, expires_at)` | Refuse a token at once (a logout passed through this service) until it expires. |
| method | `RevocationList.mark_stale()` | Make the next check reload the list (used after a restart-like event and in tests). |
| method | `RevocationList._refresh_if_due()` | Reload at most every few seconds, in ONE thread; the others keep using the old list. Before the first successful load there is no old list: the other threads wait for that load (instead of answering 503) and a failed first load is retried soon. |
| function | `fetch_from_auth_service()` | Ask the auth service for the ids of the revoked, still unexpired tokens. |
| function | `shared_revocations()` | The process-wide list used by `require_jwt` (built on first use, fetching from auth). |
| function | `use_revocations(revocations)` | Replace the process-wide list (the auth service reads its own database; tests use fakes). |

#### `common/ase_common/secret_files.py`

Secret loading with no built-in defaults.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `SecretError` | A required secret is missing or unusable. |
| function | `read_secret(name, min_length)` | Read a secret from `&lt;NAME>_FILE`, else from the environment, and refuse weak values. |

#### `common/ase_common/security_headers.py`

Response headers every service sends (a pure JSON API: nothing to frame, sniff or cache).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `apply_security_headers(response)` | After-request hook: security headers, request id, Bearer challenge on a 401. |

#### `common/ase_common/service_client.py`

Calls from one microservice to another.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `peer_session()` | The pooled HTTPS session shared by all calls to other services. |
| function | `call_service(service, method, path, user_token, timeout, **kwargs)` | Call a peer service over HTTPS, signed as this service. |

#### `common/ase_common/service_identity.py`

Service-to-service identity: short-lived Ed25519 tokens verified with the caller's public key.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `service_token(audience)` | Single-use token proving which service is calling `audience`. |
| class | `ReplayGuard` | Remembers the service tokens already used until they expire (in memory, per process). |
| method | `ReplayGuard.__init__(clock)` | Create an empty guard. |
| method | `ReplayGuard.first_use(jti, expires_at)` | True the first time a token id is presented, False for every later presentation. |
| function | `require_service(*allowed_callers)` | Accept only the listed services, proven by a signature checked against the caller's PUBLIC key. The init job only hands out the public keys of allowed callers, so an unlisted service fails even if the code were changed. |

#### `common/ase_common/shared_store.py`

The shared store (Redis over TLS with a password): state that every process must see.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `SharedStore` | A thin, failure-tolerant client of the shared store. |
| method | `SharedStore.__init__(client, clock)` | Wrap a Redis client. |
| method | `SharedStore._guard(operation)` | Run `operation`; `UNAVAILABLE` when the store is known to be down or fails now. |
| method | `SharedStore.rate_check(key, limit, window)` | Record a hit: 0.0 if allowed, else seconds to wait; None if the store did not answer. |
| method | `SharedStore.first_use(jti, ttl)` | True the first time a token id is seen anywhere, False for a replay, None if unknown. |
| function | `shared_store()` | The process's store, created on first use; None when `REDIS_HOST` is not set. |

#### `common/ase_common/url_converters.py`

URL helpers shared by every service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `is_row_id(value)` | True for an integer that can be a primary key: 1 .. 2**63-1 (a bool is not an id). |
| class | `RowIdConverter` | `&lt;id:name>`: a positive 63-bit integer. Anything else (0, -1, 99999999999999999999) cannot name a resource, so the route simply does not match: a clean 404, never a database error. |
| method | `RowIdConverter.to_python(value)` | The id as an int; a value outside 1..2**63-1 does not match the route (404). |
| method | `RowIdConverter.to_url(value)` | The id as it appears in a URL. |

#### `common/ase_common/user_tokens.py`

User tokens: EdDSA JWTs issued by the auth service and verified with the public key.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `issue_token(player_id, username, auth_time)` | Sign a user token (EdDSA, with iss, aud, jti, iat, exp and auth_time) for a player. |
| function | `decode_token(token)` | Verify a user token and return its claims. |
| function | `bearer_token()` | The token of the `Authorization: Bearer` header, or an empty string. |
| function | `require_jwt(view)` | Reject requests without a valid, non-revoked bearer token; expose g.player_id. |

#### `common/ase_common/view_decorators.py`

Decorators that remove the boilerplate every endpoint used to repeat.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `with_json_body(view)` | Give the view the request body as a JSON object (`body=`); anything else is a 400. |
| function | `owned_resource(loader, not_found, key)` | Load a resource by the id in the URL and only continue if the caller owns it. |
| function | `loopback_only(view)` | Answer 404 unless the caller is the container itself: health probes must not be a way for other containers (or anyone on the network) to explore a service. |

## gateway

`services/gateway/` - The only public service: route table, rate limits, token checks, revocation list.

#### `services/gateway/app.py`

gateway: the only endpoint clients talk to.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_authenticate()` | Verify the bearer token and its revocation state: (claims, None) or (None, error). |
| function | `_login_fields()` | The fields of a login, JSON or OAuth2 form, so the per-account limit sees the username. |
| function | `proxy(service, path)` | Forward a documented route: authenticate, rate-limit, call the owning service. |

#### `services/gateway/responses.py`

How the gateway answers: the upstream answer rebuilt for the browser, the 429 and the CORS headers. No routing and no authentication here (see `route_table` and `app`).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `too_many(wait)` | A 429 answer with `Retry-After`. |
| function | `rebuild_answer(upstream, service, path)` | Rebuild the upstream answer, keeping only the headers the browser needs. |
| function | `add_cors_headers(response)` | The frontend runs outside Docker, so it needs CORS on the gateway. Every answer also names the API version, so the page can tell when it talks to an older or newer server. |

#### `services/gateway/route_table.py`

The only routes the gateway forwards: deny by default.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `match(service, method, path)` | Return (found, allowed): the path exists, and the method is allowed on it. |
| function | `allowed_methods(service, path)` | The methods the table allows on a path (for the `Allow` header of a 405). |
| function | `is_public(service, method, path)` | True for the routes that need no token (register, login, the catalogue). |

#### `services/gateway/throttling.py`

Abuse limits per minute: a baseline on every route (OWASP API4: no unrestricted resource consumption) and stricter limits on the routes worth abusing (login, registration, encounters).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_starts_an_encounter(service, method, path)` | True for the requests that begin an encounter: the instant one, a battle, a duel challenge and the answer to one (the actions inside a battle count against the baseline). |
| function | `canonical_username(body)` | The account a login targets, spelled as the auth service spells it (trimmed, ASCII lower-case): padding or case changes cannot open a fresh counter for the same account. |
| class | `Throttle` | Login is limited per client, and per client+account so one client cannot spend its whole budget on a single account (the account is NOT locked for other clients: nobody can lock a victim out). Registration is limited per client, encounters per player, and every other request counts against a generous baseline per player (or per address if anonymous). |
| method | `Throttle.__init__(limiter, limits)` | Create the throttle. |
| method | `Throttle._checks(service, method, path, client, player_id, body)` | The (counter key, limit) pairs that apply to this request. |
| method | `Throttle.retry_after(service, method, path, client, player_id, body)` | 0 if the request may go on, else the seconds to wait. |

## auth

`services/auth/` - Accounts, login, logout, password hashing, token issuing.

#### `services/auth/account_registration.py`

The registration flow: create the credential, then the player, and finish only when both exist.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `register_account(db, call_service, username, password, first_monster_id)` | Create an account in two steps (credential, then player) and finish only when both exist. |

#### `services/auth/app.py`

auth: registration, login and JWT issuing (US-01, US-02).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_request_fields()` | The request body as a dict: the OAuth2 form (RFC 6749 section 4.3.2) or a JSON object. |
| function | `_credentials_body(body)` | The (username, password) of the request: strings only, name trimmed and lower-cased. |
| function | `_loggable(username)` | A name that is safe to write in a log line: a valid username, or a placeholder (an attacker-chosen name could contain a newline and forge further log lines). |
| function | `_client_address()` | The player's address as the gateway saw it (`X-Forwarded-For`, which the gateway sets itself and which only the gateway can reach us with), else the direct peer. |
| route | `POST /auth/register` | POST /auth/register: Create an account. |
| function | `_oauth_error(status, code, message)` | An error of the token endpoint: the RFC 6749 (section 5.2) code in `error`, the explanation in `message` and, for OAuth2 clients, also in `error_description`. |
| route | `POST /auth/login` | POST /auth/login: Log in (OAuth2 token endpoint). |
| route | `GET /auth/me` | GET /auth/me: Who the presented token belongs to. |
| function | `_revoke_presented_token()` | Revoke the token of this request; False if somebody had already revoked it. |
| route | `POST /auth/refresh` | POST /auth/refresh: Exchange the presented token for a new one with a full lifetime. |
| route | `POST /auth/logout` | POST /auth/logout: Revoke the presented token. |
| function | `_revoked_ids()` | Ids of revoked tokens that have not expired yet (expired ones are harmless). |
| route | `GET /internal/revoked` | The revocation list, for every service that verifies user tokens. |

#### `services/auth/password_hashing.py`

Password hashing with a bounded memory cost.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `hash_password(password)` | A salted scrypt hash of `password`, computed in one of the limited hashing slots. |
| function | `verify_password(stored_hash, password)` | True if `password` matches `stored_hash` (constant-time comparison inside Werkzeug). |

## players

`services/players/` - Profile, progress and the personal collection.

#### `services/players/app.py`

players: profile, saved progress, the personal collection (monsters level up on their own by fighting), the starter choice and friends (US-03, US-06, US-07, US-09, US-13, US-26).

| Kind | Name | What it does |
| --- | --- | --- |
| route | `POST /internal/players` | POST /internal/players (auth only): create the player and the starter monsters. |
| route | `GET /internal/starter-candidates` | GET /internal/starter-candidates (auth only): the monsters a new player may pick first. |
| route | `GET /internal/players/<player_id>/monsters` | GET /internal/players/&lt;id>/monsters: a collection read by another service (owner token). |
| route | `GET /players/me` | GET /players/me: Profile and progress of the signed-in player. |
| route | `PATCH /players/me` | PATCH /players/me: Change the display name, the avatar and the faction. |
| route | `GET /internal/players/<player_id>/faction` | GET /internal/players/&lt;id>/faction: the faction of the player (owner token), for the reward draw. |
| route | `GET /players/me/monsters` | GET /players/me/monsters: The monsters the player owns. |
| route | `PATCH /players/me/monsters/<id:monster_id>` | PATCH /players/me/monsters/&lt;id:monster_id>: Give one of the player's monsters a nickname (US-13). |
| route | `GET /players/me/friends` | GET /players/me/friends: Friends and friend requests of the player (US-26). |
| route | `GET /internal/players/<player_id>/friends` | GET /internal/players/&lt;id>/friends: the accepted friends, read by the encounters service (owner token: a service cannot read anyone else's friends). |
| route | `POST /players/me/friends` | POST /players/me/friends: Ask a player to be a friend (US-26). |
| route | `PATCH /players/me/friends/<id:friendship_id>` | PATCH /players/me/friends/&lt;id:friendship_id>: Accept a friend request somebody sent to the player (US-26). |
| route | `DELETE /players/me/friends/<id:friendship_id>` | DELETE /players/me/friends/&lt;id:friendship_id>: Remove a friend, decline a request or cancel one the player sent (US-26). |

#### `services/players/friend_list.py`

Friends (US-26): how the friendships of a player are presented, and the limit on them.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `status_for_me(row)` | `friend`, `outgoing` or `incoming`, from the point of view of the player who asked. |
| function | `public_relation(row)` | One friendship as a client sees it. |
| function | `involves(friendship, player_id)` | True if the player is one of the two sides of the friendship row. |

#### `services/players/player_creation.py`

Creating a player with the starter monsters, idempotently (US-06, US-07).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `starter_candidates(db)` | The ids of the monsters a new player may pick as the first one: the common ones. |
| function | `choose_starters(db, first_monster_id)` | The three starter monsters: the chosen one first, then the default ones (lowest ids). |
| function | `_summary(player_id, username, starters)` | The answer of a provisioning: ids and starter monsters. |
| function | `_already_provisioned(db, player_id, username)` | The existing player's summary, or 409 if the id belongs to another name. |
| function | `provision_player(db, player_id, username, first_monster_id)` | The player and the starters in ONE transaction. Returns a Flask answer. |

#### `services/players/player_views.py`

How the players service shows a player and the collection: the profile with the progress to the next level, and the owned monsters joined with the catalogue. Shared by the routes in `app.py`.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `profile_view(db, player)` | The profile as every route returns it: identity, appearance and progress. |
| function | `collection_of(db, player_id)` | Player monsters joined with the (cached) catalogue. |

#### `services/players/profile_update.py`

Validation of `PATCH /players/me`: the display name, the avatar and the faction.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_printable(text)` | True when the text has no control character (newline, NUL, escape...). |
| function | `profile_changes(body)` | Turn the request body into the columns to change. |

## monsters

`services/monsters/` - The public catalogue and the generated artwork.

#### `services/monsters/app.py`

monsters: the public catalogue and generated artwork (US-10, US-11).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_find(monster_id)` | Look a monster up in the cached catalogue index (O(1), no database round trip). |
| route | `GET /monsters` | GET /monsters: The monster catalogue. |
| route | `GET /monsters/<id:monster_id>` | GET /monsters/&lt;id:monster_id>: One monster's characteristics. |
| route | `GET /monsters/<id:monster_id>/image` | GET /monsters/&lt;id:monster_id>/image: The monster's picture. |

## teams

`services/teams/` - Team rules, team storage and the team endpoints.

#### `services/teams/app.py`

teams: create, modify and validate teams (US-14, US-15, US-16). Routes only: the data access is in `team_store` and the rules in `team_rules`.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_checked_members(body)` | (member_ids, None) for a valid team of the caller, else (None, error response). |
| route | `GET /teams` | GET /teams: The player's teams. |
| route | `POST /teams` | POST /teams: Create a team. |
| route | `GET /teams/<id:team_id>` | GET /teams/&lt;id:team_id>: One of the player's teams. |
| route | `PUT /teams/<id:team_id>` | PUT /teams/&lt;id:team_id>: Rename a team and replace its members. |
| route | `DELETE /teams/<id:team_id>` | DELETE /teams/&lt;id:team_id>: Delete a team. |
| route | `GET /teams/<id:team_id>/validation` | GET /teams/&lt;id:team_id>/validation: Check a stored team against the game rules. |
| route | `GET /internal/teams/<id:team_id>` | GET /internal/teams/&lt;id> (encounters only): a team for an encounter (owner's token). |

#### `services/teams/team_rules.py`

Team composition rules (US-14, US-15, US-16). Pure functions, unit tested.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `validate_team(member_ids, owned_player_monster_ids)` | Return the list of rule violations; empty means the team is valid. |

#### `services/teams/team_store.py`

Reading teams and asking the players service what a player owns (no HTTP routes here).

| Kind | Name | What it does |
| --- | --- | --- |
| class | `TeamStore` | Reads teams and their members through the db client. |
| method | `TeamStore.__init__(get_db)` | Create the store. |
| method | `TeamStore.db()` | The current db client. |
| method | `TeamStore.load(team_id)` | A team row with its `member_ids` (one database call), or None. |
| method | `TeamStore.of_player(player_id)` | The player's team rows, oldest first. |
| method | `TeamStore.payloads(teams)` | Payloads for several teams with ONE slot query (no N+1), in O(teams + slots). |
| method | `TeamStore.payload(team)` | The client view of one team (no query when the members came with the team). |
| function | `owned_monster_ids(player_id)` | The player's own monster ids, asked to the players service with the player's token. |
| function | `member_ids_from(body)` | The `member_ids` of a request body if it is a list of integers, else None. |
| function | `name_from(body, default)` | Return (name, valid). A missing name takes the default; a present one must be a non-blank string of at most NAME_MAX characters (longer is refused, not cut). |

## encounters

`services/encounters/` - The fight rules and the resolution of an encounter.

#### `services/encounters/app.py`

encounters: browse, start and read encounters (US-17..US-20), play them action by action (US-21, US-22) and duel a friend (US-27). Routes only; the work is in `encounter_resolution`, `battle_flow` and `duel_flow`, the rules in `encounter_rules`, `battle_rules` and `duel_rules`.

| Kind | Name | What it does |
| --- | --- | --- |
| route | `GET /encounters` | GET /encounters: The encounters the player can start. |
| function | `_resolve(team, template, wild)` | One attempt at resolving and saving the encounter (see `resolve_and_save`). |
| route | `POST /encounters` | POST /encounters: Start an encounter with one of the player's teams. |
| route | `GET /encounters/<id:encounter_id>` | GET /encounters/&lt;id:encounter_id>: One of the player's encounters, as it was resolved. |
| route | `POST /encounters/battles` | POST /encounters/battles: Open an interactive battle (US-21, US-22). |
| route | `GET /encounters/battles/current` | GET /encounters/battles/current: The player's open battle, to resume it (US-21). |
| route | `GET /encounters/battles/<id:battle_id>` | GET /encounters/battles/&lt;id:battle_id>: One of the player's battles. |
| route | `POST /encounters/battles/<id:battle_id>/actions` | POST /encounters/battles/&lt;id:battle_id>/actions: Attack, try to capture or flee (US-21, US-22). |
| route | `POST /encounters/duels` | POST /encounters/duels: Challenge a friend with one of the player's teams (US-27). |
| route | `GET /encounters/duels` | GET /encounters/duels: Challenges the player sent and received (US-27). |
| route | `GET /encounters/duels/<id:duel_id>` | GET /encounters/duels/&lt;id:duel_id>: A duel the player takes part in (US-27). |
| route | `PATCH /encounters/duels/<id:duel_id>` | PATCH /encounters/duels/&lt;id:duel_id>: Fight a challenge with one of the player's teams, or decline it (US-27). |

#### `services/encounters/battle_flow.py`

Interactive battles without any HTTP routing: open one, play an action, end it.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `battle_view(row)` | A battle as a client sees it. |
| function | `open_battle(db, call_service, player_id, team, template, wild)` | Open a battle for one of the player's teams: `(view, None)` or `(None, failure)`. |
| function | `play(db, call_service, player_id, row, action, reward_chance, public)` | Play one action of an open battle: `(body, None)` or `(None, failure)`. |
| function | `_finish(db, call_service, player_id, row, state, ended, reward_chance, public)` | Save the result of a battle that has just ended, and close the battle with it. |

#### `services/encounters/battle_rules.py`

The rules of an interactive battle (US-21 leave, US-22 attack or capture). Pure functions.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `BattleRuleError` | An action the rules do not allow right now (`status`: 400 for nonsense, 409 for a state). |
| method | `BattleRuleError.__init__(message, status)` | Build the error with the HTTP status it should become. |
| function | `scaled(value, level)` | A statistic raised by the monster's level. |
| function | `wild_scale(difficulty)` | The (hit points, attack) multipliers of a difficulty; out-of-range values are clamped. |
| function | `wild_hp(wild, difficulty)` | The wild monster's hit points in a battle of this difficulty. |
| function | `start_state(members, wild, template, can_capture)` | The state of a battle that has just begun. |
| function | `alive(state)` | The team members that can still fight. |
| function | `team_damage(state, rng)` | The damage the standing members deal to the wild monster this turn. |
| function | `capture_chance(state)` | The chance that a capture attempt works now. |
| function | `wild_strike(state, rng)` | The wild monster hits the first standing member; returns what happened. |
| function | `perform(state, action, rng)` | Apply one action. Returns the new state and, if the battle is over, `{"outcome": "win" \| "loss" \| "fled", "captured": bool}` (else None). |
| function | `available_actions(state, status)` | What the player may do now. |

#### `services/encounters/duel_flow.py`

Friendly duels without any HTTP routing (US-27): challenge a friend, answer, decline, list.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `duel_view(row, me)` | A duel as `me` sees it. The challenger's team stays secret until the duel is settled. |
| function | `list_duels(db, player_id)` | The player's duels, newest first (the ones they started and the ones they received). |
| function | `challenge(db, call_service, player_id, username, friend_id, team_id)` | Challenge a friend with one of the caller's teams: `(view, None)` or `(None, failure)`. |
| function | `answer(db, call_service, player_id, row, team_id)` | Accept a challenge with one of the caller's teams: the duel is fought and settled. |
| function | `decline(db, player_id, row)` | Decline a challenge (the challenged player) or cancel it (the challenger). |
| function | `_team_members(call_service, token, player_id, team_id)` | `(members, None)` of one of the caller's teams, or `(None, failure)`. |
| function | `_settle(db, player_id, row, status, winner, details)` | Settle a pending duel once; a duel someone else settled first is a 409. |

#### `services/encounters/duel_rules.py`

The rules of a friendly duel (US-27). Pure functions.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `advantage(team, opponents)` | The share of `team` whose element beats an element on the other side. |
| function | `score(team, opponents, rng)` | One team's score against the other. |
| function | `resolve_duel(challenger, challenged, rng)` | Who wins: `{"winner": "challenger" \| "challenged", scores, teams}`. |

#### `services/encounters/encounter_inputs.py`

What every way of fighting needs first: the player's team, the template with its wild monster, and the team members with their stats. Each lookup returns `(value, failure)`, where `failure` is an error answer ready to send (never an exception for a client mistake).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `progress_view(encounter, player, members)` | What a saved result gave: the player's XP and level, and each fighting monster's new XP and level (`level_before` lets a client show a level-up). |
| function | `member_snapshot(members)` | The members of a team as stored with a result: the fields a fight uses, nothing else. |
| function | `load_team(call_service, token, player_id, team_id)` | The caller's team (read from the teams service with the caller's own token). Another player's team is a 404 like a missing one, so a team id does not tell whether it exists. |
| function | `load_template(db, template_id)` | `(template, wild monster)` of an encounter template. |
| function | `load_members(call_service, token, player_id, team)` | `(collection, members)`: the player's whole collection and the team's monsters in slot order. A team with a monster the player no longer owns is refused (422). |
| function | `player_faction(call_service, token, player_id)` | The faction of the player, which tilts the reward draw. A reward must never fail because of it: when the players service cannot answer, the draw simply has no affinity. |

#### `services/encounters/encounter_requests.py`

Reading what a request names: the encounter fields a client sees, the team and template of a start request, and a duel the caller takes part in. Shared by the routes in `app.py`.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `public_encounter(encounter)` | The fields of an encounter a client may see. |
| function | `team_and_template(db, call_service)` | Read `team_id` and `template_id` from the body and load both: `((team, template, wild), None)`, or `((None, None, None), failure)` with an error answer ready to send. |
| function | `my_duel(db, duel_id)` | `(row, None)` if the caller is one of the two players of the duel, else a 404. |

#### `services/encounters/encounter_resolution.py`

Resolving one encounter and persisting its consequences, without any HTTP concern.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `snapshot(members, wild, template, outcome)` | What is stored with the encounter: enough to explain the result forever. |
| function | `resolve_and_save(db, call_service, player_id, team, template, wild, reward_chance, public)` | One attempt: read the collection, resolve, save; (body, None) or (None, failure). |

#### `services/encounters/encounter_rules.py`

Encounter resolution rules (US-18, US-19).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `team_power(members)` | Attack raised 10% per level above 1; every member counts. |
| function | `toughness(wild)` | How hard the wild monster is to beat before the difficulty is applied. |
| function | `element_advantage(members, wild_element)` | Share of the team that is strong against the wild element (0.0 .. 1.0). |
| function | `resolve(members, wild, difficulty, rng)` | Compare team power against a difficulty-scaled threshold. |
| function | `reward_info(outcome, captured, reward, unowned, chance)` | Why the player did or did not get a monster, for the result the player reads. |
| function | `pick_reward(catalogue, rng, chance, faction)` | Rarity-weighted reward, granted with probability `chance`. |

## history

`services/history/` - The read-only view of past encounters.

#### `services/history/app.py`

history: read-only view of a player's past encounters (US-23, US-24).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_object(value)` | The value if it is a dict, else an empty dict. |
| function | `_text(value)` | The value if it is a string, else None. |
| function | `_whole(value)` | The value if it is a non-negative integer, else 0. |
| function | `_public(encounter, details)` | The list view of an encounter: ids, outcome and a short summary of its snapshot. |
| function | `_cursor(value)` | The `before` query parameter as an encounter id, or None if it cannot be one. |
| route | `GET /history` | GET /history: The player's previous encounters, newest first. |
| route | `GET /history/<id:encounter_id>` | GET /history/&lt;id:encounter_id>: One previous encounter with its details. |

## db-manager (entry point)

`services/db_manager/` - The only component that talks SQL.

#### `services/db_manager/app.py`

db-manager: the only service allowed to touch PostgreSQL.

| Kind | Name | What it does |
| --- | --- | --- |
| route | `GET /ready` | Container healthcheck: only for the container itself, and it proves the database works. |

## db-manager package `dbmanager`

`services/db_manager/dbmanager/` - The access policy, validation, SQL building and the routes of the db-manager.

#### `services/db_manager/dbmanager/access_policy.py`

Who owns which data and who may do what. Pure data: no Flask, no SQL, no I/O.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `Table` | One table as the db-manager knows it: owner schema and the columns of each operation. |
| method | `Table.server()` | The service whose PostgreSQL server holds the table (its schema is `&lt;service>_data`). |
| method | `Table.filterable()` | Columns a caller may filter or order by (the encrypted ones never). |
| function | `_t(schema, writable, **kwargs)` | Shorthand to declare a Table with its column sets. |
| function | `role_for(caller)` | The PostgreSQL role a caller's statements run as. |
| function | `server_for(table)` | The service (and so the PostgreSQL server `db-&lt;service>`) that owns a table. |
| function | `authorize(caller, table, action)` | Abort with 403 unless `caller` may perform `action` on `table`. |
| function | `table_spec(table)` | The declaration of a table, or a 404 for an unknown table name. |

## init (first-start provisioning)

`init/` - One-shot job that generates secrets, keys and certificates.

#### `init/init.py`

First-start provisioning of secrets and TLS material.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `main()` | Run the whole provisioning: secrets, certificates and identity keys (idempotent). |

## init provisioning modules

`init/provisioning/` - One module per kind of material.

#### `init/provisioning/files.py`

Writing and serialising key material.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `write(path, data)` | Atomic write, world-readable: only the owning service mounts this directory. |
| function | `pem_private(key)` | A private key as unencrypted PKCS8 PEM bytes. |
| function | `pem_public(key)` | A public key as SubjectPublicKeyInfo PEM bytes. |

#### `init/provisioning/identity_keys.py`

Ed25519 identities: who may call whom, and who may sign or only verify user tokens.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_master_ed25519(name)` | Load (or create once) the Ed25519 private key kept in .master. |
| function | `provision_keys()` | Create the token key pair and the service keys; public keys go only to allowed callers. |

#### `init/provisioning/layout.py`

Who gets what: the directories, the services and the key/secret distribution rules.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `root()` | Where the per-service volumes are mounted: `/runtime/&lt;service>`, one volume each. |
| function | `master()` | Never mounted by any service: the CA key and the master copy of every private key. |

#### `init/provisioning/secrets_store.py`

Random secrets (database passwords, data-encryption key), one copy per allowed service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_generate_secret(name)` | A new random secret of the length the named secret needs. |
| function | `provision_secrets()` | Create every missing secret and copy it only to the services that need it. |

#### `init/provisioning/tls.py`

A private CA and one TLS certificate per service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_load_ca()` | The project certificate authority, created on the first run. |
| function | `_needs_certificate(service)` | True if the service has no certificate and key, or its certificate is close to expiry. |
| function | `provision_certificates()` | Issue a TLS certificate for every service that needs one. |

## Build and audit tools

`tools/` - Generators of the files CI checks for drift.

#### `tools/backlog_data.py`

The completed backlog as data: the single table both outputs are generated from.

#### `tools/build_backlog.py`

Build the completed project backlog from one data table.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `markdown()` | The backlog as the Markdown text of docs/backlog.md. |
| function | `workbook()` | The backlog as an Excel workbook (stories, criteria, dependencies). |
| function | `save_reproducible(book, path)` | Write the workbook (to a path or a binary file) with fixed timestamps, so the same data gives the same bytes with the same Python version. |
| function | `sheet_content(book)` | What a reader sees in a workbook: per sheet, the merged ranges, the column widths and, for every cell, its value, comment, font weight and fill colour. |
| function | `check()` | Compare the committed files with what the generator would write; 0 if they agree. |
| function | `main()` | Write docs/backlog.md and the spreadsheet (or only check them with --check). |

#### `tools/build_db_access.py`

Generate db/access/&lt;server>.sql (roles and grants of each PostgreSQL server) from the policy.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `rights(caller)` | Every right of a caller: generic operations and domain endpoints, per table. |
| function | `grants(caller, server)` | The GRANT statements of one service role on one server (only that server's tables). |
| function | `schema_of(server)` | The one schema of a server. |
| function | `build(server)` | The whole text of db/access/&lt;server>.sql. |

#### `tools/build_module_reference.py`

Generate docs/module-reference.md: every module, its purpose and each function, class and route.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `first_paragraph(text)` | The first paragraph of a docstring on one line. |
| function | `route_of(node)` | `GET /path` when the function is a Flask route, else None. |
| function | `signature(node)` | `name(arguments)` without annotations, to keep the table readable. |
| function | `python_rows(tree)` | (kind, name, description) of each top-level function and class and its methods. |
| function | `javascript_rows(text)` | (kind, name, description) of each top-level JS function, from the `//` comment above it. |
| function | `escape(text)` | Text safe inside a Markdown table cell (no stray HTML tag, no column break). |
| function | `module_section(path)` | The Markdown block of one module. |
| function | `modules_in(folder)` | The source modules directly in `folder` (no tests, caches or package markers). |
| function | `main()` | Write docs/module-reference.md. |

#### `tools/build_service_images.py`

Generate each microservice's Dockerfile and requirements.txt (one pair per service folder).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `dockerfile(folder, name, port)` | The Dockerfile of one service, from the shared template. |
| function | `requirements(name)` | The pinned dependencies of one service: the shared set, plus the database driver if needed. |
| function | `main()` | Write `Dockerfile` and `requirements.txt` into every services/&lt;folder>/. |

#### `tools/build_service_openapi.py`

Generate the OpenAPI file of each microservice from the gateway's one.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `references(node, found)` | Collect the names of every `#/components/...` object a piece of the spec points to. |
| function | `prune(spec)` | Keep only the components the paths use, directly or through other components. |
| function | `_refs_of(node)` | The component references (`$ref`) found anywhere inside a schema node. |
| function | `build(name, gateway)` | The OpenAPI document of one service. |
| function | `main()` | Write one `&lt;service>.yaml` per microservice next to the gateway's file. |

## Audit scripts

`tools/pentest/` - Re-runnable attack and consistency scripts (own stack).

#### `tools/pentest/blackbox_attacks.py`

Black-box attack run against the local stack (own system, authorised audit).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `check(name, ok, detail)` | Record and print one check. |
| function | `req(method, url, **kw)` | Send a request; a failed connection becomes a status -1 answer. |
| function | `b64(d)` | Base64url of a JSON object, without padding (to build tokens by hand). |
| function | `register()` | Register a throw-away player; returns (name, token, response). |

#### `tools/pentest/business_logic_abuse.py`

Business-logic and protocol abuse that a schema fuzzer cannot see.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `note(ok, what, detail)` | Record and print one check. |
| function | `new(prefix)` | A session logged in as a new throw-away player. |
| function | `raw(payload, expect)` | Send raw bytes over TLS and return what the gateway answers (no HTTP library in between). |

#### `tools/pentest/concurrency_races.py`

Concurrency checks: parallel encounters, edits, deletions and registrations must leave the data consistent (no lost XP, no duplicate account, no half-saved team).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `new()` | A session logged in as a new throw-away player. |
| function | `edit(i)` | One concurrent team edit. |
| function | `kill(i)` | One concurrent team delete. |
| function | `reg(i)` | One concurrent registration attempt. |

#### `tools/pentest/contract_audit.py`

Contract audit through the gateway: every endpoint answers with the right status, the right headers and a well-formed JSON body.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_deref(node)` | Follow a local `$ref` (for example a shared response) to the object it names. |
| function | `documented_schema(method, path, status)` | The response schema the OpenAPI file promises, or a reason why there is none. |
| function | `check_against_spec(label, method, path, status, body)` | The answer must match its documented schema (the OpenAPI file is the contract). |
| function | `fail(label, what)` | Record one contract violation. |
| function | `call(method, path, expect, label, token, **kw)` | One request; checks status and the headers every answer must carry. |
| function | `flat_keys(value)` | Every key of a nested JSON value. |
| function | `shape(label, body, spec)` | spec: key -> type or tuple of types; every key must be present with that type. |
| function | `timestamp(label, value)` | Record a violation unless the value is an ISO 8601 timestamp. |

#### `tools/pentest/dbmanager_fuzz.py`

White-box threat model: one service is compromised and speaks to the db-manager with its REAL key. Every request it can legitimately authenticate is mutated; the db-manager must answer with a 4xx JSON error, never a 5xx, and never cross the caller's table/action rights.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `token(caller)` | A fresh service token signed with the real key of `caller`. |
| function | `call(caller, method, path, label, **kw)` | One request to the db-manager as `caller`; the answer must be no 5xx, JSON and leak-free. |

#### `tools/pentest/gateway_fuzz.py`

Gateway fuzzer: about a thousand mutated requests (types, sizes, characters, methods). The answer must always be a JSON error in the uniform shape, never a 5xx or a leak.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `judge(r, label)` | Check one answer: no 5xx, JSON error shape, no internal detail. |

#### `tools/pentest/mtls_probe.py`

Checks mutual TLS between internal services; run it inside the gateway container.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `handshake(host, port, with_cert)` | Return True when the TLS handshake and a first read succeed. |
| function | `main()` | Probe every internal service and exit non-zero on the first wrong answer. |

#### `tools/pentest/policy_loader.py`

Loads the access policy without importing Flask-side modules' side effects.

## Browser client

`frontend/` - a static client with no business logic.

#### `frontend/api.js`

Talking to the API gateway: the one place that knows the base URL, the token and the timeouts.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `checkServerVersion(server)` | (no description) |
| function | `notify(message, kind = "error")` | The notice under the top bar: what just happened, as a success, a piece of information or an error. Errors are announced at once by screen readers, the rest when the reader is idle. |
| function | `status(message, error = true)` | Shorthand kept for the actions: an error by default, a success with `error = false`. |
| function | `api(path, { method = "GET", body, withHeaders = false } = {})` | One call to the gateway: JSON in and out, the token added, errors turned into an ApiError. |
| function | `explain(code, serverMessage, retryAfter)` | What a failed request means for the player and what to do about it. |
| function | `once(name, action, { manageButton = false } = {})` | Wrap an action so a second click while it runs is ignored (and the button is disabled). |
| function | `imageUrl(path)` | The address of a monster's artwork, served by the gateway. |

#### `frontend/app.js`

Minimal Monster Tamers client. No game logic here: every rule lives in the backend.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `fieldError(id, message)` | Show (or clear, with "") the message under one field of a form and mark the field for readers. |
| function | `setAuthMode(mode)` | Switch the sign-in form between logging in and creating an account. |
| function | `credentialProblems(username, password, register)` | The problems of the typed credentials, per field (empty when they can be sent). |
| function | `login(register = authMode === "register")` | Register or sign in, keep the token for this tab and show the player's data. |
| function | `createStarterTeam()` | A new account gets a team of its starter monsters, so it can play at once. The server checks the team like any other; if this fails the player builds one in the Teams tab, so the error is not shown. |
| function | `resetPlayerView()` | Forget everything of the player who was signed in: what the screens show, what was fetched and the screen that was open. Used when the player leaves (logout, expired login) and before another one signs in, so nobody ever sees the previous player's data, not even for a moment. |
| function | `logout()` | Revoke the token on the server and clear everything the page shows. |
| function | `onSessionEnded()` | A request answered 401 with a token: the login is over. Leave the game screens at once, so nobody keeps playing on a page that can no longer save anything. |
| function | `renderCatalogue()` | Draw the catalogue, only the monsters of the chosen element (a view filter, nothing is asked to the server). |
| function | `loadCatalogue()` | Fetch the public catalogue and draw it (works when signed out). The common monsters are the ones a new player may choose as the first. |
| function | `withData(option, data)` | Extra data for the drop-down menus (see select.js); a plain &lt;option> works without it. |
| function | `loadStatic()` | Fetch the encounter templates once: they do not change while playing. |
| function | `drawOpponent()` | Show the chosen opponent: what the encounter is and the wild monster's characteristics. |
| function | `loadProfile()` | Fetch and show the profile: level, experience and collection size. |
| function | `drawCollection()` | Draw the player's own monsters, each with its experience. |
| function | `loadCollection()` | Fetch and show the player's own monsters. |
| function | `drawTeams()` | Draw the team list and the team choice of the encounter console (keeping the chosen team). |
| function | `drawTeamSummary()` | Under the team choice of Play: who is in the chosen team, and a way to change it. |
| function | `useTeam(team)` | Pick a team for the next fight and go to Play. |
| function | `loadTeams()` | Fetch and show the teams with the names of their members. |
| function | `drawTeamPicker()` | Draw the member checkboxes and the count of the team being built. |
| function | `toggleTeamMember(id)` | Add a monster to the team being built, or take it out. |
| function | `openTeamForm(team = null)` | Open the team form, empty for a new team or filled with an existing one. |
| function | `closeTeamForm()` | Close the team form without saving. |
| function | `saveTeam()` | Create the team, or save the changes to the one being edited. |
| function | `checkTeam(team)` | Ask the server whether a team follows the game rules (US-16) and show the answer under it. |
| function | `deleteTeam(team)` | Delete a team: the first click asks for confirmation on the same button, the second deletes. |
| function | `refresh({ profile = false, collection = false, teams = false, history = false } = {})` | Reload only what an action can have changed (a request costs time, bandwidth and server work). |
| function | `loadPlayer()` | Load everything a signed-in player sees, in parallel. |
| function | `drawBattle()` | Show the open battle in place of the fight choice, or the choice when no battle is open. |
| function | `loadCurrentBattle()` | The player's open battle, if there is one (after a reload, or when another start was refused). |
| function | `startBattle()` | Open a battle with the chosen team and opponent. |
| function | `playBattleAction(action)` | Play one action (attack, capture or flee). The answer is the battle after it, and carries `result` when the action ended it. |
| function | `startEncounter()` | Ask the server to resolve an encounter, then show the battle report and refresh the progress. |

#### `frontend/battle.js`

The interactive battle: the wild monster and your team with their hit points, the three actions

| Kind | Name | What it does |
| --- | --- | --- |
| function | `describeTurn(entry, wildName)` | One turn of the log as a sentence a player can follow: what you did, then what the wild monster did. |
| function | `renderBattleLog(log, wildName)` | The log as a list, newest turn first. |
| function | `renderFighter({ name, level, hp, max_hp: maxHp }, kind)` | One fighter: name, level and a hit point bar. |
| function | `renderBattle(battle, onAction, busy = false)` | The battle panel: `onAction(action)` plays one move; `busy` greys the buttons while it runs. |

#### `frontend/history.js`

The encounter history panel: newest first, 5 or 10 per page, pages back and forth, safe across

| Kind | Name | What it does |
| --- | --- | --- |
| function | `drawHistoryPager(busyNow = false)` | Show where the list is and which way it can move. |
| function | `clearHistory()` | Empty the history list and forget its position. |
| function | `loadHistory(page = 0)` | Fetch one page of the history (0 is the newest) and show it in place of the current one. |
| function | `markHistoryStale()` | The history changed (an encounter ended): reload it now if it is on screen, else when it opens. |
| function | `setHistoryLimit(limit)` | Show 5 or 10 encounters per page, starting again from the newest. |
| function | `toggleHistoryDetail(entry, row, button)` | Open the full record of a past encounter under its row (fetched once), or hide it again. |

#### `frontend/monster_names.js`

Giving a monster of the collection a nickname (US-13): 1 to 30 characters, or none to go back to its name.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `nicknameEditor(entry)` | The "nickname" strip at the foot of a monster plate: a button that opens a small form. |

#### `frontend/profile_edit.js`

The profile screen (US-04, US-08): display name, avatar and faction of the player.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `drawAvatarPicker()` | The avatar picker: the player's initial, or the portrait of any monster of the catalogue. |
| function | `chooseAvatar(value)` | Pick an avatar in the form (it is saved with the rest of the form). |
| function | `resetProfileForm()` | Empty the form (nobody is signed in, or another player is about to be). |
| function | `drawProfileForm()` | Fill the form with what the server knows about the player. |
| function | `profileProblem(name)` | What is wrong with the form, as a sentence for the player (empty when it is fine). |
| function | `saveProfile()` | Send the form: an empty name or faction clears it. |

#### `frontend/select.js`

Drop-down menus. Every &lt;select> of the page stays in the DOM as the source of truth (its value,

| Kind | Name | What it does |
| --- | --- | --- |
| function | `enhanceSelect(select)` | Turn one &lt;select> into a button that opens a listbox; `redraw` follows later changes. |
| function | `enhanceSelects()` | Enhance every &lt;select> of the page (a browser without the needed APIs keeps the native ones). |

#### `frontend/session.js`

How long the login lasts and how long the server asks the player to wait.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `clockText(seconds)` | 125 seconds as "2:05". |
| function | `everySecond(step)` | Run `step` again in a second; the timer never keeps a test process alive. |
| function | `sessionSecondsLeft()` | Seconds left of the login (Infinity when the page does not know the end). |
| function | `tickSession()` | Draw the clock and the warning for the seconds left, and schedule the next tick. |
| function | `startSessionClock(seconds, endsAt = Date.now()` | Start counting a login that lasts `seconds` from now (or until `endsAt`, after a page reload). |
| function | `stopSessionClock()` | Forget the clock (logout, or a login that ended). |
| function | `resumeSessionClock()` | After a reload the token is still in the tab: pick the clock up where it was. |
| function | `cooldownRemaining()` | Seconds the server asked the player to wait (0 when nothing is pending). |
| function | `tickCooldown()` | Draw the wait banner and schedule the next tick. |
| function | `startCooldown(seconds, reason = "Too many requests in a short time.")` | The server said "wait `seconds`" (429 or 503 with Retry-After): count it down in a banner. |
| function | `loginRenewalDue(path)` | True when a request to `path` should wait for a renewal of the login first (under five minutes left). |
| function | `renewLoginIfDue(force = false)` | Swap the token for a new one (`POST /auth/refresh`) so an active player is never signed out; always with `force`. Requests that arrive during a renewal wait for the same one. A failure is left to the request that follows, which shows the usual "session ended" message if the login is really over. |

#### `frontend/social.js`

The friends screen: friend requests (US-26) and duels between friends (US-27).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `actionButton(label, action, primary = false)` | A button that runs `action` when clicked. |
| function | `duelTeamId()` | The team chosen for a duel (the same team list as Play, kept in step by drawTeams). |
| function | `loadSocial()` | Fetch the friends and the duels, and draw both (only when something changed, so a click is never lost to a redraw). |
| function | `resetSocial()` | Forget everything of the previous player: the lists, the typed username, the half-made removal. |
| function | `watchSocial()` | (no description) |
| function | `refreshSocialOnReturn()` | Back on the page (another window or browser tab was in front): read the lists at once. |
| function | `drawDuelTeams()` | The team choice of the duels, kept while the list is redrawn. |
| function | `socialRow(title, detail, ...buttons)` | One line of a list: a main text, what it means and the buttons. |
| function | `drawFriends()` | Friend requests received, friends and requests sent. |
| function | `friendProblem(username)` | What stops a request before it is sent (empty when it can go): the server checks the same things, but saying so here costs no request and names the cause. |
| function | `addFriend()` | Ask a player, by username, to be a friend. |
| function | `answerFriend(entry)` | Accept a request somebody sent. |
| function | `removeFriend(entry, message)` | Decline a request, cancel one, or remove a friend. |
| function | `confirmRemove(entry)` | Removing a friend asks once more, on the same button. |
| function | `challenge(entry)` | Challenge a friend with the team chosen above. |
| function | `answerDuel(duel, accept)` | Fight a challenge with the chosen team, or decline it (or cancel one the player sent). |
| function | `duelRow(duel)` | One line about a duel, from the point of view of the player. |
| function | `drawDuels()` | The duels of the player, newest first. |

#### `frontend/views.js`

Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `el(tag, className, text)` | Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML. |
| function | `showTab(tab)` | Show one screen of the game; the page CSS hides the sections of the others. |
| function | `showSections(signedIn)` | Show or hide the sections that need a signed-in player. |
| function | `setStatMaxima(monsters)` | Remember the catalogue's largest value of each characteristic. |
| function | `attackAtLevel(monster)` | The attack of a monster at its current level: what a level up changes. |
| function | `statBars(monster)` | One labelled bar per characteristic: easier to compare than a sentence. The attack of a monster of the collection is shown at its level (the catalogue value is the one of level 1). |
| function | `renderMonster(monster)` | A monster plate: portrait on an element-tinted ground, name, element, rarity and stat bars. A monster of the player's collection also shows its experience (it levels up by fighting). |
| function | `monsterXp(monster)` | The experience of a monster of the collection: a bar to its next level, filled by the fights it takes part in (the server says where the level starts and ends). |
| function | `avatarOf(monsterId)` | (no description) |
| function | `avatarMonsterId(avatar)` | (no description) |
| function | `renderProfile(profile)` | The trainer chip of the top bar: initial, name, level and the progress to the next level. |
| function | `renderTeam(team, collection, actions)` | A team with the names of its members (the collection is already on the page) and, when `actions` is given, its Edit and Delete buttons. Delete asks once more on the same button. |
| function | `renderTeamPicker(collection, chosen, max, onToggle)` | The members of a team being built: one checkbox per monster of the collection, at most `max`. |
| function | `renderOpponent(template)` | The chosen opponent: the template's story and difficulty, and the wild monster's plate. |
| function | `teamLine(team)` | Who fought: the team members as they were in the encounter (a snapshot, kept even if the team changed later). |
| function | `renderHistoryDetail(entry)` | The full record of a past encounter (US-24): team, opponent, how it went, experience and reward. |
| function | `renderHistoryEntry(entry, onDetails)` | One past encounter: number, outcome, opponent, when, team and reward; `onDetails` adds the button that opens its full record. |
| function | `xpLines(progress, team, gained)` | What the encounter gave: the player's XP, then one line for each monster of the team. |
| function | `rewardLine(outcome, details)` | One sentence that says whether the player got a monster and why (the server gives the reason in `reward_status`; a record saved before that field existed gets a plain sentence). |
| function | `verdictOf(outcome, resolution)` | The headline word of an outcome. |
| function | `whyLine(verdict, details, resolution)` | One sentence that says why it ended like this. |
| function | `renderResult(encounter)` | The report of one encounter, from a quick fight or a battle: who you met, what happened, the moves used, the experience of the player and of every monster, and the reward. |

## Other files

| File | What it is |
| --- | --- |
| `db/schema/<service>.sql` | Tables, constraints, the generated `level` column and the seed data of the PostgreSQL server of one service (auth, players, monsters, teams, encounters). |
| `db/access/<service>.sql` | Generated roles and grants of one server (`tools/build_db_access.py`): do not edit. |
| `db/load-schema.sh` | First start: loads the schema of the service named by `DB_OWNER`. |
| `db/provision-app.sh` | First start: creates the restricted application login and roles. |
| `db/start.sh` | Starts PostgreSQL with TLS and the project's `pg_hba.conf`. |
| `db/pg_hba.conf` | Accepts only verified-TLS connections from the application login. |
| `docker/gunicorn.conf.py` | The one server configuration every service image uses. |
| `docker-compose.yml` | The whole backend: services, networks, volumes, hardening. |
| `docker-compose.test.yml` | Test override: loopback ports and higher gateway rate limits. |
| `services/<name>/Dockerfile` | Generated per-service image (`tools/build_service_images.py`). |
| `frontend/nginx.conf` | Static file server of the browser client, with security headers. |
| `docs/openapi/*.yaml` | The API contract: `gateway.yaml` by hand, the other files generated. |
| `docs/postman/*.json` | Generated Newman collections (`tests/api/build_collections.py`). |
