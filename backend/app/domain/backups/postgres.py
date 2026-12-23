"""Save and load the whole database with PostgreSQL's own tools."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote as quote_for_url

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from app.db import session as db_session
from app.domain.backups.errors import BackupError

BACKEND_DIR = Path(__file__).resolve().parents[3]

# Nobody else may use the database while it is replaced. Waiting for a lock would keep the app closed.
_BEFORE = """
BEGIN;
SET LOCAL lock_timeout = '60s';
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
WHERE datname = current_database() AND usename = current_user AND pid <> pg_backend_pid();
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
"""


def database_url() -> URL:
    return db_session.SessionLocal.kw["bind"].url


def major_version(db: Session) -> int:
    return int(db.execute(text("SHOW server_version_num")).scalar_one()) // 10000


def migration(db: Session) -> str:
    return db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def knows_migration(revision: str) -> bool:
    """False for a backup from a newer version of the app."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from alembic.util import CommandError

    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    try:
        return ScriptDirectory.from_config(config).get_revision(revision) is not None
    except CommandError:
        return False


def _command(tool: str, *options: str) -> list[str]:
    path = shutil.which(tool)
    if path is None:
        raise BackupError("tools_missing", f"{tool} is not installed")
    return [path, *options]


def _environment(url: URL) -> dict[str, str]:
    return {
        **os.environ,
        "PGHOST": url.host or "",
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "",
        "PGPASSWORD": str(url.password or ""),
        "PGDATABASE": url.database or "",
        "PGCONNECT_TIMEOUT": "15",
    }


def dump(target: Path) -> None:
    with target.open("wb") as output:
        result = subprocess.run(
            _command("pg_dump", "--format=custom", "--no-owner", "--no-acl"),
            env=_environment(database_url()),
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.PIPE,
        )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        if "version mismatch" in message:
            raise BackupError("tools_too_old", message)
        # pg_dump can only say that the disk is full in words.
        raise BackupError("disk_full" if "No space left" in message else "database_failed", message)


def quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def load(source: Path, after: str = "") -> None:
    """Replace the database with ``source`` and then run the SQL in ``after``.

    It is one transaction: if anything fails, the database is what it was.
    """
    url = database_url()
    # Files rather than pipes for the messages, so that neither program waits for us to read them.
    with tempfile.TemporaryFile() as psql_errors, tempfile.TemporaryFile() as restore_errors, source.open("rb") as dump_file:
        psql = subprocess.Popen(
            _command("psql", "--no-psqlrc", "--quiet", "--set=ON_ERROR_STOP=1", "--file=-"),
            env=_environment(url),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=psql_errors,
        )
        restore = subprocess.Popen(
            _command("pg_restore", "--no-owner", "--no-acl", "--exit-on-error", "--file=-"),
            env=_environment(url),
            stdin=dump_file,
            stdout=subprocess.PIPE,
            stderr=restore_errors,
        )
        try:
            psql.stdin.write(_BEFORE.encode())
            shutil.copyfileobj(restore.stdout, psql.stdin, 1024 * 1024)
            if restore.wait() == 0:
                # Without this, psql stops and PostgreSQL undoes everything.
                psql.stdin.write(f"\n{after}\nCOMMIT;\n".encode())
            psql.stdin.close()
        except BrokenPipeError:
            pass  # psql stopped at an error, which is read below.
        finally:
            restore.stdout.close()
            if restore.poll() is None:
                restore.kill()
            restore.wait()
            try:
                psql.stdin.close()
            except BrokenPipeError:
                pass  # psql has stopped already.
            psql.wait()
        for process, errors in ((psql, psql_errors), (restore, restore_errors)):
            if process.returncode != 0:
                errors.seek(0)
                message = errors.read(4000).decode("utf-8", "replace").strip()
                raise BackupError("database_failed", message)
    db_session.SessionLocal.kw["bind"].dispose()


def upgrade() -> None:
    """Bring a database from an older version up to date, in a process of its own like at a start."""
    url = database_url()
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={
            **os.environ,
            "POSTGRES_HOST": url.host or "",
            "POSTGRES_PORT": str(url.port or 5432),
            # The settings put these two in an address as they are.
            "POSTGRES_USER": quote_for_url(url.username or "", safe=""),
            "POSTGRES_PASSWORD": quote_for_url(str(url.password or ""), safe=""),
            "POSTGRES_DB": url.database or "",
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    if result.returncode != 0:
        raise BackupError("upgrade_failed", result.stderr.decode("utf-8", "replace").strip()[-500:])
