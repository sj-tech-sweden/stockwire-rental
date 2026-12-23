"""The backup folder: the backups on this server, and what is running right now.

What runs is kept in files here and not in the database, because a restore replaces the database.
Several backend containers must share this folder, like they share the uploads.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.app_version import app_version
from app.config import settings
from app.domain.backups.errors import BackupError

MANUAL, SCHEDULED, BEFORE_RESTORE, UPLOADED = "manual", "scheduled", "before_restore", "uploaded"

# The name says everything the list shows, also for a file in S3.
_NAME = re.compile(
    r"stockwire-(?P<time>\d{8}-\d{6})-(?P<version>[0-9A-Za-z.+]{1,40})"
    r"-(?P<kind>manual|scheduled|before_restore|uploaded)"
)
_FILE = re.compile(rf"(?P<name>{_NAME.pattern})\.tar(?P<age>\.age)?")

_TASK = "task.json"
_RESTORES = "restores.json"
_HEARTBEAT_SECONDS = 10
# A task that hasn't shown a sign of life for this long was stopped, for example by a restart.
_STALE_SECONDS = 60
# The app tries a piece again for a few minutes.
_UPLOAD_ABANDONED_SECONDS = 1800


@dataclass(frozen=True)
class BackupFile:
    name: str
    created_at: datetime
    version: str
    kind: str
    encrypted: bool
    size: int

    @property
    def file_name(self) -> str:
        return file_name(self.name, encrypted=self.encrypted)


def file_name(name: str, *, encrypted: bool) -> str:
    return f"{name}.tar.age" if encrypted else f"{name}.tar"


def new_name(kind: str, now: datetime | None = None) -> str:
    version = re.sub(r"[^0-9A-Za-z.+]", ".", app_version())[:40]
    return f"stockwire-{(now or datetime.now(UTC)):%Y%m%d-%H%M%S}-{version}-{kind}"


def is_name(name: str) -> bool:
    return _NAME.fullmatch(name) is not None


def parse(filename: str, size: int) -> BackupFile | None:
    match = _FILE.fullmatch(filename)
    if match is None:
        return None
    try:
        created_at = datetime.strptime(match["time"], "%Y%m%d-%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None
    return BackupFile(match["name"], created_at, match["version"], match["kind"], bool(match["age"]), size)


def root() -> Path:
    path = Path(settings.backup_local_path or "./data/backups").expanduser().resolve()
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError("folder_not_writable", str(exc)) from exc
    return path


def backups() -> list[BackupFile]:
    """Newest first."""
    found = []
    for entry in os.scandir(root()):
        backup = parse(entry.name, entry.stat().st_size) if entry.is_file() else None
        if backup is not None:
            found.append(backup)
    return sorted(found, key=lambda backup: backup.created_at, reverse=True)


def find(name: str) -> BackupFile | None:
    return next((backup for backup in backups() if backup.name == name), None)


def path_of(backup: BackupFile) -> Path:
    return root() / backup.file_name


@contextmanager
def saving() -> Iterator[None]:
    """Around everything that writes to the folder: says what is wrong with it."""
    try:
        yield
    except PermissionError as exc:
        raise BackupError("folder_not_writable", str(exc)) from exc
    except OSError as exc:
        if exc.errno in (28, 122):  # No space left, or over the quota
            raise BackupError("disk_full", str(exc)) from exc
        raise


@contextmanager
def work_folder() -> Iterator[Path]:
    """A place for unfinished files, removed afterwards."""
    with saving():
        path = Path(tempfile.mkdtemp(prefix=".work-", dir=root()))
        try:
            yield path
        finally:
            shutil.rmtree(path, ignore_errors=True)


def _write_json(path: Path, content: dict[str, Any]) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.part")
    part.write_text(json.dumps(content))
    part.replace(path)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        content = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


# ── What runs now ────────────────────────────────────────────────────────────


class Task:
    """A backup or a restore. Only one runs at a time, also with several workers and containers."""

    def __init__(self, kind: str) -> None:
        self._path = root() / _TASK
        self._state: dict[str, Any] = {"kind": kind, "step": "starting", "closed": False}
        with saving(), (root() / ".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if current_task() is not None:
                raise BackupError("busy")
            _remove_leftovers()
            _write_json(self._path, self._state)
        self._stop = threading.Event()
        threading.Thread(target=self._beat, name="backup-heartbeat", daemon=True).start()

    def _beat(self) -> None:
        while not self._stop.wait(_HEARTBEAT_SECONDS):
            try:
                os.utime(self._path)
            except OSError:
                pass  # Tried again in a moment.

    def step(self, step: str, *, closed: bool | None = None) -> None:
        """``closed`` keeps everyone out of the app while the database is replaced."""
        self._state["step"] = step
        if closed is not None:
            self._state["closed"] = closed
        _write_json(self._path, self._state)

    def finish(self) -> None:
        self._stop.set()
        self._path.unlink(missing_ok=True)

    def __enter__(self) -> Task:
        return self

    def __exit__(self, *_: object) -> None:
        self.finish()


def current_task() -> dict[str, Any] | None:
    path = Path(settings.backup_local_path or "./data/backups").expanduser() / _TASK
    try:
        age_seconds = time.time() - path.stat().st_mtime
    except OSError:
        return None
    if age_seconds > _STALE_SECONDS:
        return None
    return _read_json(path) or None


def is_closed() -> bool:
    """Whether the app is closed because the database is being replaced. Asked on every request."""
    task = current_task()
    return task is not None and bool(task.get("closed"))


def _remove_leftovers() -> None:
    """Unfinished files of a task that was stopped, and uploads that nobody finished."""
    remove_abandoned_uploads()
    for entry in os.scandir(root()):
        if entry.name.startswith(".work-"):
            shutil.rmtree(entry.path, ignore_errors=True)
        elif entry.name.endswith(".part") and time.time() - entry.stat().st_mtime > 86400:
            Path(entry.path).unlink(missing_ok=True)


def upload_path(upload_id: str) -> Path:
    return root() / f".upload-{upload_id}.part"


def remove_abandoned_uploads() -> None:
    """Uploads without a new piece for a while. They can be large, and nobody sees them."""
    for path in root().glob(".upload-*.part"):
        try:
            if time.time() - path.stat().st_mtime > _UPLOAD_ABANDONED_SECONDS:
                path.unlink()
        except FileNotFoundError:
            pass  # Finished or removed just now.


# ── Earlier restores ─────────────────────────────────────────────────────────

_restores_seen: tuple[int, dict[str, Any]] = (0, {})


def restores() -> dict[str, Any]:
    """``last`` is the latest try, ``data`` the one that the data in use came from. Asked on every request."""
    global _restores_seen
    path = Path(settings.backup_local_path or "./data/backups").expanduser() / _RESTORES
    try:
        changed = path.stat().st_mtime_ns
    except OSError:
        return {}
    if _restores_seen[0] != changed:
        _restores_seen = (changed, _read_json(path))
    return _restores_seen[1]


def record_replacing(restore_id: str) -> None:
    """Called just before the database is replaced, so that it also counts if the server stops then."""
    before = restores()
    _write_json(
        root() / _RESTORES,
        {**before, "data": {"id": restore_id, "at": time.time()}, "data_before": before.get("data")},
    )


def record_restore(restore_id: str, backup: str, error: BackupError | None, *, undone: bool = True) -> None:
    """``undone`` is False when a failed restore left the app without its earlier data."""
    entry = {
        "id": restore_id,
        "backup": backup,
        "at": time.time(),
        "error": error.code if error else None,
        "detail": error.detail if error else "",
        "undone": undone,
    }
    content = {**restores(), "last": entry}
    before = content.pop("data_before", None)
    if error is not None and undone and (content.get("data") or {}).get("id") == restore_id:
        content["data"] = before
    _write_json(root() / _RESTORES, content)


def data_id() -> str:
    """Another value each time that the data was replaced."""
    return str((restores().get("data") or {}).get("id") or "")


def restored_at() -> float:
    """When the data was last replaced, or 0. Whoever signed in before that must sign in again."""
    return float((restores().get("data") or {}).get("at") or 0)
