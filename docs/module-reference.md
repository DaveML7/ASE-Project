# Module reference

Every module of the project with its purpose and each function, class, method and route. Generated from the docstrings by `tools/build_module_reference.py`: do not edit by hand.
A route is shown as `METHOD /path`. Names starting with `_` are internal to their module.

## Shared library `ase_common`

`common/ase_common/` - Code every service needs, installed as a package into each image. Each module has one job: configuration, secrets, tokens, errors, caching, resilience, the db-manager client.

#### `common/ase_common/__init__.py`

Shared library of the Monster Tamers microservices.

#### `common/ase_common/api_responses.py`

One shape for every error response: {"error": &lt;reason phrase>, "message": ...}.

| Kind | Name | What it does |
| --- | --- | --- |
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
| method | `DB.record_encounter(encounter, reward_monster_id, battle)` | Save an encounter and apply its result to the player in one transaction. |
| method | `DB.open_battle(battle)` | Open an interactive battle (409 if the player already has one open). |
| method | `DB.advance_battle(battle_id, player_id, turn, state)` | Save the state after an action, if the battle is still at `turn` (else a 409). |
| method | `DB.settle_duel(duel_id, actor_id, status, winner_id, details)` | Resolve or decline a pending duel (a duel that is not pending is a 409). |
| method | `DB.train_monster(player_id, player_monster_id)` | Spend one of the player's training points to raise a monster by one level. |
| method | `DB.friendships_of(player_id)` | A player's friendships (pending and accepted) with the other player's name and level. |
| method | `DB.batch(operations)` | Run several operations in a single database transaction. |

#### `common/ase_common/error_handlers.py`

Error handlers: every failure leaves a service as the same JSON shape.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_drain_request_body(limit)` | Read and discard what is left of the request body (up to `limit` bytes). |
| function | `register_error_handlers(app)` | Make every failure leave the app as `{"error", "message"}` JSON with the right status. |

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

#### `common/ase_common/monster_serializer.py`

Single definition of how a monster is exposed by every service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `monster_public(monster)` | Catalogue monster as seen by clients (and stored in encounter snapshots). |
| function | `collection_entry(owned, monster)` | A monster owned by a player: catalogue data plus the player's own fields. |

#### `common/ase_common/rate_limiter.py`

Sliding-window rate limiter (in memory, no dependency).

| Kind | Name | What it does |
| --- | --- | --- |
| class | `RateLimiter` | Sliding-window counter per key, in memory and bounded. |
| method | `RateLimiter.__init__(clock)` | Create an empty limiter. |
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
| function | `require_string(value, field, min_length, max_length)` | A string field of bounded length, or a 400 naming the field. |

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
| function | `guarded_request(session, target, method, url, timeout, **kwargs)` | One outgoing call: circuit breaker, timeouts and failure accounting in one place. |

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
| function | `service_token(audience)` | Short-lived token proving which service is calling `audience`. |
| function | `require_service(*allowed_callers)` | Accept only the listed services, proven by a signature checked against the caller's PUBLIC key. The init job only hands out the public keys of allowed callers, so an unlisted service fails even if the code were changed. |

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
| function | `issue_token(player_id, username)` | Sign a user token (EdDSA, with iss, aud, jti, iat and exp) for a player. |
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
| function | `add_cors_headers(response)` | The frontend runs outside Docker, so it needs CORS on the gateway. |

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
| route | `POST /auth/register` | POST /auth/register: validate the credentials and create the account. |
| function | `_oauth_error(status, code, message)` | An error of the token endpoint: the RFC 6749 (section 5.2) code in `error`, the explanation in `message` and, for OAuth2 clients, also in `error_description`. |
| route | `POST /auth/login` | POST /auth/login: the OAuth2 token endpoint (resource owner password credentials grant). |
| route | `GET /auth/me` | GET /auth/me: who the presented token belongs to. |
| route | `POST /auth/logout` | Revoke the presented token: it stops working at the gateway immediately. |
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

players: profile, saved progress, the personal collection, the starter choice, monster training and friends (US-03, US-06, US-07, US-09, US-13, US-26).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_training_points(player, owned)` | Unspent training points: one per player level above 1, one spent per monster level above 1 (the db-manager applies the same rule when it trains a monster, under a lock). |
| function | `_profile_view(player)` | The profile as every route returns it: identity, appearance, progress and training points. |
| function | `_collection(player_id)` | Player monsters joined with the (cached) catalogue. |
| route | `POST /internal/players` | POST /internal/players (auth only): create the player and the starter monsters. |
| route | `GET /internal/starter-candidates` | GET /internal/starter-candidates (auth only): the monsters a new player may pick first. |
| route | `GET /internal/players/<player_id>/monsters` | GET /internal/players/&lt;id>/monsters: a collection read by another service (owner token). |
| route | `GET /players/me` | GET /players/me: profile and progress of the caller. |
| route | `PATCH /players/me` | PATCH /players/me: change the avatar and the faction. |
| route | `GET /players/me/monsters` | GET /players/me/monsters: the caller's collection with each monster's characteristics. |
| route | `PATCH /players/me/monsters/<id:monster_id>` | PATCH /players/me/monsters/&lt;id>: give one of the caller's monsters a nickname (US-13). |
| route | `POST /players/me/monsters/<id:monster_id>/train` | POST /players/me/monsters/&lt;id>/train: spend a training point to raise the monster's level. |
| route | `GET /players/me/friends` | GET /players/me/friends: friends, requests I sent and requests I received (US-26). |
| route | `GET /internal/players/<player_id>/friends` | GET /internal/players/&lt;id>/friends: the accepted friends, read by the encounters service (owner token: a service cannot read anyone else's friends). |
| route | `POST /players/me/friends` | POST /players/me/friends: ask a player, by username, to be a friend. If that player already asked me, the two requests meet and we are friends at once. |
| route | `POST /players/me/friends/<id:friendship_id>/accept` | POST /players/me/friends/&lt;id>/accept: accept a request somebody sent me. |
| route | `DELETE /players/me/friends/<id:friendship_id>` | DELETE /players/me/friends/&lt;id>: remove a friend, decline a request or cancel mine. |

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

## monsters

`services/monsters/` - The public catalogue and the generated artwork.

#### `services/monsters/app.py`

monsters: the public catalogue and generated artwork (US-10, US-11).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_find(monster_id)` | Look a monster up in the cached catalogue index (O(1), no database round trip). |
| route | `GET /monsters` | The catalogue, at most `limit` monsters (cached and revalidated with an ETag). |
| route | `GET /monsters/<id:monster_id>` | One monster's public characteristics. |
| route | `GET /monsters/<id:monster_id>/image` | Every monster needs an image: a deterministic SVG keeps the repo asset-free. |

## teams

`services/teams/` - Team rules, team storage and the team endpoints.

#### `services/teams/app.py`

teams: create, modify and validate teams (US-14, US-15, US-16). Routes only: the data access is in `team_store` and the rules in `team_rules`.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_checked_members(body)` | (member_ids, None) for a valid team of the caller, else (None, error response). |
| route | `GET /teams` | GET /teams: the caller's teams with their members. |
| route | `POST /teams` | POST /teams: create a team from monsters the caller owns. |
| route | `GET /teams/<id:team_id>` | GET /teams/&lt;id>: one of the caller's teams. |
| route | `PUT /teams/<id:team_id>` | PUT /teams/&lt;id>: rename a team and replace its members. |
| route | `DELETE /teams/<id:team_id>` | DELETE /teams/&lt;id>: remove a team. |
| route | `POST /teams/<id:team_id>/validate` | POST /teams/&lt;id>/validate: check a stored team against the game rules. |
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
| function | `_public(encounter)` | The fields of an encounter a client may see. |
| function | `_team_and_template()` | Read `team_id` and `template_id` from the body and load both: `((team, template, wild), None)`, or `((None, None, None), failure)` with an error answer ready to send. |
| route | `GET /encounters` | The encounter templates, each with its wild monster. |
| function | `_resolve(team, template, wild)` | One attempt at resolving and saving the encounter (see `resolve_and_save`). |
| route | `POST /encounters` | POST /encounters: resolve an encounter for one of the caller's teams and save the result. |
| route | `GET /encounters/<id:encounter_id>` | GET /encounters/&lt;id>: one of the player's own encounters, with its full snapshot. |
| route | `POST /encounters/battles` | POST /encounters/battles: open a battle with one of the caller's teams. |
| route | `GET /encounters/battles/current` | GET /encounters/battles/current: the caller's open battle, if there is one. |
| route | `GET /encounters/battles/<id:battle_id>` | GET /encounters/battles/&lt;id>: one of the caller's battles. |
| route | `POST /encounters/battles/<id:battle_id>/actions` | POST /encounters/battles/&lt;id>/actions: attack, capture or flee. |
| route | `POST /encounters/duels` | POST /encounters/duels: challenge a friend with one of the caller's teams (US-27). |
| route | `GET /encounters/duels` | GET /encounters/duels: the challenges the caller sent and received, newest first. |
| function | `_my_duel(duel_id)` | `(row, None)` if the caller is one of the two players of the duel, else a 404. |
| route | `GET /encounters/duels/<id:duel_id>` | GET /encounters/duels/&lt;id>: a duel the caller takes part in. |
| route | `POST /encounters/duels/<id:duel_id>/accept` | POST /encounters/duels/&lt;id>/accept: fight a challenge with one of the caller's teams. |
| route | `POST /encounters/duels/<id:duel_id>/decline` | POST /encounters/duels/&lt;id>/decline: refuse a challenge, or cancel one the caller sent. |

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
| function | `member_snapshot(members)` | The members of a team as stored with a result: the fields a fight uses, nothing else. |
| function | `load_team(call_service, token, player_id, team_id)` | The caller's team (read from the teams service with the caller's own token). |
| function | `load_template(db, template_id)` | `(template, wild monster)` of an encounter template. |
| function | `load_members(call_service, token, player_id, team)` | `(collection, members)`: the player's whole collection and the team's monsters in slot order. A team with a monster the player no longer owns is refused (422). |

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
| function | `team_power(members)` | Attack scaled by level; every member counts. |
| function | `toughness(wild)` | How hard the wild monster is to beat before the difficulty is applied. |
| function | `element_advantage(members, wild_element)` | Share of the team that is strong against the wild element (0.0 .. 1.0). |
| function | `resolve(members, wild, difficulty, rng)` | Compare team power against a difficulty-scaled threshold. |
| function | `pick_reward(catalogue, rng, chance)` | Rarity-weighted reward, granted with probability `chance`. |

## history

`services/history/` - The read-only view of past encounters.

#### `services/history/app.py`

history: read-only view of a player's past encounters (US-23, US-24).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_object(value)` | The value if it is a dict, else an empty dict. |
| function | `_text(value)` | The value if it is a string, else None. |
| function | `_public(encounter, details)` | The list view of an encounter: ids, outcome and a short summary of its snapshot. |
| function | `_cursor(value)` | The `before` query parameter as an encounter id, or None if it cannot be one. |
| route | `GET /history` | GET /history: the player's encounters, newest first, paged by a `Link: rel="next"` header. |
| route | `GET /history/<id:encounter_id>` | GET /history/&lt;id>: one encounter of the player with its full snapshot. |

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

#### `services/db_manager/dbmanager/auth_routes.py`

Routes reserved for the auth service: housekeeping of the logged-out token list.

| Kind | Name | What it does |
| --- | --- | --- |
| route | `DELETE /db/revoked_tokens/expired` | DELETE /db/revoked_tokens/expired: remove the revocations whose token has expired. |

#### `services/db_manager/dbmanager/batch_routes.py`

The transactional batch endpoint: several generic operations, validated and authorised first, executed afterwards in a single database transaction (so all on the same server: a batch that spans two services' data would need the two-phase commit and is refused).

| Kind | Name | What it does |
| --- | --- | --- |
| route | `POST /db/batch` | Up to 50 operations in ONE transaction: validated and authorised first, run second. |
| function | `_arguments(name, table, operation)` | The validated arguments a batch operation passes to its repository handler. |

#### `services/db_manager/dbmanager/battle_operations.py`

Interactive battles (US-21, US-22): open one, save an action, close it with its result.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `open_battle(cursor, values)` | Open a battle for a player (an abandoned old one is closed first). |
| function | `advance_battle(cursor, battle_id, player_id, turn, state)` | Save the state after an action, if the battle is open and still at `turn`. |
| function | `close_battle(cursor, battle_id, player_id, turn, state, encounter_id)` | Finish a battle with its final state and the encounter that holds the result. |
| function | `_update_open_battle(cursor, extra_set, values, battle_id, player_id, turn)` | Compare and set: move an open battle of `player_id` from `turn` to the next one, with the new state and the `extra_set` assignments (fixed SQL text, never user input). A battle that is no longer open or has moved on is a 409. |

#### `services/db_manager/dbmanager/column_encryption.py`

Transparent encryption of sensitive columns (the key is read once, at start-up).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `protect(table, values)` | Encrypt the sensitive columns of a row about to be written. |
| function | `reveal(table, row)` | Decrypt the sensitive columns of a row read from the database. |

#### `services/db_manager/dbmanager/connections.py`

Connections: one thread-safe pool per PostgreSQL server, and one transaction per request run as the caller's role.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `get_pool(server)` | The connection pool of one server (created on first use, TLS verified). |
| function | `act_as(cursor, service)` | Run the rest of the transaction with the privileges of `service`'s own role. |
| function | `checkout(server)` | A pooled connection of one server, returned to the pool afterwards (the caller owns the transaction: used by the two-phase commit and by the recovery of in-doubt transactions). |
| function | `transaction(caller, server)` | A transaction on `server` whose statements run with the privileges of `caller`'s role. |

#### `services/db_manager/dbmanager/duel_operations.py`

Friendly duels (US-27): settle a pending challenge, once, by one of its two players.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `settle_duel(cursor, duel_id, actor_id, status, winner_id, details)` | Move a pending duel to `resolved` (only the challenged player settles it that way) or `declined` (either player: declining or cancelling). A duel that is not pending is a 409. |

#### `services/db_manager/dbmanager/encounter_history.py`

The read model of the history: a page of one player's encounters, in one query.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `encounter_history(cursor, player_id, before, limit)` | A page of a player's encounters, newest first, after the cursor `before`. |

#### `services/db_manager/dbmanager/encounter_results.py`

Saving the result of an encounter: the one place where an encounter touches a player's data.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_apply_to_player(connection, values, reward_monster_id, xp)` | Phase 1 work: the reward and the experience, as the players role, in the open transaction. |
| function | `record_encounter(values, reward_monster_id, battle)` | Save an encounter and apply its consequences to the player; return both rows. |

#### `services/db_manager/dbmanager/encounter_routes.py`

Routes about encounters that need more than a generic statement, for the encounters service: saving a result, opening and advancing a battle, settling a duel; and, for the history service, reading a page of the history.

| Kind | Name | What it does |
| --- | --- | --- |
| route | `GET /db/encounters/history` | GET /db/encounters/history: a page of one player's encounters, newest first. |
| route | `POST /db/encounters/resolution` | POST /db/encounters/resolution: save an encounter and apply its result to the player. |
| function | `_battle_ref(battle)` | `{"id", "turn", "state"}` of a battle, checked. |
| route | `POST /db/battles/open` | POST /db/battles/open: open a battle for a player (409 if one is already open). |
| route | `POST /db/battles/<battle_id>/advance` | POST /db/battles/&lt;id>/advance: save the state after an action (409 if the turn moved on). |
| route | `POST /db/duels/<duel_id>/settle` | POST /db/duels/&lt;id>/settle: resolve or decline a pending duel, once. |

#### `services/db_manager/dbmanager/error_handlers.py`

Database and encryption failures, translated to the same JSON errors as everywhere else.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `register_database_errors(app)` | Map database and encryption failures to 400, 403, 409, 503 or 500 JSON answers. |

#### `services/db_manager/dbmanager/field_cipher.py`

Transparent column encryption for the db-manager (AES-256-GCM).

| Kind | Name | What it does |
| --- | --- | --- |
| class | `CryptoError` | Encryption key invalid or ciphertext failed authentication. |
| class | `FieldCipher` | AES-256-GCM encryption of single column values. |
| method | `FieldCipher.__init__(key)` | Create the cipher. |
| method | `FieldCipher.from_base64(encoded)` | Build a cipher from a base64-encoded 32-byte key. |
| method | `FieldCipher.encrypt(plaintext, context)` | Encrypt a value for storage. |
| method | `FieldCipher.decrypt(token, context)` | Decrypt a stored value. |

#### `services/db_manager/dbmanager/friend_operations.py`

Friends (US-26): the list of a player's friendships with the other player's name, in ONE query.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `friends_of(cursor, player_id)` | Every friendship of a player (pending or accepted), oldest first. |

#### `services/db_manager/dbmanager/in_doubt_recovery.py`

Finishing the two-phase commits that a crash interrupted (see `encounter_results.py`).

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_decided(resolution_id)` | True if the encounter row of that transaction exists, i.e. the decision was 'commit'. |
| function | `resolve_in_doubt(min_age)` | Commit or roll back every old enough prepared transaction; return how many were handled. |
| function | `_loop()` | Resolve in-doubt transactions for ever, every `INTERVAL` seconds. |
| function | `start_recovery()` | Start the background thread (one per worker; resolving twice is harmless). |

#### `services/db_manager/dbmanager/monster_training.py`

Training a monster (US-13): spend a training point to raise its level by one.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `training_points(cursor, player_id)` | The unspent points of a player (None if the player does not exist); the caller holds the lock. |
| function | `train_monster(cursor, player_id, player_monster_id)` | Raise the level of one of the player's monsters by one, if a point is left. |

#### `services/db_manager/dbmanager/player_routes.py`

Routes reserved for the players service that need more than one generic statement: training a monster (US-13) and reading a player's friendships with the other players' names (US-26).

| Kind | Name | What it does |
| --- | --- | --- |
| route | `POST /db/player_monsters/<monster_id>/train` | POST /db/player_monsters/&lt;id>/train: spend a training point of the owner on the monster. |
| route | `GET /db/players/<player_id>/friends` | GET /db/players/&lt;id>/friends: the player's friendships, with the other player's name. |

#### `services/db_manager/dbmanager/references.py`

Referential integrity across servers.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `exists(table, row_id)` | True if the row exists, looked up on the server that owns `table`. |
| function | `check_references(table, values)` | Abort with 409 if a column of `values` points to a row that does not exist. |
| function | `owns_all(player_id, player_monster_ids)` | True if every id is a monster of `player_id` (read on the players' server as teams). |

#### `services/db_manager/dbmanager/repository.py`

Runs the built SQL on a cursor and applies encryption. One small function per operation.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_value(value)` | A value ready for a query parameter (dicts and lists become JSON). |
| function | `insert(cursor, table, values)` | INSERT one row (sensitive columns encrypted) and return it as stored. |
| function | `select(cursor, table, query)` | SELECT the rows matching a parsed query, sensitive columns decrypted. |
| function | `count(cursor, table, filters)` | Number of rows matching the filters. |
| function | `select_one(cursor, table, row_id)` | One row by id, or None. |
| function | `update(cursor, table, row_id, values)` | UPDATE one row by id and return it, or None if it does not exist. |
| function | `increment(cursor, table, row_id, column, by)` | Atomically add `by` to a numeric column; the allowed columns, or None if no such row. |
| function | `delete(cursor, table, row_id)` | DELETE one row by id; True if it existed. |

#### `services/db_manager/dbmanager/revocation_cleanup.py`

Housekeeping of the logged-out token list, run in the caller's transaction.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `purge_expired_revocations(cursor)` | Delete revoked-token entries whose token has expired anyway (they can never be presented again), so the table does not grow for ever. Returns how many were removed. |

#### `services/db_manager/dbmanager/sql_builder.py`

Builds the SQL text. Pure functions: (sql, parameters) in, nothing executed here.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `table_ref(table)` | The schema-qualified identifier of a table (unknown names are refused). |
| function | `_columns(columns)` | A comma-separated list of quoted column identifiers. |
| function | `_where(filters)` | The WHERE clause and its parameters for a list of filters. |
| function | `insert(table, columns)` | INSERT ... RETURNING * for the given columns. |
| function | `select(table, query)` | SELECT with filters, ordering and LIMIT; returns (statement, parameters). |
| function | `count(table, filters)` | SELECT count(*) with filters; returns (statement, parameters). |
| function | `select_one(table)` | SELECT one row by id. |
| function | `update(table, columns)` | UPDATE the given columns of one row by id, RETURNING *. |
| function | `increment(table, column, returned)` | UPDATE col = col + %s for one row by id, RETURNING the allowed columns. |
| function | `delete(table)` | DELETE one row by id. |

#### `services/db_manager/dbmanager/table_routes.py`

Generic table routes of the db-manager: select, count, insert, update, delete.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `db_endpoint(action)` | Only known services, and only for the table/operation their role allows. |
| route | `GET /db/<table>` | GET /db/&lt;table>: rows matching the filters in the query string. |
| route | `GET /db/<table>/count` | GET /db/&lt;table>/count: number of matching rows. |
| route | `GET /db/<table>/<row_id>` | GET /db/&lt;table>/&lt;id>: one row, or 404. |
| route | `POST /db/<table>` | POST /db/&lt;table>: insert one row. |
| route | `PATCH /db/<table>/<row_id>` | PATCH /db/&lt;table>/&lt;id>: change the updatable columns of one row. |
| route | `DELETE /db/<table>/<row_id>` | DELETE /db/&lt;table>/&lt;id>: remove one row, or 404. |

#### `services/db_manager/dbmanager/team_operations.py`

Team operations that are more than one generic statement, each run inside the caller's transaction: create a team with its members, replace its members, read a team with its members.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_set_members(cursor, team, members, name, owns_all)` | Rename `team` and replace its members, after checking that the team's owner owns every monster. The caller holds the row lock of the team. |
| function | `replace_team_slots(cursor, team_id, members, name, owns_all)` | Rename a team and replace its members in ONE transaction (the row lock serialises concurrent edits). |
| function | `create_team(cursor, player_id, name, members, owns_all)` | Create a team and its members in ONE transaction: either all of it exists or none of it does (no half-created team, whatever fails or is lost). The per-player limit is enforced by a database trigger, so concurrent requests cannot exceed it. |
| function | `team_with_members(cursor, team_id)` | A team row plus its `member_ids` in slot order, in ONE query; None if it does not exist. |

#### `services/db_manager/dbmanager/team_routes.py`

Routes of the teams service that need one transaction: create a team, replace its members, read a team with its members. Reserved for the teams service.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `_team_members(body)` | The `member_ids` of a team request: 1-3 distinct, valid player-monster ids. |
| route | `GET /db/teams/<team_id>/with-slots` | GET /db/teams/&lt;id>/with-slots: one team and its members in a single query. |
| route | `PUT /db/teams/<team_id>/slots` | PUT /db/teams/&lt;id>/slots: rename a team and replace its members in one transaction. |
| route | `POST /db/teams/with-slots` | POST /db/teams/with-slots: create a team and its members in one transaction. |

#### `services/db_manager/dbmanager/validation.py`

Checks on everything a caller sends before any SQL is built. Pure: no database access.

| Kind | Name | What it does |
| --- | --- | --- |
| class | `Filter` | One parsed condition: operator, column and value. |
| class | `Query` | A parsed select: filters, ordering and limit. |
| function | `require_object(value, field)` | Abort with 400 unless `value` is a JSON object. |
| function | `row_id(table, value)` | A valid row id (a UUID for players, a positive 63-bit integer elsewhere), or a 400. |
| function | `check_columns(table_name, columns, allowed)` | Abort with 400 if any column is not in the allowed set. |
| function | `write_values(table_name, spec, values, allowed)` | The values of an insert or update after checking columns, types and sizes. |
| function | `_filter(table_name, spec, key, value)` | One filter from a `&lt;op>.&lt;column>=value` query parameter. |
| function | `parse_filters(table_name, spec, params)` | All the filters of a query string, checked against the table's filterable columns. |
| function | `parse_query(table_name, spec, params)` | A full query (filters, order_by, limit) from the query string; limit is capped. |
| function | `increment_args(table_name, spec, column, by)` | The (column, amount) of an increment after checking the column and the size of the amount. |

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

#### `tools/pentest/policy_loader.py`

Loads the access policy without importing Flask-side modules' side effects.

## Browser client

`frontend/` - a static client with no business logic.

#### `frontend/api.js`

Talking to the API gateway: the one place that knows the base URL, the token and the timeouts.

| Kind | Name | What it does |
| --- | --- | --- |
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
| function | `logout()` | Revoke the token on the server and clear everything the page shows. |
| function | `renderCatalogue()` | Draw the catalogue, only the monsters of the chosen element (a view filter, nothing is asked to the server). |
| function | `loadCatalogue()` | Fetch the public catalogue and draw it (works when signed out). The common monsters are the ones a new player may choose as the first. |
| function | `loadStatic()` | Fetch the encounter templates once: they do not change while playing. |
| function | `drawOpponent()` | Show the chosen opponent: what the encounter is and the wild monster's characteristics. |
| function | `loadProfile()` | Fetch and show the profile: level, experience, collection size, training points. |
| function | `drawCollection()` | Draw the player's own monsters, each with its training action. |
| function | `loadCollection()` | Fetch and show the player's own monsters. |
| function | `drawTeams()` | Draw the team list and the team choice of the encounter console (keeping the chosen team). |
| function | `loadTeams()` | Fetch and show the teams with the names of their members. |
| function | `drawTeamPicker()` | Draw the member checkboxes and the count of the team being built. |
| function | `toggleTeamMember(id)` | Add a monster to the team being built, or take it out. |
| function | `openTeamForm(team = null)` | Open the team form, empty for a new team or filled with an existing one. |
| function | `closeTeamForm()` | Close the team form without saving. |
| function | `saveTeam()` | Create the team, or save the changes to the one being edited. |
| function | `checkTeam(team)` | Ask the server whether a team follows the game rules (US-16) and show the answer under it. |
| function | `deleteTeam(team)` | Delete a team: the first click asks for confirmation on the same button, the second deletes. |
| function | `trainMonster(monster, button)` | ---- training: spend a training point to raise one monster by a level |
| function | `refresh({ profile = false, collection = false, teams = false, history = false } = {})` | Reload only what an action can have changed (a request costs time, bandwidth and server work). |
| function | `loadPlayer()` | Load everything a signed-in player sees, in parallel. |
| function | `startEncounter()` | Ask the server to resolve an encounter, then show the battle report and refresh the progress. |

#### `frontend/history.js`

The encounter history panel: newest first, 5 or 10 per page, pages back and forth, safe across

| Kind | Name | What it does |
| --- | --- | --- |
| function | `drawHistoryPager(busyNow = false)` | Show where the list is and which way it can move. |
| function | `clearHistory()` | Empty the history list and forget its position. |
| function | `loadHistory(page = 0)` | Fetch one page of the history (0 is the newest) and show it in place of the current one. |
| function | `setHistoryLimit(limit)` | Show 5 or 10 encounters per page, starting again from the newest. |
| function | `toggleHistoryDetail(entry, row, button)` | Open the full record of a past encounter under its row (fetched once), or hide it again. |

#### `frontend/views.js`

Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML.

| Kind | Name | What it does |
| --- | --- | --- |
| function | `el(tag, className, text)` | Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML. |
| function | `showSections(signedIn)` | Show or hide the sections that need a signed-in player. |
| function | `setStatMaxima(monsters)` | Remember the catalogue's largest value of each characteristic. |
| function | `statBars(monster)` | One labelled bar per characteristic: easier to compare than a sentence. |
| function | `renderMonster(monster, train)` | A monster plate: portrait on an element-tinted ground, name, element, rarity and stat bars. In the player's collection `train` adds the training action (`points` left to spend). |
| function | `trainButton(monster, { points, onTrain })` | "Train" raises a monster by one level and spends a training point: without points it says how to earn one instead of just greying out. |
| function | `renderProfile(profile)` | The player's card: name, level, progress to the next level and unspent training points. |
| function | `renderTeam(team, collection, actions)` | A team with the names of its members (the collection is already on the page) and, when `actions` is given, its Edit and Delete buttons. Delete asks once more on the same button. |
| function | `renderTeamPicker(collection, chosen, max, onToggle)` | The members of a team being built: one checkbox per monster of the collection, at most `max`. |
| function | `renderOpponent(template)` | The chosen opponent: the template's story and difficulty, and the wild monster's plate. |
| function | `teamLine(team)` | Who fought: the team members as they were in the encounter (a snapshot, kept even if the team changed later). |
| function | `renderHistoryDetail(entry)` | The full record of a past encounter (US-24): team, opponent, figures, experience and reward. |
| function | `renderHistoryEntry(entry, onDetails)` | One past encounter: number, outcome, opponent, when, team and reward; `onDetails` adds the button that opens its full record. |
| function | `renderResult(encounter)` | The battle report: your team's score against what the wild monster demands. |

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
