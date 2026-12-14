"""The system against its specification, endpoint by endpoint, with mocks instead of a stack.

`docs/openapi/*.yaml` is the specification of every route. These tests load the real Flask apps
and replace the network (db-manager and peer services) with fakes, then check that:

* every route a service serves is in its OpenAPI file and every documented route is served,
  and the gateway forwards exactly the documented public API;
* every endpoint answers without a token with `401` + `WWW-Authenticate: Bearer`, every internal
  one without a service identity with `403`, and a malformed body with `400`;
* with its dependencies down, or answering "not found", no endpoint answers `500`: only a status
  its specification documents, or `502`/`503`/`504` (dependency failures), always as the JSON
  shape `{"error", "message"}`;
* the rate limits in the documentation are the ones the gateway applies, every route that starts
  an encounter (instant, battle, duel challenge, duel answer) counts against the encounter limit,
  and an answer over the limit is a JSON `429` with `Retry-After`;
* the Postman collections test every public endpoint of each service with a valid (2xx) and an
  invalid (4xx) request, and Locust drives only the gateway through the whole core loop.

Behaviour of single rules (team size, encounter odds, rewards) is in the service suites.
"""

import importlib.util
import json
import pathlib
import re
import sys

import pytest
import requests
import yaml
from ase_common import RevocationList, issue_token, resilience, use_revocations

ROOT = pathlib.Path(__file__).parents[3]
OPENAPI = ROOT / "docs" / "openapi"
SERVICES = ["auth", "players", "monsters", "teams", "encounters", "history"]
PLAYER = "11111111-1111-1111-1111-111111111111"
METHODS = {"get", "post", "put", "patch", "delete"}
DEPENDENCY_FAILURES = {502, 503, 504}
# Answered by the framework for any route, described once in the gateway's "Errors" section.
GENERIC = {405, 413}


def spec(name: str) -> dict:
    """The parsed OpenAPI file of a service (or of the gateway)."""
    return yaml.safe_load((OPENAPI / f"{name}.yaml").read_text())


def operations(name: str):
    """(method, path, operation) for every documented operation of a service."""
    for path, item in spec(name)["paths"].items():
        for method, operation in item.items():
            if method in METHODS:
                yield method.upper(), path, operation


def template(path: str) -> str:
    """A path with every parameter, Flask or OpenAPI style, written as `{}`."""
    return re.sub(r"<(?:\w+:)?\w+>|\{\w+\}", "{}", path)


def concrete(path: str) -> str:
    """A documented path with example values for its parameters."""
    return re.sub(r"\{player_id\}", PLAYER, re.sub(r"\{(?!player_id)\w+\}", "1", path))


def example_body(operation: dict):
    """The documented example of the request body, or `{}` (the service must still cope)."""
    content = operation.get("requestBody", {}).get("content", {}).get("application/json", {})
    return content.get("example", {})


def load(name: str):
    """Import a service's `app.py` as a fresh module."""
    folder = ROOT / "services" / name
    spec_ = importlib.util.spec_from_file_location(f"spec_{name}_app", folder / "app.py")
    module = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(module)
    return module


def is_internal(path: str) -> bool:
    """Service-to-service routes, reachable only with a service identity."""
    return path.startswith("/internal/")


def is_public(operation: dict) -> bool:
    """Routes documented with `security: []` (registration, login, catalogue)."""
    return operation.get("security") == []


def assert_error_shape(response, label: str) -> None:
    """Every error is JSON `{"error": str, "message": str}` with nothing internal in it."""
    body = response.get_json(silent=True)
    assert isinstance(body, dict), f"{label}: the error is not JSON: {response.data[:80]!r}"
    assert set(body) >= {"error", "message"}, f"{label}: error shape {body}"
    assert isinstance(body["error"], str) and isinstance(body["message"], str), label
    assert "Traceback" not in response.get_data(as_text=True), f"{label}: traceback leaked"


class Network:
    """Stands in for every outgoing HTTPS call (db-manager and peers) of the service under test.

    `down`: nothing answers (connection refused). `missing`: the data is not there, as a real
    db-manager or peer says it: a single row is a 404, a list is empty; a write that creates something fails as if the
    database were down (nothing can be written without it).
    """

    def __init__(self, mode: str):
        self.mode = mode
        self.calls = 0

    def __call__(self, method, url, **kwargs):
        self.calls += 1
        path = url.split("?")[0].rstrip("/")
        row = re.search(r"/([0-9]+|[0-9a-f-]{36})(/with-slots|/advance|/settle)?$", path)
        if self.mode == "down" or (method != "GET" and not row):
            raise requests.ConnectionError("connection refused")  # a write needs the database
        if path.endswith(("/internal/revoked", "/starter-candidates")):
            status, body = 200, {"jtis": [], "monster_ids": []}
        elif row:
            status, body = 404, {"error": "Not Found", "message": "not found"}
        elif path.endswith("/count"):
            status, body = 200, {"count": 0}
        else:
            status, body = 200, []
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(body).encode()
        response.headers["Content-Type"] = "application/json"
        return response


@pytest.fixture
def services(key_dir):
    """The six apps, loaded once per test with the shared test keys and no revoked token (the
    auth app installs a list read from its database when it is imported)."""
    apps = {name: load(name) for name in SERVICES}
    use_revocations(RevocationList(lambda: []))
    return apps


@pytest.fixture
def network(monkeypatch):
    """Route every outgoing call to a fake; fresh circuit breakers so no state leaks out."""
    monkeypatch.setattr(resilience, "_breakers", {})

    def install(mode: str) -> Network:
        fake = Network(mode)
        monkeypatch.setattr(
            requests.Session, "request", lambda session, method, url, **kw: fake(method, url, **kw)
        )
        return fake

    return install


def user_header() -> dict:
    """A valid user token for PLAYER."""
    return {"Authorization": f"Bearer {issue_token(PLAYER, 'ash')}"}


def call(app, method: str, path: str, body=None, headers=None):
    """One request through the Flask test client (`body` may be raw text)."""
    client = app.test_client()
    if isinstance(body, str):
        return client.open(
            path, method=method, data=body, content_type="application/json", headers=headers
        )
    return client.open(path, method=method, json=body, headers=headers)


ALL_OPERATIONS = [(name, *op) for name in SERVICES for op in operations(name)]
IDS = [f"{name} {method} {path}" for name, method, path, _ in ALL_OPERATIONS]


# ------------------------------------------------------------------ routes = specification
@pytest.mark.parametrize("name", SERVICES)
def test_every_route_a_service_serves_is_documented_and_every_documented_one_is_served(
    services, name
):
    """No hidden endpoint and no documented one missing (`/health` answers only on loopback,
    to the container's own healthcheck, so it is not part of any API)."""
    served = {
        (method, template(rule.rule))
        for rule in services[name].app.url_map.iter_rules()
        for method in rule.methods - {"HEAD", "OPTIONS"}
        if rule.endpoint != "static" and rule.rule != "/health"
    }
    documented = {(method, template(path)) for method, path, _ in operations(name)}
    assert served - documented == set(), f"{name}: served but not documented"
    assert documented - served == set(), f"{name}: documented but not served"


def test_the_gateway_forwards_exactly_the_documented_public_api():
    """The reverse of test_api_contract: every operation of gateway.yaml is forwarded, with
    the documented security (public or not), and an undocumented one is not."""
    sys.path.insert(0, str(ROOT / "services" / "gateway"))
    from route_table import is_public as gateway_public
    from route_table import match

    for method, path, operation in operations("gateway"):
        service, _, rest = concrete(path).lstrip("/").partition("/")
        assert match(service, method, rest) == (True, True), f"{method} {path} is not forwarded"
        assert gateway_public(service, method, rest) == is_public(
            operation
        ), f"{method} {path}: the gateway and the documentation disagree on authentication"
    assert match("players", "GET", "internal/players/1/monsters") == (False, False)


@pytest.mark.parametrize(("name", "method", "path", "operation"), ALL_OPERATIONS, ids=IDS)
def test_every_documented_operation_describes_its_answers(name, method, path, operation):
    """Each operation documents a success with its schema, a 401 when it needs a token, a 400
    when it takes input, and a 403 when it is service-to-service."""
    responses = {int(code) for code in operation["responses"]}
    assert any(200 <= code < 300 for code in responses), "no success documented"
    for code, answer in operation["responses"].items():
        if code not in {"204", "304"} and code.startswith("2"):
            assert "content" in answer or "$ref" in answer, f"{code} has no body schema"
    if is_internal(path):
        assert 403 in responses, "an internal route must document the 403 for a wrong caller"
    elif not is_public(operation):
        assert 401 in responses, "a protected route must document its 401"
    takes_input = "requestBody" in operation or any(
        p.get("in") == "query" for p in operation.get("parameters", []) if "in" in p
    )
    if takes_input and method != "GET":
        assert responses & {400, 422}, "input is accepted but no 400 is documented"


# ------------------------------------------------------------------ authentication on every route
@pytest.mark.parametrize(("name", "method", "path", "operation"), ALL_OPERATIONS, ids=IDS)
def test_without_credentials_every_protected_endpoint_refuses_with_json(
    services, network, name, method, path, operation
):
    fake = network("down")
    response = call(services[name].app, method, concrete(path), body=example_body(operation))
    if is_internal(path):
        assert response.status_code == 403, response.get_json()
    elif is_public(operation):
        return  # public: covered by the dependency tests below
    else:
        assert response.status_code == 401, response.get_json()
        assert response.headers.get("WWW-Authenticate", "").startswith("Bearer")
    assert_error_shape(response, f"{method} {path}")
    assert fake.calls == 0, "the request reached the database or a peer before it was checked"


@pytest.mark.parametrize(
    ("name", "method", "path", "operation"),
    [op for op in ALL_OPERATIONS if "requestBody" in op[3] and not is_internal(op[2])],
    ids=[
        i for i, op in zip(IDS, ALL_OPERATIONS) if "requestBody" in op[3] and not is_internal(op[2])
    ],
)
@pytest.mark.parametrize("body", ["[1]", '"text"', "{not json", "42"])
def test_every_body_that_is_not_a_json_object_is_a_400_before_any_work(
    services, network, name, method, path, operation, body
):
    fake = network("down")
    response = call(services[name].app, method, concrete(path), body=body, headers=user_header())
    assert response.status_code == 400, (body, response.get_json())
    assert_error_shape(response, f"{method} {path}")
    assert fake.calls == 0


@pytest.mark.parametrize("path", ["/auth/register", "/auth/login"])
@pytest.mark.parametrize(
    "body", ["", "null", "{}", '{"username": "ash"}', '{"password": "longenough1"}']
)
def test_missing_credentials_are_an_invalid_request_not_a_failed_login(
    services, network, path, body
):
    """RFC 6749 section 5.2: a missing parameter is `400`, only wrong credentials are `401`."""
    fake = network("down")
    response = call(services["auth"].app, "POST", path, body=body)
    assert response.status_code == 400, response.get_json()
    assert_error_shape(response, path)
    assert fake.calls == 0


# ------------------------------------------------------------------ contingencies on every route
@pytest.mark.parametrize("mode", ["down", "missing"])
@pytest.mark.parametrize(
    ("name", "method", "path", "operation"),
    [op for op in ALL_OPERATIONS if not is_internal(op[2])],
    ids=[i for i, op in zip(IDS, ALL_OPERATIONS) if not is_internal(op[2])],
)
def test_no_endpoint_fails_with_a_500_when_its_dependencies_fail_or_find_nothing(
    services, network, name, method, path, operation, mode
):
    """The database or a peer is unreachable, or finds nothing: the client gets a documented
    status or a dependency failure, never an unexpected error."""
    network(mode)
    response = call(
        services[name].app,
        method,
        concrete(path),
        body=example_body(operation) if "requestBody" in operation else None,
        headers=user_header(),
    )
    documented = {int(code) for code in operation["responses"]}
    allowed = documented | DEPENDENCY_FAILURES | GENERIC
    assert response.status_code != 500, response.get_json()
    assert (
        response.status_code in allowed
    ), f"{method} {path} answered {response.status_code}, documented {sorted(documented)}"
    if response.status_code >= 400:
        assert_error_shape(response, f"{method} {path}")
    if response.status_code == 503:
        assert response.headers.get("Retry-After", "").isdigit()


def test_an_open_circuit_answers_503_with_retry_after_without_calling_the_dependency(
    services, network
):
    """Overload protection: after repeated failures the dependency is not called at all."""
    fake = network("down")
    app = services["teams"].app
    statuses = [call(app, "GET", "/teams", headers=user_header()).status_code for _ in range(12)]
    assert set(statuses) <= {502, 503} and statuses[-1] == 503
    calls_before = fake.calls
    response = call(app, "GET", "/teams", headers=user_header())
    assert response.status_code == 503 and int(response.headers["Retry-After"]) >= 1
    assert_error_shape(response, "open circuit")
    assert fake.calls == calls_before


# ------------------------------------------------------------------ rate limits
def gateway_text() -> str:
    """The description of the gateway's API, where the limits are documented."""
    return spec("gateway")["info"]["description"]


def test_the_documented_rate_limits_are_the_configured_ones():
    sys.path.insert(0, str(ROOT / "services" / "gateway"))
    from throttling import LIMITS

    text = " ".join(gateway_text().split())
    expected = {
        "login_user": r"login (\d+) per account",
        "login_ip": r"and (\d+) per client address, registration",
        "register": r"registration (\d+) per client",
        "encounter": r"encounters (\d+) per player",
        "player": r"every other request (\d+) per player",
        "public_ip": r"\((\d+) per anonymous",
    }
    for rule, pattern in expected.items():
        found = re.search(pattern, text)
        assert found, f"the limit {rule} is not documented"
        assert int(found.group(1)) == LIMITS[rule], f"{rule}: documented {found.group(1)}"
    security = " ".join((ROOT / "docs" / "security.md").read_text().split())
    assert f"encounters {LIMITS['encounter']} per player" in security


@pytest.fixture
def throttle():
    sys.path.insert(0, str(ROOT / "services" / "gateway"))
    from throttling import Throttle

    return Throttle(limits={"login_ip": 4, "login_user": 2, "register": 2, "encounter": 2,
                            "player": 50, "public_ip": 50})  # fmt: skip


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", ""), ("POST", "battles"), ("POST", "duels"), ("PATCH", "duels/7")],
    ids=["instant", "battle", "duel", "answer"],
)
def test_every_way_to_start_an_encounter_counts_against_the_same_limit(throttle, method, path):
    """Battles and duels are encounters too: they cannot be used to get around the limit."""
    other = "battles" if path != "battles" else ""
    assert throttle.retry_after("encounters", "POST", other, "1.1.1.1", PLAYER, None) == 0
    assert throttle.retry_after("encounters", method, path, "1.1.1.1", PLAYER, None) == 0
    assert throttle.retry_after("encounters", method, path, "1.1.1.1", PLAYER, None) > 0


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "battles/7/actions"), ("GET", ""), ("GET", "duels"), ("GET", "duels/7")],
)
def test_reading_and_playing_turns_only_count_against_the_baseline(throttle, method, path):
    for _ in range(10):
        assert throttle.retry_after("encounters", method, path, "1.1.1.1", PLAYER, None) == 0


def test_the_encounter_limit_is_per_player(throttle):
    for _ in range(2):
        throttle.retry_after("encounters", "POST", "", "1.1.1.1", PLAYER, None)
    assert throttle.retry_after("encounters", "POST", "", "1.1.1.1", PLAYER, None) > 0
    assert throttle.retry_after("encounters", "POST", "", "1.1.1.1", "another", None) == 0


def test_registration_is_limited_per_address(throttle):
    codes = [throttle.retry_after("auth", "POST", "register", "2.2.2.2", "", {}) for _ in range(3)]
    assert codes[:2] == [0, 0] and codes[2] > 0
    assert throttle.retry_after("auth", "POST", "register", "3.3.3.3", "", {}) == 0


def test_login_is_limited_per_address_whatever_the_account(throttle):
    codes = [
        throttle.retry_after("auth", "POST", "login", "4.4.4.4", "", {"username": f"u{i}"})
        for i in range(5)
    ]
    assert codes[:4] == [0] * 4 and codes[4] > 0


class NoRevokedTokens:
    """Stands in for the auth service's `/internal/revoked`: nothing is revoked."""

    def __call__(self, service, method, path, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"jtis": []}'
        return response


@pytest.fixture
def gateway(key_dir, monkeypatch):
    """The gateway with a fake upstream that always answers 201."""
    use_revocations(None)  # the gateway builds its own list, from the (fake) auth service
    monkeypatch.setattr("ase_common.service_client.call_service", NoRevokedTokens())
    monkeypatch.setattr(resilience, "_breakers", {})
    location = ROOT / "services" / "gateway" / "app.py"
    spec_ = importlib.util.spec_from_file_location("spec_gateway_app", location)
    module = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(module)

    class Upstream:
        status_code = 201
        content = b"{}"
        headers = {"Content-Type": "application/json"}

    class Session:
        def request(self, *args, **kwargs):
            return Upstream()

    monkeypatch.setattr(module, "peer_session", lambda: Session())
    return module


def test_over_the_limit_the_gateway_answers_a_json_429_with_retry_after(gateway, monkeypatch):
    """A battle, a duel and an instant encounter share one budget; the third one is refused."""
    monkeypatch.setitem(gateway.throttle.limits, "encounter", 2)
    client = gateway.app.test_client()
    headers = user_header()
    paths = ["/api/v1/encounters/battles", "/api/v1/encounters/duels", "/api/v1/encounters"]
    answers = [client.post(path, json={}, headers=headers) for path in paths]
    assert [a.status_code for a in answers] == [201, 201, 429]
    assert int(answers[2].headers["Retry-After"]) >= 1
    assert_error_shape(answers[2], "429")


# ------------------------------------------------------------------ tests required by the course
def postman_requests(items):
    """Every request of a Postman collection, folders flattened."""
    for item in items:
        if "item" in item:
            yield from postman_requests(item["item"])
        else:
            yield item


def expected_statuses(item: dict) -> set[int]:
    """The statuses a Postman request's test script accepts."""
    script = " ".join(
        line
        for event in item.get("event", [])
        if event["listen"] == "test"
        for line in event["script"]["exec"]
    )
    codes = {int(code) for code in re.findall(r"have\.status\((\d{3})\)", script)}
    for group in re.findall(r"oneOf\(\[([\d,\s]+)\]", script):
        codes |= {int(code) for code in group.split(",")}
    return codes


def postman_path(raw: str) -> str:
    """The URL of a Postman request as a path template (variables and ids become `{}`)."""
    path = re.sub(r"^\{\{\w+\}\}", "", raw.split("?")[0])
    return re.sub(r"/(\{\{\w+\}\}|\d+|[0-9a-f-]{36})(?=/|$)", "/{}", path)


@pytest.mark.parametrize("name", SERVICES)
def test_every_public_endpoint_has_a_valid_and_an_invalid_postman_test(name):
    """Section 5: for each endpoint, one test expecting 2xx and one expecting an error."""
    collection = json.loads(
        (ROOT / "docs" / "postman" / f"{name}.postman_collection.json").read_text()
    )
    seen: dict[tuple, set] = {}
    for item in postman_requests(collection["item"]):
        key = (item["request"]["method"], postman_path(item["request"]["url"]["raw"]))
        seen.setdefault(key, set()).update(expected_statuses(item))
    missing = []
    for method, path, _ in operations(name):
        if is_internal(path):
            continue
        codes = seen.get((method, template(path)), set())
        if not (any(200 <= c < 300 for c in codes) and any(400 <= c < 500 for c in codes)):
            missing.append((method, path, sorted(codes)))
    assert not missing, f"{name}: endpoints without a valid and an invalid test: {missing}"


def test_locust_drives_only_the_gateway_through_the_whole_core_loop():
    """Section 5: performance tests target only the gateway and cover the core functionality."""
    source = (ROOT / "tests" / "locust" / "locustfile.py").read_text()
    urls = re.findall(r'"(/[^"]*)"', source)
    called = [u for u in urls if not u.startswith("/api/v1/")]
    assert not called, f"Locust calls something other than the gateway API: {called}"
    for step in ["/auth/register", "/players/me/monsters", "/teams", "/encounters", "/history",
                 "/monsters"]:  # fmt: skip
        assert f'"/api/v1{step}"' in source, f"the core loop step {step} is not load-tested"
    assert not re.search(r":50\d\d|db-manager|https?://(?!localhost:(?:8443|8089))", source)


# ------------------------------------------------------------------ microservice boundaries
def service_modules() -> dict[str, set[str]]:
    """The module names each service defines (its own files, tests excluded)."""
    return {
        folder.name: {p.stem for p in folder.glob("*.py") if not p.stem.startswith("test_")}
        | ({"dbmanager"} if folder.name == "db_manager" else set())
        for folder in (ROOT / "services").iterdir()
        if (folder / "app.py").is_file()
    }


def test_no_service_imports_the_code_of_another_service():
    """Services share only the `ase_common` library: logic is never borrowed from a peer, so
    each one can be changed, built and deployed on its own."""
    owners = service_modules()
    for service, own in owners.items():
        foreign = set().union(*(m for name, m in owners.items() if name != service)) - own
        foreign -= {"app"}
        folder = ROOT / "services" / service
        for path in folder.rglob("*.py"):
            if path.name.startswith("test_"):
                continue
            imported = set(re.findall(r"^\s*(?:from|import)\s+(\w+)", path.read_text(), flags=re.M))
            assert not imported & foreign, f"{path.relative_to(ROOT)} imports {imported & foreign}"


def test_services_reach_each_other_only_through_the_signed_https_client():
    """No ad-hoc HTTP call: every request to a peer goes through `call_service` (service
    identity, TLS with the project CA, timeouts, circuit breaker)."""
    adhoc = re.compile(
        r"requests\.(get|post|put|patch|delete|head|request|Session)\b|urllib|http\.client"
    )
    for path in (ROOT / "services").rglob("*.py"):
        if path.name.startswith("test_"):
            continue
        assert not adhoc.search(path.read_text()), f"{path.relative_to(ROOT)} calls HTTP directly"
    from ase_common.config import SERVICE_URLS

    assert all(url.startswith("https://") for url in SERVICE_URLS.values()), SERVICE_URLS
    compose = (ROOT / "docker-compose.yml").read_text()
    assert not re.search(r"_URL\W+http://", compose), "a service address in Compose is plain HTTP"
