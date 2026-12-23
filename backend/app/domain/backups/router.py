"""Backup and restore (/api/v1/backups). For admins, and for a new server that has no users yet."""

from __future__ import annotations

import re
import secrets
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import bearer, get_current_user, require_admin, require_profile
from app.domain.auth.models import User
from app.domain.auth.security import verify_password
from app.domain.backups import config, folder, restore, service
from app.domain.backups.errors import BackupError
from app.domain.backups.folder import BackupFile, Task
from app.domain.backups.s3 import Bucket
from app.domain.realtime.events import emit_realtime_event

router = APIRouter(prefix="/backups", tags=["backups"])
limiter = Limiter(key_func=get_remote_address, enabled=settings.app_env != "test")

DOWNLOAD = "backup_download"
MAX_PIECE_BYTES = 8 * 1024 * 1024
# Leave the server some room: a full disk stops the database too.
MIN_FREE_BYTES = 512 * 1024 * 1024

_STATUS_CODES = {"busy": 409, "not_found": 404, "folder_not_writable": 500, "disk_full": 507, "s3_failed": 502}


@contextmanager
def _answering() -> Iterator[None]:
    """Turns a BackupError into an answer with its code, which the app translates."""
    try:
        yield
    except BackupError as exc:
        raise HTTPException(_STATUS_CODES.get(exc.code, 422), {"code": exc.code, "message": str(exc)}) from exc


def backup_admin(current_user: User = Depends(require_admin)) -> User:
    # A backup holds everything, also what an API key can't read elsewhere, such as password hashes.
    require_profile(current_user)
    return current_user


def _is_new_server(db: Session) -> bool:
    return db.scalar(select(User.id).limit(1)) is None


def admin_or_setup(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """An admin, or None on a server without users: whoever sets it up may start from a backup."""
    if _is_new_server(db):
        return None
    return backup_admin(require_admin(get_current_user(request, creds, db)))


Admin = Annotated[User, Depends(backup_admin)]
AdminOrSetup = Annotated[User | None, Depends(admin_or_setup)]
Database = Annotated[Session, Depends(get_db)]


# ── The list ─────────────────────────────────────────────────────────────────


class Copy(BaseModel):
    place: Literal["server", "s3"]
    encrypted: bool
    size: int


class BackupRead(BaseModel):
    name: str
    created_at: datetime
    version: str
    kind: str
    copies: list[Copy]


class ErrorRead(BaseModel):
    code: str
    detail: str = ""


class BackupList(BaseModel):
    backups: list[BackupRead]
    # The bucket could not be read, so the list shows only this server.
    s3_error: ErrorRead | None = None


class Overview(BaseModel):
    task: dict[str, Any] | None
    last_success_at: datetime | None
    last_error: dict[str, Any] | None
    # The other systems wait after a restore, until an admin has looked at them.
    paused: bool
    uploads_in_s3: bool


def _listed(files: list[tuple[str, BackupFile]]) -> list[BackupRead]:
    found: dict[str, BackupRead] = {}
    for place, file in files:
        entry = found.setdefault(
            file.name,
            BackupRead(name=file.name, created_at=file.created_at, version=file.version, kind=file.kind, copies=[]),
        )
        entry.copies.append(Copy(place=place, encrypted=file.encrypted, size=file.size))
    return sorted(found.values(), key=lambda entry: entry.created_at, reverse=True)


@router.get("", response_model=BackupList)
def list_backups(user: AdminOrSetup, db: Database) -> BackupList:
    with _answering():
        files = [("server", file) for file in folder.backups()]
    s3 = config.load(db)["s3"]
    error = None
    if user is not None and s3["enabled"]:
        try:
            files += [("s3", file) for file in Bucket(s3).backups()]
        except BackupError as exc:
            error = ErrorRead(code=exc.code, detail=exc.detail)
    return BackupList(backups=_listed(files), s3_error=error)


@router.get("/overview", response_model=Overview)
def overview(_: Admin, db: Database) -> Overview:
    state = config.load_status(db)
    return Overview(
        task=folder.current_task(),
        last_success_at=state["last_success_at"],
        last_error=state["last_error"],
        paused=config.paused(db) is not None,
        uploads_in_s3=service.uploads_in_s3(),
    )


@router.post("/resume", status_code=status.HTTP_204_NO_CONTENT)
def resume_after_restore(_: Admin, db: Database) -> None:
    config.resume(db)
    emit_realtime_event("backups.updated", {"entity": "pause", "action": "delete"})


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def back_up_now(_: Admin, db: Database, background: BackgroundTasks) -> dict:
    with _answering():
        task = Task("backup")
    db.close()  # The work can take minutes, and this connection isn't needed for it.
    background.add_task(service.back_up_now, task)
    emit_realtime_event("backups.updated", {"entity": "backup", "action": "start"})
    return {"started": True}


def _s3_file(db: Session, name: str) -> tuple[Bucket, BackupFile] | None:
    s3 = config.load(db)["s3"]
    if not s3["enabled"]:
        return None
    bucket = Bucket(s3)
    file = next((file for file in bucket.backups() if file.name == name), None)
    return (bucket, file) if file else None


@router.delete("/files/{name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_backup(name: str, _: Admin, db: Database) -> None:
    """Remove it from the server and from S3."""
    with _answering():
        if folder.current_task() is not None:
            raise BackupError("busy")
        here = folder.find(name)
        # First the copy here: with S3 out of reach, that one can still make room on the disk.
        if here is not None:
            with folder.saving():
                folder.path_of(here).unlink(missing_ok=True)
            emit_realtime_event("backups.updated", {"entity": "backup", "action": "delete", "id": name})
        there = _s3_file(db, name)
        if there is not None:
            there[0].delete(there[1])
            emit_realtime_event("backups.updated", {"entity": "backup", "action": "delete", "id": name})
        if here is None and there is None:
            raise BackupError("not_found")


# ── Download ─────────────────────────────────────────────────────────────────


@router.post("/files/{name}/download-link")
def create_download_link(name: str, place: Literal["server", "s3"], user: Admin) -> dict[str, str]:
    """An address that works for two minutes, so that the browser can save a large file itself."""
    if not folder.is_name(name):
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "not_found", "message": "not_found"})
    claims = {
        "sub": str(user.id),
        "purpose": DOWNLOAD,
        "name": name,
        "place": place,
        "exp": datetime.now(UTC) + timedelta(minutes=2),
    }
    token = jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return {"path": f"/api/v1/backups/download?token={token}"}


@router.get("/download")
def download_backup(token: str, db: Database) -> Response:
    try:
        claims = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "The link has expired") from exc
    if claims.get("purpose") != DOWNLOAD:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a download link")
    with _answering():
        if claims["place"] == "server":
            file = folder.find(claims["name"])
            if file is None:
                raise BackupError("not_found")
            return FileResponse(folder.path_of(file), media_type="application/octet-stream", filename=file.file_name)
        found = _s3_file(db, claims["name"])
        if found is None:
            raise BackupError("not_found")
        bucket, file = found
        body = bucket.open(file)
        db.close()
        return StreamingResponse(
            iter(lambda: body.read(1024 * 1024), b""),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{file.file_name}"',
                "Content-Length": str(file.size),
            },
        )


# ── Settings ─────────────────────────────────────────────────────────────────


class Schedule(BaseModel):
    enabled: bool = False
    frequency: Literal["daily", "weekly"] = "daily"
    # Monday is 0.
    weekday: int = Field(0, ge=0, le=6)
    time: str = Field("03:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = "UTC"
    keep: int = Field(14, ge=1, le=365)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, ValueError, OSError) as exc:
            raise ValueError("Unknown time zone") from exc
        return value


class ServerRead(BaseModel):
    encrypt: bool


class S3Read(BaseModel):
    enabled: bool
    endpoint_url: str
    region: str
    bucket: str
    prefix: str
    access_key_id: str
    has_secret_access_key: bool
    encrypt: bool


class SettingsRead(BaseModel):
    schedule: Schedule
    server: ServerRead
    s3: S3Read


class ServerUpdate(BaseModel):
    encrypt: bool = False
    # Only when encryption is turned on: the new key, which the user has saved.
    key: str | None = Field(None, min_length=20, max_length=200)


class S3Update(ServerUpdate):
    enabled: bool = False
    endpoint_url: str = Field("", max_length=500)
    region: str = Field("", max_length=100)
    bucket: str = Field("", max_length=255)
    prefix: str = Field("stockwire-backups", max_length=255)
    access_key_id: str = Field("", max_length=255)
    # Left out: keep the saved one.
    secret_access_key: str | None = Field(None, max_length=500)

    @field_validator("endpoint_url", "region", "bucket", "prefix", "access_key_id")
    @classmethod
    def _trimmed(cls, value: str) -> str:
        return value.strip()

    @field_validator("endpoint_url")
    @classmethod
    def _web_address(cls, value: str) -> str:
        if value and (urlparse(value).scheme not in ("http", "https") or not urlparse(value).hostname):
            raise ValueError("Must start with https:// or http://")
        return value


class SettingsUpdate(BaseModel):
    schedule: Schedule
    server: ServerUpdate
    s3: S3Update


def _shown(stored: dict[str, Any]) -> SettingsRead:
    s3 = stored["s3"]
    return SettingsRead(
        schedule=stored["schedule"],
        server=stored["server"],
        s3={**s3, "has_secret_access_key": bool(s3["secret_access_key"])},
    )


@router.get("/settings", response_model=SettingsRead)
def get_backup_settings(_: Admin, db: Database) -> SettingsRead:
    return _shown(config.load(db))


def _s3_with_changes(stored: dict[str, Any], payload: S3Update) -> dict[str, Any]:
    changes = payload.model_dump(exclude={"key", "encrypt"})
    if not changes["secret_access_key"]:
        changes["secret_access_key"] = stored["secret_access_key"]
        # Never send the saved secret to another address than the one it was entered for.
        if changes["endpoint_url"] != stored["endpoint_url"] and stored["secret_access_key"]:
            raise BackupError("secret_needed")
    return {**stored, **changes}


@router.put("/settings", response_model=SettingsRead)
def update_backup_settings(payload: SettingsUpdate, _: Admin, db: Database) -> SettingsRead:
    stored = config.load(db)
    with _answering():
        s3 = _s3_with_changes(stored["s3"], payload.s3)
        if s3["enabled"] and not s3["bucket"]:
            raise BackupError("bucket_needed")
        updated = {**stored, "server": dict(stored["server"]), "s3": s3, "schedule": payload.schedule.model_dump()}
        for place, change in (("server", payload.server), ("s3", payload.s3)):
            target = updated[place]
            if change.encrypt and change.key and change.key.strip() != target["key"]:
                _retire_key(updated, target)
                target["key"] = change.key.strip()
            elif not change.encrypt:
                _retire_key(updated, target)
            target["encrypt"] = change.encrypt
            if change.encrypt and not target["key"]:
                raise BackupError("key_needed")
    config.save(db, updated)
    if updated["schedule"]["enabled"] and updated["schedule"] != stored["schedule"]:
        # Start at the next time, not at once for the one that has passed today.
        config.save_status(db, last_slot_at=datetime.now(UTC).isoformat())
    emit_realtime_event("backups.updated", {"entity": "settings", "action": "update"})
    return _shown(updated)


def _retire_key(updated: dict[str, Any], target: dict[str, Any]) -> None:
    if target["key"]:
        updated["old_keys"] = [*(key for key in updated["old_keys"] if key != target["key"]), target["key"]]
        target["key"] = ""


@router.post("/settings/new-key")
def suggest_key(_: Admin) -> dict[str, str]:
    """A new key to show. It is used once the settings are saved with it."""
    return {"key": config.new_key()}


class PasswordCheck(BaseModel):
    password: str = Field("", max_length=1000)


def _check_password(user: User, password: str) -> None:
    # Someone who signs in through single sign-on has no password here.
    if user.auth_source == "local" and not verify_password(password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "wrong_password", "message": "Wrong password"})


@router.post("/settings/keys")
@limiter.limit("5/minute")
def show_keys(request: Request, payload: PasswordCheck, user: Admin, db: Database) -> dict[str, str | None]:
    """The keys in use, for someone who lost their copy."""
    _check_password(user, payload.password)
    stored = config.load(db)
    return {place: config.key_for(stored, place) for place in ("server", "s3")}


@router.post("/settings/test-s3", status_code=status.HTTP_204_NO_CONTENT)
def test_s3(payload: S3Update, _: Admin, db: Database) -> None:
    with _answering():
        s3 = _s3_with_changes(config.load(db)["s3"], payload)
        if not s3["bucket"]:
            raise BackupError("bucket_needed")
        Bucket(s3).test()


# ── Upload a backup file, in pieces so that it fits through any proxy ─────────


class UploadStart(BaseModel):
    filename: str = Field("", max_length=300)
    size: int = Field(gt=0)


_UPLOAD_ID = re.compile(r"[0-9a-f]{32}")


def _upload_path(upload_id: str) -> Path:
    if not _UPLOAD_ID.fullmatch(upload_id):
        raise BackupError("not_found")
    return folder.upload_path(upload_id)


@router.post("/uploads", status_code=status.HTTP_201_CREATED)
def start_upload(payload: UploadStart, _: AdminOrSetup) -> dict[str, Any]:
    with _answering(), folder.saving():
        folder.remove_abandoned_uploads()
        if shutil.disk_usage(folder.root()).free < payload.size + MIN_FREE_BYTES:
            raise BackupError("disk_full")
        upload_id = secrets.token_hex(16)
        _upload_path(upload_id).touch(mode=0o600)
    return {"id": upload_id, "piece_bytes": MAX_PIECE_BYTES // 2}


@router.put("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def upload_piece(upload_id: str, offset: int, request: Request, _: AdminOrSetup) -> None:
    piece = bytearray()
    async for data in request.stream():
        piece += data
        if len(piece) > MAX_PIECE_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "The piece is too large")

    def save() -> None:
        with _answering(), folder.saving():
            path = _upload_path(upload_id)
            if not path.is_file():
                raise BackupError("not_found")
            # A piece that is sent again after a lost answer lands in the same place.
            if not 0 <= offset <= path.stat().st_size:
                raise BackupError("upload_incomplete")
            with path.open("r+b") as handle:
                handle.seek(offset)
                handle.write(piece)

    await run_in_threadpool(save)


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_upload(upload_id: str, _: AdminOrSetup) -> None:
    with _answering(), folder.saving():
        _upload_path(upload_id).unlink(missing_ok=True)


@router.post("/uploads/{upload_id}/finish")
def finish_upload(upload_id: str, payload: UploadStart, _: AdminOrSetup) -> dict[str, str]:
    """Add the file to the list. What is in it is checked before a restore."""
    from app.domain.backups import age

    with _answering(), folder.saving():
        path = _upload_path(upload_id)
        if not path.is_file():
            raise BackupError("not_found")
        if path.stat().st_size != payload.size:
            raise BackupError("upload_incomplete")
        with path.open("rb") as handle:
            encrypted = handle.read(len(age.MAGIC)) == age.MAGIC
        original = folder.parse(Path(payload.filename).name, payload.size)
        # Its own time and version, but not its kind: automatic backups are removed after a while.
        name = f"{original.name.removesuffix(original.kind)}{folder.UPLOADED}" if original else ""
        if not name or folder.find(name) is not None:
            name = folder.new_name(folder.UPLOADED)
        path.replace(folder.root() / folder.file_name(name, encrypted=encrypted))
    emit_realtime_event("backups.updated", {"entity": "backup", "action": "create", "id": name})
    return {"name": name}


# ── Restore ──────────────────────────────────────────────────────────────────


class InspectRequest(BaseModel):
    key: str | None = Field(None, max_length=200)


class BackupContent(BaseModel):
    app_version: str
    created_at: str
    postgres_version: int | None
    # "s3": the uploaded files are in a bucket, and not in the backup.
    uploads: Literal["included", "s3"]
    # Lines for infra/env/.env that this server doesn't have.
    environment: list[str]


class RestoreRequest(InspectRequest):
    password: str = Field("", max_length=1000)


def _key(payload: InspectRequest) -> str | None:
    return (payload.key or "").strip() or None


@router.post("/files/{name}/inspect", response_model=BackupContent)
@limiter.limit("20/minute")
def inspect_backup(request: Request, name: str, payload: InspectRequest, _: AdminOrSetup, db: Database) -> dict:
    with _answering():
        return restore.inspect(db, name, _key(payload))


@router.post("/files/{name}/restore", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/minute")
def restore_backup(
    request: Request,
    name: str,
    payload: RestoreRequest,
    user: AdminOrSetup,
    db: Database,
    background: BackgroundTasks,
) -> dict[str, str]:
    """Replace all data with this backup. The app is closed while it runs: see /backups/status."""
    if user is not None:
        _check_password(user, payload.password)
    with _answering():
        restore.inspect(db, name, _key(payload))
        task = Task("restore")
    # This connection would be in the way when the database is replaced.
    db.close()
    restore_id = secrets.token_hex(8)
    background.add_task(restore.run, task, restore_id, name, _key(payload), setup=user is None)
    emit_realtime_event("backups.updated", {"entity": "restore", "action": "start", "id": restore_id})
    return {"id": restore_id}


class RestoreStatus(BaseModel):
    # What it does right now, or None when no restore runs.
    step: str | None
    # Whether the app is closed for everyone.
    closed: bool
    # The last restore, also one that failed.
    last_id: str | None
    last_error: str | None
    last_undone: bool
    # Changes when the data was replaced: everything a browser remembers is out of date then.
    data_id: str | None


@router.get("/status", response_model=RestoreStatus)
def restore_status() -> RestoreStatus:
    """Open to everyone and without the database, because nobody is signed in during a restore."""
    task = folder.current_task() or {}
    restoring = task if task.get("kind") == "restore" else {}
    last = folder.restores().get("last") or {}
    return RestoreStatus(
        step=restoring.get("step"),
        closed=bool(restoring.get("closed")),
        last_id=last.get("id"),
        last_error=last.get("error"),
        last_undone=last.get("undone", True),
        data_id=folder.data_id() or None,
    )
