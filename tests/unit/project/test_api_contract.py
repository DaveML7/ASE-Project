"""The OpenAPI files are part of the deliverable: they must be valid OpenAPI 3 documents, and
the gateway's routes must be described (Lab 3: "a valid OpenAPI specification")."""

import pathlib
import re

import pytest
import yaml
from openapi_spec_validator import validate

OPENAPI = pathlib.Path(__file__).parents[3] / "docs" / "openapi"
FILES = sorted(OPENAPI.glob("*.yaml"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_specification_is_valid_openapi(path):
    validate(yaml.safe_load(path.read_text()))


def test_every_route_the_gateway_forwards_is_documented():
    import sys

    sys.path.insert(0, str(pathlib.Path(__file__).parents[3] / "services" / "gateway"))
    from route_table import ID, ROUTE_TABLE

    documented = yaml.safe_load((OPENAPI / "gateway.yaml").read_text())["paths"]
    described = {
        (method.upper(), re.sub(r"\{\w+\}", "{id}", path).rstrip("/"))
        for path, item in documented.items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    }
    missing = []
    for service, methods, pattern in ROUTE_TABLE:
        for alternative in pattern.split("|"):
            path = (
                f"/{service}/" + alternative.replace(ID, "{id}") if alternative else f"/{service}"
            )
            missing += [(m, path) for m in methods if (m, path) not in described]
    assert not missing, f"forwarded by the gateway but not in gateway.yaml: {sorted(missing)}"


def test_the_service_specifications_are_generated_from_the_gateway_one():
    """The six service files are derived, not edited: they must equal the generator's output."""
    import sys

    sys.path.insert(0, str(pathlib.Path(__file__).parents[3] / "tools"))
    import build_service_openapi as generator

    gateway = yaml.safe_load((OPENAPI / "gateway.yaml").read_text())
    for name in generator.SERVICES:
        expected = yaml.safe_dump(
            generator.build(name, gateway), sort_keys=False, width=100, allow_unicode=True
        )
        assert (
            OPENAPI / f"{name}.yaml"
        ).read_text() == expected, f"run tools/build_service_openapi.py ({name})"
