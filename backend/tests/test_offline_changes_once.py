"""A change made offline is saved once, also when the app sends it again."""

import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import Depends, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.auth.deps import get_current_user
from app.domain.customers.models import Company
from app.domain.offline import saved_changes
from app.domain.offline.models import SavedChange
from app.main import app
from test_roles import as_role  # noqa: F401 - a fixture

ID = {"X-Change-Id": "1798037173000-abc"}


@pytest.fixture()
def signed_in(client, as_role):  # noqa: F811
    """``client`` signs in like the app does, instead of acting as a fixed admin."""
    as_role("viewer", "GET", "/health/live")  # removes the overrides
    return client


@pytest.fixture()
def route():
    """Add a route that behaves in a way that is hard to provoke with a real one."""
    before = list(app.router.routes)

    def add(run):
        def endpoint(db: Session = Depends(get_db), _user=Depends(get_current_user)):  # noqa: B008
            return run(db)

        app.add_api_route("/api/v1/try-change", endpoint, methods=["POST"])

    yield add
    app.router.routes[:] = before


def _count(db, name):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(Company).where(Company.name == name))


def _send(client, name="Twice AB", headers=ID):
    return client.post("/api/v1/companies", json={"name": name}, headers=headers)


def test_a_change_that_is_sent_again_is_saved_once_and_answers_with_the_same_id(signed_in, db_session):
    first, second = _send(signed_in), _send(signed_in)
    assert first.status_code == second.status_code < 300, (first.text, second.text)
    assert second.json() == {"id": first.json()["id"]}
    assert _count(db_session, "Twice AB") == 1


def test_changes_with_another_id_or_none_are_all_saved(signed_in, db_session):
    _send(signed_in)
    _send(signed_in, headers={"X-Change-Id": "another"})
    _send(signed_in, headers={})
    _send(signed_in, headers={})
    assert _count(db_session, "Twice AB") == 4


def test_a_deletion_that_is_sent_again_succeeds(signed_in):
    company = _send(signed_in, headers={}).json()["id"]
    answers = [signed_in.delete(f"/api/v1/companies/{company}", headers=ID).status_code for _ in range(2)]
    assert answers[0] == answers[1] < 300


def test_a_change_that_was_refused_can_be_sent_again(signed_in, db_session, route):
    tries = []

    def refuse_first(db):
        tries.append(1)
        db.add(Company(name="Log line"))
        db.commit()  # such as a refused scan, which is logged
        if len(tries) == 1:
            raise HTTPException(status_code=409, detail="Already out")
        return {"id": 7}

    route(refuse_first)
    assert [signed_in.post("/api/v1/try-change", headers=ID).status_code for _ in range(3)] == [409, 200, 200]
    assert len(tries) == 2
    invalid = [signed_in.post("/api/v1/companies", json={}, headers={"X-Change-Id": "x"}).status_code for _ in range(2)]
    assert invalid == [422, 422]


def test_a_change_that_was_saved_before_the_server_failed_is_not_saved_again(signed_in, db_session, route):
    def fail_after_saving(db):
        db.add(Company(name="Half"))
        db.commit()
        raise RuntimeError("after saving")

    route(fail_after_saving)
    app_errors = TestClient(app, raise_server_exceptions=False, headers=signed_in.headers)
    first = app_errors.post("/api/v1/try-change", headers=ID)
    soon = app_errors.post("/api/v1/try-change", headers=ID)
    assert (first.status_code, soon.status_code) == (500, 425)
    assert "retry" in soon.json()["detail"].lower()

    db_session.scalar(select(SavedChange)).created_at = datetime.now(UTC) - timedelta(minutes=5)
    db_session.commit()
    later = app_errors.post("/api/v1/try-change", headers=ID)
    assert (later.status_code, later.json()["message_code"]) == (409, "maybe_saved")
    assert _count(db_session, "Half") == 1


def test_a_change_that_failed_before_it_was_saved_is_tried_again(signed_in, db_session, route):
    tries = []

    def fail_first(db):
        tries.append(1)
        db.add(Company(name="Later"))
        db.flush()
        if len(tries) == 1:
            raise HTTPException(status_code=503, detail="Busy")
        db.commit()
        return {"id": 1}

    route(fail_first)
    assert [signed_in.post("/api/v1/try-change", headers=ID).status_code for _ in range(2)] == [503, 200]
    assert _count(db_session, "Later") == 1


def test_the_id_is_kept_only_for_signed_in_users_and_never_with_amounts(signed_in, db_session):
    refused = signed_in.post("/api/v1/companies", json={"name": "No"}, headers={**ID, "Authorization": "Bearer x"})
    assert refused.status_code == 401
    assert db_session.scalar(select(func.count()).select_from(SavedChange)) == 0

    _send(signed_in)
    db_session.expire_all()
    assert set(db_session.scalar(select(SavedChange)).answer) == {"id"}
    too_long = _send(signed_in, headers={"X-Change-Id": "x" * 65})
    assert too_long.status_code == 400


def test_two_at_the_same_moment_are_saved_once(signed_in, db_session):
    if db_session.get_bind().dialect.name != "postgresql":
        pytest.skip("SQLite tests share one connection")
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(_send(signed_in).status_code)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert set(answers) <= {200, 201, 425}
    assert _count(db_session, "Twice AB") == 1


def test_old_ids_are_forgotten(db_session, signed_in):
    db_session.add(SavedChange(change_id="old", created_at=datetime.now(UTC) - timedelta(days=91)))
    db_session.add(SavedChange(change_id="new"))
    db_session.commit()
    saved_changes.forget_old_changes()
    db_session.expire_all()
    assert list(db_session.scalars(select(SavedChange.change_id))) == ["new"]
