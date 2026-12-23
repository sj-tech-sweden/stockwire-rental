"""The backup file itself: what goes in comes out, and nothing broken is accepted."""

import base64
import io
import json
import tarfile

import pytest

from app.domain.backups import age, archive
from app.domain.backups.errors import BackupError

KEY = "ABCDE-FGHJK-MNPQR-STUVW-XYZ23-45678-9ABCD-EFGHJ"
MANIFEST = {"format": 1, "migration": "abc", "app_version": "1.0.0", "created_at_epoch": 1_700_000_000}


@pytest.fixture()
def make(tmp_path):
    def _make(key=None, environment=None, manifest=MANIFEST) -> bytes:
        dump = tmp_path / "dump"
        dump.write_bytes(b"database" * 50_000)
        photo = tmp_path / "photo.jpg"
        photo.write_bytes(b"\x00\x01\x02" * 70_000)
        files = [("product/photo/å.jpg", photo), ("gone/already.jpg", tmp_path / "missing")]
        target = io.BytesIO()
        with archive.encrypting(target, key) as output:
            archive.write(output, manifest, dump, files, environment)
        return target.getvalue()

    return _make


def _check(data: bytes, tmp_path, *keys):
    return archive.check(archive.open_stream(io.BytesIO(data), keys), tmp_path / "out")


@pytest.mark.parametrize("key", [None, KEY])
def test_what_goes_in_comes_out(make, tmp_path, key):
    manifest, checksums = _check(make(key), tmp_path, "another-key-that-is-tried-first", KEY)

    assert manifest == MANIFEST
    assert set(checksums) == {"manifest.json", "database.dump", "uploads/product/photo/å.jpg"}
    assert (tmp_path / "out").read_bytes() == b"database" * 50_000


@pytest.mark.parametrize("key", [None, KEY])
def test_a_damaged_or_cut_off_file_is_refused(make, tmp_path, key):
    whole = make(key)
    flipped = bytearray(whole)
    flipped[len(whole) // 2] ^= 1
    # Also exactly between two encrypted pieces, and in front of the checksums.
    for broken in (bytes(flipped), whole[: len(whole) // 2], whole[: 200 + 65552 * 3], whole[:-10_000 if not key else -1]):
        with pytest.raises(BackupError) as error:
            _check(broken, tmp_path, KEY)
        assert error.value.code == "damaged"


def test_a_key_is_needed_and_must_fit(make, tmp_path):
    data = make(KEY)
    with pytest.raises(BackupError, match="key_needed"):
        _check(data, tmp_path)
    with pytest.raises(BackupError, match="wrong_key"):
        _check(data, tmp_path, "not the key")


def test_other_files_are_refused(tmp_path):
    zipped = io.BytesIO()
    with tarfile.open(fileobj=zipped, mode="w") as tar:
        tar.addfile(tarfile.TarInfo("holiday.jpg"))
    for data in (b"", b"hello" * 1000, zipped.getvalue()):
        with pytest.raises(BackupError, match="not_a_backup"):
            _check(data, tmp_path)


def test_a_newer_format_is_refused(make, tmp_path):
    with pytest.raises(BackupError, match="newer_version"):
        _check(make(manifest={**MANIFEST, "format": 2}), tmp_path)


def test_the_environment_is_read_back_as_lines(make):
    environment = {"API_KEY_PEPPER": "a$b#c", "NAME": "It's $5", "PLAIN": "x", "JSON": '{"a":"b"}'}
    stream = archive.open_stream(io.BytesIO(make(KEY, environment)), [KEY])

    manifest, lines = archive.read_manifest(stream)

    assert manifest == MANIFEST
    assert lines == {
        "API_KEY_PEPPER": "API_KEY_PEPPER='a$b#c'",
        "NAME": 'NAME="It\'s \\$5"',
        "PLAIN": "PLAIN=x",
        "JSON": """JSON='{"a":"b"}'""",
    }


@pytest.mark.parametrize("key", ["../outside", "/etc/passwd", "a/../../b", "a//b", "", "a\\b"])
def test_a_file_name_cannot_leave_the_uploads_folder(key):
    with pytest.raises(BackupError, match="damaged"):
        archive.safe_key(key)


@pytest.mark.parametrize("size", [0, 1, 65535, 65536, 65537, 131072])
def test_every_length_survives_encryption(size):
    target = io.BytesIO()
    writer = age.EncryptingWriter(target, KEY, work_factor=4)
    writer.write(b"x" * size)
    writer.close()

    assert io.BufferedReader(age.DecryptingReader(io.BytesIO(target.getvalue()), KEY)).read() == b"x" * size


def test_reads_a_file_from_the_real_age():
    """Made with filippo.io/age. It works the other way around too, so the age tool opens our backups."""
    made_by_age = base64.b64decode(
        "YWdlLWVuY3J5cHRpb24ub3JnL3YxCi0+IHNjcnlwdCBkUzBla3BlTHg3aTg4NGNTbXFiQzFnIDEwCnMrdEJBOUR4cXZCaUtnaWt4"
        "OW5zWlhFMDJEWkR4UHV3ZHRRQXZzK3dyYVEKLS0tIFVpbUM1Mm1lVFhiZ2tFTGZCTVFYUjVwODdlRlpreTFLbmx3VHNSRW9VU28K"
        "ECU6DHNuil9swXpkLz4RgfKQ1kP0TgekNbFFL7en4Kahu5NSZDpVnU1DEg=="
    )
    assert io.BufferedReader(age.DecryptingReader(io.BytesIO(made_by_age), "ABCDE-FGHJK")).read() == b"made by age"


def test_the_manifest_is_the_first_entry(make):
    with tarfile.open(fileobj=io.BytesIO(make())) as tar:
        assert tar.getnames()[0] == "manifest.json"
        assert json.load(tar.extractfile("manifest.json")) == MANIFEST
