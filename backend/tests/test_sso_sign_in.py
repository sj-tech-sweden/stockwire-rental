"""Sign-in through an identity provider: who gets in, and with which role."""

import base64
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi import HTTPException
from onelogin.saml2.utils import OneLogin_Saml2_Utils
from sqlalchemy import select

from app.domain.auth import sso
from app.domain.auth.models import User

ACS = "https://rental.example.com/api/v1/auth/sso/saml/acs"
SP = "https://rental.example.com/saml/metadata"


def _runtime(**changes):
    values = {
        "enabled": True,
        "auto_create_users": True,
        "sync_roles_on_login": True,
        "default_role": "viewer",
        "group_role_map": {},
        "oidc_providers": {},
        "saml_providers": {},
    }
    return sso.SSORuntimeConfig(**{**values, **changes})


def _sign_in(db, email, groups=(), runtime=None, subject=None, **extra):
    return sso.upsert_external_user(
        db,
        provider_key="idp",
        source="oidc",
        subject=subject or email,
        email=email,
        full_name="Kim Lee",
        groups=list(groups),
        allow_auto_create=True,
        runtime=runtime or _runtime(),
        **extra,
    )


def _user(db, email, role):
    user = User(
        email=email,
        password_hash="x",
        full_name=email,
        role=role,
        is_active=True,
        is_admin=role == "admin",
        created_at=datetime.now(UTC),
    )
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def address():
    """The test database is shared, so every test signs in someone of its own."""
    prefix = uuid.uuid4().hex[:8]
    return lambda name: f"{name}.{prefix}@example.com"


@pytest.fixture
def no_other_admins(db_session):
    others = db_session.scalars(select(User).where(User.role == "admin", User.is_active.is_(True))).all()
    for user in others:
        user.is_active = False
    db_session.commit()
    yield
    for user in others:
        user.is_active = True
    db_session.commit()


def test_role_set_in_the_app_stays_without_a_group_mapping(db_session, address):
    _user(db_session, address("boss"), "admin")
    _user(db_session, address("kim"), "manager")
    assert _sign_in(db_session, address("kim")).role == "manager"
    assert _sign_in(db_session, address("new")).role == "viewer"


def test_group_mapping_sets_the_role_but_keeps_the_last_admin(db_session, address, no_other_admins):
    runtime = _runtime(group_role_map={"Crew": "warehouse"})
    kim = _user(db_session, address("kim"), "admin")
    # Whatever the provider says, somebody must be able to manage the system.
    assert _sign_in(db_session, address("kim"), ["crew"], runtime).role == "admin"

    _user(db_session, address("boss"), "admin")
    assert _sign_in(db_session, address("kim"), ["crew"], runtime).role == "warehouse"
    assert kim.is_admin is False


def test_unverified_address_does_not_open_an_existing_account(db_session, address):
    _user(db_session, address("kim"), "admin")
    with pytest.raises(HTTPException) as refused:
        _sign_in(db_session, address("kim"), email_verified=False)
    assert refused.value.status_code == 403
    assert db_session.scalar(select(User.external_subject).where(User.email == address("kim"))) is None

    # Someone who already signed in this way is recognised by the provider's own id.
    _sign_in(db_session, address("kim"))
    assert _sign_in(db_session, address("kim"), email_verified=False).role == "admin"


def test_user_list_shows_an_internal_address(client, db_session):
    _sign_in(db_session, "kim@company.local")
    users = client.get("/api/v1/auth/users")
    assert users.status_code == 200, users.text
    assert "kim@company.local" in users.text


@pytest.fixture(scope="module")
def signer():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "idp")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return pem.decode(), cert.public_bytes(serialization.Encoding.PEM).decode()


def _provider(cert):
    raw = {
        "idp_entity_id": "https://idp",
        "idp_sso_url": "https://idp.example.com/sso",
        "idp_x509_cert": cert,
        "sp_entity_id": SP,
        "acs_url": ACS,
    }
    return sso._parse_saml_provider("idp", raw, _runtime())


def _response(signer, *, audience=SP, sent_to=ACS, signed=True):
    def at(minutes):
        return (datetime.now(UTC) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    xml = f"""<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" \
xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_{uuid.uuid4().hex}" Version="2.0" \
IssueInstant="{at(0)}" Destination="{sent_to}"><saml:Issuer>https://idp</saml:Issuer><samlp:Status>\
<samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/></samlp:Status>\
<saml:Assertion ID="_{uuid.uuid4().hex}" Version="2.0" IssueInstant="{at(0)}">\
<saml:Issuer>https://idp</saml:Issuer><saml:Subject><saml:NameID>kim@example.com</saml:NameID>\
<saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">\
<saml:SubjectConfirmationData NotOnOrAfter="{at(5)}" Recipient="{sent_to}"/></saml:SubjectConfirmation>\
</saml:Subject><saml:Conditions NotBefore="{at(-5)}" NotOnOrAfter="{at(5)}"><saml:AudienceRestriction>\
<saml:Audience>{audience}</saml:Audience></saml:AudienceRestriction></saml:Conditions>\
<saml:AuthnStatement AuthnInstant="{at(0)}" SessionIndex="1"><saml:AuthnContext><saml:AuthnContextClassRef>\
urn:oasis:names:tc:SAML:2.0:ac:classes:Password</saml:AuthnContextClassRef></saml:AuthnContext>\
</saml:AuthnStatement><saml:AttributeStatement><saml:Attribute Name="email"><saml:AttributeValue>\
kim@example.com</saml:AttributeValue></saml:Attribute></saml:AttributeStatement></saml:Assertion></samlp:Response>"""
    if signed:
        xml = OneLogin_Saml2_Utils.add_sign(xml, *signer)
        xml = xml.decode() if isinstance(xml, bytes) else xml
    return base64.b64encode(xml.encode()).decode()


def test_saml_response_signs_in(signer):
    identity = sso.parse_saml_response(_provider(signer[1]), _response(signer))
    assert identity["email"] == "kim@example.com"


@pytest.mark.parametrize(
    "wrong",
    [{"audience": "https://other"}, {"sent_to": "https://other.example.com/acs"}, {"signed": False}],
)
def test_saml_response_for_someone_else_is_refused(signer, wrong):
    with pytest.raises(HTTPException) as refused:
        sso.parse_saml_response(_provider(signer[1]), _response(signer, **wrong))
    assert refused.value.status_code == 401


@pytest.mark.parametrize(("email", "accepted"), [("kim@company.local", True), ("kim", False), ("", False)])
def test_sign_in_needs_an_email_address(email, accepted):
    names = {"subject_claim": "sub", "email_claim": "email", "name_claim": "name", "group_claim": "groups"}
    claims = {"sub": "s1", "email": email}
    if accepted:
        assert sso.claims_to_identity(SimpleNamespace(**names), claims)["email"] == email
        return
    with pytest.raises(HTTPException) as refused:
        sso.claims_to_identity(SimpleNamespace(**names), claims)
    assert refused.value.status_code == 400
