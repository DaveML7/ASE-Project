"""Administrative access to the PostgreSQL servers of the running stack (for live tests only)."""

import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.test.yml"]


def server_of(sql: str) -> str:
    """The service whose server holds the schema `<service>_data` named in a statement."""
    return re.search(r"\b(auth|players|monsters|teams|encounters)_data\b", sql).group(1)


def psql(server: str, sql: str, role: str | None = None, tuples: bool = False):
    """Run one statement on the server of `server` (optionally as the service role `svc_<role>`)."""
    script = f"SET ROLE svc_{role}; {sql}" if role else sql
    flags = "-At" if tuples else ""
    return subprocess.run(
        [
            *COMPOSE,
            "exec",
            "-T",
            f"db-{server}",
            "sh",
            "-c",
            f'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 {flags} -c "$0"',
            script,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


def scalar(server: str, sql: str) -> str:
    """The single value a statement returns, as administrator."""
    done = psql(server, sql, tuples=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def run_script(server: str, script: str):
    """Run a multi-statement psql script (several transactions) on one server, as administrator."""
    return subprocess.run(
        [
            *COMPOSE,
            "exec",
            "-T",
            f"db-{server}",
            "sh",
            "-c",
            'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -q -At -v ON_ERROR_STOP=1 -f -',
        ],
        cwd=ROOT,
        input=script,
        capture_output=True,
        text=True,
        timeout=60,
    )
