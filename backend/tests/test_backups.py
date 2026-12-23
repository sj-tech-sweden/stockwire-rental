"""The backup pages: who may do what, settings and keys, the schedule, S3, and uploads."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, insert

from app.config import settings
from app.db import session as db_session
from app.domain.auth.models import APIKey, User
from app.domain.auth.security import hash_api_key, hash_api_key_lookup
from app.domain.backups import config, folder, postgres, restore, service
from app.domain.backups import router as backups_router
from app.domain.backups.errors import BackupError
from app.domain.backups.folder import Task

URL = "/api/v1/backups"
S3 = {"enabled": True, "bucket": "b", "access_key_id": "id", "secret_access_key": "secret"}


class FakeBucket:
    files: dict[str, bytes] = {}
    broken = False

    def __init__(self, stored):
        if self.broken:
            raise BackupError("s3_failed", "no connection")

    def backups(self):
        found = [folder.parse(name, len(data)) for name, data in self.files.items()]
        return sorted(found, key=lambda backup: backup.created_at, reverse=True)

    def upload(self, filename, source):
        self.files[filename] = source.read()

    def open(self, backup):
        return io.BytesIO(self.files[backup.file_name])

    def delete(self, backup):
        del self.files[backup.file_name]

    def test(self):
        pass


@pytest.fixture(autouse=True)
def backup_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "backup_local_path", str(tmp_path / "backups"))
    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path / "uploads"))
    # The database itself is covered by test_backup_restore.py.
    monkeypatch.setattr(postgres, "dump", lambda target: target.write_bytes(b"database"))
    monkeypatch.setattr(postgres, "migration", lambda db: "20270201_0150")
    monkeypatch.setattr(postgres, "major_version", lambda db: 19)
    monkeypatch.setattr(postgres, "knows_migration", lambda revision: True)
    monkeypatch.setattr(FakeBucket, "files", {})
    monkeypatch.setattr(FakeBucket, "broken", False)
    for module in (service, restore, backups_router):
        monkeypatch.setattr(module, "Bucket", FakeBucket)
    return tmp_path / "backups"


def _save(client, **changes):
    payload = {"schedule": {}, "server": {}, "s3": {}, **changes}
    return client.put(f"{URL}/settings", json=payload)


def _names(client):
    return [backup["name"] for backup in client.get(URL).json()["backups"]]


def test_back_up_now_download_and_delete(client, realtime_events):
    assert client.post(URL).status_code == 202

    (backup,) = client.get(URL).json()["backups"]
    assert backup["kind"] == "manual"
    assert backup["copies"] == [{"place": "server", "encrypted": False, "size": backup["copies"][0]["size"]}]
    assert client.get(f"{URL}/overview").json()["last_success_at"]

    link = client.post(f"{URL}/files/{backup['name']}/download-link?place=server").json()["path"]
    # The browser opens the link without the sign-in header.
    download = client.get(link, headers={"Authorization": ""})
    assert download.status_code == 200
    assert len(download.content) == backup["copies"][0]["size"]
    assert f"{backup['name']}.tar" in download.headers["content-disposition"]

    answer = client.delete(f"{URL}/files/{backup['name']}")
    assert answer.status_code == 204
    assert _names(client) == []
    answer = client.delete(f"{URL}/files/{backup['name']}")
    assert answer.status_code == 404


def test_a_sign_in_token_is_no_download_link(client):
    token = client.headers["Authorization"].removeprefix("Bearer ")
    assert client.get(f"{URL}/download?token={token}").status_code == 401


def test_only_admins_who_are_people_get_in(client, test_engine):
    from app.domain.auth.deps import get_current_user, require_admin
    from app.main import app

    del app.dependency_overrides[get_current_user], app.dependency_overrides[require_admin]
    raw = "a-full-api-key"
    with test_engine.begin() as conn:
        conn.execute(
            insert(APIKey).values(
                name="script", api_key_hash=hash_api_key(raw), api_key_lookup=hash_api_key_lookup(raw), is_admin=True
            )
        )
    paths = ["", "/overview", "/settings"]
    assert [client.get(URL + path).status_code for path in paths] == [200] * 3
    key = {"X-API-Key": raw, "Authorization": ""}
    assert [client.get(URL + path, headers=key).status_code for path in paths] == [403] * 3
    assert [client.get(URL + path, headers={"Authorization": ""}).status_code for path in paths] == [401] * 3
    with test_engine.begin() as conn:
        conn.execute(User.__table__.update().values(role="manager"))
    assert [client.get(URL + path).status_code for path in paths] == [403] * 3
    assert client.post(f"{URL}/uploads", json={"size": 5}).status_code == 403


# ── Settings and keys ────────────────────────────────────────────────────────


def test_each_place_has_its_own_encryption(client, monkeypatch):
    monkeypatch.setenv("API_KEY_PEPPER", "the-pepper")
    key = client.post(f"{URL}/settings/new-key").json()["key"]
    assert len(key) == 47
    saved = _save(client, s3={**S3, "encrypt": True, "key": key}).json()
    assert (saved["server"]["encrypt"], saved["s3"]["encrypt"]) == (False, True)
    assert key not in str(saved)
    assert "secret" not in saved["s3"].values()

    client.post(URL)

    (backup,) = client.get(URL).json()["backups"]
    assert {copy["place"]: copy["encrypted"] for copy in backup["copies"]} == {"server": False, "s3": True}
    on_server = folder.path_of(folder.find(backup["name"])).read_bytes()
    assert b"the-pepper" not in on_server
    assert b"\0env\0" not in on_server
    (in_s3,) = FakeBucket.files.values()
    assert in_s3.startswith(b"age-encryption.org/v1\n")


def test_only_an_encrypted_backup_holds_the_environment(client, monkeypatch):
    monkeypatch.setenv("API_KEY_PEPPER", "the-pepper")
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-password")
    key = config.new_key()
    _save(client, server={"encrypt": True, "key": key})
    client.post(URL)
    (name,) = _names(client)
    # On the same server there is nothing to copy.
    assert client.post(f"{URL}/files/{name}/inspect", json={}).json()["environment"] == []

    monkeypatch.setenv("API_KEY_PEPPER", "another")
    monkeypatch.setenv("POSTGRES_PASSWORD", "another")
    content = client.post(f"{URL}/files/{name}/inspect", json={}).json()

    assert content["environment"] == ["API_KEY_PEPPER=the-pepper"]
    assert content["uploads"] == "included"


def test_encryption_needs_a_key_and_old_keys_still_open_old_backups(client):
    assert _save(client, server={"encrypt": True}).json()["detail"]["code"] == "key_needed"
    _save(client, server={"encrypt": True, "key": config.new_key()})
    client.post(URL)
    (name,) = _names(client)
    _save(client, server={"encrypt": False})

    assert client.post(f"{URL}/files/{name}/inspect", json={}).status_code == 200
    wrong = client.post(f"{URL}/files/{name}/inspect", json={"key": "wrong"})
    assert (wrong.status_code, wrong.json()["detail"]["code"]) == (422, "wrong_key")


def test_showing_the_keys_needs_the_password(client, monkeypatch):
    key = config.new_key()
    _save(client, server={"encrypt": True, "key": key})
    monkeypatch.setattr(backups_router, "verify_password", lambda password, _: password == "right")

    assert client.post(f"{URL}/settings/keys", json={"password": "wrong"}).status_code == 403
    assert client.post(f"{URL}/settings/keys", json={"password": "right"}).json() == {"server": key, "s3": None}


def test_the_saved_secret_is_not_sent_to_another_address(client):
    _save(client, s3=S3)
    kept = _save(client, s3={**S3, "secret_access_key": None}).json()
    assert kept["s3"]["has_secret_access_key"] is True

    moved = {**S3, "secret_access_key": None, "endpoint_url": "https://other.example.com"}
    assert _save(client, s3=moved).json()["detail"]["code"] == "secret_needed"
    assert client.post(f"{URL}/settings/test-s3", json=moved).json()["detail"]["code"] == "secret_needed"


@pytest.mark.parametrize("schedule", [{"time": "25:00"}, {"timezone": "Mars/Base"}, {"keep": 0}, {"weekday": 7}])
def test_a_schedule_that_makes_no_sense_is_refused(client, schedule):
    assert _save(client, schedule=schedule).status_code == 422


# ── The schedule ─────────────────────────────────────────────────────────────


def _at(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("changes", "now", "slot"),
    [
        ({}, "2026-12-23T02:30", "2026-12-23T02:00"),
        ({}, "2026-12-23T01:59", "2026-12-22T02:00"),
        # Summer time: 03:00 in Stockholm is 01:00 UTC.
        ({}, "2026-07-01T01:00", "2026-07-01T01:00"),
        ({"frequency": "weekly", "weekday": 6}, "2026-12-23T12:00", "2026-12-20T02:00"),
        ({"frequency": "weekly", "weekday": 2}, "2026-12-23T01:00", "2026-12-16T02:00"),
    ],
)
def test_when_a_backup_is_due(changes, now, slot):
    schedule = {**config.DEFAULTS["schedule"], "timezone": "Europe/Stockholm", **changes}
    assert config.latest_slot(schedule, _at(now)) == _at(slot)


@pytest.fixture()
def daily(client, monkeypatch):
    """A daily backup whose time has just come."""
    sent = []
    monkeypatch.setattr("app.domain.notifications.events.backup_failed", lambda *args: sent.append(args))
    _save(client, schedule={"enabled": True, "keep": 2})
    _forget_last_slot()
    return sent


def _forget_last_slot(**changes):
    with db_session.SessionLocal() as db:
        config.save_status(db, last_slot_at=None, **changes)


def _run():
    service.run_scheduled(Task("backup"))


def _status():
    with db_session.SessionLocal() as db:
        return config.load_status(db)


def test_turning_the_schedule_on_waits_for_the_next_time(client):
    _save(client, schedule={"enabled": True})
    with db_session.SessionLocal() as db:
        assert service._due(db, datetime.now(UTC)) is None
        assert service._due(db, datetime.now(UTC) + timedelta(days=1)) is not None


def test_a_scheduled_backup_runs_once(client, daily):
    _run()
    _run()
    assert len(_names(client)) == 1
    assert _status()["last_error"] is None


def test_only_the_newest_automatic_backups_are_kept(client, daily, backup_folder):
    client.post(URL)
    for day in range(1, 5):
        (backup_folder / f"stockwire-2026010{day}-030000-1.0.0-scheduled.tar").write_bytes(b"x")
    _run()
    kinds = [backup["kind"] for backup in client.get(URL).json()["backups"]]
    assert sorted(kinds) == ["manual", "scheduled", "scheduled"]


def test_a_failure_is_told_once_a_day_and_tried_again_after_an_hour(client, daily, monkeypatch):
    def fail(target):
        raise BackupError("database_failed", "no")

    monkeypatch.setattr(postgres, "dump", fail)
    _run()
    assert len(daily) == 1
    assert _status()["last_error"]["code"] == "database_failed"
    with db_session.SessionLocal() as db:
        assert service._due(db, datetime.now(UTC)) is None
        assert service._due(db, datetime.now(UTC) + timedelta(hours=1, minutes=1)) is not None

    hour_ago = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    _forget_last_slot(last_error={"code": "x", "at": hour_ago})
    _run()
    assert len(daily) == 1
    _forget_last_slot(last_error={"code": "x", "at": hour_ago}, notified_at="2026-01-01T00:00:00+00:00")
    _run()
    assert len(daily) == 2


def test_a_backup_that_did_not_reach_s3_is_a_failure(client, daily, monkeypatch):
    _save(client, schedule={"enabled": True, "keep": 2}, s3=S3)
    monkeypatch.setattr(FakeBucket, "broken", True)
    _run()
    assert _status()["last_error"]["code"] == "s3_failed"
    # The next tries don't fill the disk.
    monkeypatch.setattr(folder, "new_name", lambda kind: "stockwire-20980101-000000-1-scheduled")
    _forget_last_slot(last_error=None)
    _run()
    listed = client.get(URL).json()
    assert [backup["name"] for backup in listed["backups"]] == ["stockwire-20980101-000000-1-scheduled"]
    assert listed["s3_error"]["code"] == "s3_failed"

    monkeypatch.setattr(FakeBucket, "broken", False)
    monkeypatch.setattr(folder, "new_name", lambda kind: "stockwire-20990101-000000-1-scheduled")
    _forget_last_slot(last_error=None)
    _run()
    # The new try replaces the one that stayed on this server only.
    (backup,) = client.get(URL).json()["backups"]
    assert {copy["place"] for copy in backup["copies"]} == {"server", "s3"}


def test_admins_hear_about_a_failed_backup(client, monkeypatch):
    from app.domain.notifications import events

    sent = []
    monkeypatch.setattr(events, "send_notification", lambda db, payload: sent.append(payload))
    with db_session.SessionLocal() as db:
        db.add(User(email="m@example.com", password_hash="x", role="manager"))
        db.commit()
        events._send_backup_failed(db, "disk_full", None)
        admins = [user.id for user in db.query(User).filter(User.role == "admin")]
    assert sorted(payload["recipient_id"] for payload in sent) == sorted(admins)
    assert sent[0]["context"] == {"error": "disk_full"}


def test_a_backup_can_be_deleted_while_s3_is_out_of_reach(client, monkeypatch):
    client.post(URL)
    _save(client, s3=S3)
    monkeypatch.setattr(FakeBucket, "broken", True)
    (name,) = _names(client)
    answer = client.delete(f"{URL}/files/{name}")
    assert answer.status_code == 502
    assert _names(client) == []


def test_twenty_can_not_change_anything_until_the_syncs_are_turned_on_again(client, monkeypatch):
    from unittest.mock import AsyncMock

    from app.domain.integrations import twenty_webhook
    from app.domain.integrations.models import TwentyConfig

    handler = AsyncMock()
    monkeypatch.setattr(twenty_webhook, "_handle_company_event", handler)
    monkeypatch.setattr(twenty_webhook, "_fetch_record", AsyncMock(return_value={"id": "1"}))
    with db_session.SessionLocal() as db:
        db.add(TwentyConfig(api_key="k", base_url="https://twenty.example.com", is_active=True))
        db.commit()
        config._write(db, config.PAUSED_KEY, {"backups": False})
    event = {"eventName": "company.updated", "record": {"id": "1"}}
    assert client.post("/api/v1/integrations/twenty/webhook", json=event).status_code == 200
    handler.assert_not_called()
    assert client.post(f"{URL}/resume").status_code == 204
    client.post("/api/v1/integrations/twenty/webhook", json=event)
    handler.assert_called_once()


# ── One at a time, and closed during a restore ───────────────────────────────


def test_only_one_runs_at_a_time(client):
    with Task("backup"):
        assert client.post(URL).status_code == 409
    assert client.post(URL).status_code == 202


def test_a_task_that_was_stopped_does_not_block_for_ever(client, backup_folder):
    import os
    import time

    task = Task("restore")
    task.step("database", closed=True)
    task._stop.set()
    assert client.get("/api/v1/jobs").status_code == 503
    old = time.time() - 120
    os.utime(backup_folder / "task.json", (old, old))
    assert client.get("/api/v1/jobs").status_code == 200
    assert client.post(URL).status_code == 202


def test_the_app_is_closed_while_the_database_is_replaced(client):
    with Task("restore") as task:
        task.step("checking")
        assert client.get("/api/v1/jobs").status_code == 200
        task.step("database", closed=True)
        answer = client.get("/api/v1/jobs")
        assert (answer.status_code, answer.json()["code"]) == (503, "restoring")
        assert client.get("/api/v1/health/live").status_code == 200
        state = client.get(f"{URL}/status", headers={"Authorization": ""}).json()
        assert (state["step"], state["closed"]) == ("database", True)
    assert client.get("/api/v1/jobs").status_code == 200


def test_a_restore_needs_the_password(client, monkeypatch):
    client.post(URL)
    (name,) = _names(client)
    started = []
    monkeypatch.setattr(restore, "run", lambda task, *args, **kwargs: started.append((args, kwargs)) or task.finish())
    monkeypatch.setattr(backups_router, "verify_password", lambda password, _: password == "right")

    refused = client.post(f"{URL}/files/{name}/restore", json={"password": "wrong"})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "wrong_password")
    assert started == []
    answer = client.post(f"{URL}/files/{name}/restore", json={"password": "right"})
    assert answer.status_code == 202
    assert started == [((answer.json()["id"], name, None), {"setup": False})]


# ── Upload a file ────────────────────────────────────────────────────────────


def _upload(client, data, filename="backup.tar"):
    upload = client.post(f"{URL}/uploads", json={"filename": filename, "size": len(data)}).json()
    size = 7
    for offset in range(0, len(data), size):
        piece = data[offset : offset + size]
        for _ in range(2):  # An answer that got lost: the same piece again.
            answer = client.put(f"{URL}/uploads/{upload['id']}?offset={offset}", content=piece)
            assert answer.status_code == 204
    return client.post(f"{URL}/uploads/{upload['id']}/finish", json={"filename": filename, "size": len(data)})


def test_a_file_can_be_uploaded_in_pieces(client):
    data = b"some backup file"
    # Never as an automatic one, because those are removed after a while.
    name = "stockwire-20260102-030405-1.2.3-uploaded"
    assert _upload(client, data, f"{name.replace('uploaded', 'scheduled')}.tar").json() == {"name": name}
    assert folder.path_of(folder.find(name)).read_bytes() == data
    # The same file again doesn't replace the first one.
    second = _upload(client, data, f"{name}.tar").json()["name"]
    assert second.endswith("-uploaded")
    assert client.post(f"{URL}/files/{second}/inspect", json={}).json()["detail"]["code"] == "not_a_backup"


def test_an_unfinished_upload_gives_its_space_back(client, backup_folder):
    import os

    def start():
        return client.post(f"{URL}/uploads", json={"size": 100}).json()["id"]

    upload = start()
    answer = client.delete(f"{URL}/uploads/{upload}")
    assert answer.status_code == 204
    assert list(backup_folder.glob("*.part")) == list(backup_folder.glob(".upload-*")) == []
    start()
    (left,) = backup_folder.glob(".upload-*")
    os.utime(left, (0, 0))
    recent = start()
    assert [path.name for path in backup_folder.glob(".upload-*")] == [f".upload-{recent}.part"]


def test_an_upload_with_a_gap_is_refused(client):
    upload = client.post(f"{URL}/uploads", json={"size": 100}).json()["id"]
    assert client.put(f"{URL}/uploads/{upload}?offset=5", content=b"x").status_code == 422
    assert client.post(f"{URL}/uploads/{upload}/finish", json={"size": 100}).status_code == 422
    assert client.put(f"{URL}/uploads/..%2f..%2fetc?offset=0", content=b"x").status_code == 404


def test_a_new_server_can_start_from_a_backup(client, test_engine, monkeypatch):
    client.post(URL)
    (name,) = _names(client)
    started = []
    monkeypatch.setattr(restore, "run", lambda task, *args, **kwargs: started.append(kwargs) or task.finish())
    with test_engine.begin() as conn:
        conn.execute(delete(User))
    client.headers.pop("Authorization")

    assert _names(client) == [name]
    assert client.post(f"{URL}/files/{name}/inspect", json={}).status_code == 200
    assert client.post(f"{URL}/files/{name}/restore", json={}).status_code == 202
    assert started == [{"setup": True}]
