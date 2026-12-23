from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.domain.auth import invitations
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User, UserInvitation
from app.domain.auth.security import create_access_token
from app.domain.auth.sso import get_runtime_sso_config, upsert_external_user
from app.main import app

URL = "/api/v1/auth/invitations"
PERSON = {"email": "Kim@Example.com", "full_name": "Kim Berg Larsson", "role": "warehouse"}
PASSWORD = "kims-own-password"


@pytest.fixture
def mail(monkeypatch):
    """Outgoing mail: what was sent, and the error to answer with."""

    class Mail(list):
        error = None

    sent = Mail()

    def send(message, db=None):
        sent.append(message)
        return sent.error

    monkeypatch.setattr(invitations, "is_email_configured", lambda db=None: True)
    monkeypatch.setattr(invitations, "send_email", send)
    return sent


def invite(client, **changes):
    response = client.post(URL, json={**PERSON, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def token_of(answer):
    return answer["link"].rsplit("/", 1)[1]


def accept(client, token, password=PASSWORD):
    return client.post(f"{URL}/accept", json={"token": token, "password": password})


def test_an_invited_person_chooses_a_password_and_signs_in(client, mail, db_session, realtime_events):
    answer = invite(client)
    assert answer["invitation"]["email_status"] == "sent"
    assert answer["email_error"] is None
    assert answer["link"] in mail[0].text_body
    assert mail[0].to == "kim@example.com"
    # No account yet, and the database doesn't hold the link.
    assert db_session.scalar(select(User).where(User.email == "kim@example.com")) is None
    assert client.post("/api/v1/auth/login", json={"email": PERSON["email"], "password": PASSWORD}).status_code == 401
    assert db_session.scalar(select(UserInvitation.token_hash)) != token_of(answer)

    shown = client.post(f"{URL}/lookup", json={"token": token_of(answer)}).json()
    assert shown == {"email": "kim@example.com", "full_name": PERSON["full_name"], "company_name": None}

    accepted = accept(client, token_of(answer))
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["user"]["role"] == "warehouse"
    assert accepted.json()["access_token"]
    login = client.post("/api/v1/auth/login", json={"email": PERSON["email"], "password": PASSWORD})
    assert login.json()["user"]["full_name"] == PERSON["full_name"]
    assert (login.json()["user"]["first_name"], login.json()["user"]["last_name"]) == ("Kim", "Berg Larsson")

    # The link works once.
    assert accept(client, token_of(answer), "another-password").status_code == 404
    assert client.get(URL).json() == []
    assert [event[1]["entity"] for event in realtime_events if event[0] == "auth.updated"] == ["invitation", "user"]


def test_an_invited_admin_is_an_admin(client, db_session):
    accept(client, token_of(invite(client, role="admin")))
    assert db_session.scalar(select(User.is_admin).where(User.email == "kim@example.com")) is True


def test_expired_and_withdrawn_links_are_refused(client, db_session):
    answer = invite(client)
    invitation = db_session.scalar(select(UserInvitation))
    invitation.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()
    for path in ("lookup", "accept"):
        body = {"token": token_of(answer), "password": PASSWORD}
        assert client.post(f"{URL}/{path}", json=body).status_code == 404

    # A new link starts a new period, and replaces the old one.
    renewed = client.post(f"{URL}/{invitation.id}/resend", json={}).json()
    assert client.post(f"{URL}/lookup", json={"token": token_of(answer)}).status_code == 404
    assert client.post(f"{URL}/lookup", json={"token": token_of(renewed)}).status_code == 200

    assert client.delete(f"{URL}/{invitation.id}").status_code == 204
    assert accept(client, token_of(renewed)).status_code == 404
    assert client.delete(f"{URL}/{invitation.id}").status_code == 404


def test_the_admin_sees_when_the_email_was_not_sent(client, mail):
    mail.error = "Connection refused"
    answer = invite(client)
    assert answer["email_error"] == "Connection refused"
    assert client.get(URL).json()[0]["email_status"] == "failed"
    assert "token" not in str(client.get(URL).json())

    mail.error = None
    client.post(f"{URL}/{answer['invitation']['id']}/resend", json={})
    assert client.get(URL).json()[0]["email_status"] == "sent"

    # A link to pass on in another way.
    link_only = client.post(f"{URL}/{answer['invitation']['id']}/resend", json={"send_email": False}).json()
    assert link_only["invitation"]["email_status"] == "not_sent"
    assert len(mail) == 2


def test_without_email_the_admin_gets_a_link_to_the_address_they_use(client, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "password_reset_base_url", "")
    monkeypatch.setattr(settings, "frontend_base_url", "")
    answer = invite(client, app_url="http://192.168.1.20:9000/settings?tab=auth")
    assert answer["link"].startswith("http://192.168.1.20:9000/invitation/")
    assert (answer["invitation"]["email_status"], answer["email_error"]) == ("not_sent", None)

    # A configured address is the one that works for everybody.
    monkeypatch.setattr(settings, "frontend_base_url", "https://rental.example.com/")
    resent = client.post(
        f"{URL}/{answer['invitation']['id']}/resend", json={"app_url": "http://localhost:9000"}
    ).json()
    assert resent["link"].startswith("https://rental.example.com/invitation/")


def test_the_email_follows_the_company_and_cannot_hold_html(client, mail):
    client.put(
        "/api/v1/settings/company-profile",
        json={"company_name": "Ljud & Ljus <AB>", "default_language": "sv"},
    )
    invite(client, full_name="<b>Kim</b> {days}")
    assert mail[0].subject == "Du är inbjuden till Ljud & Ljus <AB>"
    assert "<b>Kim</b> {days}" in mail[0].text_body
    assert "&lt;b&gt;Kim&lt;/b&gt;" in mail[0].html_body
    assert "Ljud &amp; Ljus &lt;AB&gt;" in mail[0].html_body


def test_one_invitation_or_account_per_address(client, db_session):
    assert client.post(URL, json={**PERSON, "email": "ADMIN@example.com"}).status_code == 409
    answer = invite(client)
    assert client.post(URL, json={**PERSON, "email": "kim@example.com"}).status_code == 409

    # The admin creates the account by hand instead: the invitation is no longer needed.
    created = client.post("/api/v1/auth/users", json={**PERSON, "password": PASSWORD})
    assert created.status_code == 201
    assert client.get(URL).json() == []
    assert accept(client, token_of(answer), "another-password").status_code == 404


def test_an_account_that_appeared_meanwhile_is_not_taken_over(client, db_session):
    answer = invite(client)
    db_session.add(User(email="kim@example.com", password_hash="untouched", full_name="Kim", role="viewer"))
    db_session.commit()
    assert accept(client, token_of(answer)).status_code == 409
    db_session.expire_all()
    assert db_session.scalar(select(User.password_hash).where(User.email == "kim@example.com")) == "untouched"


def test_wrong_input_is_refused(client):
    for changes in ({"email": "kim"}, {"full_name": "  "}, {"role": "owner"}, {"app_url": "javascript:alert(1)"}):
        assert client.post(URL, json={**PERSON, **changes}).status_code == 422
    assert accept(client, token_of(invite(client)), "short").status_code == 422
    assert accept(client, "not-a-token").status_code == 404


def test_only_admins_invite(client, db_session):
    invitation_id = invite(client)["invitation"]["id"]
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)
    for role in ("manager", "warehouse", "viewer"):
        user = User(email=f"{role}@invite.test", password_hash="x", full_name=role, role=role)
        db_session.add(user)
        db_session.commit()
        headers = {"Authorization": f"Bearer {create_access_token(user.id, user.email, role)}"}
        assert client.get(URL, headers=headers).status_code == 403
        assert client.post(URL, headers=headers, json=PERSON).status_code == 403
        assert client.post(f"{URL}/{invitation_id}/resend", headers=headers, json={}).status_code == 403
        assert client.delete(f"{URL}/{invitation_id}", headers=headers).status_code == 403


def test_withdrawn_while_the_email_is_being_sent(client, db_session, monkeypatch):
    def slow_mail_server(message, db=None):
        db_session.execute(delete(UserInvitation))
        db_session.commit()

    monkeypatch.setattr(invitations, "is_email_configured", lambda db=None: True)
    monkeypatch.setattr(invitations, "send_email", slow_mail_server)
    assert client.post(URL, json=PERSON).status_code == 404
    assert client.get(URL).json() == []


@pytest.mark.parametrize(
    ("sync_roles", "group_roles", "role"),
    [
        (False, {"Admins": "admin"}, "warehouse"),
        (True, {"Admins": "admin"}, "viewer"),
        # Without a group mapping the directory says nothing about roles.
        (True, {}, "warehouse"),
    ],
)
def test_an_invited_person_who_signs_in_with_sso_gets_the_role(client, db_session, sync_roles, group_roles, role):
    invite(client)
    runtime = replace(
        get_runtime_sso_config(db_session), sync_roles_on_login=sync_roles, group_role_map=group_roles
    )
    user = upsert_external_user(
        db_session,
        provider_key="entra",
        source="oidc",
        subject="kim-1",
        email="Kim@example.com",
        full_name="Kim",
        groups=[],
        allow_auto_create=True,
        runtime=runtime,
    )
    assert (user.role, user.is_admin) == (role, False)
    assert client.get(URL).json() == []


def test_an_unconfirmed_address_cannot_claim_an_invitation(client, db_session):
    invite(client)
    user = upsert_external_user(
        db_session,
        provider_key="entra",
        source="oidc",
        subject="stranger",
        email="kim@example.com",
        full_name="Kim",
        groups=[],
        allow_auto_create=True,
        runtime=get_runtime_sso_config(db_session),
        email_verified=False,
    )
    assert user.role == "viewer"
    assert len(client.get(URL).json()) == 1
