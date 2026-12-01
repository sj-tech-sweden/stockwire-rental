import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.domain.auth.deps import _api_key_user
from app.domain.auth.models import APIKey
from app.domain.inventory.models import Product
from app.domain.partners import router as partners_router
from app.domain.partners.matching import compute_mapping_suggestions
from app.domain.partners.service import PartnerRequestError, decode_invite, encode_invite
from app.domain.settings.models import AppSetting


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch):
    monkeypatch.setattr(partners_router, "validate_partner_url", lambda raw, resolve=True: raw.strip().rstrip("/"))


def _instances(db):
    db.expire_all()
    setting = db.query(AppSetting).filter_by(key="integrations.plugins").one()
    return json.loads(setting.value_json)["stockwire_instances"]


def test_invite_code_round_trip():
    code = encode_invite("https://a.example.com", "tok" * 12, "Partner A")
    assert decode_invite(code) == {"url": "https://a.example.com", "token": "tok" * 12, "name": "Partner A"}
    with pytest.raises(HTTPException):
        decode_invite("garbage")


def test_pairing_creates_scoped_key_and_instance_and_invite_is_single_use(client, db_session):
    invite = client.post("/api/v1/partner-links/invites", json={"api_url": "https://a.example.com"})
    assert invite.status_code == 200, invite.text
    token = decode_invite(invite.json()["code"])["token"]

    body = {
        "token": token,
        "instance_name": "Partner B",
        "api_url": "https://b.example.com",
        "api_key": "b" * 40,
    }
    paired = client.post("/api/v1/partner/pair", json=body)
    assert paired.status_code == 200, paired.text
    assert len(paired.json()["api_key"]) >= 40

    (instance,) = _instances(db_session)
    assert instance["api_url"] == "https://b.example.com"
    assert instance["api_key"] == "b" * 40
    assert instance["create_subrent_jobs"] and instance["accept_subrent_jobs"]
    assert instance["supplier_company_id"]
    key = db_session.query(APIKey).filter_by(name=instance["inbound_key_name"]).one()
    assert key.scope == "partner" and key.is_active

    assert client.post("/api/v1/partner/pair", json=body).status_code == 403


def test_pair_rejects_unknown_token(client):
    response = client.post(
        "/api/v1/partner/pair",
        json={"token": "x" * 30, "instance_name": "B", "api_url": "https://b.example.com", "api_key": "k" * 30},
    )
    assert response.status_code == 403


def test_partner_key_scope_is_enforced():
    key = APIKey(name="partner:x", scope="partner")
    allowed = SimpleNamespace(url=SimpleNamespace(path="/api/v1/partner/catalog"))
    allowed_sub = SimpleNamespace(url=SimpleNamespace(path="/api/v1/jobs/subrentals/incoming"))
    denied = SimpleNamespace(url=SimpleNamespace(path="/api/v1/inventory/products"))
    assert _api_key_user(key, allowed).email == "api-key:partner:x"
    assert _api_key_user(key, allowed_sub).email == "api-key:partner:x"
    with pytest.raises(HTTPException) as exc:
        _api_key_user(key, denied)
    assert exc.value.status_code == 403
    # Full keys keep working everywhere.
    assert _api_key_user(APIKey(name="full", scope="full"), denied).role == "admin"


def test_connect_redeems_invite_and_configures_partner(client, db_session, monkeypatch):
    sent = {}

    def fake_request(method, url, api_key, body=None):
        sent.update(method=method, url=url, body=body)
        return {"instance_name": "Partner A", "api_key": "a" * 40}

    monkeypatch.setattr(partners_router, "partner_json_request", fake_request)
    code = encode_invite("https://a.example.com", "t" * 40, "Partner A")
    response = client.post(
        "/api/v1/partner-links/connect",
        json={"code": code, "api_url": "https://b.example.com", "instance_name": "Partner B"},
    )
    assert response.status_code == 200, response.text
    assert sent["url"] == "https://a.example.com/api/v1/partner/pair"
    assert sent["body"]["token"] == "t" * 40
    assert sent["body"]["api_url"] == "https://b.example.com"
    assert db_session.query(APIKey).filter_by(scope="partner").count() == 1

    (instance,) = _instances(db_session)
    assert instance["name"] == "Partner A"
    assert instance["api_key"] == "a" * 40
    assert instance["api_url"] == "https://a.example.com"

    self_connect = client.post(
        "/api/v1/partner-links/connect",
        json={"code": code, "api_url": "https://a.example.com"},
    )
    assert self_connect.status_code == 422


def test_mapping_suggestions_endpoint(client, db_session, monkeypatch):
    db_session.add_all(
        [
            Product(sku="MIC-1", name="Shure SM58 microphone", category="audio"),
            Product(sku="LOCAL-2", name="Wireless handheld mic SLX", category="audio", barcode="0012345678905"),
            Product(sku="CABLE-3", name="XLR cable 5m", category="cables"),
        ]
    )
    db_session.add(
        AppSetting(
            key="integrations.plugins",
            value_json=json.dumps(
                {
                    "stockwire_instances": [
                        {"id": "p1", "name": "Partner", "enabled": True, "api_url": "https://a.example.com", "api_key": "k" * 30}
                    ]
                }
            ),
        )
    )
    db_session.commit()
    catalog = [
        {"sku": "mic-1", "name": "SM58", "category": "audio"},
        {"sku": "REMOTE-9", "name": "Wireless handheld mic SLX-D", "category": "audio", "barcode": "12345678905"},
        {"sku": "REMOTE-5", "name": "XLR kabel 5 m", "category": "cables"},
    ]
    monkeypatch.setattr(partners_router, "partner_json_request", lambda *a, **k: catalog)

    response = client.get("/api/v1/partner-links/p1/mapping-suggestions")
    assert response.status_code == 200, response.text
    data = response.json()
    by_sku = {m["remote_product_sku"]: m for m in data["auto"]}
    assert by_sku["mic-1"]["reason"] == "sku"
    assert by_sku["REMOTE-9"]["reason"] == "barcode"
    assert len(data["remote_products"]) == 3
    # The cable has no exact match but is suggested by name.
    (cable,) = data["suggestions"]
    assert cable["candidates"][0]["remote_product_sku"] == "REMOTE-5"

    assert client.get("/api/v1/partner-links/missing/mapping-suggestions").status_code == 404


def test_matching_skips_existing_mappings_and_ambiguous_barcodes():
    local = [
        {"id": 1, "sku": "A", "name": "Alpha speaker", "barcode": "111"},
        {"id": 2, "sku": "B", "name": "Beta speaker", "barcode": "222"},
        {"id": 3, "sku": "C", "name": "Gamma stand", "barcode": None},
    ]
    remote = [
        {"sku": "R-A", "name": "Alpha speaker", "barcode": "111"},
        {"sku": "R-B1", "name": "Beta speaker", "barcode": "222"},
        {"sku": "R-B2", "name": "Beta speaker mk2", "barcode": "222"},
        {"sku": "R-C", "name": "Gamma stand tall"},
    ]
    result = compute_mapping_suggestions(local, remote, [{"local_product_id": 3, "remote_product_sku": "R-C"}])
    assert [a["local_product_id"] for a in result["auto"]] == [1]
    # Ambiguous barcode (two remote products) falls back to name suggestions.
    (suggestion,) = result["suggestions"]
    assert suggestion["local_product_id"] == 2
    assert {c["remote_product_sku"] for c in suggestion["candidates"]} == {"R-B1", "R-B2"}
    assert 3 not in [s["local_product_id"] for s in result["suggestions"]]


def _seed_partner(db, **extra):
    db.add(
        AppSetting(
            key="integrations.plugins",
            value_json=json.dumps(
                {
                    "stockwire_instances": [
                        {
                            "id": "p1",
                            "name": "Partner",
                            "enabled": True,
                            "api_url": "https://a.example.com",
                            "api_key": "k" * 30,
                            **extra,
                        }
                    ]
                }
            ),
        )
    )
    db.commit()


def test_link_check_records_health(client, db_session, monkeypatch):
    _seed_partner(db_session)

    monkeypatch.setattr(partners_router, "partner_json_request", lambda *a, **k: {"ok": True, "instance_name": "Partner A"})
    ok = client.post("/api/v1/partner-links/p1/check")
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "connected"
    assert ok.json()["last_ok_at"]
    first_ok = _instances(db_session)[0]["link_last_ok_at"]

    def rejected(*a, **k):
        raise PartnerRequestError("Partner returned HTTP 401", 401)

    monkeypatch.setattr(partners_router, "partner_json_request", rejected)
    bad = client.post("/api/v1/partner-links/p1/check").json()
    assert bad["status"] == "key_rejected"
    # The last successful contact is kept when a later check fails.
    assert bad["last_ok_at"] == first_ok

    def down(*a, **k):
        raise PartnerRequestError("Partner could not be reached")

    monkeypatch.setattr(partners_router, "partner_json_request", down)
    assert client.post("/api/v1/partner-links/p1/check").json()["status"] == "unreachable"
    assert client.post("/api/v1/partner-links/missing/check").status_code == 404


def test_link_check_without_key_is_not_configured(client, db_session):
    db_session.add(
        AppSetting(
            key="integrations.plugins",
            value_json=json.dumps({"stockwire_instances": [{"id": "p2", "name": "No key", "enabled": True}]}),
        )
    )
    db_session.commit()
    assert client.post("/api/v1/partner-links/p2/check").json()["status"] == "not_configured"


def test_link_health_survives_settings_save(client, db_session):
    _seed_partner(
        db_session,
        link_status="connected",
        link_checked_at="2026-12-01T10:00:00+00:00",
        link_last_ok_at="2026-12-01T10:00:00+00:00",
        inbound_key_name="partner:x",
    )
    current = client.get("/api/v1/settings/integrations").json()
    (instance,) = current["stockwire_instances"]
    assert instance["link_status"] == "connected"
    assert "api_key" not in instance

    saved = client.put("/api/v1/settings/integrations", json={**current, "stockwire_instances": [{**instance, "link_status": "tampered"}]})
    assert saved.status_code == 200, saved.text
    (stored,) = _instances(db_session)
    assert stored["link_status"] == "connected"
    assert stored["inbound_key_name"] == "partner:x"
    assert stored["api_key"] == "k" * 30


def test_eventory_sync_status_updates_keep_other_integrations(db_session):
    from app.domain.settings import router as settings_router

    db_session.query(AppSetting).filter_by(key="integrations.plugins").delete()
    db_session.commit()
    db_session.add(
        AppSetting(
            key="integrations.plugins",
            value_json=json.dumps(
                {
                    "eventory_instances": [{"id": "e1", "name": "E", "enabled": True}],
                    "stockwire_instances": [
                        {"id": "p1", "name": "P", "enabled": True, "api_key": "k", "inbound_key_name": "x"}
                    ],
                }
            ),
        )
    )
    db_session.commit()
    settings_router._record_eventory_sync_status(db_session, "e1", 1, 2, 3, 4)
    settings_router._set_eventory_sync_runtime_status(db_session, "e1", {"sync_running": True})
    data = json.loads(db_session.query(AppSetting).filter_by(key="integrations.plugins").one().value_json)
    assert data["stockwire_instances"][0]["inbound_key_name"] == "x"
    assert data["eventory_instances"][0]["last_sync_imported"] == 1
    assert data["eventory_instances"][0]["sync_running"] is True
