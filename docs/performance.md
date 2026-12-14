# Performance test (Locust, gateway only)

Scenario (`tests/locust/locustfile.py`): every virtual user registers, reads its collection, creates a
team, starts encounters and reads its history and the catalogue, with a 1-3 s think time. It covers the
core loop *prepare -> encounter -> result -> progress* through the API gateway only.

```bash
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait
locust -f tests/locust/locustfile.py --host https://localhost:8443 --headless -u 50 -r 10 -t 40s
```

## Measured results (single 4-core machine, all containers on it)

The 100-user row was measured on the final stack (Redis, two db-manager replicas, mutual TLS, single-use service
tokens) with the gateway's per-IP limits raised, because all users share one address; the 10 and 50 rows are older.

| Users | Requests | Failures | Median | p95 | p99 | Requests/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 226 | 0 | 17 ms | 45 ms | 990 ms | 5.8 |
| 50 | 1077 | 0 | 16 ms | 110 ms | 800 ms | 27.6 |
| 100 | 2547 | 0 | 16 ms | 220 ms | 850 ms | 56.6 |

Per route at 100 users: reads 5-15 ms median, `POST /encounters` 40 ms median (72 ms p95), `POST /teams`
24 ms. The long tail is registration only: scrypt is slow and memory-hard on purpose, and hashes
take turns (see below). Peak memory under load: auth 111 MiB, every other container below 95 MiB
(limit 256 MiB).

## Complexity and cost suites

* `tests/performance/test_complexity.py` (no Docker): the per-operation cost of the hot paths does
  not grow with the data - rate limiter and revocation lookups O(1), catalogue loaded once and
  indexed by id, team listing with ONE member query whatever the number of teams, one query for a
  team and its members, validation and reward choice linear at most.
* `tests/integration/test_query_plans_live.py`: every hot SQL statement (login, profile, collection,
  teams, members, history keyset page and detail, revocation list and purge, team limit trigger)
  can use an index; with sequential scans disabled none of them falls back to a `Seq Scan`.
* `tests/integration/test_request_cost_live.py`: database calls per API request, counted from the
  db-manager access log through the request id (`GET /players/me` 2, `GET /teams` 2, a team 1,
  `GET /history` 1, `GET /monsters` 0, `POST /teams` 2, `POST /encounters` 5, the faction read of US-08 included) and a p95 latency
  budget of 250 ms for the common reads.

## What the load test found

* Workers serve 4 requests at once (gthread), which halved the encounter latency; the db-manager
  keeps one PostgreSQL connection per thread open (the pool used to close connections above 1).
* With threads, parallel scrypt hashes (32 MiB each) got the auth workers killed for lack of memory
  (workers were "sent SIGKILL" during registration bursts). Fixed: hashes take turns per worker
  (`services/auth/password_hashing.py`), the rest of the auth service keeps flowing.
* A team and its members are read with one JOIN instead of two queries (one fewer call per
  encounter); the catalogue cache lasts 5 minutes (it is seed data).
* An oversized body (413) left its unread bytes on the keep-alive connection and broke the next
  request of the same client; the 413 now drains the body first.

* After a start, the first parallel requests got `503 revocation state unavailable` while one thread
  was still loading the revocation list. Fixed: requests wait for the first load; a failed first load
  is retried within a second (unit tests `test_requests_arriving_during_the_first_revocation_load...`).

## Limits and next step

The gateway is one process with several threads (its rate-limit counters are exact only that way).
To scale it out, the counters would move to a shared store such as Redis.
