"""Who is told about what. The messages are captured where they would reach the mail server or the push service."""

from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import settings
from app.domain.auth.models import User
from app.domain.crew.models import CrewMember, JobCrewRequirement
from app.domain.customers.models import Company
from app.domain.inventory.models import Device, DeviceMaintenance, Product
from app.domain.notifications import events, service
from app.domain.notifications.models import (
    NotificationPreference,
    NotificationTemplate,
    UserNotificationPreference,
)
from app.domain.notifications.seed import seed_notification_defaults

ACTOR = 999  # the signed-in admin of the client fixture, who has no row


@pytest.fixture()
def world(client, db_session, staff_notifications, monkeypatch):
    """A manager, a job owner, a crew member and a device; ``sent()`` gives (name, title, text) for every push."""
    seed_notification_defaults(db_session)

    def user(name, role):
        row = User(email=f"{name}@example.com", password_hash="x", full_name=name, role=role, is_admin=role == "admin")
        db_session.add(row)
        db_session.flush()
        return row

    # The account of the client fixture's setup call would get every manager message too.
    for account in db_session.scalars(select(User)):
        account.is_active = False
    manager, owner, crew = user("manager", "manager"), user("owner", "viewer"), user("crew", "viewer")
    product = Product(sku="SPK", name="Speaker")
    db_session.add(product)
    db_session.flush()
    devices = [Device(product_id=product.id, serial_number=f"S{n}", asset_tag=f"A{n}") for n in (1, 2, 3)]
    member = CrewMember(user_id=crew.id)
    db_session.add_all([*devices, member])
    db_session.commit()
    names = {row.id: row.full_name for row in (manager, owner, crew)}
    pushed = []
    monkeypatch.setattr(
        service, "send_to_user", lambda _db, user_id, m: pushed.append((names[user_id], m["title"], m["body"])) or True
    )

    def sent():
        staff_notifications.send_all()
        messages = list(pushed)
        pushed.clear()
        return messages

    return SimpleNamespace(
        client=client, db=db_session, manager=manager, owner=owner, crew=crew, devices=devices, member=member, sent=sent
    )


def _create_job(world, owner=None, **data):
    owner_id = owner.id if owner is not None else None
    response = world.client.post("/api/v1/jobs", json={"job_code": "J-1", "owner_id": owner_id, **data})
    assert response.status_code == 200, response.text
    assert response.json()["owner_id"] == owner_id
    return response.json()["id"]


def _put(world, job_id, **data):
    response = world.client.put(f"/api/v1/jobs/{job_id}", json=data)
    assert response.status_code == 200, response.text


def _assign(world, job_id):
    requirement = JobCrewRequirement(job_id=job_id, custom_role_name="Rigger", quantity=1)
    world.db.add(requirement)
    world.db.commit()
    response = world.client.post(
        "/api/v1/crew/assignments",
        json={"job_crew_requirement_id": requirement.id, "crew_member_id": world.member.id},
    )
    assert response.status_code == 201, response.text


def test_the_owner_is_told_about_a_new_job(world):
    _create_job(world, owner=world.owner, start_date="2027-01-02")
    assert world.sent() == [
        ("owner", "New job created: J-1", "Customer: N/A\nStart: 2027-01-02\nEnd: N/A"),
    ]


def test_managers_are_told_when_a_job_has_no_owner(world):
    _create_job(world)
    assert [name for name, *_ in world.sent()] == ["manager"]


def test_a_new_owner_is_told_instead_of_the_managers(world):
    job_id = _create_job(world)
    world.sent()
    _put(world, job_id, owner_id=world.owner.id)
    assert [name for name, *_ in world.sent()] == ["owner"]


def test_handing_a_job_over_tells_both_owners_but_not_the_crew(world):
    job_id = _create_job(world, owner=world.owner)
    _assign(world, job_id)
    world.sent()
    _put(world, job_id, owner_id=world.manager.id)
    assert [name for name, *_ in world.sent()] == ["manager", "owner"]


def test_the_owner_must_be_a_user(world):
    assert world.client.post("/api/v1/jobs", json={"job_code": "J-1", "owner_id": 123456}).status_code == 404


def test_deleting_the_owner_keeps_the_job(world):
    job_id = _create_job(world, owner=world.owner)
    assert world.client.delete(f"/api/v1/auth/users/{world.owner.id}").status_code == 204
    assert world.client.get(f"/api/v1/jobs/{job_id}").json()["owner_id"] is None


def test_nobody_is_told_about_their_own_job(world):
    job_id = _create_job(world)
    world.sent()
    events.job_created(job_id, world.manager.id)
    assert world.sent() == []


def test_several_changes_to_a_job_make_one_message(world):
    job_id = _create_job(world, owner=world.owner)
    _assign(world, job_id)
    world.sent()
    _put(world, job_id, start_date="2027-01-02")
    _put(world, job_id, status="in_progress")
    assert world.sent() == [
        ("owner", "Job updated: J-1", "Status: In progress"),
        ("crew", "Job updated: J-1", "Status: In progress"),
    ]


def test_small_edits_and_unchanged_values_send_nothing(world):
    job_id = _create_job(world, owner=world.owner, start_date="2027-01-02")
    world.sent()
    _put(world, job_id, notes="Bring tape", sales_price=100)
    _put(world, job_id, start_date="2027-01-02")
    assert world.sent() == []


def test_a_change_by_two_people_reaches_both(world):
    job_id = _create_job(world, owner=world.owner)
    world.sent()
    before = {"status": "confirmed"}
    events.job_changed(job_id, before, world.owner.id)
    assert world.sent() == []
    events.job_changed(job_id, before, world.owner.id)
    events.job_changed(job_id, before, ACTOR)
    assert [name for name, *_ in world.sent()] == ["owner"]


def test_a_change_that_is_undone_in_time_sends_nothing(world):
    job_id = _create_job(world, owner=world.owner, start_date="2027-01-02")
    world.sent()
    _put(world, job_id, start_date="2027-01-05")
    _put(world, job_id, start_date="2027-01-02")
    assert world.sent() == []


def test_workers_share_the_waiting_change(world, valkey_fake, monkeypatch):
    job_id = _create_job(world, owner=world.owner)
    world.sent()
    before = {"status": "confirmed"}
    events.job_changed(job_id, before, ACTOR)
    # Another worker: it has none of this process's timers and copies.
    monkeypatch.setattr(events, "_timers", {})
    monkeypatch.setattr(events, "_local_changes", {})
    events.job_changed(job_id, before, world.owner.id)
    # Both timers fire. One message goes out, and it reaches the owner, who missed the first change.
    assert [name for name, *_ in world.sent()] == ["owner"]


def test_completing_a_job_tells_its_crew_and_replaces_a_waiting_update(world):
    job_id = _create_job(world, owner=world.owner)
    _assign(world, job_id)
    world.sent()
    _put(world, job_id, start_date="2027-01-02")
    response = world.client.post(f"/api/v1/returns/jobs/{job_id}/close", json={"status": "completed"})
    assert response.status_code == 200, response.text
    assert [(name, title) for name, title, _ in world.sent()] == [
        ("owner", "Job completed: J-1"),
        ("crew", "Job completed: J-1"),
    ]


def test_crew_with_an_account_are_told_about_their_job(world):
    job_id = _create_job(world, owner=world.owner)
    world.sent()
    _assign(world, job_id)
    assert world.sent() == [
        ("crew", "You are on job J-1", "Role: Rigger\nCustomer: N/A\nStart: N/A\nEnd: N/A"),
    ]


def test_a_defect_reaches_the_managers(world):
    response = world.client.post(
        "/api/v1/inventory/defect-reports",
        json={"device_id": world.devices[0].id, "title": "Torn cone", "severity": "high"},
    )
    assert response.status_code == 200, response.text
    assert world.sent() == [
        ("manager", "Defect reported: Speaker (A1)", "Title: Torn cone\nSeverity: High"),
    ]


def test_a_scanned_defect_reaches_the_managers(world):
    response = world.client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "A1", "action": "report_defect", "defect_title": "Torn cone"},
    )
    assert response.status_code == 200, response.text
    assert [title for _, title, _ in world.sent()] == ["Defect reported: Speaker (A1)"]


def test_scheduling_many_devices_makes_one_message(world):
    response = world.client.post(
        "/api/v1/inventory/maintenance/bulk-schedule",
        json={"device_ids": [d.id for d in world.devices], "maintenance_type": "pat_test", "scheduled_date": "2027-02-01"},
    )
    assert response.status_code == 200, response.text
    assert world.sent() == [
        ("manager", "Maintenance scheduled: Speaker (A1) +2", "Type: Pat test\nDue: 2027-02-01"),
    ]


def test_devices_due_on_different_days_show_the_range(world):
    rows = [
        DeviceMaintenance(device_id=device.id, scheduled_date=day)
        for device, day in zip(world.devices, (date(2027, 6, 1), date(2027, 3, 1), None), strict=True)
    ]
    world.db.add_all(rows)
    world.db.commit()
    events.maintenance_scheduled([row.id for row in rows], ACTOR)
    assert world.sent()[0][2].endswith("Due: 2027-03-01 – 2027-06-01")


def test_logged_past_maintenance_sends_nothing(world):
    response = world.client.post(
        "/api/v1/inventory/maintenance",
        json={"device_id": world.devices[0].id, "maintenance_type": "repair", "status": "completed"},
    )
    assert response.status_code == 200, response.text
    assert world.sent() == []


def test_email_goes_to_staff_only_and_only_with_a_mail_server(world, monkeypatch):
    mailed = []
    monkeypatch.setattr("app.services.email.send_email", lambda message, db=None: mailed.append(message.to))
    company = Company(name="Client", email="client@example.com")
    world.db.add(company)
    world.db.commit()
    job_id = _create_job(world, owner=world.owner, company_id=company.id)
    world.sent()
    assert mailed == []
    monkeypatch.setattr(settings, "smtp_host", "mail.example.com")
    events.job_completed(job_id, ACTOR)
    world.sent()
    assert mailed == ["owner@example.com"]


def test_names_cannot_add_markup_to_an_email(world, monkeypatch):
    mailed = []
    monkeypatch.setattr("app.services.email.send_email", lambda message, db=None: mailed.append(message))
    monkeypatch.setattr(settings, "smtp_host", "mail.example.com")
    response = world.client.post(
        "/api/v1/inventory/defect-reports",
        json={"device_id": world.devices[0].id, "title": "<a href='https://x.example'>Sign in</a>", "severity": "low"},
    )
    assert response.status_code == 200, response.text
    world.sent()
    assert "<a " not in mailed[0].html_body
    assert "<a " in mailed[0].text_body


def test_a_switched_off_template_sends_nothing(world):
    for template in world.db.scalars(select(NotificationTemplate)):
        template.is_enabled = False
    world.db.commit()
    _create_job(world)
    assert world.sent() == []


def test_a_switched_off_event_sends_nothing(world):
    world.db.add(
        UserNotificationPreference(
            user_id=world.owner.id, event_type="job.created", email_enabled=False, web_push_enabled=False
        )
    )
    world.db.commit()
    _create_job(world, owner=world.owner)
    assert world.sent() == []


def test_one_failed_message_does_not_stop_the_others(world, monkeypatch):
    other = User(email="z@example.com", password_hash="x", full_name="z", role="admin")
    world.db.add(other)
    world.db.commit()
    reached = []

    def send(_db, user_id, _message):
        if user_id == world.manager.id:
            raise RuntimeError("boom")
        reached.append(user_id)
        return True

    monkeypatch.setattr(service, "send_to_user", send)
    _create_job(world)
    world.sent()
    assert reached == [other.id]


def test_swedish_values(world, monkeypatch):
    monkeypatch.setattr(events, "_company_default_locale", lambda _db: "sv")
    monkeypatch.setattr(service, "_company_default_locale", lambda _db: "sv")
    job_id = _create_job(world, owner=world.owner)
    world.sent()
    _put(world, job_id, status="confirmed")
    assert world.sent() == [("owner", "Jobb uppdaterat: J-1", "Status: Bekräftad")]


def test_every_listed_event_has_a_message_in_both_languages(world):
    listed = set(world.db.scalars(select(NotificationPreference.event_type)))
    for locale in ("en", "sv"):
        templates = select(NotificationTemplate.template_key).where(NotificationTemplate.locale == locale)
        assert set(world.db.scalars(templates)) == listed


def test_the_invoice_event_of_earlier_versions_is_removed(world):
    world.db.add(NotificationPreference(event_type="invoice.sent", label="Invoice sent"))
    world.db.commit()
    seed_notification_defaults(world.db)
    assert "invoice.sent" not in set(world.db.scalars(select(NotificationPreference.event_type)))
