"""The backup file: a tar with everything needed to start over.

    manifest.json     what the backup holds and which version made it
    env               settings and secrets from the environment. Only in an encrypted backup
    database.dump     pg_dump, custom format
    uploads/...       every uploaded file, unless the uploads live in S3
    checksums.json    SHA-256 of all of the above. It comes last, so a file that was cut off has none

It is written and read from start to end, so it can be encrypted, and streamed from S3.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tarfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from app.domain.backups import age
from app.domain.backups.errors import BackupError

FORMAT = 1
MANIFEST = "manifest.json"
ENVIRONMENT = "env"
DATABASE = "database.dump"
CHECKSUMS = "checksums.json"
UPLOADS = "uploads/"
_PIECE = 1024 * 1024
# Only the small files are read into memory.
_MAX_SMALL = 1024 * 1024
_MAX_CHECKSUMS = 512 * 1024 * 1024


class _Hashing(io.RawIOBase):
    """Passes a stream on, and remembers its checksum and size."""

    def __init__(self, source: BinaryIO) -> None:
        self._source = source
        self._hash = hashlib.sha256()
        self.size = 0

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        data = self._source.read(size)
        self._hash.update(data)
        self.size += len(data)
        return data

    @property
    def digest(self) -> str:
        return self._hash.hexdigest()


@contextmanager
def encrypting(target: BinaryIO, passphrase: str | None) -> Iterator[BinaryIO]:
    if not passphrase:
        yield target
        return
    writer = age.EncryptingWriter(target, passphrase)
    try:
        yield writer
    except BaseException:
        writer.abandon()
        raise
    writer.close()


def write(
    target: BinaryIO,
    manifest: dict[str, Any],
    dump: Path,
    files: Iterable[tuple[str, Path]],
    environment: dict[str, str] | None = None,
) -> None:
    """``environment`` holds secrets, so only pass it for an encrypted backup."""
    checksums: dict[str, str] = {}
    with tarfile.open(fileobj=target, mode="w|", format=tarfile.PAX_FORMAT) as tar:

        def add(name: str, source: BinaryIO, size: int) -> None:
            member = tarfile.TarInfo(name)
            member.size = size
            member.mode = 0o600
            member.mtime = int(manifest["created_at_epoch"])
            hashed = _Hashing(source)
            tar.addfile(member, hashed)
            checksums[name] = hashed.digest

        def add_json(name: str, content: Any) -> None:
            data = json.dumps(content, indent=2, sort_keys=True).encode()
            add(name, io.BytesIO(data), len(data))

        add_json(MANIFEST, manifest)
        if environment is not None:
            data = _format_environment(environment)
            add(ENVIRONMENT, io.BytesIO(data), len(data))
        with dump.open("rb") as handle:
            add(DATABASE, handle, dump.stat().st_size)
        for key, path in files:
            try:
                handle = path.open("rb")
            except FileNotFoundError:
                continue  # Deleted while the backup was running.
            with handle:
                add(UPLOADS + key, handle, os.fstat(handle.fileno()).st_size)
        add_json(CHECKSUMS, checksums)


class _Source(io.RawIOBase):
    """Gives a plain ``read`` (such as a download from S3) what a buffered reader needs."""

    def __init__(self, source: BinaryIO) -> None:
        self._source = source

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        data = self._source.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


def open_stream(source: BinaryIO, keys: Iterable[str]) -> BinaryIO:
    """The tar inside ``source``. With an encrypted one, the first of ``keys`` that fits is used."""
    buffered = io.BufferedReader(_Source(source), _PIECE)
    if not buffered.peek(len(age.MAGIC)).startswith(age.MAGIC):
        return buffered
    keys = [key for key in dict.fromkeys(keys) if key]
    if not keys:
        raise BackupError("key_needed")
    header = age.read_header(buffered)
    for key in keys:
        try:
            return io.BufferedReader(age.DecryptingReader(buffered, key, header), _PIECE)
        except age.WrongPassphrase:
            continue
        except age.DamagedFile as exc:
            raise BackupError("damaged", str(exc)) from exc
    raise BackupError("wrong_key")


@contextmanager
def reading() -> Iterator[None]:
    """Around everything that reads a backup: says so when the file is damaged."""
    try:
        yield
    except (tarfile.TarError, age.DamagedFile, EOFError) as exc:
        raise BackupError("damaged", str(exc)) from exc


def members(stream: BinaryIO) -> Iterator[tuple[str, BinaryIO]]:
    """Every file in the backup, in order. Read each one before asking for the next."""
    try:
        tar = tarfile.open(fileobj=stream, mode="r|")
    except tarfile.ReadError as exc:
        raise BackupError("not_a_backup") from exc
    with tar:
        for member in tar:
            if not member.isreg():
                raise BackupError("damaged", f"Unexpected entry {member.name!r}")
            yield member.name, tar.extractfile(member)
    # The end of an encrypted file shows that nothing is missing.
    while stream.read(_PIECE):
        pass


def _json(source: BinaryIO, limit: int) -> dict:
    try:
        content = json.loads(source.read(limit))
    except (ValueError, RecursionError) as exc:
        raise BackupError("damaged", "Unreadable content list") from exc
    if not isinstance(content, dict):
        raise BackupError("damaged", "Unreadable content list")
    return content


@reading()
def read_manifest(stream: BinaryIO) -> tuple[dict, dict[str, str]]:
    """The manifest and the saved environment settings, without reading the rest."""
    manifest: dict | None = None
    for name, content in members(stream):
        if manifest is None:
            manifest = _check_manifest(name, content)
        else:
            return manifest, _read_environment(content) if name == ENVIRONMENT else {}
    raise BackupError("damaged", "The file is cut off")


def _check_manifest(name: str, content: BinaryIO) -> dict:
    if name != MANIFEST:
        raise BackupError("not_a_backup")
    manifest = _json(content, _MAX_SMALL)
    if not isinstance(manifest.get("format"), int) or not isinstance(manifest.get("migration"), str):
        raise BackupError("not_a_backup")
    if manifest["format"] > FORMAT:
        raise BackupError("newer_version", str(manifest.get("app_version") or ""))
    return manifest


@reading()
def check(stream: BinaryIO, dump: Path) -> tuple[dict, dict[str, str]]:
    """Read all of it and compare the checksums. Only ``dump`` is written. Gives manifest and checksums."""
    manifest: dict | None = None
    found: dict[str, str] = {}
    expected: dict | None = None
    for name, content in members(stream):
        if manifest is None:
            hashed = _Hashing(content)
            manifest = _check_manifest(name, hashed)
        elif expected is not None or name in found:
            raise BackupError("damaged", f"Unexpected entry {name!r}")
        elif name == CHECKSUMS:
            expected = _json(content, _MAX_CHECKSUMS)
            continue
        else:
            if name.startswith(UPLOADS):
                safe_key(name.removeprefix(UPLOADS))
            hashed = _Hashing(content)
            if name == DATABASE:
                with dump.open("wb") as target:
                    shutil.copyfileobj(hashed, target, _PIECE)
        while hashed.read(_PIECE):
            pass
        found[name] = hashed.digest
    if manifest is None:
        raise BackupError("not_a_backup")
    if expected is None or DATABASE not in found:
        raise BackupError("damaged", "The file is cut off")
    if expected != found:
        raise BackupError("damaged", "The checksums don't match")
    return manifest, found


def safe_key(key: str) -> str:
    """Refuse a name that would end up outside the uploads folder."""
    path = PurePosixPath(key)
    if not key or path.is_absolute() or ".." in path.parts or str(path) != key or "\\" in key or "\0" in key:
        raise BackupError("damaged", f"Unsafe file name {key!r}")
    return key


# ── Environment settings ─────────────────────────────────────────────────────


def _format_environment(values: dict[str, str]) -> bytes:
    """As lines for a .env file. Docker Compose changes "$" in a value unless it is quoted."""
    lines = []
    for name, value in sorted(values.items()):
        if value and re.search(r"[\s#$\"'\\\\]", value):
            if "'" in value or "\n" in value:
                escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("\n", "\\n")
                value = f'"{escaped}"'
            else:
                value = f"'{value}'"
        lines.append(f"{name}={value}\n")
    return "".join(lines).encode()


def _read_environment(content: BinaryIO) -> dict[str, str]:
    """The lines by name, still in the format of a .env file."""
    lines = content.read(_MAX_SMALL).decode("utf-8", "replace").splitlines()
    return {line.partition("=")[0]: line for line in lines if "=" in line}


def environment_lines(values: dict[str, str]) -> dict[str, str]:
    return _read_environment(io.BytesIO(_format_environment(values)))
