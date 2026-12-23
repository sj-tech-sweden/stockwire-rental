"""Put a backup back: check it, close the app, replace the database and the files, open the app."""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy.orm import Session

from app.db import session as db_session
from app.domain.backups import archive, config, folder, postgres
from app.domain.backups.errors import BackupError
from app.domain.backups.folder import BEFORE_RESTORE, Task
from app.domain.backups.s3 import Bucket
from app.domain.backups.stale_work import stop_checking
from app.domain.backups.service import create, uploaded_files, uploads_in_s3
from app.domain.storage.service import StorageService

logger = logging.getLogger(__name__)

# Requests that already run get this long to finish. After that, their database connections are closed.
CLOSING_SECONDS = 3
_PIECE = 1024 * 1024


@contextmanager
def _opened(name: str, db: Session | None = None) -> Iterator[BinaryIO]:
    """The backup as a stream, from this server if it is here and otherwise from S3."""
    here = folder.find(name)
    if here is not None:
        with folder.path_of(here).open("rb") as handle:
            yield handle
        return
    settings = config.load(db)[config.S3] if db is not None else None
    if settings and settings["enabled"]:
        bucket = Bucket(settings)
        there = next((backup for backup in bucket.backups() if backup.name == name), None)
        if there is not None:
            body = bucket.open(there)
            try:
                yield body
            finally:
                body.close()
            return
    raise BackupError("not_found")


def check_version(manifest: dict[str, Any], db: Session) -> None:
    if not postgres.knows_migration(manifest["migration"]):
        raise BackupError("newer_version", str(manifest.get("app_version") or ""))
    made_with = manifest.get("postgres_version")
    if isinstance(made_with, int) and made_with > postgres.major_version(db):
        raise BackupError("newer_postgres", str(made_with))


def inspect(db: Session, name: str, key: str | None) -> dict[str, Any]:
    """What a backup holds, read from its first lines. The rest is checked when a restore starts."""
    keys = [key] if key else config.known_keys(config.load(db))
    with _opened(name, db) as source:
        manifest, environment = archive.read_manifest(archive.open_stream(source, keys))
    check_version(manifest, db)
    return {
        "app_version": str(manifest.get("app_version") or ""),
        "created_at": str(manifest.get("created_at") or ""),
        "postgres_version": manifest.get("postgres_version"),
        "uploads": "included" if manifest.get("uploads") == "included" else "s3",
        "environment": config.environment_to_copy(environment),
    }


class _Files:
    """Puts uploaded files back. Until ``finish``, no file that was there before is changed."""

    def __init__(self, work: Path) -> None:
        self._work = work
        self._storage = StorageService()
        self._added: list[Path] = []
        self._replacements: list[tuple[Path, Path]] = []

    def add(self, stream: BinaryIO, checksums: dict[str, str]) -> None:
        with archive.reading():
            for name, content in archive.members(stream):
                if name.startswith(archive.UPLOADS):
                    key = archive.safe_key(name.removeprefix(archive.UPLOADS))
                    if uploads_in_s3():
                        client, bucket, object_key = self._storage._s3_client_and_key(key)
                        with (self._work / "upload").open("w+b") as copy:
                            shutil.copyfileobj(content, copy, _PIECE)
                            copy.seek(0)
                            client.upload_fileobj(
                                copy,
                                bucket,
                                object_key,
                                ExtraArgs={
                                    "ContentType": mimetypes.guess_type(key)[0] or "application/octet-stream"
                                },
                            )
                    else:
                        self._add_local(key, content, checksums[name])

    def _add_local(self, key: str, content: BinaryIO, checksum: str) -> None:
        root = self._storage._local_root()
        target = root / key
        if not target.resolve().is_relative_to(root):
            raise BackupError("damaged", f"Unsafe file name {key!r}")
        exists = target.is_file()
        if exists:
            with target.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() == checksum:
                    return
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f".{target.name}.restoring")
        self._added.append(part)
        with part.open("wb") as handle:
            shutil.copyfileobj(content, handle, _PIECE)
        if exists:
            self._replacements.append((part, target))
        else:
            part.replace(target)
            self._added[-1] = target

    def finish(self, checksums: dict[str, str], *, remove_others: bool) -> None:
        for part, target in self._replacements:
            part.replace(target)
        if remove_others and not uploads_in_s3():
            # Files from after the backup. The copy made before this restore has them.
            for key, path in list(uploaded_files()):
                if archive.UPLOADS + key not in checksums:
                    path.unlink(missing_ok=True)

    def undo(self) -> None:
        for path in self._added:
            path.unlink(missing_ok=True)


def _sql_after_load(kept: dict[str, str], *, backups_paused: bool) -> str:
    """Signs everyone out, keeps this server's backup settings, and pauses what talks to others."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    # Backup settings that came with the backup belong to another server. Running them could remove
    # that server's backups from their shared bucket.
    pause = {"at": now, "backups": backups_paused or config.SETTINGS_KEY not in kept}
    values = {**kept, config.PAUSED_KEY: json.dumps(pause)}
    lines = [
        "DELETE FROM public.sessions;",
        "DELETE FROM public.mcp_oauth_refresh_tokens;",
        "DELETE FROM public.mcp_oauth_codes;",
    ]
    for key, value in values.items():
        lines.append(
            "INSERT INTO public.app_settings (key, value_json, created_at, updated_at) "
            f"VALUES ({postgres.quote(key)}, {postgres.quote(value)}, now(), now()) "
            "ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json, updated_at = now();"
        )
    return "\n".join(lines)


def run(task: Task, restore_id: str, name: str, key: str | None, *, setup: bool) -> None:
    """``task`` was started by the request. ``setup`` is a server without any users yet."""
    from app.domain.realtime.events import emit_realtime_event

    stop_checking()
    error: BackupError | None = None
    undone = True
    with task:
        try:
            _restore(task, restore_id, name, key, setup=setup)
        except _NotUndone as exc:
            error, undone = exc.error, False
        except BackupError as exc:
            error = exc
        except Exception as exc:
            logger.exception("Restore failed")
            error = BackupError("failed", str(exc))
        if error is not None:
            logger.error("Restore of %s failed: %s", name, error)
        with folder.saving():
            folder.record_restore(restore_id, name, error, undone=undone)
    emit_realtime_event("backups.updated", {"entity": "restore", "action": "finished", "id": restore_id})


class _NotUndone(Exception):
    def __init__(self, error: BackupError) -> None:
        super().__init__(str(error))
        self.error = error


def _restore(task: Task, restore_id: str, name: str, key: str | None, *, setup: bool) -> None:
    from app.domain.realtime.events import emit_realtime_event

    with folder.work_folder() as work, folder.saving():
        with db_session.SessionLocal() as db:
            keys = [key] if key else config.known_keys(config.load(db))
            here = folder.find(name)
            path = folder.path_of(here) if here else work / "downloaded"
            if here is None:
                task.step("downloading")
                with _opened(name, db) as source, path.open("wb") as target:
                    shutil.copyfileobj(source, target, _PIECE)
        # Nothing is changed until all of the file was read and found to be whole.
        task.step("checking")
        dump = work / "database.dump"
        with path.open("rb") as source:
            manifest, checksums = archive.check(archive.open_stream(source, keys), dump)
        with db_session.SessionLocal() as db:
            check_version(manifest, db)

        task.step("closing", closed=True)
        emit_realtime_event("backups.updated", {"entity": "restore", "action": "started"})
        time.sleep(CLOSING_SECONDS)

        previous = work / "previous.dump"
        if setup:
            postgres.dump(previous)
        else:
            task.step("saving")
            create(BEFORE_RESTORE, task, keep_dump=previous)
        with db_session.SessionLocal() as db:
            kept = config.raw_values(db)
            backups_paused = bool((config.paused(db) or {}).get("backups"))

        files = _Files(work)
        replaced = False
        try:
            task.step("files")
            with path.open("rb") as source:
                files.add(archive.open_stream(source, keys), checksums)
            task.step("database")
            folder.record_replacing(restore_id)
            postgres.load(dump, _sql_after_load(kept, backups_paused=backups_paused))
            replaced = True
            task.step("upgrading")
            postgres.upgrade()
            _add_missing_defaults()
        except Exception as exc:
            try:
                task.step("undoing")
            except OSError:
                pass  # A full disk must not keep the earlier data from coming back.
            files.undo()
            if replaced:
                try:
                    postgres.load(previous)
                except Exception as second:
                    logger.exception("Could not put the earlier database back")
                    raise _NotUndone(BackupError("not_undone", f"{exc}; {second}")) from exc
            raise
        try:
            files.finish(checksums, remove_others=manifest.get("uploads") == "included")
        except OSError:
            # The data is back. A file too many is no reason to call the restore failed.
            logger.exception("Could not clean up the uploads folder after the restore")


def _add_missing_defaults() -> None:
    """What every start adds, for a backup from a version that didn't have it yet."""
    from app.db.startup_seed import seed_defaults

    seed_defaults()
