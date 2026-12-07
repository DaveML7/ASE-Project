# Threat model (Lab 11) - Monster Tamers backend

A living document: update it when the architecture changes. Method: DFD, assets, attack surfaces,
trust boundaries, STRIDE per element, every threat ends with a control and a test, or an honest GAP.

## 1. Data flow diagram

```mermaid
flowchart LR
    P["Player (browser, outside Docker)"]
    subgraph B["Docker network: backend (trust boundary 2)"]
        G["Gateway (TLS 1.3, JWT check, rate limit)"]
        A["Auth"]
        PL["Players"]
        M["Monsters"]
        T["Teams"]
        E["Encounters"]
        H["History"]
        D["DB manager (per-service role)"]
        DB[("PostgreSQL: 1 schema per service")]
        I["Init job (keys, certificates, secrets)"]
    end
    P -->|"1 HTTPS, bearer token"| G
    G -->|"2 HTTPS"| A
    G -->|"2 HTTPS"| PL
    G -->|"2 HTTPS"| M
    G -->|"2 HTTPS"| T
    G -->|"2 HTTPS"| E
    G -->|"2 HTTPS"| H
    E -->|"3 service token + user token"| T
    E -->|"3 service token + user token"| PL
    A -->|"4 service token"| D
    PL -->|"4 service token"| D
    T -->|"4 service token"| D
    E -->|"4 service token"| D
    H -->|"4 service token"| D
    M -->|"4 service token"| D
    D -->|"5 TLS, SET ROLE svc_x"| DB
    I -.->|"6 volume, read-only per service"| B
    AG["AI coding agent (repository access only)"] -.->|"7 pull request, reviewed"| R["GitHub repository and CI"]
```

Trust boundary 1: the Internet/browser to the gateway (the only published port, 8443).
Trust boundary 2: between services (each holds only its own keys and the public keys of its callers).
Trust boundary 3: db-manager to PostgreSQL (each service runs as its own database role).
Trust boundary 4: the repository/CI to the running system (an agent never touches production).

## 2. Assets

| Asset | Where | Why it matters |
| --- | --- | --- |
| Passwords | `auth_data.credentials` (scrypt hash, AES-256-GCM encrypted) | account takeover |
| User tokens | EdDSA JWT, 30 min, revocable | impersonation |
| Signing keys | `init` volume (token key only in auth, service keys per service) | forging tokens or service calls |
| Data-encryption key | db-manager only | decrypting the database |
| Player progress | XP, level, collection, teams, history | game integrity, fairness |
| Availability | gateway and services | the game must stay playable |

## 3. Attack surfaces

The gateway API (HTTPS 8443), the login/registration endpoints, the request bodies and parameters,
the service-to-service calls, the db-manager API, the database, the container images, the
dependencies, the CI pipeline and the repository.

## 4. STRIDE, control and test

| # | STRIDE | Element | Threat | Control | Test | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | S | Login | Guess or stolen password | scrypt hash, same answer and cost for unknown user, per-account and per-IP rate limit | `test_gateway_hardening` (login rate limit), acceptance US-02 | Covered |
| 2 | S | Token | Forged, altered, alg=none or expired JWT | EdDSA fixed by the service, signature+exp+iss+aud+jti checked | `test_gateway_hardening`, `test_service_identity`, Newman acceptance US-05 | Covered |
| 3 | S | Service call | A compromised container calls another service | per-service Ed25519 identity, 60 s tokens, public keys given only to allowed callers | `test_service_identity`, `test_service_identity_live` | Covered |
| 4 | T | Request body | Malformed JSON, NaN, huge or nested input, NUL | validation in every service, 64 KiB limit, JSON depth guard | `test_service_input_validation`, `test_request_and_response_rules`, `tools/pentest/gateway_fuzz.py` | Covered |
| 5 | T | Game state | Client posts an outcome or XP | outcome computed by the encounters service; XP amounts decided by the db-manager, one transaction, encounters role has no right on player tables | `test_progress_integrity`, `tools/pentest/blackbox_attacks.py` | Covered |
| 6 | T | Database | A service edits another service's tables | one schema and one role per service, grants generated from the policy | `test_db_isolation_live`, `test_db_access_control` | Covered |
| 7 | R | Auth | A user denies a login or logout | audit log (account, client address, result; never the password) with the request id | `test_security_events_leave_an_audit_trail_without_the_password` | Covered (was the top GAP) |
| 8 | R | Encounters | A player denies an encounter | every result is stored with its full snapshot and cannot be changed or deleted by any service | `test_db_access_control` (history is read only) | Covered |
| 9 | I | Database dump | Stolen volume exposes passwords | AES-256-GCM columns, key held only by the db-manager | `test_crypto` | Covered |
| 10 | I | Errors | Stack traces, SQL or versions in answers | uniform JSON errors, neutral `Server`, parser text not echoed | `tools/pentest/gateway_fuzz.py` (no leak), `test_errors_raised_by_gunicorn_itself_are_json` | Covered |
| 11 | I | Another player's data | IDOR on teams, history, encounters | ownership check in the service, same 404 for missing and foreign | Newman `teams`/`history`, `tools/pentest/blackbox_attacks.py` IDOR block | Covered |
| 12 | I | Transport | Sniffing between containers | TLS 1.3 everywhere, certificates verified, no `verify=False` | `test_gateway_hardening`, `tools/pentest/blackbox_attacks.py` (TLS1.2 refused) | Covered |
| 13 | D | Gateway | Brute force or flooding | rate limits (login, register, encounters), body limit, worker limits | `test_gateway_hardening`, Locust | Partial: counters live in one process |
| 14 | D | Dependencies | A failing service blocks callers | timeouts, bounded retry, circuit breaker, stale catalogue | `test_resilience`, `test_resilience_live` | Covered |
| 15 | D | First requests | Startup race returned 503 | cold-start wait for the revocation list | `test_requests_arriving_during_the_first_revocation_load...` | Covered |
| 16 | E | Roles | A player acts on another player's resources | player id taken from the verified token, owner token on internal calls | `test_service_identity` (owner token), Newman internal folders | Covered |
| 17 | E | Containers | Escape through a root container | non-root, `cap_drop: ALL`, read-only root, `no-new-privileges`, limits | `docker inspect` (documented), CI Trivy | Covered |
| 18 | E | Supply chain | Vulnerable library or image | bandit, pip-audit, Trivy on 11 images, Dependabot | CI jobs `quality` and `stack` | Covered |
| 19 | S/T | AI agent | An agent adds a secret, weakens a control or a test | `AGENTS.md` rules, Ruff + pre-commit, CI, human review of every pull request | CI (any failing test turns the run red) | Partial: relies on review |
| 20 | D | Token theft | A stolen token works until it expires | 30 min lifetime, logout revokes at once at the gateway | `test_logout_revokes_the_token_immediately` | Partial: no refresh token flow |

## 5. Ranking of the remaining gaps

| Gap or Partial | Likelihood | Impact | Decision |
| --- | --- | --- | --- |
| #13 rate-limit counters in a single process | medium | medium | accepted: documented, the gateway runs as one process by design; a shared store is the fix at scale |
| #19 AI agent changes rely on human review | medium | high | mitigated: `AGENTS.md`, pre-commit, CI; review is mandatory and cannot be automated away |
| #20 no refresh token | low | medium | accepted: tokens last 30 minutes and are revoked at logout; a refresh flow is out of scope |

The previous top gap (#7, no audit trail) is closed in code with a test, and its row updated.
