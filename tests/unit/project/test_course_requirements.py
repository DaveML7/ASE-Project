"""The project's own deliverables against the functional requirements document (sections 1-6).

These are structural checks that need no running stack: dependencies pinned, documents present,
every red and yellow user story documented, containers non-root, only the gateway published, the
frontend outside Compose. Behaviour is covered by the other suites; this file keeps the
deliverables from silently disappearing.
"""

import pathlib
import re
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).parents[3]
RED_AND_YELLOW = [
    "US-01", "US-02", "US-03", "US-05", "US-06", "US-09", "US-10", "US-11", "US-12", "US-14",
    "US-15", "US-16", "US-17", "US-18", "US-19", "US-20", "US-23", "US-24", "US-25", "US-28",
]  # fmt: skip
SERVICES = ["gateway", "auth", "players", "monsters", "teams", "encounters", "history"]


def compose() -> dict:
    """The parsed docker-compose.yml."""
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text())


# ------------------------------------------------------------ 2) architecture and repository
def test_every_dependency_is_pinned_to_an_exact_version():
    files = [
        *ROOT.glob("requirements*.txt"),
        *ROOT.glob("*/requirements*.txt"),
        *ROOT.glob("services/*/requirements*.txt"),
    ]
    assert files, "no requirements file found"
    for path in files:
        for line in path.read_text().splitlines():
            line = line.split("#")[0].strip()
            if line and not line.startswith(("-r", "-c")):
                assert re.search(r"==\d", line), f"{path.relative_to(ROOT)}: '{line}' is not pinned"


def test_the_backend_is_one_compose_file_with_a_microservice_each():
    names = set(compose()["services"])
    assert set(SERVICES) | {"db-manager", "init"} <= names


def test_every_service_that_owns_data_has_its_own_postgresql_server():
    """No shared database: auth, players, monsters, teams and encounters each have a server."""
    services = compose()["services"]
    owners = {"auth", "players", "monsters", "teams", "encounters"}
    assert {name for name in services if name.startswith("db-") and name != "db-manager"} == {
        f"db-{owner}" for owner in owners
    }
    volumes = {name: services[name]["volumes"][0] for name in services if name.startswith("db-")}
    assert len({v for name, v in volumes.items() if name != "db-manager"}) == len(owners)
    for owner in owners:
        assert services[f"db-{owner}"]["environment"]["DB_OWNER"] == owner


def test_only_the_gateway_is_published_and_the_frontend_is_not_in_compose():
    services = compose()["services"]
    published = {name for name, spec in services.items() if spec.get("ports")}
    assert published == {"gateway"}
    assert "frontend" not in services, "the frontend must run outside Docker Compose"


def test_the_readme_has_a_get_started_and_a_separate_frontend_section():
    readme = (ROOT / "README.md").read_text()
    assert re.search(r"^## Get started", readme, re.M)
    assert "docker compose up" in readme
    assert re.search(r"^## Frontend", readme, re.M) and "docker run" in readme
    assert "pytest" in readme and "newman" in readme


# ------------------------------------------------------------ 3) documentation
def test_the_required_documents_exist():
    docs = ROOT / "docs"
    for service in [*SERVICES, "db-manager"]:
        assert (docs / "openapi" / f"{service}.yaml").is_file(), f"OpenAPI of {service}"
    collections = {
        p.name.split(".")[0] for p in (docs / "postman").glob("*.postman_collection.json")
    }
    internal = collections & {"auth", "players", "monsters", "teams", "encounters", "history"}
    assert len(internal) >= 3, "component tests are required for at least three internal services"
    assert (ROOT / "tests" / "locust" / "locustfile.py").is_file()
    assert (docs / "backlog.md").is_file() and (
        docs / "Monster_Tamers_Backlog_completed.xlsx"
    ).is_file()


def test_the_workflow_copy_in_docs_is_the_real_workflow():
    real = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert (ROOT / "docs" / "github-actions" / "ci.yml").read_text() == real


@pytest.mark.parametrize("name", ["locustfile.py", "requirements.txt"])
def test_the_locust_copy_in_docs_is_the_real_locust_file(name):
    """Section 3 asks for the Locust file(s) in docs/: the copy is the file CI runs."""
    real = (ROOT / "tests" / "locust" / name).read_text()
    assert (ROOT / "docs" / "locust" / name).read_text() == real


def test_every_red_and_yellow_story_has_criteria_dependencies_and_tests():
    backlog = (ROOT / "docs" / "backlog.md").read_text()
    for story in RED_AND_YELLOW:
        section = re.search(rf"### {story} - .*?(?=\n### |\Z)", backlog, re.S)
        assert section, f"{story} is not in the backlog"
        text = section.group(0)
        assert "Given" in text and "When" in text and "Then" in text, f"{story}: criteria"
        assert "**Dependencies:**" in text, f"{story}: dependencies"
        assert "**Verified by:**" in text, f"{story}: tests"


# ------------------------------------------------------------ 6) security
def test_no_container_runs_as_root():
    for dockerfile in [
        *ROOT.glob("docker/Dockerfile"),
        *ROOT.glob("services/*/Dockerfile"),
        ROOT / "init/Dockerfile",
        ROOT / "frontend/Dockerfile",
    ]:
        users = re.findall(r"^USER\s+(\S+)", dockerfile.read_text(), re.M)
        assert users and users[-1] not in (
            "root",
            "0",
        ), f"{dockerfile.relative_to(ROOT)} ends as root"
    services = compose()["services"]
    for owner in ("auth", "players", "monsters", "teams", "encounters"):
        assert services[f"db-{owner}"].get("user") == "postgres"


@pytest.mark.parametrize("name", SERVICES + ["db-manager"])
def test_application_containers_are_hardened(name):
    spec = compose()["services"][name]
    merged = {**compose().get("x-app", {}), **spec}
    assert merged.get("cap_drop") == ["ALL"] or spec.get("cap_drop") == ["ALL"]
    assert merged.get("read_only") is True or spec.get("read_only") is True


def test_tls_verification_is_never_switched_off_in_the_code():
    for path in [*(ROOT / "common").rglob("*.py"), *(ROOT / "services").rglob("*.py")]:
        if "test_" in path.name:
            continue
        assert "verify=False" not in path.read_text(), path.relative_to(ROOT)


def test_static_and_dependency_analysis_run_in_the_pipeline():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    for tool in ("bandit", "pip-audit", "trivy", "ruff", "newman", "locust"):
        assert tool in workflow, f"{tool} is not part of the pipeline"


def test_every_service_has_its_own_image_with_only_its_own_dependencies():
    services = compose()["services"]
    for name in [*SERVICES, "db-manager"]:
        folder = ROOT / "services" / name.replace("-", "_")
        assert (folder / "Dockerfile").is_file() and (folder / "requirements.txt").is_file()
        dockerfile = services[name]["build"]["dockerfile"]
        assert dockerfile == f"services/{folder.name}/Dockerfile"
        needs_driver = "psycopg2" in (folder / "requirements.txt").read_text()
        assert needs_driver == (
            name == "db-manager"
        ), f"{name}: only the db-manager needs PostgreSQL"


def test_the_images_are_generated_from_one_template():
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    import build_service_images as generator

    for folder, name, port in generator.SERVICES:
        target = ROOT / "services" / folder
        assert (target / "Dockerfile").read_text() == generator.dockerfile(folder, name, port)
        assert (target / "requirements.txt").read_text() == generator.requirements(name)


def test_every_debian_image_removes_the_unused_packages_with_unfixed_findings():
    """Packages with high findings and no fix yet (perl, util-linux, ...): no Debian image keeps them."""
    import sys

    sys.path.insert(0, str(ROOT / "tools"))
    import build_service_images as generator

    packages = generator.UNUSED_SYSTEM_PACKAGES.split()
    assert {"perl-base", "util-linux", "libsqlite3-0", "libtinfo6", "libacl1"} <= set(packages)
    assert packages[-1] == "libacl1"  # the removal scripts of the others still need coreutils
    debian = [path for path in dockerfiles() if "python:3.12-slim" in path.read_text()]
    assert len(debian) == len(generator.SERVICES) + 1  # the services and the init job
    for path in debian:
        text = path.read_text()
        purge = text[text.rindex("dpkg --purge") :].split("\nCOPY", 1)[0]
        assert all(package in purge.split() for package in packages), path
        assert "uninstall -y" in text and " pip" in text.split("uninstall -y", 1)[1][:40], path


# ------------------------------------------------------------ portability of the Docker setup
def dockerfiles() -> list[pathlib.Path]:
    """Every Dockerfile of the project."""
    return sorted(p for p in ROOT.rglob("Dockerfile") if ".git" not in p.parts)


def test_the_images_build_with_the_classic_builder_too():
    """No BuildKit-only syntax: the images also build where BuildKit is off or missing
    (older Docker Engine, `DOCKER_BUILDKIT=0`)."""
    buildkit_only = re.compile(
        r"COPY\s+--(?:chmod|link|parents|exclude)|ADD\s+--(?:chmod|link)"
        r"|RUN\s+--(?:mount|network|security)|<<-?\s*['\"]?[A-Z]+['\"]?\s*$",
        re.M | re.I,
    )
    for path in dockerfiles():
        text = path.read_text()
        assert not re.match(r"\s*#\s*syntax=", text), f"{path.relative_to(ROOT)}: # syntax="
        instructions = "\n".join(
            line for line in text.splitlines() if not line.lstrip().startswith("#")
        )
        found = buildkit_only.search(instructions)
        assert not found, f"{path.relative_to(ROOT)} needs BuildKit: {found.group(0)!r}"


def test_compose_uses_no_feature_of_recent_docker_releases_only():
    """`volume.subpath` needs Docker Engine 26+ and a recent Compose; build secrets, `include`,
    `develop` and the `!reset` tag need recent Compose too. Plain named volumes work everywhere."""
    for name in ("docker-compose.yml", "docker-compose.test.yml"):
        text = re.sub(r"#.*", "", (ROOT / name).read_text())  # the comments may name them
        for feature in ("subpath", "include:", "develop:", "!reset", "!override", "start_interval"):
            assert feature not in text, f"{name} uses `{feature}`"


def test_every_healthcheck_verifies_the_certificate():
    """No TLS shortcut, not even in a probe: the healthchecks trust the project's own CA."""
    for name, spec in compose()["services"].items():
        probe = " ".join(spec.get("healthcheck", {}).get("test", []))
        if "https://" in probe:
            assert "_create_unverified_context" not in probe, name
            assert "cafile='/run/app-config/ca.crt'" in probe, name


def test_every_service_mounts_only_its_own_configuration_volume():
    """Least privilege without `subpath`: one read-only volume per service, written by `init`,
    shared with nobody else; the master copies are mounted by `init` only."""
    sys.path.insert(0, str(ROOT / "init"))
    from provisioning.layout import TLS_SERVICES

    services = compose()["services"]
    owners: dict[str, list[str]] = {}
    for name, spec in services.items():
        for mount in spec.get("volumes", []):
            source = mount.split(":")[0] if isinstance(mount, str) else mount["source"]
            if source.startswith("config_"):
                owners.setdefault(source, []).append(name)
                if name != "init":
                    assert (
                        mount == f"config_{name.replace('-', '_')}:/run/app-config:ro"
                    ), f"{name} mounts {mount}"
    for directory in TLS_SERVICES:
        volume = f"config_{directory.replace('-', '_')}"
        assert sorted(owners.get(volume, [])) == sorted(["init", directory]), volume
        assert f"{volume}:/runtime/{directory}" in services["init"]["volumes"]
    assert owners["config_master"] == ["init"], "only init may see the CA key"
    init_image = (ROOT / "init" / "Dockerfile").read_text()
    for directory in [*TLS_SERVICES, ".master"]:
        # the directory must exist in the image, owned by appuser, so the new volume is writable
        assert f"/runtime/{directory} " in init_image or f"/runtime/{directory}\n" in init_image


def test_files_used_inside_containers_keep_unix_line_endings_on_windows():
    """Git for Windows converts text to CRLF by default; a shell script with CRLF fails inside
    a Linux container. `.gitattributes` keeps LF in the working tree on every platform."""
    attributes = (ROOT / ".gitattributes").read_text()
    assert re.search(r"^\*\s+text=auto\s+eol=lf\s*$", attributes, re.M)
    for script in ROOT.rglob("*.sh"):
        assert b"\r\n" not in script.read_bytes(), script.relative_to(ROOT)
