"""The standalone frontend and the backend contract agree: files shipped, routes called, fields read."""

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[3]
FRONTEND = ROOT / "frontend"
OPENAPI = yaml.safe_load((ROOT / "docs/openapi/gateway.yaml").read_text())
METHODS = ("get", "post", "put", "patch", "delete")


def scripts():
    """The scripts of the frontend, as the page loads them."""
    return re.findall(r'<script src="([^"]+)"', (FRONTEND / "index.html").read_text())


def normalised(path):
    """A path with every parameter written `{x}`."""
    return re.sub(r"\{[^}]*\}", "{x}", path)


def calls_of_the_frontend():
    """Every (method, path) the scripts send through `api()`."""
    code = "".join(p.read_text() for p in FRONTEND.glob("*.js"))
    found = set()
    for match in re.finditer(r"api\(\s*([`\"'])(.*?)\1(?:\s*,\s*\{([^}]*)\})?", code, re.S):
        method = re.search(r'method:\s*"(\w+)"', match.group(3) or "")
        path = normalised(re.sub(r"\$\{[^}]*\}", "{x}", match.group(2))).split("?")[0]
        found.add(((method.group(1) if method else "GET"), path))
    return found


def test_the_frontend_image_ships_every_script_the_page_loads():
    """The Dockerfile copies index.html and each script of the page, and no script is left out."""
    copied = " ".join(
        line
        for line in (FRONTEND / "Dockerfile").read_text().splitlines()
        if line.startswith("COPY")
    )
    names = {p.name for p in FRONTEND.glob("*.js")}
    assert (
        set(scripts()) == names
    ), "a script is not loaded by the page, or the page loads a missing one"
    for name in ["index.html", *names]:
        assert re.search(rf"\b{re.escape(name)}\b", copied), f"{name} is not copied into the image"


def test_every_route_the_frontend_calls_is_in_the_api_contract():
    """A call to a path or method that gateway.yaml does not declare would fail in a real browser."""
    declared = {
        (method.upper(), normalised(path))
        for path, item in OPENAPI["paths"].items()
        for method in item
        if method in METHODS
    }
    unknown = {
        call
        for call in calls_of_the_frontend()
        if call not in declared and call != ("GET", "/history{x}")
    }
    assert (
        not unknown
    ), f"the frontend calls routes that gateway.yaml does not declare: {sorted(unknown)}"


def test_the_screens_of_every_optional_story_call_their_endpoints():
    """US-04/08 (profile), US-13 (nickname), US-26 (friends) and US-27 (duels) are reachable from the page."""
    calls = calls_of_the_frontend()
    for needed in [
        ("PATCH", "/players/me"),
        ("PATCH", "/players/me/monsters/{x}"),
        ("GET", "/players/me/friends"),
        ("POST", "/players/me/friends"),
        ("PATCH", "/players/me/friends/{x}"),
        ("DELETE", "/players/me/friends/{x}"),
        ("GET", "/encounters/duels"),
        ("POST", "/encounters/duels"),
        ("PATCH", "/encounters/duels/{x}"),
        ("POST", "/encounters/battles"),
        ("POST", "/encounters/battles/{x}/actions"),
    ]:
        assert needed in calls, f"no screen calls {needed}"


def test_the_battle_log_fields_the_frontend_reads_are_documented():
    """battle.js draws damage, chance, success and the counter-attack: the contract must name them."""
    entry = OPENAPI["components"]["schemas"]["BattleLogEntry"]["properties"]
    code = (FRONTEND / "battle.js").read_text()
    for field in ("damage", "chance", "success", "wild_strike", "action", "turn"):
        assert field in entry, f"{field} is not in BattleLogEntry"
        assert field in code, f"{field} is not used by battle.js any more"
    assert set(entry["wild_strike"]["properties"]) == {"target", "damage", "fainted"}


def test_the_level_bonus_shown_by_the_frontend_is_the_one_the_server_uses():
    """A level up must change the attack on the page by the same share the fights count."""
    server = re.search(
        r"^LEVEL_BONUS = ([0-9.]+)",
        (ROOT / "services/encounters/encounter_rules.py").read_text(),
        re.M,
    )
    page = re.search(r"^const LEVEL_BONUS = ([0-9.]+);", (FRONTEND / "views.js").read_text(), re.M)
    assert server and page and float(server.group(1)) == float(page.group(1))


def test_the_page_and_the_server_name_the_same_api_version():
    """The page warns when the gateway names another API version: both must be raised together."""
    from ase_common.config import API_VERSION

    page = re.search(r'^const API_VERSION = "([^"]+)";', (FRONTEND / "api.js").read_text(), re.M)
    assert page and page.group(1) == API_VERSION
