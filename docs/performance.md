# Performance test (Locust, gateway only)

Scenario (`tests/locust/locustfile.py`): every virtual user registers, reads its collection, creates a
team, starts encounters and reads its history and the catalogue, with a 1-3 s think time. It covers the
core loop *prepare -> encounter -> result -> progress* through the API gateway only.

```bash
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait
locust -f tests/locust/locustfile.py --host https://localhost:8443 --headless -u 50 -r 10 -t 40s
```

## Measured results (single machine, all containers on it, first run right after the start)

| Users | Requests | Failures | Median | p95 | p99 | Requests/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 228 | 0 | 21 ms | 310 ms | 560 ms | 5.8 |
| 50 | 1045 | 0 | 18 ms | 90 ms | 630 ms | 26.8 |
| 100 | 2043 | 0 | 22 ms | 150 ms | 650 ms | 52.3 |

Reading: throughput grows linearly with the users, the median stays near 20 ms and there are no
failures up to 100 users. The long tail (p99 about 600 ms) is registration: scrypt password hashing is
slow on purpose. Memory of every container stays flat during the runs (`docker stats`), and the
rate limits (login, registration, encounters) answer 429 instead of overloading the services.

## What the load test found

* After a start, the first parallel requests got `503 revocation state unavailable` while one thread
  was still loading the revocation list. Fixed: requests wait for the first load; a failed first load
  is retried within a second (unit tests `test_requests_arriving_during_the_first_revocation_load...`).

## Limits and next step

The gateway is one process with several threads (its rate-limit counters are exact only that way).
To scale it out, the counters would move to a shared store such as Redis.
