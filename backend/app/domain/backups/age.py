"""Encrypt a stream with a passphrase, in the age format (https://age-encryption.org/v1).

age is a public format with its own tools, so ``age -d backup.tar.age > backup.tar`` opens a
backup also when this app is gone. Data is read and written in pieces and never held in memory.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import io
import os
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b"age-encryption.org/v1\n"
_SCRYPT_LABEL = b"age-encryption.org/v1/scrypt"
# 2^16 takes about 64 MB and a tenth of a second for each guess. The app makes the keys itself, and
# they are far too long to guess.
_WORK_FACTOR = 16
# A file can ask for more. Refuse what would take several GB of memory.
_MAX_WORK_FACTOR = 20
_CHUNK = 64 * 1024
_TAG = 16
_MAX_HEADER_LINE = 200


class WrongPassphrase(Exception):
    pass


class DamagedFile(Exception):
    pass


def _b64(data: bytes) -> bytes:
    return base64.b64encode(data).rstrip(b"=")


def _unb64(text: bytes) -> bytes:
    try:
        return base64.b64decode(text + b"=" * (-len(text) % 4), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DamagedFile("Unreadable encryption header") from exc


def _hkdf(key: bytes, *, salt: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt or None, info=info).derive(key)


def _wrap_key(passphrase: str, salt: bytes, work_factor: int) -> bytes:
    n = 2**work_factor
    return hashlib.scrypt(
        passphrase.encode("utf-8"),
        salt=_SCRYPT_LABEL + salt,
        n=n,
        r=8,
        p=1,
        maxmem=128 * 8 * (n + 32),
        dklen=32,
    )


def _nonce(counter: int, last: bool) -> bytes:
    return counter.to_bytes(11, "big") + (b"\x01" if last else b"\x00")


class EncryptingWriter(io.RawIOBase):
    """Encrypts what is written to it. ``close`` writes the last piece but leaves ``target`` open.

    Without ``close`` the file has no last piece, and reading it fails.
    """

    def __init__(self, target: BinaryIO, passphrase: str, *, work_factor: int = _WORK_FACTOR) -> None:
        self._target = target
        file_key, salt = os.urandom(16), os.urandom(16)
        wrapped = ChaCha20Poly1305(_wrap_key(passphrase, salt, work_factor)).encrypt(bytes(12), file_key, None)
        header = MAGIC + b"-> scrypt " + _b64(salt) + f" {work_factor}\n".encode() + _b64(wrapped) + b"\n---"
        mac = hmac.digest(_hkdf(file_key, salt=b"", info=b"header"), header, "sha256")
        nonce = os.urandom(16)
        target.write(header + b" " + _b64(mac) + b"\n" + nonce)
        self._cipher = ChaCha20Poly1305(_hkdf(file_key, salt=nonce, info=b"payload"))
        self._buffer = bytearray()
        self._counter = 0

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self._buffer += data
        # The last piece is marked, so always keep something back for ``close``.
        while len(self._buffer) > _CHUNK:
            self._flush_chunk(bytes(self._buffer[:_CHUNK]), last=False)
            del self._buffer[:_CHUNK]
        return len(data)

    def _flush_chunk(self, chunk: bytes, *, last: bool) -> None:
        self._target.write(self._cipher.encrypt(_nonce(self._counter, last), chunk, None))
        self._counter += 1

    def close(self) -> None:
        if not self.closed:
            self._flush_chunk(bytes(self._buffer), last=True)
            super().close()

    def abandon(self) -> None:
        """Close without writing the last piece, after a failure."""
        super().close()

    def __del__(self) -> None:
        # The base class would call ``close`` and so finish a file that was given up.
        pass


def _read_exactly(source: BinaryIO, size: int) -> bytes:
    """Up to ``size`` bytes: less only at the end. A network stream can return less at a time."""
    parts = bytearray()
    while len(parts) < size:
        part = source.read(size - len(parts))
        if not part:
            break
        parts += part
    return bytes(parts)


def _read_line(source: BinaryIO) -> bytes:
    line = bytearray()
    while len(line) < _MAX_HEADER_LINE:
        byte = source.read(1)
        if not byte:
            break
        line += byte
        if byte == b"\n":
            return bytes(line)
    raise DamagedFile("Unreadable encryption header")


def read_header(source: BinaryIO) -> list[bytes]:
    """Read the header once, to try several passphrases on a stream that can't go back."""
    return [_read_line(source) for _ in range(4)]


class DecryptingReader(io.RawIOBase):
    """Reads what ``EncryptingWriter``, or the age tool with a passphrase, wrote."""

    def __init__(self, source: BinaryIO, passphrase: str, header: list[bytes] | None = None) -> None:
        self._source = source
        self._plain = b""
        self._position = 0
        self._counter = 0
        self._finished = False

        magic, stanza, body, footer = header or read_header(source)
        fields = stanza.split()
        if magic != MAGIC or len(fields) != 4 or fields[:2] != [b"->", b"scrypt"] or not footer.startswith(b"--- "):
            raise DamagedFile("Not encrypted with a passphrase")
        if not fields[3].isdigit() or not 1 <= int(fields[3]) <= _MAX_WORK_FACTOR:
            raise DamagedFile("Unsupported encryption settings")
        cipher = ChaCha20Poly1305(_wrap_key(passphrase, _unb64(fields[2]), int(fields[3])))
        try:
            file_key = cipher.decrypt(bytes(12), _unb64(body.strip()), None)
        except InvalidTag as exc:
            raise WrongPassphrase from exc
        mac = hmac.digest(_hkdf(file_key, salt=b"", info=b"header"), magic + stanza + body + b"---", "sha256")
        if not hmac.compare_digest(mac, _unb64(footer[4:].strip())):
            raise DamagedFile("The encryption header was changed")
        nonce = _read_exactly(source, 16)
        if len(nonce) != 16:
            raise DamagedFile("The file is cut off")
        self._cipher = ChaCha20Poly1305(_hkdf(file_key, salt=nonce, info=b"payload"))
        self._next = _read_exactly(source, _CHUNK + _TAG)

    def readable(self) -> bool:
        return True

    def _load(self) -> None:
        chunk = self._next
        self._next = _read_exactly(self._source, _CHUNK + _TAG) if len(chunk) == _CHUNK + _TAG else b""
        last = not self._next
        try:
            self._plain = self._cipher.decrypt(_nonce(self._counter, last), chunk, None)
        except (InvalidTag, ValueError) as exc:
            raise DamagedFile("The file is damaged or cut off") from exc
        self._position = 0
        self._counter += 1
        self._finished = last

    def readinto(self, buffer) -> int:
        while self._position >= len(self._plain):
            if self._finished:
                return 0
            self._load()
        part = self._plain[self._position : self._position + len(buffer)]
        buffer[: len(part)] = part
        self._position += len(part)
        return len(part)
