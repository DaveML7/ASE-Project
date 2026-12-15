# Use of AI in this project

The course (Lab 1) allows AI for the project and asks the group to document **where it was used,
which problems occurred and how the result was verified**. This page does that. The group stays
responsible for the correctness, security and maintainability of what is delivered.

## Where AI was used

| Area | Tool | What it did | What a person did |
| --- | --- | --- | --- |
| Code of the services, the shared library `ase_common`, the frontend | Claude Code (Anthropic) with the Claude Sonnet 5.5 and Claude Opus 5.5 models, an agent working in a cloud sandbox on this repository | Wrote and refactored code, wrote unit and live tests, Postman suites, the generators in `tools/` | Chose the requirements and the game rules, reviewed the diffs, ran the project on a local machine, decided every change of direction |
| Documentation (`README.md`, `docs/`, `THREAT_MODEL.md`, the final report) | Claude Code | First drafts, kept in sync with the code by generators and by tests | Corrected and approved the text |
| Reviews | Claude Code skills `code-review` and `security-review`, plus the audit scripts in `tools/pentest/` | Looked for correctness and security problems in the pending changes | Decided which findings to fix |
| Other assistants | DeepSeek, used by members of the group | | No other AI tool was used |

## The rules the agent works under

`AGENTS.md` lists the commands and the rules the agent must follow: never weaken or delete a test
to make it pass, never disable TLS verification, no secrets in the repository, one responsibility
per module, a new endpoint needs an OpenAPI entry and tests, and the documentation is part of the
change. Ruff, the unit tests and a module-size test turn most of these rules into failing checks.

## Problems that occurred

* **A requirement was broken by a convenient change.** The frontend was added to the main
  `docker-compose.yml`. The course requires the frontend to run outside it. A test
  (`tests/unit/project/test_course_requirements.py`) failed, the change was reverted and the frontend
  got its own `frontend/docker-compose.yml`.
* **A claim made without evidence.** The agent reported that `pip-audit` could not run. The real cause
  was a missing CA bundle in a cleaned environment. It was re-run and passed. Reports must name the
  command and its output.
* **A feature that did nothing.** A "log in again" button after the session expired only returned to the
  login page. A real `POST /auth/refresh` (single-use rotation, absolute session limit) replaced it.
* **Review findings.** The review skills found seven real problems, among them log-line forging through
  control characters in a URL (now escaped) and an XP increment that did not check which columns may be
  incremented. All were fixed with a test.
* **Drift from the course material.** A comparison with the lab slides found API paths that contained
  verbs (`/accept`, `/decline`, `/validate`), no redirect for a trailing slash and no scan of the
  Dockerfiles. They were corrected (see the API conventions in the README and the `trivy config` step of CI).

* **Bugs that every automated test had passed.** Members playing the game in a browser found that,
  after logging out and in as another player, the page still showed the previous player's data; that
  the collection showed the base attack instead of the attack at the monster's level; and that a
  member running an older backend image got `405` when accepting a friend. Each was fixed with a test
  that fails on the old code, and the page now compares its API version with the server's
  (`X-API-Version`). AI-written tests check what the AI thought of: manual play is still needed.

## How the result is verified

AI-written tests are weak evidence on their own, because the same author may write the code and the
expectation. The checks that do not depend on it:

* the contract in `docs/openapi/gateway.yaml` is written first and a test refuses an endpoint without
  a valid and an invalid Postman test, a 401 test and an ownership check;
* `tools/pentest/` sends real requests to a running stack and compares the answers with the contract
  (`contract_audit.py`), attacks it (`blackbox_attacks.py`, `business_logic_abuse.py`,
  `concurrency_races.py`, `dbmanager_fuzz.py`);
* the course requirements and the user stories are checked by tests (`tests/unit/project/`);
* CI repeats Ruff, bandit, pip-audit, the unit and live tests, Newman, Locust and Trivy on every push,
  so a result is not accepted because an agent said so;
* a person reads the diff, as `AGENTS.md` asks: a green CI is evidence, not proof.
