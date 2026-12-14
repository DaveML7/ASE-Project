"""Run the Postman collections of `docs/postman/` with the Bruno CLI (`bru`).

Bruno imports a Postman collection and runs its tests, so the same files serve both clients::

    npm install --global @usebruno/cli@4.4.0
    python tests/api/run_with_bruno.py component            # every service on its own port
    python tests/api/run_with_bruno.py integration          # the same requests through the gateway
    python tests/api/run_with_bruno.py integration auth     # one collection only

The environment (`component` or `integration`) is the Postman environment file of the same name; its
variables are passed to `bru run` as `--env-var`. The collections are imported into a temporary folder.
"""

import json
import pathlib
import subprocess
import sys
import tempfile

DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs" / "postman"
SERVICES = ["auth", "players", "monsters", "teams", "encounters", "history", "acceptance"]
# Through the gateway these collections run only their public part (their internal folders need the
# service ports), exactly like the Newman runs of CI.
PUBLIC_ONLY = {"players", "teams", "history", "encounters"}
ENCOUNTER_FOLDERS = ["Setup", "Public API", "Interactive battles", "Friendly duels"]


def environment_arguments(name: str) -> list[str]:
    """The variables of a Postman environment file as `--env-var key=value` arguments."""
    values = json.loads((DOCS / f"{name}.postman_environment.json").read_text())["values"]
    return [f"--env-var={v['key']}={v['value']}" for v in values if v.get("enabled", True)]


def run(service: str, environment: str, workdir: pathlib.Path) -> int:
    """Import one collection into Bruno format and run it; return the exit code of `bru run`."""
    source = DOCS / f"{service}.postman_collection.json"
    target = workdir / service
    subprocess.run(
        ["bru", "import", "postman", "-s", str(source), "-o", str(target), "-n", service],
        check=True,
        capture_output=True,
    )
    command = ["bru", "run", "-r", "--insecure", *environment_arguments(environment)]
    if environment == "integration" and service in PUBLIC_ONLY:
        folders = ENCOUNTER_FOLDERS if service == "encounters" else ["Setup", "Public API"]
        command += [f"{folder}" for folder in folders]
    print(f"== {environment}: {service}", flush=True)
    return subprocess.run(command, cwd=target / service).returncode


def main(argv: list[str]) -> int:
    """Run the requested collections; the exit code is non-zero when any of them fails."""
    environment = argv[1] if len(argv) > 1 else "component"
    if environment not in {"component", "integration"}:
        print(__doc__)
        return 2
    chosen = argv[2:] or [s for s in SERVICES if environment == "integration" or s != "acceptance"]
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for service in chosen:
            failed += run(service, environment, pathlib.Path(tmp)) != 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
