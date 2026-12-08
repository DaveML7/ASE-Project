"""Generate docs/module-reference.md: every module, its purpose and each function, class and route.

    python tools/build_module_reference.py

The text comes from the module and function docstrings (and the `//` comment above each frontend
function), so the reference cannot drift from the code: CI fails if the committed file differs
from this output. To change a description, change the docstring.
"""

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "module-reference.md"
ROUTE = re.compile(r"^(?:app|bp)\.(get|post|put|patch|delete)$")

# Part title, folder, what the folder is for (the reader's first question).
PARTS = [
    (
        "Shared library `ase_common`",
        "common/ase_common",
        "Code every service needs, installed as a package into each image. Each module has one"
        " job: configuration, secrets, tokens, errors, caching, resilience, the db-manager client.",
    ),
    (
        "gateway",
        "services/gateway",
        "The only public service: route table, rate limits, token checks, revocation list.",
    ),
    ("auth", "services/auth", "Accounts, login, logout, password hashing, token issuing."),
    ("players", "services/players", "Profile, progress and the personal collection."),
    ("monsters", "services/monsters", "The public catalogue and the generated artwork."),
    ("teams", "services/teams", "Team rules, team storage and the team endpoints."),
    ("encounters", "services/encounters", "The fight rules and the resolution of an encounter."),
    ("history", "services/history", "The read-only view of past encounters."),
    ("db-manager (entry point)", "services/db_manager", "The only component that talks SQL."),
    (
        "db-manager package `dbmanager`",
        "services/db_manager/dbmanager",
        "The access policy, validation, SQL building and the routes of the db-manager.",
    ),
    (
        "init (first-start provisioning)",
        "init",
        "One-shot job that generates secrets, keys and certificates.",
    ),
    ("init provisioning modules", "init/provisioning", "One module per kind of material."),
    ("Build and audit tools", "tools", "Generators of the files CI checks for drift."),
    ("Audit scripts", "tools/pentest", "Re-runnable attack and consistency scripts (own stack)."),
]

OTHER_FILES = [
    (
        "db/schema/<service>.sql",
        "Tables, constraints, the generated `level` column and the seed data of the PostgreSQL "
        "server of one service (auth, players, monsters, teams, encounters).",
    ),
    (
        "db/access/<service>.sql",
        "Generated roles and grants of one server (`tools/build_db_access.py`): do not edit.",
    ),
    ("db/load-schema.sh", "First start: loads the schema of the service named by `DB_OWNER`."),
    ("db/provision-app.sh", "First start: creates the restricted application login and roles."),
    ("db/start.sh", "Starts PostgreSQL with TLS and the project's `pg_hba.conf`."),
    ("db/pg_hba.conf", "Accepts only verified-TLS connections from the application login."),
    ("docker/gunicorn.conf.py", "The one server configuration every service image uses."),
    ("docker-compose.yml", "The whole backend: services, networks, volumes, hardening."),
    ("docker-compose.test.yml", "Test override: loopback ports and higher gateway rate limits."),
    (
        "services/<name>/Dockerfile",
        "Generated per-service image (`tools/build_service_images.py`).",
    ),
    ("frontend/nginx.conf", "Static file server of the browser client, with security headers."),
    ("docs/openapi/*.yaml", "The API contract: `gateway.yaml` by hand, the other files generated."),
    ("docs/postman/*.json", "Generated Newman collections (`tests/api/build_collections.py`)."),
]


def first_paragraph(text: str | None) -> str:
    """The first paragraph of a docstring on one line."""
    if not text:
        return "(no description)"
    return " ".join(text.strip().split("\n\n")[0].split())


def route_of(node: ast.FunctionDef) -> str | None:
    """`GET /path` when the function is a Flask route, else None."""
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute):
            if ROUTE.match(f"{getattr(decorator.func.value, 'id', '')}.{decorator.func.attr}"):
                if decorator.args and isinstance(decorator.args[0], ast.Constant):
                    return f"{decorator.func.attr.upper()} {decorator.args[0].value}"
    return None


def signature(node: ast.FunctionDef) -> str:
    """`name(arguments)` without annotations, to keep the table readable."""
    names = [a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs]
    if node.args.vararg:
        names.append("*" + node.args.vararg.arg)
    if node.args.kwarg:
        names.append("**" + node.args.kwarg.arg)
    return f"{node.name}({', '.join(n for n in names if n not in ('self', 'cls'))})"


def python_rows(tree: ast.Module) -> list[tuple[str, str, str]]:
    """(kind, name, description) of each top-level function and class and its methods."""
    rows = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            route = route_of(node)
            kind = "route" if route else "function"
            rows.append((kind, route or signature(node), first_paragraph(ast.get_docstring(node))))
        elif isinstance(node, ast.ClassDef):
            rows.append(("class", node.name, first_paragraph(ast.get_docstring(node))))
            for method in node.body:
                if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if method.name.startswith("__") and method.name != "__init__":
                        continue
                    text = first_paragraph(ast.get_docstring(method))
                    rows.append(("method", f"{node.name}.{signature(method)}", text))
    return rows


def javascript_rows(text: str) -> list[tuple[str, str, str]]:
    """(kind, name, description) of each top-level JS function, from the `//` comment above it."""
    rows, comment = [], []
    for line in text.splitlines():
        if line.startswith("//"):
            comment.append(line[2:].strip())
            continue
        match = re.match(
            r"(?:async )?function (\w+)\(([^)]*)\)|const (\w+) = (?:async )?\(([^)]*)\) =>", line
        )
        if match:
            name, args = (
                (match.group(1), match.group(2))
                if match.group(1)
                else (match.group(3), match.group(4))
            )
            rows.append(
                ("function", f"{name}({args.strip()})", " ".join(comment) or "(no description)")
            )
        comment = []
    return rows


def escape(text: str) -> str:
    """Text safe inside a Markdown table cell (no stray HTML tag, no column break)."""
    return text.replace("|", "\\|").replace("<", "&lt;")


def module_section(path: pathlib.Path) -> str:
    """The Markdown block of one module."""
    relative = path.relative_to(ROOT)
    if path.suffix == ".js":
        text = path.read_text()
        purpose = (
            first_paragraph(text.splitlines()[0].lstrip("/ ")) if text.startswith("//") else ""
        )
        rows = javascript_rows(text)
    else:
        tree = ast.parse(path.read_text())
        purpose = first_paragraph(ast.get_docstring(tree))
        rows = python_rows(tree)
    lines = [f"#### `{relative}`", "", purpose.replace("<", "&lt;"), ""]
    if rows:
        lines += ["| Kind | Name | What it does |", "| --- | --- | --- |"]
        lines += [
            f"| {kind} | `{name.replace('|', chr(92) + '|')}` | {escape(text)} |"
            for kind, name, text in rows
        ]
        lines.append("")
    return "\n".join(lines)


def modules_in(folder: str) -> list[pathlib.Path]:
    """The source modules directly in `folder` (no tests, caches or package markers)."""
    found = sorted((ROOT / folder).glob("*.py"))
    return [
        p
        for p in found
        if not p.name.startswith("test_")
        and p.name not in ("conftest.py", "__init__.py")
        or (p.name == "__init__.py" and p.read_text().strip() and folder == "common/ase_common")
    ]


def main() -> None:
    """Write docs/module-reference.md."""
    out = [
        "# Module reference",
        "",
        "Every module of the project with its purpose and each function, class, method and route."
        " Generated from the docstrings by `tools/build_module_reference.py`: do not edit by hand.",
        "A route is shown as `METHOD /path`. Names starting with `_` are internal to their module.",
        "",
    ]
    for title, folder, summary in PARTS:
        out += [f"## {title}", "", f"`{folder}/` - {summary}", ""]
        paths = modules_in(folder)
        if folder == "services/gateway":
            paths = [ROOT / "services/gateway/app.py", *[p for p in paths if p.name != "app.py"]]
        out += [module_section(p) for p in paths]
    out += ["## Browser client", "", "`frontend/` - a static client with no business logic.", ""]
    out += [module_section(p) for p in sorted((ROOT / "frontend").glob("*.js"))]
    out += ["## Other files", "", "| File | What it is |", "| --- | --- |"]
    out += [f"| `{name}` | {text} |" for name, text in OTHER_FILES]
    out += [""]
    OUT.write_text("\n".join(out))


if __name__ == "__main__":
    main()
