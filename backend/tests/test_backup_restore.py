"""Make a real backup and put it back, on PostgreSQL. Skipped without TEST_DATABASE_URL."""

import os
import shutil
import subprocess
import tarfile
from contextvars import copy_context
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import session as db_session
from app.domain.auth.security import create_access_token, decode_token
from app.domain.backups import config, folder, postgres, restore, service, stale_work
from app.domain.backups.errors import BackupError
from app.domain.backups.folder import Task

SERVER_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not SERVER_URL, reason="needs TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def database():
    """A database of its own, because a restore replaces all of it."""
    admin = create_engine(SERVER_URL, isolation_level="AUTOCOMMIT")
    name = "stockwire_backup_test"
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {name}"))
    engine = create_engine(make_url(SERVER_URL).set(database=name), pool_pre_ping=True)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(db_session, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
        postgres.upgrade()
        yield engine
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture()
def install(database, tmp_path, monkeypatch):
    """An install with a user, a signed-in browser and an uploaded file."""
    monkeypatch.setattr(settings, "backup_local_path", str(tmp_path / "backups"))
    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path / "uploads"))
    monkeypatch.setattr(restore, "CLOSING_SECONDS", 0)
    with database.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS from_a_newer_version"))
        connection.execute(text("TRUNCATE users, app_settings, companies CASCADE"))
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, first_name, last_name, full_name, role, "
                "notification_channel, is_active, is_admin, auth_source, created_at) "
                "VALUES (1, 'a@example.com', 'x', '', '', 'Åsa', 'admin', 'both', true, true, 'local', now())"
            )
        )
        connection.execute(
            text(
                "INSERT INTO sessions (session_id, user_id, expires_at, created_at) "
                "VALUES ('s', 1, now() + interval '1 day', now())"
            )
        )
    photo = tmp_path / "uploads/product/photo/one.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"one" * 1000)
    return tmp_path


def _value(database, sql):
    with database.connect() as connection:
        return connection.execute(text(sql)).scalar()


def _change_everything(database, install):
    with database.begin() as connection:
        connection.execute(text("UPDATE users SET full_name = 'Changed'"))
        connection.execute(text("CREATE TABLE from_a_newer_version (id int)"))
    (install / "uploads/product/photo/one.jpg").unlink()
    (install / "uploads/product/photo/two.jpg").write_bytes(b"two")


def _restore(name, key=None, *, setup=False):
    restore.run(Task("restore"), "r1", name, key, setup=setup)
    return folder.restores()["last"]


def _files(install):
    root = install / "uploads"
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def _backup(kind=folder.MANUAL):
    with Task("backup") as task:
        return service.create(kind, task)


@pytest.mark.parametrize("encrypted", [False, True])
def test_a_restore_brings_back_the_data_and_the_files(database, install, encrypted, monkeypatch):
    monkeypatch.setenv("API_KEY_PEPPER", "secret-pepper")
    key = config.new_key()
    if encrypted:
        with db_session.SessionLocal() as db:
            config.save(db, {**config.DEFAULTS, "server": {"encrypt": True, "key": key}})
    name = _backup()
    data = folder.path_of(folder.find(name)).read_bytes()
    assert (b"one" * 100 in data) is not encrypted
    assert b"secret-pepper" not in data
    old_token = jwt.encode(
        {"sub": "1", "iat": datetime.now(UTC) - timedelta(minutes=5), "exp": datetime.now(UTC) + timedelta(hours=1)},
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    decode_token(old_token)
    _change_everything(database, install)

    result = _restore(name)

    assert result["error"] is None, result
    assert _value(database, "SELECT full_name FROM users") == "Åsa"
    assert _value(database, "SELECT to_regclass('public.from_a_newer_version')") is None
    assert _files(install) == ["product/photo/one.jpg"]
    assert (install / "uploads/product/photo/one.jpg").read_bytes() == b"one" * 1000
    # Everyone is signed out, and can sign in again.
    assert _value(database, "SELECT count(*) FROM sessions") == 0
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(old_token)
    assert decode_token(create_access_token(1, "a@example.com", "admin"))
    assert folder.current_task() is None
    # The data from just before can be put back too.
    safety = next(backup for backup in folder.backups() if backup.kind == folder.BEFORE_RESTORE)
    assert _restore(safety.name)["error"] is None
    assert _value(database, "SELECT full_name FROM users") == "Changed"
    assert _files(install) == ["product/photo/two.jpg"]


def test_a_restored_database_can_be_backed_up_and_restored_again(database, install):
    for _ in range(2):
        name = _backup(folder.UPLOADED)
        assert _restore(name)["error"] is None
        folder.path_of(folder.find(name)).unlink()


def test_syncs_wait_after_a_restore_and_backup_settings_stay(database, install):
    name = _backup()
    with db_session.SessionLocal() as db:
        config.save(db, {**config.DEFAULTS, "schedule": {**config.DEFAULTS["schedule"], "enabled": True, "keep": 3}})

    assert _restore(name)["error"] is None

    with db_session.SessionLocal() as db:
        assert config.load(db)["schedule"]["keep"] == 3
        assert config.paused(db)["backups"] is False


def test_a_new_server_does_not_run_the_backups_of_the_old_one(database, install):
    with db_session.SessionLocal() as db:
        config.save(db, {**config.DEFAULTS, "schedule": {**config.DEFAULTS["schedule"], "enabled": True}})
    name = _backup()
    with database.begin() as connection:
        connection.execute(text("TRUNCATE users, app_settings CASCADE"))

    assert _restore(name, setup=True)["error"] is None

    assert _value(database, "SELECT full_name FROM users") == "Åsa"
    with db_session.SessionLocal() as db:
        assert config.load(db)["schedule"]["enabled"] is True
        assert service._due(db, datetime.now(UTC) + timedelta(days=2)) is None
    # Nor after a second restore, before anyone has looked at the settings.
    assert _restore(name, setup=True)["error"] is None
    with db_session.SessionLocal() as db:
        assert config.paused(db)["backups"] is True
        config.resume(db)
        assert service._due(db, datetime.now(UTC) + timedelta(days=2)) is not None


def _rewrite(name, change):
    """Unpack a backup, change the parts, and pack it with checksums that fit."""
    from app.domain.backups import archive

    path = folder.path_of(folder.find(name))
    with tarfile.open(path) as tar:
        import json

        manifest = json.load(tar.extractfile("manifest.json"))
        dump = path.with_name("changed.dump")
        dump.write_bytes(tar.extractfile("database.dump").read())
    change(manifest, dump)
    with path.open("wb") as target:
        archive.write(target, manifest, dump, service.uploaded_files())
    dump.unlink()


@pytest.mark.parametrize(
    ("code", "change"),
    [
        ("newer_version", lambda manifest, dump: manifest.update(migration="from_the_future")),
        ("newer_postgres", lambda manifest, dump: manifest.update(postgres_version=99)),
        ("damaged", None),
    ],
)
def test_a_backup_that_does_not_fit_changes_nothing(database, install, code, change):
    name = _backup()
    if change:
        _rewrite(name, change)
    else:
        path = folder.path_of(folder.find(name))
        path.write_bytes(path.read_bytes()[:-20_000])
    _change_everything(database, install)

    result = _restore(name)

    assert (result["error"], result["undone"]) == (code, True)
    assert _value(database, "SELECT full_name FROM users") == "Changed"
    assert _value(database, "SELECT count(*) FROM sessions") == 1
    assert _files(install) == ["product/photo/two.jpg"]
    assert not [backup for backup in folder.backups() if backup.kind == folder.BEFORE_RESTORE]


def test_a_database_that_breaks_halfway_is_undone(database, install):
    name = _backup()
    # Whole according to its checksums, but the data in it is cut off.
    _rewrite(name, lambda manifest, dump: dump.write_bytes(dump.read_bytes()[: dump.stat().st_size // 2]))
    _change_everything(database, install)

    result = _restore(name)

    assert (result["error"], result["undone"]) == ("database_failed", True)
    assert _value(database, "SELECT full_name FROM users") == "Changed"
    assert _files(install) == ["product/photo/two.jpg"]


def test_a_failed_upgrade_puts_the_earlier_data_back(database, install, monkeypatch):
    name = _backup()
    _change_everything(database, install)

    def fail():
        raise BackupError("upgrade_failed", "no")

    monkeypatch.setattr(postgres, "upgrade", fail)
    result = _restore(name)

    assert (result["error"], result["undone"]) == ("upgrade_failed", True)
    assert _value(database, "SELECT full_name FROM users") == "Changed"
    assert _value(database, "SELECT count(*) FROM sessions") == 1
    assert _files(install) == ["product/photo/two.jpg"]


def test_a_full_disk_does_not_keep_the_earlier_data_away(database, install, monkeypatch):
    name = _backup()
    _change_everything(database, install)
    step = Task.step

    def full(self, name, **kwargs):
        if name in ("upgrading", "undoing"):
            raise OSError(28, "No space left on device")
        step(self, name, **kwargs)

    monkeypatch.setattr(Task, "step", full)
    result = _restore(name)

    assert (result["error"], result["undone"]) == ("disk_full", True)
    assert _value(database, "SELECT full_name FROM users") == "Changed"
    assert folder.data_id() == ""


def test_earlier_sign_ins_end_also_when_a_restore_stops_halfway(database, install, monkeypatch):
    name = _backup()
    load = postgres.load

    def fail(*_):
        monkeypatch.setattr(postgres, "load", fail)
        raise BackupError("upgrade_failed", "no")

    monkeypatch.setattr(postgres, "upgrade", fail)
    monkeypatch.setattr(postgres, "load", load)
    result = _restore(name)

    assert (result["error"], result["undone"]) == ("not_undone", False)
    assert folder.data_id() == "r1"
    assert folder.restored_at() > 0


def test_work_that_began_before_a_restore_can_not_write_after_it(database, install):
    name = _backup()

    def write():
        with db_session.SessionLocal() as db:
            db.execute(text("UPDATE users SET full_name = 'Late'"))
            db.commit()

    work = copy_context()
    work.run(stale_work.begin_work)
    work.run(write)
    assert _restore(name)["error"] is None
    with pytest.raises(stale_work.StaleWork):
        work.run(write)
    assert _value(database, "SELECT full_name FROM users") == "Åsa"


def test_a_password_with_special_characters_reaches_the_upgrade(database, install, monkeypatch):
    seen = {}

    def run(command, *, env, **_):
        seen.update(env)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(postgres, "database_url", lambda: make_url("postgresql+psycopg://u:p%40%2Fx@db/n"))
    monkeypatch.setattr(postgres.subprocess, "run", run)
    postgres.upgrade()
    assert seen["POSTGRES_PASSWORD"] == "p%40%2Fx"


def test_a_backup_from_an_older_version_is_upgraded(database, install):
    from alembic import command
    from alembic.config import Config

    alembic = Config()
    alembic.set_main_option("script_location", str(postgres.BACKEND_DIR / "alembic"))
    alembic.attributes["database_url"] = postgres.database_url().render_as_string(hide_password=False)
    newest = _value(database, "SELECT version_num FROM alembic_version")
    command.downgrade(alembic, "-1")
    name = _backup()
    postgres.upgrade()

    assert _restore(name)["error"] is None
    assert _value(database, "SELECT version_num FROM alembic_version") == newest


def test_the_tools_are_there():
    assert all(shutil.which(tool) for tool in ("pg_dump", "pg_restore", "psql"))
