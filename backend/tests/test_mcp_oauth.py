"""Tests for the MCP OAuth authorization server and protected /mcp endpoint.

These exercise the browser-facing half of the OAuth 2.0 Authorization Code + PKCE
flow (discovery metadata, dynamic client registration, the login -> authorize ->
token exchange, refresh, and revocation) plus the bearer-token protection on the
``/mcp`` endpoint. They rely on the seeded admin user created by the ``client``
fixture (admin@example.com / secret123).
"""

import asyncio
import base64
import hashlib
import json
import re
import secrets
import zlib
from datetime import UTC
from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

import jwt
import pytest

from app.assistant.mcp_oauth import MCP_AUTH_CLAIMS, StockwireTokenVerifier, get_mcp_claims
from app.assistant.mcp_oauth_router import _decode_saml_relay_state
from app.assistant.mcp_server import WRITE_TOOLS, _build_handler, iter_mcp_specs


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _new_verifier() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


REDIRECT_URI = "http://localhost/callback"


def _allow(client, page, decision="allow", **changes):
    """Answer the page that asks if the app may use the account."""
    assert page.status_code == 200 and "Allow Test MCP Client" in page.text, page.text
    fields = dict(re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', page.text))
    fields = {key: unescape(value) for key, value in fields.items()}
    return client.post(
        "/oauth/authorize", data={**fields, "decision": decision, **changes}, follow_redirects=False
    )


# ---------------------------------------------------------------------------
# Discovery metadata
# ---------------------------------------------------------------------------


def test_authorization_server_metadata(client):
    resp = client.get("/.well-known/oauth-authorization-server")
    assert resp.status_code == 200
    meta = resp.json()
    assert meta["issuer"].endswith("/api/v1") or "localhost" in meta["issuer"]
    assert meta["authorization_endpoint"].endswith("/oauth/authorize")
    assert meta["token_endpoint"].endswith("/oauth/token")
    assert meta["registration_endpoint"].endswith("/oauth/register")
    assert "S256" in meta["code_challenge_methods_supported"]


def test_protected_resource_metadata(client):
    resp = client.get("/.well-known/oauth-protected-resource")
    assert resp.status_code == 200
    meta = resp.json()
    assert meta["resource"].endswith("/mcp")


# ---------------------------------------------------------------------------
# Dynamic client registration
# ---------------------------------------------------------------------------


def _register_client(client):
    resp = client.post(
        "/oauth/register",
        json={
            "client_name": "Test MCP Client",
            "redirect_uris": [REDIRECT_URI],
            "token_endpoint_auth_method": "none",
            "scope": "mcp",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["client_id"]
    assert body["redirect_uris"] == [REDIRECT_URI]
    assert "code" in body["response_types"]
    return body["client_id"]


def test_dynamic_client_registration(client):
    _register_client(client)


# ---------------------------------------------------------------------------
# Full authorization-code + PKCE flow
# ---------------------------------------------------------------------------


def _register(client):
    return _register_client(client)


def _authorize_and_exchange(client, client_id):
    verifier = _new_verifier()
    challenge = _s256(verifier)

    # 1. Authorize without a session cookie -> login page (200, not a redirect).
    auth_params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "xyz123",
        "scope": "mcp",
    }
    resp = client.get("/oauth/authorize", params=auth_params, follow_redirects=False)
    assert resp.status_code == 200
    assert "Sign in to authorize MCP" in resp.text

    # 2. Log in (sets the mcp_session cookie).
    login = client.post(
        "/oauth/login",
        data={"email": "admin@example.com", "password": "secret123", "next": "/oauth/authorize"},
        follow_redirects=False,
    )
    assert login.status_code == 302
    assert "mcp_session" in client.cookies

    # 3. Authorize again with the session cookie, and allow the app -> 302 to redirect_uri with code.
    resp2 = _allow(client, client.get("/oauth/authorize", params=auth_params, follow_redirects=False))
    assert resp2.status_code == 302
    location = resp2.headers["location"]
    assert location.startswith(REDIRECT_URI + "?")
    assert "code=" in location
    assert "state=xyz123" in location

    code = location.split("code=", 1)[1].split("&")[0]

    # 4. Exchange the code (+ PKCE verifier) for tokens.
    token_resp = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
        },
    )
    assert token_resp.status_code == 200
    tokens = token_resp.json()
    assert tokens["token_type"] == "Bearer"
    assert tokens["access_token"]
    assert tokens["refresh_token"]
    assert "mcp" in tokens["scope"]
    return tokens


def test_authorization_code_pkce_flow(client):
    client_id = _register(client)
    tokens = _authorize_and_exchange(client, client_id)
    assert tokens["access_token"]


def test_token_exchange_rejects_bad_pkce(client):
    client_id = _register(client)
    verifier = _new_verifier()
    challenge = _s256(verifier)

    auth_params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "scope": "mcp",
    }
    client.get("/oauth/authorize", params=auth_params, follow_redirects=False)
    client.post(
        "/oauth/login",
        data={"email": "admin@example.com", "password": "secret123", "next": "/oauth/authorize"},
        follow_redirects=False,
    )
    resp2 = _allow(client, client.get("/oauth/authorize", params=auth_params, follow_redirects=False))
    code = resp2.headers["location"].split("code=", 1)[1].split("&")[0]

    # Wrong verifier -> invalid_grant.
    bad = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": _new_verifier(),
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
        },
    )
    assert bad.status_code == 400
    assert bad.json()["error"] == "invalid_grant"


def test_app_gets_no_code_without_a_yes(client):
    client_id = _register(client)
    params = {"client_id": client_id, "redirect_uri": REDIRECT_URI, "code_challenge": "c" * 43, "state": "s1"}
    client.post("/oauth/login", data={"email": "ADMIN@example.com", "password": "secret123"}, follow_redirects=False)
    page = client.get("/oauth/authorize", params=params, follow_redirects=False)
    # The page says who asks, for which account, and where the access goes.
    assert "Test MCP Client" in page.text and "admin@example.com" in page.text
    assert "<strong>localhost</strong>" in page.text

    # A form made by another site has no valid answer in it, and an answer fits one request only.
    forged = client.post("/oauth/authorize", data={**params, "decision": "allow"}, follow_redirects=False)
    assert forged.status_code == 200
    assert _allow(client, page, code_challenge="d" * 43).status_code == 200

    no = _allow(client, page, decision="deny")
    assert "error=access_denied" in no.headers["location"] and "state=s1" in no.headers["location"]
    assert "code=" in _allow(client, page).headers["location"]


def test_app_name_is_shown_as_text(client):
    body = {"client_name": "<script>x</script>", "redirect_uris": [REDIRECT_URI + "?a=1"]}
    client_id = client.post("/oauth/register", json=body).json()["client_id"]
    client.post("/oauth/login", data={"email": "admin@example.com", "password": "secret123"}, follow_redirects=False)
    params = {"client_id": client_id, "code_challenge": "c" * 43}
    assert "<script>" not in client.get("/oauth/authorize", params=params).text
    # An address that already has a query keeps it.
    refused = client.get("/oauth/authorize", params={"client_id": client_id}, follow_redirects=False)
    assert refused.headers["location"].startswith(REDIRECT_URI + "?a=1&error=")


def test_mcp_token_does_not_open_the_rest_of_the_api(client):
    from app.domain.auth.security import create_access_token, decode_token

    tokens = _authorize_and_exchange(client, _register(client))
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(tokens["access_token"])
    verify = StockwireTokenVerifier().verify_token
    assert asyncio.run(verify(tokens["access_token"])) is not None
    user_id = int(decode_token(tokens["access_token"], allow_mcp=True)["sub"])
    ordinary = create_access_token(user_id, "admin@example.com", "admin")
    assert asyncio.run(verify(ordinary)) is not None


def test_authorize_rejects_plain_pkce(client):
    client_id = _register(client)
    auth_params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "code_challenge": "abc",
        "code_challenge_method": "plain",
        "scope": "mcp",
    }
    # Unauthenticated -> login page; the plain-method rejection only applies once
    # the user is logged in, so log in first then re-check.
    client.get("/oauth/authorize", params=auth_params, follow_redirects=False)
    client.post(
        "/oauth/login",
        data={"email": "admin@example.com", "password": "secret123", "next": "/oauth/authorize"},
        follow_redirects=False,
    )
    resp2 = client.get("/oauth/authorize", params=auth_params, follow_redirects=False)
    assert resp2.status_code == 302
    assert "error=invalid_request" in resp2.headers["location"]


# ---------------------------------------------------------------------------
# Refresh + revocation
# ---------------------------------------------------------------------------


def test_refresh_token(client):
    client_id = _register(client)
    tokens = _authorize_and_exchange(client, client_id)

    refresh = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
        },
    )
    assert refresh.status_code == 200
    body = refresh.json()
    assert body["access_token"]
    assert body["refresh_token"]


def test_revoke_token(client):
    client_id = _register(client)
    tokens = _authorize_and_exchange(client, client_id)

    revoke = client.post(
        "/oauth/revoke",
        data={"token": tokens["refresh_token"]},
    )
    assert revoke.status_code == 200

    # The revoked refresh token no longer works.
    refresh = client.post(
        "/oauth/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
        },
    )
    assert refresh.status_code == 400


# ---------------------------------------------------------------------------
# /mcp endpoint protection
# ---------------------------------------------------------------------------


def test_mcp_requires_bearer_token(client):
    # The client fixture sets a default Authorization header, so drop it to test
    # the unauthenticated case. We hit ``/mcp/`` (the trailing-slash form) so the
    # request reaches the bearer-auth middleware rather than Starlette's
    # ``/mcp`` -> ``/mcp/`` redirect.
    prior = client.headers.pop("Authorization", None)
    try:
        # No token at all -> 401.
        resp = client.get("/mcp/", follow_redirects=False)
        assert resp.status_code == 401
    finally:
        if prior is not None:
            client.headers["Authorization"] = prior

    # Garbage token -> 401.
    resp2 = client.get("/mcp/", headers={"Authorization": "Bearer not-a-real-token"}, follow_redirects=False)
    assert resp2.status_code == 401


def test_mcp_accepts_valid_token(client):
    # The ``client`` fixture seeds the admin user the token refers to.
    from app.assistant.mcp_oauth import StockwireTokenVerifier
    from app.domain.auth.security import create_access_token

    admin_id = next(u["id"] for u in client.get("/api/v1/auth/users").json() if u["email"] == "admin@example.com")
    token = create_access_token(admin_id, "admin@example.com", "admin")
    result = asyncio.run(StockwireTokenVerifier().verify_token(token))
    assert result is not None
    assert result.subject == str(admin_id)
    assert "mcp" in result.scopes
    # The original JWT claims are carried on the AccessToken for the tool
    # handlers to gate on (admin-only write tools check the role).
    assert result.claims["role"] == "admin"

    bad = asyncio.run(StockwireTokenVerifier().verify_token("not-a-real-token"))
    assert bad is None


def test_mcp_verifier_rejects_disabled_user(test_engine):
    from datetime import datetime

    from sqlalchemy.orm import sessionmaker

    from app.assistant.mcp_oauth import StockwireTokenVerifier
    from app.domain.auth.models import User
    from app.domain.auth.security import create_access_token

    # Insert a disabled user directly into the test engine.
    TestingSession = sessionmaker(bind=test_engine)
    with TestingSession() as db:
        db.add(
            User(
                id=4242,
                email="disabled@example.com",
                password_hash="x",
                full_name="Disabled",
                role="admin",
                is_active=False,
                auth_source="local",
                created_at=datetime.now(UTC),
            )
        )
        db.commit()

    token = create_access_token(4242, "disabled@example.com", "admin")
    result = asyncio.run(StockwireTokenVerifier().verify_token(token))
    # A disabled user must be rejected even with a structurally valid token.
    assert result is None


# ---------------------------------------------------------------------------
# Admin gate on write tools (security)
# ---------------------------------------------------------------------------


def _dummy_kwargs(spec):
    """Build dummy keyword args for a handler from its declared parameters.

    The admin gate runs before the arguments are used, so exact values do not
    matter here.
    """
    props = spec["parameters"].get("properties", {})
    required = set(spec["parameters"].get("required", []))
    kwargs = {}
    for name, schema in props.items():
        t = schema.get("type", "string")
        if t == "integer":
            kwargs[name] = 1
        elif t == "number":
            kwargs[name] = 1.0
        elif t == "boolean":
            kwargs[name] = True
        elif t == "array":
            kwargs[name] = []
        elif t == "object":
            kwargs[name] = {}
        else:
            kwargs[name] = "x"
    # Supply only required args; optional ones keep their defaults.
    return {k: v for k, v in kwargs.items() if k in required}


def test_write_tools_rejected_for_non_admin(test_engine):
    spec = next(s for s in iter_mcp_specs() if s["name"] == "update_product_manufacturer")
    handler = _build_handler(spec)
    token = MCP_AUTH_CLAIMS.set({"sub": "2", "role": "user", "scopes": ["mcp"]})
    try:
        assert get_mcp_claims()["role"] == "user"
        result = json.loads(handler(**_dummy_kwargs(spec)))
        assert "Your role may not use this tool" in result.get("error", "")
    finally:
        MCP_AUTH_CLAIMS.reset(token)


def test_write_tools_allowed_for_admin(test_engine):
    spec = next(s for s in iter_mcp_specs() if s["name"] == "update_product_manufacturer")
    handler = _build_handler(spec)
    token = MCP_AUTH_CLAIMS.set({"sub": "1", "role": "admin", "scopes": ["mcp"]})
    try:
        assert get_mcp_claims()["role"] == "admin"
        # The gate passes; the handler proceeds (it will open a DB session and may
        # return a real result or a DB error, but it must not be the admin error).
        result = json.loads(handler(**_dummy_kwargs(spec)))
        assert "Your role may not use this tool" not in result.get("error", "")
    finally:
        MCP_AUTH_CLAIMS.reset(token)


def test_write_tools_set_is_non_empty():
    assert WRITE_TOOLS
    assert "update_product_manufacturer" in WRITE_TOOLS


# ---------------------------------------------------------------------------
# SSO (OIDC / SAML) bridge into /oauth/login
# ---------------------------------------------------------------------------


def _enable_sso_settings(monkeypatch, *, oidc: bool = True, saml: bool = False):
    """Turn on SSO in the test settings and register dummy providers."""
    from app.config import settings

    monkeypatch.setattr(settings, "sso_enabled", True, raising=False)
    if oidc:
        monkeypatch.setattr(
            settings,
            "oidc_providers",
            json.dumps(
                {
                    "testoidc": {
                        "display_name": "Test OIDC",
                        "client_id": "cid",
                        "client_secret": "secret",
                        "authorization_endpoint": "https://idp.example/authorize",
                        "token_endpoint": "https://idp.example/token",
                        "jwks_uri": "https://idp.example/jwks",
                        "scopes": "openid email",
                        "enabled": True,
                    }
                }
            ),
            raising=False,
        )
    if saml:
        monkeypatch.setattr(
            settings,
            "saml_providers",
            json.dumps(
                {
                    "testsaml": {
                        "display_name": "Test SAML",
                        "idp_entity_id": "https://idp.example",
                        "idp_sso_url": "https://idp.example/saml/login",
                        "idp_x509_cert": "cert",
                        "sp_entity_id": "sp",
                        "acs_url": "https://app.example/oauth/sso/saml/callback",
                        "enabled": True,
                    }
                }
            ),
            raising=False,
        )


def test_login_page_shows_sso_buttons_when_enabled(client, monkeypatch):
    _enable_sso_settings(monkeypatch, oidc=True, saml=True)
    resp = client.get("/oauth/login", follow_redirects=False)
    assert resp.status_code == 200
    assert "Continue with Test OIDC" in resp.text
    assert "Continue with Test SAML" in resp.text
    # The OIDC button links to the MCP SSO start endpoint.
    assert "/oauth/sso/oidc/start/testoidc" in resp.text


def test_login_page_hides_sso_buttons_when_disabled(client, monkeypatch):
    # Default test settings have SSO disabled.
    from app.config import settings

    monkeypatch.setattr(settings, "sso_enabled", False, raising=False)
    resp = client.get("/oauth/login", follow_redirects=False)
    assert resp.status_code == 200
    assert "Continue with" not in resp.text


def test_oidc_start_redirects_to_idp(client, monkeypatch):
    _enable_sso_settings(monkeypatch, oidc=True)
    resp = client.get(
        "/oauth/sso/oidc/start/testoidc",
        params={"next": "/oauth/authorize"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    location = resp.headers["location"]
    assert location.startswith("https://idp.example/authorize")
    # The callback URL (with provider + next) is the OIDC redirect_uri. It is
    # URL-encoded inside the query string.
    assert "/oauth/sso/oidc/callback" in unquote(location)
    # State cookie is bound to the browser session.
    assert "oidc_state" in client.cookies


def test_oidc_start_404_when_sso_disabled(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "sso_enabled", False, raising=False)
    resp = client.get(
        "/oauth/sso/oidc/start/testoidc",
        params={"next": "/oauth/authorize"},
        follow_redirects=False,
    )
    assert resp.status_code == 404


def test_oidc_callback_sets_mcp_session_cookie(client, monkeypatch):
    _enable_sso_settings(monkeypatch, oidc=True)
    # The OIDC token exchange, identity mapping and user upsert are external /
    # network calls; mock them. Only the cookie issuance + redirect are under test.
    from app.assistant import mcp_oauth_router as router_mod
    from app.domain.auth.models import User

    monkeypatch.setattr(router_mod, "verify_oidc_state", lambda provided, expected: True)
    monkeypatch.setattr(
        router_mod, "exchange_oidc_code", lambda provider, code, uri: {"sub": "s", "email": "sso@example.com"}
    )
    monkeypatch.setattr(
        router_mod,
        "claims_to_identity",
        lambda provider, claims: {
            "subject": "s",
            "email": "sso@example.com",
            "email_verified": True,
            "full_name": "SSO User",
            "groups": [],
        },
    )
    monkeypatch.setattr(
        router_mod,
        "upsert_external_user",
        lambda db, **kwargs: User(
            id=1,
            email="sso@example.com",
            password_hash="x",
            role="admin",
            is_active=True,
            full_name="SSO User",
        ),
    )

    # Simulate the IdP redirect back with the oidc_state cookie set by /start.
    client.cookies.set("oidc_state", "abc")
    resp = client.get(
        "/oauth/sso/oidc/callback",
        params={
            "provider": "testoidc",
            "code": "c",
            "state": "abc",
            "next": "/oauth/authorize",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["location"].startswith("/oauth/authorize")
    assert "mcp_session" in client.cookies


def test_saml_start_redirects_to_idp(client, monkeypatch):
    _enable_sso_settings(monkeypatch, saml=True)
    resp = client.get(
        "/oauth/sso/saml/start/testsaml",
        params={"next": "/oauth/authorize"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    location = resp.headers["location"]
    assert location.startswith("https://idp.example/saml/login")
    # RelayState carries the provider + the bounce-back URL.
    query = parse_qs(urlparse(location).query)
    state = _decode_saml_relay_state(query["RelayState"][0])
    assert state == {"provider": "testsaml", "redirect": "/oauth/authorize"}
    # The provider gets a request that says where the answer goes.
    request = zlib.decompress(base64.b64decode(query["SAMLRequest"][0]), -15).decode()
    assert "/oauth/sso/saml/callback" in request


# ---------------------------------------------------------------------------
# A signed-in app that uses the server
# ---------------------------------------------------------------------------


def _user_token(client, role="admin"):
    from app.domain.auth.security import create_access_token

    email = f"{role}-mcp@example.com"
    created = client.post(
        "/api/v1/auth/users",
        json={"email": email, "password": "secret123", "full_name": role, "role": role, "is_active": True},
    )
    assert created.status_code in (200, 201), created.text
    return create_access_token(created.json()["id"], email, role, mcp_only=True)


def _rpc(client, token, method, params=None, path="/mcp"):
    resp = client.post(
        path,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            # Not localhost: the address that an install has on the internet.
            "Host": "stockwire.example.com",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 200, resp.text
    data = next(line for line in resp.text.splitlines() if line.startswith("data: "))
    return json.loads(data.removeprefix("data: "))["result"]


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_signed_in_app_can_connect_and_list_the_tools(client, path):
    token = _user_token(client)
    hello = _rpc(
        client,
        token,
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
        path,
    )
    assert hello["serverInfo"]["name"] == "stockwire-assistant"

    tools = {tool["name"]: tool for tool in _rpc(client, token, "tools/list", path=path)["tools"]}
    assert set(tools) == {spec["name"] for spec in iter_mcp_specs(readonly=False)}
    # The app knows which tools change something, and which values they take.
    assert tools["search_products"]["annotations"]["readOnlyHint"] is True
    assert tools["create_customer"]["annotations"]["readOnlyHint"] is False
    severity = tools["flag_damaged_device"]["inputSchema"]["properties"]["severity"]
    assert "critical" in json.dumps(severity)
    item_name = tools["check_inventory_stock"]["inputSchema"]["properties"]["item_name"]
    assert item_name["description"].startswith("Full product name")


def test_tools_follow_the_role_of_the_one_who_signed_in(client):
    call = {"name": "create_customer", "arguments": {"name": "Acme"}}
    refused = _rpc(client, _user_token(client, "viewer"), "tools/call", call)
    assert "Your role may not use this tool" in refused["content"][0]["text"]
    allowed = _rpc(client, _user_token(client, "admin"), "tools/call", call)
    assert json.loads(allowed["content"][0]["text"])["success"] is True


def test_metadata_is_found_from_the_address_of_the_server(client):
    refused = client.post("/mcp", headers={"Authorization": "Bearer nope"}, json={})
    assert refused.status_code == 401
    pointer = re.search(r'resource_metadata="([^"]+)"', refused.headers["www-authenticate"]).group(1)
    found = client.get(urlparse(pointer).path)
    assert found.status_code == 200
    assert found.json()["resource"].endswith("/mcp")


@pytest.mark.parametrize(
    ("asked", "status"),
    [
        ("http://localhost:3118/callback", 200),
        ("http://localhost:3118/other", 400),
        ("http://evil.example:3118/callback", 400),
        ("http://localhost:3118@evil.example/callback", 400),
        ("https://localhost:3118/callback", 400),
    ],
)
def test_app_on_this_computer_may_use_another_port(client, asked, status):
    registered = client.post("/oauth/register", json={"redirect_uris": [REDIRECT_URI]}).json()
    page = client.get(
        "/oauth/authorize",
        params={"client_id": registered["client_id"], "redirect_uri": asked, "code_challenge": "x"},
        follow_redirects=False,
    )
    assert page.status_code == status


def test_other_addresses_must_match_with_the_port(client):
    registered = client.post("/oauth/register", json={"redirect_uris": ["https://app.example/cb"]}).json()
    page = client.get(
        "/oauth/authorize",
        params={"client_id": registered["client_id"], "redirect_uri": "https://app.example:8443/cb", "code_challenge": "x"},
    )
    assert page.status_code == 400
