"""Make backups, on demand and on schedule, and remove the old ones."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.app_version import app_version
from app.db import session as db_session
from app.domain.backups import archive, config, folder, postgres
from app.domain.backups.errors import BackupError
from app.domain.backups.folder import BEFORE_RESTORE, SCHEDULED, BackupFile, Task
from app.domain.backups.s3 import Bucket
from app.domain.storage.service import StorageService

logger = logging.getLogger(__name__)

RETRY_AFTER = timedelta(hours=1)
# While backups keep failing, remind once a day.
REMIND_AFTER = timedelta(hours=23)


def uploads_in_s3() -> bool:
    return StorageService().backend == "s3"


def uploaded_files() -> Iterator[tuple[str, Path]]:
    if uploads_in_s3():
        return
    root = StorageService()._local_root()
    for path in sorted(root.rglob("*")):
        key = path.relative_to(root)
        if path.is_file() and not path.is_symlink() and not any(part.startswith(".") for part in key.parts):
            yield key.as_posix(), path


def _manifest(db: Session) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "format": archive.FORMAT,
        "app_version": app_version(),
        "migration": postgres.migration(db),
        "postgres_version": postgres.major_version(db),
        "created_at": now.isoformat(timespec="seconds"),
        "created_at_epoch": int(now.timestamp()),
        # With uploads in S3, the bucket keeps them and the backup has only the database.
        "uploads": "s3" if uploads_in_s3() else "included",
    }


def _write(target: Path, manifest: dict[str, Any], dump: Path, key: str | None) -> None:
    environment = config.environment() if key else None
    with target.open("wb") as handle:
        os.fchmod(handle.fileno(), 0o600)
        with archive.encrypting(handle, key) as output:
            archive.write(output, manifest, dump, uploaded_files(), environment)
        handle.flush()
        os.fsync(handle.fileno())


def create(kind: str, task: Task, *, keep_dump: Path | None = None) -> str:
    """Make one backup and give its name. One made before a restore stays on this server only."""
    with db_session.SessionLocal() as db:
        settings = config.load(db)
        manifest = _manifest(db)
    with folder.saving(), folder.work_folder() as work:
        if kind != BEFORE_RESTORE:
            task.step("database")
        dump = keep_dump or work / "database.dump"
        postgres.dump(dump)
        if kind != BEFORE_RESTORE:
            task.step("files")
        name = folder.new_name(kind)
        server_key = config.key_for(settings, config.SERVER)
        unfinished = work / "backup"
        _write(unfinished, manifest, dump, server_key)
        saved = folder.root() / folder.file_name(name, encrypted=bool(server_key))
        unfinished.replace(saved)

        if settings[config.S3]["enabled"] and kind != BEFORE_RESTORE:
            task.step("s3")
            s3_key = config.key_for(settings, config.S3)
            source = saved
            if s3_key != server_key:
                source = work / "backup-for-s3"
                _write(source, manifest, dump, s3_key)
            with source.open("rb") as handle:
                Bucket(settings[config.S3]).upload(folder.file_name(name, encrypted=bool(s3_key)), handle)
    return name


def _old(backups: list[BackupFile], settings: dict[str, Any]) -> list[BackupFile]:
    """All but the newest automatic backups. Those made by hand or uploaded stay."""
    automatic = [backup for backup in backups if backup.kind in (SCHEDULED, BEFORE_RESTORE)]
    return automatic[settings["schedule"]["keep"] :]


def _remove_old_here(settings: dict[str, Any], slot: datetime) -> None:
    # Each try that could not be copied to S3 left a file. Only the last one is useful.
    tries = [backup for backup in folder.backups() if backup.kind == SCHEDULED and backup.created_at >= slot]
    for backup in tries[1:]:
        folder.path_of(backup).unlink(missing_ok=True)
    for backup in _old(folder.backups(), settings):
        folder.path_of(backup).unlink(missing_ok=True)


def _remove_old_in_s3(settings: dict[str, Any]) -> None:
    if settings[config.S3]["enabled"]:
        bucket = Bucket(settings[config.S3])
        for backup in _old(bucket.backups(), settings):
            bucket.delete(backup)


def back_up_now(task: Task) -> None:
    """What the button does. ``task`` was started by the request."""
    from app.domain.realtime.events import emit_realtime_event

    with task:
        try:
            create(folder.MANUAL, task)
        except Exception as exc:
            _record_failure(_as_backup_error(exc))
        else:
            _record_success()
    emit_realtime_event("backups.updated", {"entity": "backup", "action": "create"})


def _as_backup_error(exc: Exception) -> BackupError:
    if isinstance(exc, BackupError):
        logger.error("Backup failed: %s", exc)
        return exc
    logger.exception("Backup failed", exc_info=exc)
    return BackupError("failed", str(exc))


def _record_success(**changes: Any) -> None:
    with db_session.SessionLocal() as db:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        config.save_status(db, last_success_at=now, last_error=None, notified_at=None, **changes)


def _record_failure(error: BackupError) -> None:
    with db_session.SessionLocal() as db:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        config.save_status(db, last_error={"code": error.code, "detail": error.detail, "at": now})


# ── On schedule ──────────────────────────────────────────────────────────────


def _due(db: Session, now: datetime) -> datetime | None:
    """The moment that a backup is due for, or None."""
    schedule = config.load(db)["schedule"]
    if not schedule["enabled"] or (config.paused(db) or {}).get("backups"):
        return None
    slot = config.latest_slot(schedule, now)
    status = config.load_status(db)
    done = config.parse_time(status["last_slot_at"])
    if done is not None and done >= slot:
        return None
    failed_at = config.parse_time((status["last_error"] or {}).get("at"))
    if failed_at is not None and slot <= failed_at and now - failed_at < RETRY_AFTER:
        return None
    return slot


def start_if_due() -> None:
    """Called every minute. The backup runs in its own thread, so the other jobs don't wait for it."""
    with db_session.SessionLocal() as db:
        if _due(db, datetime.now(UTC)) is None:
            return
    try:
        task = Task("backup")
    except BackupError as exc:
        if exc.code == "busy":
            return
        _scheduled_failed(exc)
        return
    threading.Thread(target=run_scheduled, args=(task,), name="scheduled-backup", daemon=True).start()


def run_scheduled(task: Task) -> None:
    with task:
        try:
            with db_session.SessionLocal() as db:
                # Another worker can have made it since we looked.
                slot = _due(db, datetime.now(UTC))
                settings = config.load(db)
            if slot is None:
                return
            try:
                create(SCHEDULED, task)
            finally:
                # Also while S3 can't be reached, or the tries would fill the disk.
                _remove_old_here(settings, slot)
            _record_success(last_slot_at=slot.isoformat())
        except Exception as exc:
            _scheduled_failed(_as_backup_error(exc))
            return
        try:
            _remove_old_in_s3(settings)
        except Exception as exc:
            _record_failure(_as_backup_error(exc))


def _scheduled_failed(error: BackupError) -> None:
    from app.domain.notifications.events import backup_failed

    _record_failure(error)
    with db_session.SessionLocal() as db:
        status = config.load_status(db)
        now = datetime.now(UTC)
        notified_at = config.parse_time(status["notified_at"])
        if notified_at is not None and now - notified_at < REMIND_AFTER:
            return
        config.save_status(db, notified_at=now.isoformat(timespec="seconds"))
    backup_failed(str(error), status["last_success_at"])
