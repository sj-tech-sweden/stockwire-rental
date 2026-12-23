"""Backups in an S3-compatible bucket."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, BinaryIO

import boto3
from boto3.exceptions import Boto3Error
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.domain.backups.errors import BackupError
from app.domain.backups.folder import BackupFile, parse


@contextmanager
def _talking() -> Iterator[None]:
    try:
        yield
    except (BotoCoreError, ClientError, Boto3Error, ValueError) as exc:
        raise BackupError("s3_failed", str(exc)) from exc


class Bucket:
    def __init__(self, config: dict[str, Any]) -> None:
        self._bucket = config["bucket"]
        self._prefix = config["prefix"].strip("/")
        with _talking():
            self._client = boto3.client(
                "s3",
                region_name=config["region"] or None,
                endpoint_url=config["endpoint_url"] or None,
                aws_access_key_id=config["access_key_id"] or None,
                aws_secret_access_key=config["secret_access_key"] or None,
                config=Config(
                    connect_timeout=10,
                    read_timeout=60,
                    retries={"max_attempts": 3},
                    # Many S3-compatible services don't know the newer checksums.
                    request_checksum_calculation="when_required",
                    response_checksum_validation="when_required",
                ),
            )

    def _key(self, filename: str) -> str:
        return f"{self._prefix}/{filename}" if self._prefix else filename

    def backups(self) -> list[BackupFile]:
        found = []
        with _talking():
            pages = self._client.get_paginator("list_objects_v2").paginate(
                Bucket=self._bucket, Prefix=self._key("stockwire-")
            )
            for page in pages:
                for item in page.get("Contents", []):
                    backup = parse(item["Key"].rpartition("/")[2], item["Size"])
                    if backup is not None and self._key(backup.file_name) == item["Key"]:
                        found.append(backup)
        return sorted(found, key=lambda backup: backup.created_at, reverse=True)

    def upload(self, filename: str, source: BinaryIO) -> None:
        with _talking():
            self._client.upload_fileobj(source, self._bucket, self._key(filename))

    def open(self, backup: BackupFile) -> BinaryIO:
        with _talking():
            return self._client.get_object(Bucket=self._bucket, Key=self._key(backup.file_name))["Body"]

    def download(self, backup: BackupFile, target: BinaryIO) -> None:
        with _talking():
            self._client.download_fileobj(self._bucket, self._key(backup.file_name), target)

    def delete(self, backup: BackupFile) -> None:
        with _talking():
            self._client.delete_object(Bucket=self._bucket, Key=self._key(backup.file_name))

    def test(self) -> None:
        """Write, list and remove a small file."""
        key = self._key("stockwire-connection-test")
        with _talking():
            self._client.put_object(Bucket=self._bucket, Key=key, Body=b"test")
            self._client.list_objects_v2(Bucket=self._bucket, Prefix=key, MaxKeys=1)
            self._client.delete_object(Bucket=self._bucket, Key=key)
