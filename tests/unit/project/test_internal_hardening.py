"""The hardening of the internal network, checked from the files: mutual TLS between services, the
shared store, two db-manager replicas and single-use service tokens need no running stack to be
kept from silently disappearing."""

import pathlib
import ssl

import pytest
import yaml
from ase_common import resilience

ROOT = pathlib.Path(__file__).parents[3]
INTERNAL = ["auth", "players", "monsters", "teams", "encounters", "history", "db-manager"]


def _compose(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text())["services"]


def _environment(service: dict) -> dict:
    environment = service.get("environment", {})
    if isinstance(environment, list):
        return dict(item.split("=", 1) for item in environment)
    return {key: str(value) for key, value in environment.items()}


@pytest.mark.parametrize("name", INTERNAL)
def test_the_normal_stack_requires_a_client_certificate_from_every_caller(name):
    assert _environment(_compose("docker-compose.yml")[name]).get("REQUIRE_CLIENT_CERT") == "1"


def test_the_gateway_is_the_only_component_reached_without_a_certificate():
    assert "REQUIRE_CLIENT_CERT" not in _environment(_compose("docker-compose.yml")["gateway"])


@pytest.mark.parametrize("name", INTERNAL)
def test_only_the_test_override_relaxes_it_and_says_why(name):
    override = _compose("docker-compose.test.yml")
    assert _environment(override[name]).get("REQUIRE_CLIENT_CERT") == "0"
    assert "Newman" in (ROOT / "docker-compose.test.yml").read_text()


def test_the_server_asks_for_a_certificate_only_when_told_to(monkeypatch):
    import importlib.util

    def load(value):
        monkeypatch.setenv("REQUIRE_CLIENT_CERT", value)
        spec = importlib.util.spec_from_file_location(
            "gunicorn_conf", ROOT / "docker" / "gunicorn.conf.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    assert load("1").cert_reqs == ssl.CERT_REQUIRED
    assert load("0").cert_reqs == ssl.CERT_NONE


def test_a_service_shows_its_own_certificate_to_the_services_it_calls(tmp_path, monkeypatch):
    (tmp_path / "tls.crt").write_text("c")
    (tmp_path / "tls.key").write_text("k")
    monkeypatch.setattr(resilience, "CLIENT_CERT", str(tmp_path / "tls.crt"))
    monkeypatch.setattr(resilience, "CLIENT_KEY", str(tmp_path / "tls.key"))
    assert resilience.pooled_session().cert == (
        str(tmp_path / "tls.crt"),
        str(tmp_path / "tls.key"),
    )
    monkeypatch.setattr(resilience, "CLIENT_CERT", str(tmp_path / "missing.crt"))
    assert resilience.pooled_session().cert is None, "no certificate file, no certificate"


def test_the_db_manager_runs_two_replicas_and_redis_is_not_published():
    compose = _compose("docker-compose.yml")
    assert compose["db-manager"]["deploy"]["replicas"] == 2
    assert "ports" not in compose["redis"]
    assert compose["redis"]["user"] == "redis" and compose["redis"]["read_only"] is True


def test_ci_runs_the_gateway_suites_on_the_stack_with_mutual_tls_enforced():
    """The CI has a job that starts the shipped Compose file and probes the client-certificate rule."""
    import pathlib

    import yaml

    root = pathlib.Path(__file__).resolve().parents[3]
    ci = yaml.safe_load((root / ".github/workflows/ci.yml").read_text())
    steps = " ".join(str(s) for s in ci["jobs"]["mtls"]["steps"])
    assert "docker compose up -d --build --wait" in steps
    assert "docker-compose.test.yml" not in steps
    assert "mtls_probe.py" in steps
    assert (root / "docs/github-actions/ci.yml").read_text() == (
        root / ".github/workflows/ci.yml"
    ).read_text()
