# AGENTS.md - how to work on this repository (humans and AI agents)

Monster Tamers: a Python/Flask microservice backend (gateway, auth, players, monsters, teams,
encounters, history, db-manager) on PostgreSQL, run with Docker Compose. Read `README.md` and
`docs/architecture.md` first.

## Commands
```bash
pip install -r requirements-dev.txt         # tools, pinned
pip install ./common                        # the shared library
ruff format . && ruff check .               # style, one configuration (ruff.toml)
python -m pytest -q                         # unit tests (no Docker needed)
node --test tests/frontend/*.test.cjs       # frontend tests
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait
GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest -q          # + live tests
python tests/api/build_collections.py       # regenerate docs/postman (CI checks it is in sync)
python tools/build_db_access.py             # regenerate db/access/<service>.sql from the policy
python tools/build_service_openapi.py       # regenerate the six service OpenAPI files from gateway.yaml
python tools/build_service_images.py        # regenerate services/*/Dockerfile and requirements.txt
python tools/build_module_reference.py      # regenerate docs/module-reference.md from the docstrings
bandit -q -r common services init           # static security analysis
pip-audit -r requirements.txt               # vulnerable dependencies
```

## Rules
* One responsibility per module; services own their data (own PostgreSQL schema and role) and talk
  only through HTTPS APIs. Never read another service's tables, and never write to it: an effect on
  another service's data (an encounter's reward and XP) is applied by a db-manager transaction that
  runs it with the owner's role (`encounter_results.py`), so the owner's rules decide the amounts.
* Every input is validated in the service that receives it (not only at the gateway). Every error is
  the problem-details JSON of `ase_common.error` (RFC 7807 members plus `error` and `message`); a client mistake is a 4xx, never a 500.
* No secret, key or certificate in the repository or in an image: `init/` generates them at run time.
* A new endpoint needs: OpenAPI entry (`docs/openapi`, validated by a test), a Postman test for a valid
  and for an invalid request, a 401 test, and an ownership check when it touches player data.
* Permissions live in `services/db_manager/dbmanager/access_policy.py` only; the SQL grants are generated.
* Dependencies are pinned to an exact version. Each service has its own image (`services/<name>/Dockerfile`,
  generated: edit `tools/build_service_images.py`) with only the dependencies it uses.
* The API is documented first: edit `docs/openapi/gateway.yaml` (schemas, examples, errors); the service files
  are generated and `tools/pentest/contract_audit.py` checks real answers against it.
* Every public class and function has a short Javadoc-style docstring (what it does, `:param`/`:return:`
  only where they add something); Ruff enforces it. Module names say what the module is for.
* Repeated endpoint boilerplate belongs in a decorator of `ase_common` (`require_jwt`, `with_json_body`,
  `owned_resource`, `cacheable`, `retry_on_conflict`, `loopback_only`), not copied into views.

## Do not
* Disable TLS verification, add `verify=False`, `shell=True`, string-built SQL or `eval`.
* Weaken or delete a test to make it pass; fix the code.
* Commit `.env`, keys, `*.bundle` or build artefacts.

## Definition of done
Ruff clean, unit and live tests green, Newman collections green, bandit and pip-audit clean, the
documentation (README, `docs/`) updated, `THREAT_MODEL.md` updated if a trust boundary, an actor or an
asset changed. A person reads the diff: a green CI is evidence, not proof.
