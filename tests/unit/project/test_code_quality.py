"""The code stays organised: every function is documented, nothing is copied, layers are respected.

These checks read the source (no service runs): they fail as soon as a change adds a copied block,
an undocumented function, SQL outside the db-manager or I/O inside a rules module.
"""

import ast
import collections
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).parents[3]
SOURCE_ROOTS = ("common/ase_common", "services", "init", "tools")
RULE_MODULES = (
    "services/encounters/encounter_rules.py",
    "services/encounters/battle_rules.py",
    "services/encounters/duel_rules.py",
    "services/teams/team_rules.py",
)
PURE_IMPORTS = {"random", "copy", "math", "encounter_rules"}  # what a rules module may use
WINDOW = 6  # this many meaningful lines repeated somewhere else is a copy
MAX_FUNCTION_LINES = 80
MAX_MODULE_LINES = 300


def source_files():
    """Every Python file of the product (tests excluded, build artefacts excluded)."""
    for root in SOURCE_ROOTS:
        for path in sorted((ROOT / root).rglob("*.py")):
            if (
                path.name.startswith("test_")
                or "__pycache__" in path.parts
                or "build" in path.parts
            ):
                continue
            yield path


def relative(path) -> str:
    """The path as the repository shows it."""
    return str(path.relative_to(ROOT))


def docstring_lines(tree) -> set[int]:
    """The line numbers taken by docstrings: prose, not code (an endpoint's list of answers is
    allowed to look like another endpoint's)."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(
                getattr(first, "value", None), ast.Constant
            ):
                if isinstance(first.value.value, str):
                    lines.update(range(first.lineno, first.end_lineno + 1))
    return lines


def meaningful_lines(path):
    """`(line number, normalised text)` of the lines that carry logic: no blanks, comments,
    docstrings, imports or lone closing brackets."""
    source = path.read_text()
    prose = docstring_lines(ast.parse(source))
    for number, line in enumerate(source.splitlines(), 1):
        text = line.strip()
        if (
            number in prose
            or not text
            or text.startswith(("#", '"""', "'''", "import ", "from "))
            or text in {")", "]", "}", "),", "],", "},"}
        ):
            continue
        yield number, re.sub(r"\s+", " ", text)


def test_no_block_of_code_is_copied_anywhere_in_the_product():
    seen = collections.defaultdict(list)
    for path in source_files():
        lines = list(meaningful_lines(path))
        for start in range(len(lines) - WINDOW + 1):
            block = "\n".join(text for _, text in lines[start : start + WINDOW])
            seen[block].append(f"{relative(path)}:{lines[start][0]}")
    copies = {block: places for block, places in seen.items() if len(places) > 1}
    assert not copies, "copied code (move it into one function):\n" + "\n".join(
        " and ".join(places) for places in copies.values()
    )


@pytest.mark.parametrize("path", list(source_files()), ids=relative)
def test_every_module_class_and_function_says_what_it_does(path):
    tree = ast.parse(path.read_text())
    missing = [] if ast.get_docstring(tree) else ["the module itself"]
    missing += [
        f"{node.name} (line {node.lineno})"
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and not ast.get_docstring(node)
    ]
    assert not missing, f"{relative(path)}: no docstring for {', '.join(missing)}"


@pytest.mark.parametrize("path", list(source_files()), ids=relative)
def test_modules_and_functions_stay_small(path):
    text = path.read_text()
    if not relative(path).startswith("tools/"):  # generators and audit scripts are long by nature
        assert len(text.splitlines()) <= MAX_MODULE_LINES, f"{relative(path)}: split the module"
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not relative(
            path
        ).startswith("tools/"):
            length = node.end_lineno - node.lineno + 1
            assert length <= MAX_FUNCTION_LINES, f"{relative(path)}:{node.name} has {length} lines"


@pytest.mark.parametrize("path", RULE_MODULES)
def test_game_rules_are_pure_functions_without_input_or_output(path):
    tree = ast.parse((ROOT / path).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])
    assert imported <= PURE_IMPORTS, f"{path} imports {sorted(imported - PURE_IMPORTS)}"


def test_only_the_db_manager_and_the_database_setup_speak_sql():
    offenders = [
        relative(path)
        for path in source_files()
        if re.search(r"^\s*(import|from) psycopg2", path.read_text(), re.M)
        and not relative(path).startswith(("services/db_manager/", "tools/"))
    ]
    assert not offenders, f"SQL driver used outside the db-manager: {offenders}"


def test_route_modules_hold_no_sql_text():
    sql = re.compile(r"\b(SELECT|INSERT INTO|UPDATE \w+ SET|DELETE FROM)\b")
    offenders = [
        relative(path)
        for path in (ROOT / "services").glob("*/app.py")
        if path.parent.name != "db_manager" and sql.search(path.read_text())
    ]
    assert not offenders, f"SQL text in a route module: {offenders}"


def test_services_log_instead_of_printing():
    offenders = [
        relative(path)
        for path in source_files()
        if relative(path).startswith(("services/", "common/"))
        and re.search(r"^\s*print\(", path.read_text(), re.M)
    ]
    assert not offenders, f"print() in a service (use the app logger): {offenders}"


@pytest.mark.parametrize(
    "service",
    sorted(p.name for p in (ROOT / "services").iterdir() if p.is_dir() and p.name != "__pycache__"),
)
def test_every_service_has_the_same_layout(service):
    folder = ROOT / "services" / service
    for required in ("app.py", "Dockerfile", "requirements.txt"):
        assert (folder / required).is_file(), f"services/{service}/{required} is missing"
    app = ast.parse((folder / "app.py").read_text())
    assert ast.get_docstring(app), f"services/{service}/app.py must say what the service does"
