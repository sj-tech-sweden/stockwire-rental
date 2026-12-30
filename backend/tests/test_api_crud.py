import json
import socket
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import pytest

from app.config import settings
from app.domain.settings import schemas as settings_schemas
from app.domain.settings.routes import system as settings_system
from app.domain.settings.models import AppSetting


def test_auth_crud(client):
    created = client.post(
        "/api/v1/auth/users",
        json={
            "email": "manager@example.com",
            "password": "test-pass-123",
            "full_name": "Manager User",
            "role": "manager",
            "is_active": True,
        },
    )
    assert created.status_code == 201

    users = client.get("/api/v1/auth/users")
    assert users.status_code == 200
    # Two come from the client fixture.
    assert len(users.json()) == 3

    user_id = next(user["id"] for user in users.json() if user["email"] == "manager@example.com")
    fetched = client.get(f"/api/v1/auth/users/{user_id}")
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "manager@example.com"


def test_inventory_crud(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "SPK-01",
            "name": "Speaker",
            "category": "audio",
            "brand": "d&b",
            "manufacturer": "d&b audiotechnik",
            "product_type": "equipment",
            "weight_kg": "12.500",
            "height_cm": "55.00",
            "width_cm": "34.00",
            "depth_cm": "31.00",
            "maintenance_interval_days": 120,
            "power_consumption_watts": "560.00",
            "daily_rate": "300.00",
            "replace_cost": "1500.00",
        },
    )
    assert product.status_code == 200
    product_id = product.json()["id"]
    assert product.json()["brand"] == "d&b"
    assert product.json()["maintenance_interval_days"] == 120
    assert product.json()["replace_cost"] is not None

    updated_product = client.put(
        f"/api/v1/inventory/products/{product_id}",
        json={"name": "Speaker Pro"},
    )
    assert updated_product.status_code == 200
    assert updated_product.json()["name"] == "Speaker Pro"
    assert updated_product.json()["total_devices"] == 0

    updated_replace_cost = client.put(
        f"/api/v1/inventory/products/{product_id}",
        json={"replace_cost": "1750.55"},
    )
    assert updated_replace_cost.status_code == 200
    assert float(updated_replace_cost.json()["replace_cost"]) == 1750.55

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "SPK-01-001",
            "serial_number": "SERIAL-1",
            "barcode": "BAR-1001",
            "qr_code": "QR-1001",
            "rfid": "RFID-1001",
            "location_zone_id": 1,
            "status": "available",
            "condition": "good",
            "purchase_date": "2025-01-01",
            "warranty_end_date": "2027-01-01",
            "usage_hours": "15.50",
            "notes": "Test device",
        },
    )
    assert device.status_code == 404

    zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "A-01", "name": "Main zone", "zone_type": "rack", "sort_order": 0, "is_active": True},
    )
    assert zone.status_code == 200
    zone_id = zone.json()["id"]

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "SPK-01-001",
            "serial_number": "SERIAL-1",
            "barcode": "BAR-1001",
            "qr_code": "QR-1001",
            "rfid": "RFID-1001",
            "location_zone_id": zone_id,
            "status": "available",
            "condition": "good",
            "purchase_date": "2025-01-01",
            "warranty_end_date": "2027-01-01",
            "usage_hours": "15.50",
            "notes": "Test device",
        },
    )
    assert device.status_code == 200
    assert device.json()["location_zone_id"] == zone_id

    bulk = client.post(
        f"/api/v1/inventory/products/{product_id}/devices",
        json={
            "quantity": 2,
            "auto_generate": True,
            "asset_tag_prefix": "SPK-01",
            "status": "available",
            "condition": "good",
            "location_zone_id": zone_id,
        },
    )
    assert bulk.status_code == 200
    assert len(bulk.json()) == 2

    sub_zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "A-01-01", "name": "Shelf 1", "zone_type": "shelf", "parent_id": zone_id, "sort_order": 0, "is_active": True},
    )
    assert sub_zone.status_code == 200

    moved_zone = client.post(
        f"/api/v1/inventory/zones/{sub_zone.json()['id']}/move",
        json={"parent_id": None, "before_id": zone_id},
    )
    assert moved_zone.status_code == 200
    assert moved_zone.json()["parent_id"] is None

    updated_zone = client.put(f"/api/v1/inventory/zones/{zone_id}", json={"name": "Main rack"})
    assert updated_zone.status_code == 200

    list_products = client.get("/api/v1/inventory/products")
    list_devices = client.get("/api/v1/inventory/devices")
    list_zones = client.get("/api/v1/inventory/zones")
    zone_tree = client.get("/api/v1/inventory/zones/tree")

    assert list_products.status_code == 200 and list_products.json()["total"] == 1
    assert list_devices.status_code == 200 and list_devices.json()["total"] == 3
    assert list_zones.status_code == 200 and len(list_zones.json()) == 2
    assert zone_tree.status_code == 200 and len(zone_tree.json()) >= 1
    assert list_products.json()["items"][0]["total_devices"] == 3
    assert list_products.json()["items"][0]["in_store_devices"] == 3


def test_product_specs_persist_through_detail_and_list_endpoints(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "CAM-SPEC-01",
            "name": "Camera with lens",
            "specs": {
                "cam_sensor_width_mm": 23.5,
                "cam_max_distance_m": 20,
                "lens_focal_length_min_mm": 24,
                "lens_focal_length_max_mm": 70,
            },
        },
    )
    assert created.status_code == 200
    product_id = created.json()["id"]
    assert created.json()["specs"]["cam_sensor_width_mm"] == 23.5

    updated_specs = {
        "cam_sensor_width_mm": 36,
        "cam_max_distance_m": 30,
        "lens_focal_length_min_mm": 24,
        "lens_focal_length_max_mm": 105,
        "connectors": [
            {"connector": "sdi", "direction": "out", "count": 4, "signal": "video"},
            {"connector": "usb", "direction": "both", "count": 2},
        ],
        "power_inlet": "iec_c13",
    }
    updated = client.put(
        f"/api/v1/inventory/products/{product_id}",
        json={"specs": updated_specs},
    )
    assert updated.status_code == 200
    assert updated.json()["specs"] == updated_specs

    detail = client.get(f"/api/v1/inventory/products/{product_id}")
    listed = client.get("/api/v1/inventory/products")
    assert detail.status_code == 200
    assert detail.json()["specs"] == updated_specs
    listed_product = next(item for item in listed.json()["items"] if item["id"] == product_id)
    assert listed_product["specs"] == updated_specs


def test_stagewire_device_specs_route_returns_normalized_connector_data(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "STAGEWIRE-01",
            "name": "Stagewire test product",
            "weight_kg": "12.5",
            "power_consumption_watts": "560",
            "specs": {
                "connectors": [
                    {"connector": "sdi", "direction": "out", "count": 4, "signal": "video"},
                    {"connector": "USB", "direction": "in", "count": 2, "signal": "data"},
                ],
                "power_inlet": "attached_schuko",
                "inputs": 16,
                "outputs": 8,
            },
        },
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    response = client.get(f"/api/v1/stockwire/products/{product_id}/device-specs")
    assert response.status_code == 200
    payload = response.json()
    assert payload["connector_groups"] == [
        {"connector": "sdi", "direction": "out", "count": 4, "signal": "video"},
        {"connector": "usb", "direction": "in", "count": 2, "signal": "data"},
    ]
    assert payload["power_inlet"] == "attached_schuko"
    assert payload["inputs"] == 16
    assert payload["outputs"] == 8
    assert payload["weight_kg"] == 12.5
    assert payload["power_watts"] == 560.0

    legacy = client.put(
        f"/api/v1/inventory/products/{product_id}",
        json={"specs": ["hdmi", "ethernet"]},
    )
    assert legacy.status_code == 200
    response = client.get(f"/api/v1/stockwire/products/{product_id}/device-specs")
    assert response.status_code == 200
    assert response.json()["connector_groups"] == [
        {"connector": "hdmi", "direction": "both", "count": 1},
        {"connector": "ethernet", "direction": "both", "count": 1},
    ]


def test_product_availability_uses_peak_overlapping_job_requirements(client, db_session):
    # Availability honours the configurable pre/post-job buffers; use none here
    # so the expectations below reflect the exact job dates.
    db_session.add(AppSetting(key="cases.date_buffers", value_json='{"pre_days": 0, "post_days": 0}'))
    db_session.commit()
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "AVAIL-01", "name": "Availability test product"},
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "AVAIL-ZONE", "name": "Availability zone", "zone_type": "rack"},
    )
    assert zone.status_code == 200
    for index in range(4):
        created_device = client.post(
            "/api/v1/inventory/devices",
            json={
                "product_id": product_id,
                "asset_tag": f"AVAIL-01-{index + 1:03d}",
                "location_zone_id": zone.json()["id"],
                "status": "available",
                "condition": "good",
            },
        )
        assert created_device.status_code == 200

    def create_job(job_code, status, start_date, end_date, quantity):
        job = client.post(
            "/api/v1/jobs",
            json={
                "job_code": job_code,
                "status": status,
                "start_date": start_date,
                "end_date": end_date,
            },
        )
        assert job.status_code == 200
        requirement = client.post(
            f"/api/v1/jobs/{job.json()['id']}/requirements",
            json={"product_id": product_id, "quantity_required": quantity},
        )
        assert requirement.status_code == 200

    create_job("AVAIL-A", "confirmed", "2026-07-12", "2026-07-14", 2)
    create_job("AVAIL-B", "confirmed", "2026-07-14", "2026-07-15", 3)
    create_job("AVAIL-C", "cancelled", "2026-07-12", "2026-07-15", 20)

    partial_range = client.get(
        f"/api/v1/inventory/products/{product_id}/availability",
        params={"start_date": "2026-07-12", "end_date": "2026-07-13"},
    )
    assert partial_range.status_code == 200
    assert partial_range.json()["total_quantity"] == 4
    assert partial_range.json()["max_reserved_quantity"] == 2
    assert partial_range.json()["available_quantity"] == 2

    full_range = client.get(
        f"/api/v1/inventory/products/{product_id}/availability",
        params={"start_date": "2026-07-12", "end_date": "2026-07-15"},
    )
    assert full_range.status_code == 200
    assert full_range.json()["max_reserved_quantity"] == 5
    assert full_range.json()["available_quantity"] == 0

    second_product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "AVAIL-02", "name": "Second availability product"},
    )
    assert second_product.status_code == 200
    second_product_id = second_product.json()["id"]

    batch = client.get(
        "/api/v1/inventory/products/availability",
        params={
            "product_ids": f"{product_id},{product_id},{second_product_id}",
            "start_date": "2026-07-12",
            "end_date": "2026-07-15",
        },
    )
    assert batch.status_code == 200
    assert batch.json() == [
        {
            "product_id": product_id,
            "start_date": "2026-07-12",
            "end_date": "2026-07-15",
            "total_quantity": 4,
            "max_reserved_quantity": 5,
            "available_quantity": 0,
        },
        {
            "product_id": second_product_id,
            "start_date": "2026-07-12",
            "end_date": "2026-07-15",
            "total_quantity": 0,
            "max_reserved_quantity": 0,
            "available_quantity": 0,
        },
    ]

    product_list = client.get(
        "/api/v1/inventory/products/with-availability",
        params={
            "search": "AVAIL",
            "start_date": "2026-07-12",
            "end_date": "2026-07-15",
            "skip": 0,
            "limit": 1,
        },
    )
    assert product_list.status_code == 200
    product_list_payload = product_list.json()
    assert product_list_payload["total"] == 2
    assert product_list_payload["has_more"] is True
    assert len(product_list_payload["items"]) == 1
    first_product = product_list_payload["items"][0]
    assert first_product["id"] == product_id
    assert first_product["sku"] == "AVAIL-01"
    assert first_product["name"] == "Availability test product"
    assert first_product["total_quantity"] == 4
    assert first_product["max_reserved_quantity"] == 5
    assert first_product["available_quantity"] == 0

    repeated_ids = client.get(
        "/api/v1/inventory/products/availability",
        params=[
            ("product_ids", str(product_id)),
            ("product_ids", str(second_product_id)),
            ("start_date", "2026-07-12"),
            ("end_date", "2026-07-15"),
        ],
    )
    assert repeated_ids.status_code == 200
    assert [item["product_id"] for item in repeated_ids.json()] == [
        product_id,
        second_product_id,
    ]

    invalid_batch = client.get(
        "/api/v1/inventory/products/availability",
        params={
            "product_ids": f"{product_id},invalid",
            "start_date": "2026-07-12",
            "end_date": "2026-07-15",
        },
    )
    assert invalid_batch.status_code == 422

    invalid_range = client.get(
        f"/api/v1/inventory/products/{product_id}/availability",
        params={"start_date": "2026-07-16", "end_date": "2026-07-15"},
    )
    assert invalid_range.status_code == 422


def test_eventory_connection_get_fallback_treats_http_error_as_reachable(client):
    class FakeSocket:
        def getpeername(self):
            return ("1.1.1.1", 443)

    class FakeRaw:
        def __init__(self):
            self._sock = FakeSocket()

    class FakeBuffer:
        def __init__(self):
            self.raw = FakeRaw()

    class FakeFp:
        def __init__(self):
            self.fp = FakeBuffer()

        def close(self):
            return None

    class FakeOpener:
        def open(self, req, timeout=0):
            if req.get_method() == "HEAD":
                raise URLError("head unsupported")
            raise HTTPError(req.full_url, 302, "redirect blocked", None, FakeFp())

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo, patch(
        "app.domain.settings.outbound.build_opener", return_value=FakeOpener()
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("1.1.1.1", 443)),
        ]
        response = client.post(
            "/api/v1/settings/integrations/eventory/test",
            json={"config": {"api_url": "https://api.eventory.se"}},
        )

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "plugin": "eventory",
        "message": "Connection reached endpoint (GET status 302)",
        "status_code": 302,
    }


def test_eventory_connection_private_peer_returns_structured_error(client):
    class FakeSocket:
        def getpeername(self):
            return ("127.0.0.1", 443)

    class FakeRaw:
        def __init__(self):
            self._sock = FakeSocket()

    class FakeBuffer:
        def __init__(self):
            self.raw = FakeRaw()

    class FakeResponse:
        def __init__(self):
            self.status = 200
            self.fp = FakeBuffer()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeOpener:
        def open(self, req, timeout=0):
            return FakeResponse()

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo, patch(
        "app.domain.settings.outbound.build_opener", return_value=FakeOpener()
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("1.1.1.1", 443)),
        ]
        response = client.post(
            "/api/v1/settings/integrations/eventory/test",
            json={"config": {"api_url": "https://api.eventory.se"}},
        )

    assert response.status_code == 200
    assert response.json() == {
        "ok": False,
        "plugin": "eventory",
        "message": "API URL connected to a non-public IP address",
        "status_code": None,
    }


def test_eventory_connection_disallowed_head_peer_does_not_retry_get(client):
    calls: list[str] = []

    class FakeOpener:
        def open(self, req, timeout=0):
            calls.append(req.get_method())
            raise URLError("Outbound connection resolved to a disallowed network address")

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo, patch(
        "app.domain.settings.outbound.build_opener", return_value=FakeOpener()
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("1.1.1.1", 443)),
        ]
        response = client.post(
            "/api/v1/settings/integrations/eventory/test",
            json={"config": {"api_url": "https://api.eventory.se"}},
        )

    assert calls == ["HEAD"]
    assert response.status_code == 200
    assert response.json() == {
        "ok": False,
        "plugin": "eventory",
        "message": "API URL connected to a non-public IP address",
        "status_code": None,
    }


def test_companies_and_venues_crud(client):
    company = client.post(
        "/api/v1/companies",
        json={"name": "Tsunami Events", "email": "info@example.com", "phone": "+46 70 123 45 67"},
    )
    assert company.status_code == 200
    company_id = company.json()["id"]

    updated_company = client.put(f"/api/v1/companies/{company_id}", json={"name": "Tsunami Events AB"})
    assert updated_company.status_code == 200
    assert updated_company.json()["name"] == "Tsunami Events AB"

    venue = client.post(
        "/api/v1/venues",
        json={"name": "Main Hall", "address": "Main Street 1", "city": "Stockholm"},
    )
    assert venue.status_code == 200
    venue_id = venue.json()["id"]

    updated_venue = client.put(f"/api/v1/venues/{venue_id}", json={"city": "Gothenburg"})
    assert updated_venue.status_code == 200
    assert updated_venue.json()["city"] == "Gothenburg"

    companies = client.get("/api/v1/companies")
    venues = client.get("/api/v1/venues")

    assert companies.status_code == 200 and companies.json()["total"] == 1
    assert venues.status_code == 200 and venues.json()["total"] == 1

    # Stagewire looks a venue up by name (part of it, any case) and reads one venue by id.
    client.post("/api/v1/venues", json={"name": "Side Stage"})
    found = client.get("/api/v1/venues", params={"search": "main h"})
    assert [v["name"] for v in found.json()["items"]] == ["Main Hall"]
    assert found.json()["total"] == 1
    assert client.get("/api/v1/venues", params={"search": "  "}).json()["total"] == 2
    one = client.get(f"/api/v1/venues/{venue_id}")
    assert one.status_code == 200 and one.json()["city"] == "Gothenburg"
    assert client.get("/api/v1/venues/999999").status_code == 404


def test_companies_and_persons_crud(client):
    company = client.post(
        "/api/v1/companies",
        json={"name": "Acme Corp", "address": "Street 1", "city": "Stockholm", "is_customer": True},
    )
    assert company.status_code == 200
    company_id = company.json()["id"]
    assert company.json()["name"] == "Acme Corp"

    updated_company = client.put(f"/api/v1/companies/{company_id}", json={"name": "Acme Corporation"})
    assert updated_company.status_code == 200
    assert updated_company.json()["name"] == "Acme Corporation"

    person = client.post(
        "/api/v1/persons",
        json={"first_name": "John", "last_name": "Doe", "email": "john@acme.com", "company_id": company_id},
    )
    assert person.status_code == 200
    person_id = person.json()["id"]
    assert person.json()["first_name"] == "John"
    assert person.json()["company_id"] == company_id

    updated_person = client.put(f"/api/v1/persons/{person_id}", json={"phone": "+46 70 123 45 67"})
    assert updated_person.status_code == 200
    assert updated_person.json()["phone"] == "+46 70 123 45 67"

    companies = client.get("/api/v1/companies")
    persons = client.get("/api/v1/persons")

    assert companies.status_code == 200 and companies.json()["total"] == 1
    assert persons.status_code == 200 and persons.json()["total"] == 1

    company_info = client.get(f"/api/v1/companies/{company_id}/info")
    assert company_info.status_code == 200
    assert len(company_info.json()["persons"]) == 1

    person_info = client.get(f"/api/v1/persons/{person_id}/info")
    assert person_info.status_code == 200
    assert person_info.json()["company_name"] == "Acme Corporation"


def test_jobs_and_finance_crud(client, db_session):
    rental_supplier_product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "RNT-01",
            "name": "Supplier Rental Fixture",
            "category": "lighting",
            "daily_rate": "100.00",
            "replace_cost": "999.00",
            "is_rental_product": True,
            "eventory_available_qty": 10,
        },
    )
    assert rental_supplier_product.status_code == 200

    rental_type_product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "RNT-02",
            "name": "Rental Typed Fixture",
            "category": "lighting",
            "product_type": "rental",
            "daily_rate": "125.00",
            "replace_cost": "777.00",
        },
    )
    assert rental_type_product.status_code == 200

    stock_product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "CBL-01",
            "name": "Cable",
            "category": "accessories",
            "daily_rate": "20.00",
            "replace_cost": "200.00",
        },
    )
    assert stock_product.status_code == 200
    assert float(stock_product.json()["replace_cost"]) == 200.0

    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "LGT-01", "name": "Light", "category": "lighting", "daily_rate": "250.00", "replace_cost": "2500.00"},
    )
    assert product.status_code == 200
    product_id = product.json()["id"]
    assert float(product.json()["replace_cost"]) == 2500.0

    zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "FIN-ZONE-1", "name": "Finance Zone", "zone_type": "warehouse", "sort_order": 0, "is_active": True},
    )
    assert zone.status_code == 200

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "LGT-01-001",
            "location_zone_id": zone.json()["id"],
            "purchase_price": "2000.00",
        },
    )
    assert device.status_code == 200

    device_without_purchase_price = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "LGT-01-002",
            "location_zone_id": zone.json()["id"],
        },
    )
    assert device_without_purchase_price.status_code == 200

    in_use_device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "LGT-01-003",
            "location_zone_id": zone.json()["id"],
            "purchase_price": "9999.00",
        },
    )
    assert in_use_device.status_code == 200
    # Only scanning sets a device out on a job; stand in for that scan here.
    from app.domain.inventory.models import Device

    db_session.get(Device, in_use_device.json()["id"]).status = "in_use"
    db_session.commit()

    customer = client.post(
        "/api/v1/companies",
        json={"name": "Customer One", "email": "customer@example.com"},
    )
    customer_id = customer.json()["id"]

    venue = client.post(
        "/api/v1/venues",
        json={"name": "Venue One", "city": "Malmö"},
    )
    venue_id = venue.json()["id"]

    job = client.post(
        "/api/v1/jobs",
        json={
            "job_code": "JOB-1",
            "company_id": customer_id,
            "venue_id": venue_id,
            "status": "draft",
            "description": "Test job",
            "sales_price": "4200.00",
            "invoice_paid": False,
            # where it came from: another app (Stagewire) finds its job again by these
            "external_source": "stagewire",
            "external_reference": "job-uuid-1",
        },
    )
    assert job.status_code == 200
    job_id = job.json()["id"]
    assert job.json()["company_name"] == "Customer One"
    assert job.json()["venue_name"] == "Venue One"
    # stored as a link, apart from the job's own Twenty/subrental columns
    assert job.json()["external_links"] == [{"source": "stagewire", "reference": "job-uuid-1"}]
    assert job.json()["external_source"] is None

    updated_job = client.put(f"/api/v1/jobs/{job_id}", json={"status": "confirmed"})
    assert updated_job.status_code == 200
    assert updated_job.json()["status"] == "confirmed"
    # a partial update leaves the link alone; setting it later (linking an existing job) works
    assert updated_job.json()["external_links"] == [{"source": "stagewire", "reference": "job-uuid-1"}]
    relinked = client.put(
        f"/api/v1/jobs/{job_id}", json={"external_source": "stagewire", "external_reference": "job-uuid-2"}
    )
    assert relinked.json()["external_links"] == [{"source": "stagewire", "reference": "job-uuid-2"}]

    paid_job = client.put(
        f"/api/v1/jobs/{job_id}",
        json={"invoice_paid": True, "invoice_paid_at": "2026-01-15"},
    )
    assert paid_job.status_code == 200
    assert paid_job.json()["invoice_paid"] is True

    req = client.post(
        "/api/v1/jobs/requirements",
        json={"job_id": job_id, "product_id": product_id, "quantity_required": 2, "quantity_picked": 1},
    )
    assert req.status_code == 200
    req_id = req.json()["id"]

    req_updated = client.put(f"/api/v1/jobs/requirements/{req_id}", json={"quantity_picked": 2})
    assert req_updated.status_code == 200
    assert req_updated.json()["quantity_picked"] == 2

    tx = client.post(
        "/api/v1/finance/transactions",
        json={
            "job_id": job_id,
            "transaction_type": "payment",
            "status": "pending",
            "amount": "1200.00",
            "currency": "sek",
        },
    )
    assert tx.status_code == 200
    tx_id = tx.json()["id"]
    assert tx.json()["currency"] == "SEK"

    tx_updated = client.put(f"/api/v1/finance/transactions/{tx_id}", json={"status": "completed"})
    assert tx_updated.status_code == 200
    assert tx_updated.json()["status"] == "completed"

    tx_two = client.post(
        "/api/v1/finance/transactions",
        json={
            "job_id": job_id,
            "transaction_type": "deposit",
            "status": "pending",
            "amount": "500.00",
            "currency": "eur",
            "transaction_date": "2026-01-01T10:00:00Z",
            "due_date": "2026-01-10T10:00:00Z",
        },
    )
    assert tx_two.status_code == 200
    tx_two_id = tx_two.json()["id"]
    assert tx_two.json()["job_code"] == "JOB-1"
    assert tx_two.json()["currency"] == "EUR"

    invalid_currency = client.post(
        "/api/v1/finance/transactions",
        json={
            "job_id": job_id,
            "transaction_type": "payment",
            "status": "pending",
            "amount": "100.00",
            "currency": "EU",
        },
    )
    assert invalid_currency.status_code == 422

    filtered = client.get("/api/v1/finance/transactions", params={"transaction_type": "deposit"})
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["id"] == tx_two_id

    settled = client.post(f"/api/v1/finance/transactions/{tx_two_id}/settle")
    assert settled.status_code == 200
    assert settled.json()["status"] == "completed"

    summary = client.get("/api/v1/finance/summary")
    assert summary.status_code == 200
    summary_json = summary.json()
    expected_products_value = 200.0  # owned stock product only; rental-typed product is excluded
    expected_devices_value = 4500.0  # available device 2000 purchase_price + available device 2500 replace_cost fallback; in_use 9999 device is excluded
    assert summary_json["total_transactions"] == 2
    assert summary_json["completed_count"] == 2
    assert float(summary_json["warehouse_products_value"]) == expected_products_value
    assert float(summary_json["warehouse_devices_value"]) == expected_devices_value
    assert float(summary_json["warehouse_total_value"]) == expected_products_value + expected_devices_value

    insights = client.get("/api/v1/finance/job-insights")
    assert insights.status_code == 200
    assert insights.json()["jobs_total"] == 1
    assert insights.json()["projected_total_value"] is not None
    assert insights.json()["invoice_paid_jobs"] == 1
    assert insights.json()["sales_total_value"] is not None
    assert len(insights.json()["top_jobs"]) == 1
    assert insights.json()["top_jobs"][0]["job_code"] == "JOB-1"

    deleted = client.delete(f"/api/v1/finance/transactions/{tx_two_id}")
    assert deleted.status_code == 204

    jobs = client.get("/api/v1/jobs")
    reqs = client.get("/api/v1/jobs/requirements")
    txs = client.get("/api/v1/finance/transactions")

    assert jobs.status_code == 200 and jobs.json()["total"] == 1
    assert reqs.status_code == 200 and len(reqs.json()) == 1
    assert txs.status_code == 200 and len(txs.json()) == 1


def test_company_profile_currency_settings(client):
    initial = client.get("/api/v1/settings/company-profile")
    assert initial.status_code == 200
    assert initial.json()["currency"] == "SEK"

    updated = client.put(
        "/api/v1/settings/company-profile",
        json={
            "company_name": "Tsunami Events",
            "default_language": "sv",
            "currency": "eur",
            "city": "Stockholm",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["currency"] == "EUR"
    assert updated.json()["default_language"] == "sv"

    persisted = client.get("/api/v1/settings/company-profile")
    assert persisted.status_code == 200
    assert persisted.json()["currency"] == "EUR"

    fallback = client.put(
        "/api/v1/settings/company-profile",
        json={
            "currency": "   ",
        },
    )
    assert fallback.status_code == 200
    assert fallback.json()["currency"] == "SEK"


def test_settings_modules_crud(client):
    location_types = client.get("/api/v1/settings/location-types")
    assert location_types.status_code == 200
    assert isinstance(location_types.json().get("options"), list)

    updated_location_types = client.put(
        "/api/v1/settings/location-types",
        json={"options": ["rack", "shelf", "truck"]},
    )
    assert updated_location_types.status_code == 200
    assert updated_location_types.json()["options"] == ["rack", "shelf", "truck"]

    category_prefill = client.get("/api/v1/settings/category-prefill")
    assert category_prefill.status_code == 200
    assert isinstance(category_prefill.json().get("paths"), list)

    updated_category_prefill = client.put(
        "/api/v1/settings/category-prefill",
        json={"paths": [["Audio", "Speakers"], ["Lighting", "Fixtures"]]},
    )
    assert updated_category_prefill.status_code == 200
    assert updated_category_prefill.json()["paths"] == [["Audio", "Speakers"], ["Lighting", "Fixtures"]]

    product_defaults = client.get("/api/v1/settings/product-defaults")
    assert product_defaults.status_code == 200
    assert product_defaults.json()["brand_options"] == settings_schemas.DEFAULT_BRAND_OPTIONS
    assert product_defaults.json()["manufacturer_options"] == settings_schemas.DEFAULT_MANUFACTURER_OPTIONS
    assert product_defaults.json()["brand_manufacturer_map"] == settings_schemas.DEFAULT_BRAND_MANUFACTURER_MAP
    assert product_defaults.json()["brand_links"] == settings_schemas.DEFAULT_BRAND_LINKS
    assert product_defaults.json()["manufacturer_links"] == settings_schemas.DEFAULT_MANUFACTURER_LINKS

    updated_product_defaults = client.put(
        "/api/v1/settings/product-defaults",
        json={
            "brand_options": ["generic", "yamaha"],
            "manufacturer_options": ["generic", "yamaha"],
            "default_brand": "yamaha",
            "default_manufacturer": "yamaha",
            "brand_manufacturer_map": {"yamaha": "yamaha"},
            "brand_links": {"yamaha": "https://example.com/yamaha"},
            "manufacturer_links": {"yamaha": "https://example.com/yamaha-mfg"},
        },
    )
    assert updated_product_defaults.status_code == 200
    assert updated_product_defaults.json()["default_brand"] == "yamaha"
    assert updated_product_defaults.json()["default_manufacturer"] == "yamaha"

    integrations = client.get("/api/v1/settings/integrations")
    assert integrations.status_code == 200
    assert isinstance(integrations.json().get("eventory_instances"), list)
    assert isinstance(integrations.json().get("stockwire_instances"), list)

    # Stockwire instance CRUD
    stockwire_integrations = client.put(
        "/api/v1/settings/integrations",
        json={
            "stockwire_instances": [
                {
                    "id": "partner-a",
                    "name": "Partner A",
                    "enabled": True,
                    "api_url": "https://partner-a.example.com",
                    "api_key": "sw-secret-key",
                    "supplier_customer_id": None,
                    "remote_customer_id": "42",
                }
            ]
        },
    )
    assert stockwire_integrations.status_code == 200
    sw_instances = stockwire_integrations.json().get("stockwire_instances", [])
    assert len(sw_instances) == 1
    assert sw_instances[0]["id"] == "partner-a"
    assert sw_instances[0]["name"] == "Partner A"
    assert sw_instances[0]["enabled"] is True
    assert sw_instances[0]["api_url"] == "https://partner-a.example.com"
    assert sw_instances[0]["remote_customer_id"] == "42"
    # api_key should not be returned in response
    assert sw_instances[0].get("api_key") is None

    # Verify stockwire instances are persisted
    persisted_sw = client.get("/api/v1/settings/integrations")
    assert persisted_sw.status_code == 200
    persisted_instances = persisted_sw.json().get("stockwire_instances", [])
    assert len(persisted_instances) == 1
    assert persisted_instances[0]["id"] == "partner-a"

    # API key is preserved when empty string is sent
    preserved_key_update = client.put(
        "/api/v1/settings/integrations",
        json={
            "stockwire_instances": [
                {
                    "id": "partner-a",
                    "name": "Partner A",
                    "enabled": True,
                    "api_url": "https://partner-a.example.com",
                    "api_key": "",
                    "supplier_customer_id": None,
                    "remote_customer_id": "42",
                }
            ]
        },
    )
    assert preserved_key_update.status_code == 200

    # Test stockwire connection - SSRF blocked IP
    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443)),
        ]
        ssrf_blocked = client.post(
            "/api/v1/settings/integrations/stockwire/test",
            json={"config": {"api_url": "https://partner-a.example.com", "instance_id": "partner-a"}},
        )
    assert ssrf_blocked.status_code == 200
    assert ssrf_blocked.json()["ok"] is False
    assert "non-public IP" in ssrf_blocked.json()["message"]

    # Test stockwire connection - invalid URL (no scheme)
    invalid_url_result = client.post(
        "/api/v1/settings/integrations/stockwire/test",
        json={"config": {"api_url": "not-a-url", "instance_id": "partner-a"}},
    )
    assert invalid_url_result.status_code == 200
    assert invalid_url_result.json()["ok"] is False

    # Test stockwire connection - successful connection
    class FakeHttpxStockwireResponse:
        status_code = 200

    def fake_stockwire_get(url, headers=None, timeout=None, follow_redirects=None):
        return FakeHttpxStockwireResponse()

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo, patch(
        "app.domain.settings.connection_tests.httpx.get", side_effect=fake_stockwire_get
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("1.2.3.4", 443)),
        ]
        sw_ok = client.post(
            "/api/v1/settings/integrations/stockwire/test",
            json={"config": {"api_url": "https://partner-a.example.com", "instance_id": "partner-a"}},
        )
    assert sw_ok.status_code == 200
    assert sw_ok.json()["ok"] is True
    assert sw_ok.json()["plugin"] == "stockwire"

    updated_integrations = client.put(
        "/api/v1/settings/integrations",
        json={
            "eventory_instances": [
                {
                    "id": "eventory-main",
                    "name": "Eventory Main",
                    "enabled": False,
                    "api_url": "https://api.eventory.se",
                    "api_key": "",
                    "username": "",
                    "password": "",
                    "token_endpoint": "",
                    "supplier_name": "Eventory",
                    "sync_interval_minutes": 60,
                    "price_margin_percent": 5,
                    "last_sync_at": None,
                    "last_sync_imported": 0,
                    "last_sync_updated": 0,
                    "last_sync_skipped": 0,
                    "last_sync_total": 0,
                    "sync_running": False,
                    "sync_started_at": None,
                    "sync_finished_at": None,
                    "sync_progress_current": 0,
                    "sync_progress_total": 0,
                    "sync_progress_percent": 0,
                    "sync_message": None,
                }
            ]
        },
    )
    assert updated_integrations.status_code == 200
    assert updated_integrations.json()["eventory_instances"][0]["sync_interval_minutes"] == 60

    invalid_port_integrations = client.put(
        "/api/v1/settings/integrations",
        json={
            "eventory_instances": [
                {
                    "id": "eventory-main",
                    "name": "Eventory Main",
                    "enabled": False,
                    "api_url": "https://api.eventory.se:0",
                    "api_key": "",
                    "username": "",
                    "password": "",
                    "token_endpoint": "",
                    "supplier_name": "Eventory",
                    "sync_interval_minutes": 60,
                    "price_margin_percent": 5,
                }
            ]
        },
    )
    assert invalid_port_integrations.status_code == 422
    assert invalid_port_integrations.json() == {"detail": "API URL contains an invalid port"}

    insecure_productionplanner_url = client.put(
        "/api/v1/settings/integrations",
        json={
            "productionplanner": {
                "enabled": True,
                "api_key": "pp-secret",
                "base_url": "http://api.productionplanner.io/v1",
            }
        },
    )
    assert insecure_productionplanner_url.status_code == 422
    assert insecure_productionplanner_url.json() == {
        "detail": "ProductionPlanner Base URL must use HTTPS"
    }

    productionplanner_integrations = client.put(
        "/api/v1/settings/integrations",
        json={
            "productionplanner": {
                "enabled": True,
                "api_key": "pp-secret",
                "base_url": "https://api.productionplanner.io/v1",
            }
        },
    )
    assert productionplanner_integrations.status_code == 200
    assert productionplanner_integrations.json()["productionplanner"] == {
        "enabled": True,
        "base_url": "https://api.productionplanner.io/v1",
        "has_api_key": True,
    }

    persisted_integrations = client.get("/api/v1/settings/integrations")
    assert persisted_integrations.status_code == 200
    assert persisted_integrations.json()["productionplanner"] == {
        "enabled": True,
        "base_url": "https://api.productionplanner.io/v1",
        "has_api_key": True,
    }

    preserved_productionplanner_integrations = client.put(
        "/api/v1/settings/integrations",
        json={
            "productionplanner": {
                "enabled": True,
                "api_key": "",
                "base_url": "https://api.productionplanner.io/v1",
            }
        },
    )
    assert preserved_productionplanner_integrations.status_code == 200

    seen_headers = {}

    class FakeHttpxResponse:
        status_code = 200

    def fake_httpx_get(url, headers=None, timeout=None, follow_redirects=None):
        if headers:
            seen_headers["authorization"] = headers.get("Authorization")
            seen_headers["x_api_key"] = headers.get("X-API-Key")
        return FakeHttpxResponse()

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo, patch(
        "app.domain.settings.connection_tests.httpx.get", side_effect=fake_httpx_get
    ):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("1.1.1.1", 443)),
        ]
        productionplanner_test = client.post(
            "/api/v1/settings/integrations/productionplanner/test",
            json={"config": {"api_url": "https://api.productionplanner.io/v1"}},
        )

    assert productionplanner_test.status_code == 200
    assert productionplanner_test.json()["ok"] is True
    assert seen_headers["authorization"].startswith("Bearer ")
    assert seen_headers["authorization"].endswith("pp-secret")
    assert seen_headers["x_api_key"] == "pp-secret"

    class FakeSocket:
        def getpeername(self):
            return ("1.1.1.1", 443)

    class FakeResponse:
        status = 200

        def __init__(self):
            self._sock = FakeSocket()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo:
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("1.1.1.1", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443)),
        ]
        mixed_dns = client.post(
            "/api/v1/settings/integrations/eventory/test",
            json={"config": {"api_url": "https://api.eventory.se"}},
        )
    assert mixed_dns.status_code == 200
    assert mixed_dns.json() == {
        "ok": False,
        "plugin": "eventory",
        "message": "API URL resolves to a non-public IP address",
        "status_code": None,
    }

    with patch("app.domain.settings.outbound.socket.getaddrinfo") as mock_getaddrinfo:
        zero_port = client.post(
            "/api/v1/settings/integrations/eventory/test",
            json={"config": {"api_url": "https://api.eventory.se:0"}},
        )
    assert zero_port.status_code == 200
    assert zero_port.json() == {
        "ok": False,
        "plugin": "eventory",
        "message": "API URL port is invalid",
        "status_code": None,
    }
    mock_getaddrinfo.assert_not_called()

    auth_sso = client.get("/api/v1/settings/auth-sso")
    assert auth_sso.status_code == 200

    updated_auth_sso = client.put(
        "/api/v1/settings/auth-sso",
        json={
            "enabled": True,
            "auto_create_users": True,
            "sync_roles_on_login": True,
            "default_role": "viewer",
            "group_role_map": {"warehouse-admins": "admin"},
            "oidc_providers": [],
            "saml_providers": [],
        },
    )
    assert updated_auth_sso.status_code == 200
    assert updated_auth_sso.json()["enabled"] is True
    assert updated_auth_sso.json()["group_role_map"]["warehouse-admins"] == "admin"

    templates = client.get("/api/v1/settings/label-templates")
    assert templates.status_code == 200

    created_template = client.post(
        "/api/v1/settings/label-templates",
        json={
            "name": "Default Product Label",
            "entity_type": "product",
            "print_preset": "62x29",
            "visibility": "all",
            "edit_roles": ["admin", "manager"],
            "canvas": {"width": 420, "height": 280},
            "elements": [
                {
                    "id": "name",
                    "kind": "field",
                    "source": "name",
                    "x": 10,
                    "y": 10,
                    "w": 200,
                    "h": 30,
                    "fontSize": 12,
                }
            ],
        },
    )
    assert created_template.status_code == 200
    template_id = created_template.json()["id"]

    updated_template = client.put(
        f"/api/v1/settings/label-templates/{template_id}",
        json={
            "name": "Default Product Label v2",
            "entity_type": "product",
            "print_preset": "62x29",
            "visibility": "all",
            "edit_roles": ["admin", "manager"],
            "canvas": {"width": 420, "height": 280},
            "elements": [
                {
                    "id": "name",
                    "kind": "field",
                    "source": "name",
                    "x": 12,
                    "y": 10,
                    "w": 220,
                    "h": 30,
                    "fontSize": 12,
                }
            ],
        },
    )
    assert updated_template.status_code == 200
    assert updated_template.json()["name"] == "Default Product Label v2"
    # A template from before the design in mm says so, so that it prints as it did.
    assert updated_template.json()["design"] is None

    design = {
        "version": 2,
        "widthMm": 25,
        "heightMm": 29,
        "grow": "width",
        "elements": [
            {"id": "a", "kind": "text", "text": "{name}", "x": 2, "y": 2, "w": 30, "h": 5, "size": 4, "rotate": 270},
            {
                "id": "b",
                "kind": "repeat",
                "source": "parts",
                "w": 20,
                "h": 20,
                "elements": [{"id": "c", "kind": "line", "w": 10, "h": 0.3}],
            },
        ],
    }
    body = {"name": "In mm", "entity_type": "product", "print_preset": "25x29", "design": design}
    assert client.put(f"/api/v1/settings/label-templates/{template_id}", json=body).status_code == 200
    (saved,) = [
        item
        for item in client.get("/api/v1/settings/label-templates").json()
        if item["id"] == template_id
    ]
    assert saved["design"]["grow"] == "width"
    text, repeat = saved["design"]["elements"]
    assert (text["text"], text["size"], text["rotate"]) == ("{name}", 4, 270)
    assert repeat["elements"][0]["h"] == 0.3

    # A picture is a part of the design. An address would be loaded from somewhere else.
    picture = {"id": "d", "kind": "picture", "w": 9, "h": 9, "src": "data:image/webp;base64,UklGRg==", "photo": True}
    box = {"id": "e", "kind": "box", "w": 30, "h": 9, "stroke": 0.5, "radius": 2, "fill": False}
    design["elements"] += [picture, box]
    design["elements"][0]["invert"] = True
    saved = client.put(f"/api/v1/settings/label-templates/{template_id}", json=body).json()["design"]["elements"]
    assert saved[0]["invert"] is True
    assert (saved[2]["src"], saved[2]["photo"], saved[3]["radius"]) == (picture["src"], True, 2)
    for src in ("https://example.com/a.png", "data:image/svg+xml;base64,AAAA", "data:image/png;base64," + "A" * 400_000):
        picture["src"] = src
        assert client.put(f"/api/v1/settings/label-templates/{template_id}", json=body).status_code == 422
    design["elements"] = design["elements"][:2]

    design["elements"][0]["rotate"] = 45
    assert client.put(f"/api/v1/settings/label-templates/{template_id}", json=body).status_code == 422

    deleted_template = client.delete(f"/api/v1/settings/label-templates/{template_id}")
    assert deleted_template.status_code == 204


def test_inventory_category_move_and_custom_fields(client):
    root_audio = client.post(
        "/api/v1/inventory/categories",
        json={"name": "Audio", "parent_id": None, "sort_order": 0, "is_active": True},
    )
    assert root_audio.status_code == 201
    audio_id = root_audio.json()["id"]

    root_lighting = client.post(
        "/api/v1/inventory/categories",
        json={"name": "Lighting", "parent_id": None, "sort_order": 1, "is_active": True},
    )
    assert root_lighting.status_code == 201

    child = client.post(
        "/api/v1/inventory/categories",
        json={"name": "Speakers", "parent_id": audio_id, "sort_order": 0, "is_active": True},
    )
    assert child.status_code == 201
    child_id = child.json()["id"]

    moved_to_root = client.post(
        f"/api/v1/inventory/categories/{child_id}/move",
        json={"parent_id": None, "before_id": root_lighting.json()["id"]},
    )
    assert moved_to_root.status_code == 200
    assert moved_to_root.json()["parent_id"] is None

    product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "CF-01",
            "name": "Custom Field Product",
            "category_id": moved_to_root.json()["id"],
            "daily_rate": "10.00",
        },
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    definition = client.post(
        "/api/v1/custom-fields/definitions",
        json={
            "entity_type": "product",
            "key": "serial_batch",
            "label": "Serial batch",
            "value_type": "text",
            "options": [],
            "is_required": False,
            "is_active": True,
        },
    )
    assert definition.status_code == 201
    definition_id = definition.json()["id"]

    upsert = client.put(
        f"/api/v1/custom-fields/values/product/{product_id}",
        json={"values": [{"field_definition_id": definition_id, "value": "Batch-A"}]},
    )
    assert upsert.status_code == 200
    assert upsert.json()["values"][0]["value"] == "Batch-A"

    # Bulk endpoint returns all values for the entity type keyed by entity_id
    bulk = client.get("/api/v1/custom-fields/values/bulk?entity_type=product")
    assert bulk.status_code == 200
    bulk_data = bulk.json()
    assert bulk_data["entity_type"] == "product"
    assert str(product_id) in bulk_data["values_by_entity_id"]
    assert bulk_data["values_by_entity_id"][str(product_id)]["serial_batch"] == "Batch-A"

    cable_prefill = client.post("/api/v1/custom-fields/definitions/prefill-product-cable")
    assert cable_prefill.status_code == 200
    keys = {item["key"] for item in cable_prefill.json()}
    assert "cable_type" in keys
    assert "length_m" in keys


def test_settings_lists_and_defaults(client):
    initial_types = client.get("/api/v1/settings/location-types")
    assert initial_types.status_code == 200
    assert "warehouse" in initial_types.json()["options"]

    location_types = client.put(
        "/api/v1/settings/location-types",
        json={"options": ["rack", "warehouse", "stage"]},
    )
    assert location_types.status_code == 200
    assert "warehouse" in location_types.json()["options"]

    created_zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "W-01", "name": "Warehouse", "zone_type": "warehouse", "sort_order": 0, "is_active": True},
    )
    assert created_zone.status_code == 200

    listed_types = client.get("/api/v1/settings/location-types")
    assert listed_types.status_code == 200
    assert "warehouse" in listed_types.json()["options"]

    category_paths = [
        ["Warehouse", "Shelving"],
        ["Warehouse", "Packing"],
    ]
    updated_paths = client.put(
        "/api/v1/settings/category-prefill",
        json={"paths": category_paths},
    )
    assert updated_paths.status_code == 200
    assert updated_paths.json()["paths"] == category_paths

    prefill_categories = client.post("/api/v1/inventory/categories/prefill")
    assert prefill_categories.status_code == 200
    names = {item["name"] for item in prefill_categories.json()}
    assert "Warehouse" in names

    updated_defaults = client.put(
        "/api/v1/settings/product-defaults",
        json={
            "brand_options": ["Generic", "Yamaha"],
            "manufacturer_options": ["Generic", "Yamaha Corp"],
            "default_brand": "Yamaha",
            "default_manufacturer": "Yamaha Corp",
        },
    )
    assert updated_defaults.status_code == 200
    assert updated_defaults.json()["default_brand"] == "Yamaha"
    assert updated_defaults.json()["default_manufacturer"] == "Yamaha Corp"


def test_settings_version(client):
    response = client.get("/api/v1/settings/version")
    assert response.status_code == 200
    data = response.json()
    assert "version" in data
    assert isinstance(data["version"], str)
    assert data["version"]
    assert data.get("backend_version") == data["version"]
    assert "image_tag" in data
    assert data.get("image_tag") is None or isinstance(data.get("image_tag"), str)
    assert "postgres_version" in data
    assert data.get("valkey_version") is None or isinstance(data.get("valkey_version"), str)
    # Without check_updates the update fields should be absent / null
    assert data.get("latest_version") is None
    assert data.get("up_to_date") is None


def test_settings_version_check_updates_network_error(client):
    """When GitHub is unreachable the endpoint still returns 200 with only the current version."""
    with patch("app.domain.settings.routes.system.build_opener") as mock_opener:
        mock_opener.return_value.open.side_effect = URLError("network error")
        response = client.get("/api/v1/settings/version", params={"check_updates": "true"})

    assert response.status_code == 200
    data = response.json()
    assert data["version"]
    assert data.get("backend_version") == data["version"]
    assert data.get("latest_version") is None
    assert data.get("up_to_date") is None


@pytest.mark.parametrize(
    ("running", "latest", "up_to_date"),
    [
        ("0.52.0", "0.52.0", True),
        ("0.51.0", "0.52.0", False),
        # Python writes 1.0.0-rc.1 like this. GitHub's latest release is never a candidate.
        ("1.0.0rc1", "0.52.0", True),
        ("1.0.0rc1", "1.0.0", False),
        ("unknown", "1.0.0", False),
    ],
)
def test_settings_version_knows_which_version_is_newer(client, running, latest, up_to_date):
    answer = json.dumps({"tag_name": latest}).encode()
    with patch.object(settings_system, "app_version", return_value=running), patch.object(
        settings_system, "_get_image_tag", return_value="latest"
    ), patch.object(settings_system, "build_opener") as opener:
        opener.return_value.open.return_value.__enter__.return_value.read.return_value = answer
        response = client.get("/api/v1/settings/version", params={"check_updates": "true"})

    data = response.json()
    assert data["latest_version"] == latest
    assert data["up_to_date"] is up_to_date


def test_settings_version_image_tag_precedence(client):
    with patch.object(settings_system, "app_version", return_value="1.0.0"), patch.object(
        settings_system, "_get_postgres_version", return_value="15.0"
    ), patch.object(settings_system.Path, "exists", return_value=True), patch.object(
        settings_system.Path, "read_text", return_value="file-9.9.9"
    ):
        with patch.object(settings_system, "_get_valkey_version", return_value="8.0.0"), patch.dict(
            settings_system.os.environ,
            {"IMAGE_TAG": "env-1.2.3"},
            clear=False,
        ):
            response = client.get("/api/v1/settings/version")

    assert response.status_code == 200
    assert response.json()["image_tag"] == "env-1.2.3"


def test_settings_version_image_tag_falls_back_to_version_file(client):
    with patch.object(settings_system, "app_version", return_value="1.0.0"), patch.object(
        settings_system, "_get_postgres_version", return_value="15.0"
    ), patch.object(settings_system.Path, "exists", return_value=True), patch.object(
        settings_system.Path, "read_text", return_value="file-9.9.9"
    ):
        with patch.object(settings_system, "_get_valkey_version", return_value="8.0.0"), patch.dict(
            settings_system.os.environ,
            {"IMAGE_TAG": ""},
            clear=False,
        ):
            response = client.get("/api/v1/settings/version")

    assert response.status_code == 200
    assert response.json()["image_tag"] == "file-9.9.9"


def test_settings_version_image_tag_missing_returns_null(client):
    with patch.object(settings_system, "app_version", return_value="1.0.0"), patch.object(
        settings_system, "_get_postgres_version", return_value="15.0"
    ), patch.object(settings_system.Path, "exists", return_value=False):
        with patch.object(settings_system, "_get_valkey_version", return_value="8.0.0"), patch.dict(
            settings_system.os.environ,
            {"IMAGE_TAG": ""},
            clear=False,
        ):
            response = client.get("/api/v1/settings/version")

    assert response.status_code == 200
    assert response.json()["image_tag"] is None


def test_inventory_maintenance_system(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "MNT-01",
            "name": "Maintenance Device Product",
            "maintenance_interval_days": 90,
            "daily_rate": "50.00",
        },
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "MNT-01-001",
            "status": "available",
            "condition": "good",
            "purchase_date": "2026-01-01",
            "warranty_end_date": "2029-01-01",
        },
    )
    assert device.status_code == 200
    device_id = device.json()["id"]

    created = client.post(
        "/api/v1/inventory/maintenance",
        json={
            "device_id": device_id,
            "maintenance_type": "inspection",
            "status": "scheduled",
            "scheduled_date": "2026-06-01",
            "notes": "Initial check",
        },
    )
    assert created.status_code == 200
    maintenance_id = created.json()["id"]
    assert created.json()["asset_tag"] == "MNT-01-001"

    listed = client.get("/api/v1/inventory/maintenance")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    filtered = client.get("/api/v1/inventory/maintenance", params={"status": "scheduled"})
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1

    updated = client.put(
        f"/api/v1/inventory/maintenance/{maintenance_id}",
        json={"status": "in_progress", "notes": "Technician assigned"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "in_progress"

    completed = client.post(
        f"/api/v1/inventory/maintenance/{maintenance_id}/complete",
        json={"completed_date": "2026-06-02", "notes": "Done"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["completed_date"] == "2026-06-02"

    second_device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "MNT-01-002",
            "status": "available",
            "condition": "good",
            "usage_hours": "120.00",
        },
    )
    assert second_device.status_code == 200

    bulk_schedule = client.post(
        "/api/v1/inventory/maintenance/bulk-schedule",
        json={
            "device_ids": [device_id, second_device.json()["id"]],
            "maintenance_type": "inspection",
            "interval_mode": "runtime",
            "interval_value": 100,
            "notes": "Runtime cycle",
        },
    )
    assert bulk_schedule.status_code == 200
    assert len(bulk_schedule.json()) == 2
    assert bulk_schedule.json()[0]["interval_mode"] == "runtime"


def test_inventory_defect_reports_comments_timeline(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "DEF-01",
            "name": "Defect Device Product",
            "daily_rate": "30.00",
        },
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "DEF-01-001",
            "status": "available",
            "condition": "fair",
        },
    )
    assert device.status_code == 200
    device_id = device.json()["id"]

    maintenance = client.post(
        "/api/v1/inventory/maintenance",
        json={
            "device_id": device_id,
            "maintenance_type": "repair",
            "status": "in_progress",
            "notes": "Repair ticket",
        },
    )
    assert maintenance.status_code == 200
    maintenance_id = maintenance.json()["id"]

    created_report = client.post(
        "/api/v1/inventory/defect-reports",
        json={
            "device_id": device_id,
            "maintenance_id": maintenance_id,
            "title": "  Audio output crackling  ",
            "description": "   ",
            "status": "open",
            "severity": "high",
        },
    )
    assert created_report.status_code == 200
    report_id = created_report.json()["id"]
    assert created_report.json()["asset_tag"] == "DEF-01-001"
    assert created_report.json()["title"] == "Audio output crackling"
    assert created_report.json()["description"] is None

    updated_report = client.put(
        f"/api/v1/inventory/defect-reports/{report_id}",
        json={
            "title": "  Audio output crackling (updated)  ",
            "status": "in_progress",
            "description": "  Inspected connectors and isolation transformer  ",
        },
    )
    assert updated_report.status_code == 200
    assert updated_report.json()["title"] == "Audio output crackling (updated)"
    assert updated_report.json()["description"] == "Inspected connectors and isolation transformer"
    assert updated_report.json()["status"] == "in_progress"

    for field in ("device_id", "title", "status", "severity"):
        invalid_null_update = client.put(
            f"/api/v1/inventory/defect-reports/{report_id}",
            json={field: None},
        )
        assert invalid_null_update.status_code == 400
        assert invalid_null_update.json()["detail"] == f"{field} cannot be null"

    created_comment = client.post(
        f"/api/v1/inventory/defect-reports/{report_id}/comments",
        json={"comment": "  Reproduced issue at 60% master volume  "},
    )
    assert created_comment.status_code == 200
    comment_id = created_comment.json()["id"]
    assert created_comment.json()["comment"] == "Reproduced issue at 60% master volume"

    updated_comment = client.put(
        f"/api/v1/inventory/defect-comments/{comment_id}",
        json={"comment": "  Reproduced issue at 65% master volume  "},
    )
    assert updated_comment.status_code == 200
    assert updated_comment.json()["comment"] == "Reproduced issue at 65% master volume"

    invalid_comment_null = client.put(
        f"/api/v1/inventory/defect-comments/{comment_id}",
        json={"comment": None},
    )
    assert invalid_comment_null.status_code == 400
    assert invalid_comment_null.json()["detail"] == "comment is required"

    report_comments = client.get(f"/api/v1/inventory/defect-reports/{report_id}/comments")
    assert report_comments.status_code == 200
    assert len(report_comments.json()) == 1

    by_device_timeline = client.get("/api/v1/inventory/defect-timeline", params={"device_id": device_id})
    assert by_device_timeline.status_code == 200
    assert [entry["entry_type"] for entry in by_device_timeline.json()] == ["defect_report", "defect_comment"]
    assert by_device_timeline.json()[0]["status"] == "in_progress"

    by_service_timeline = client.get("/api/v1/inventory/defect-timeline", params={"maintenance_id": maintenance_id})
    assert by_service_timeline.status_code == 200
    assert len(by_service_timeline.json()) == 2

    deleted_comment = client.delete(f"/api/v1/inventory/defect-comments/{comment_id}")
    assert deleted_comment.status_code == 204

    deleted_report = client.delete(f"/api/v1/inventory/defect-reports/{report_id}")
    assert deleted_report.status_code == 204


def test_inventory_maintenance_comments_crud(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "MNC-01", "name": "Maintenance Comment Product", "daily_rate": "20.00"},
    )
    assert product.status_code == 200

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product.json()["id"],
            "asset_tag": "MNC-01-001",
            "status": "available",
            "condition": "good",
        },
    )
    assert device.status_code == 200

    maintenance = client.post(
        "/api/v1/inventory/maintenance",
        json={
            "device_id": device.json()["id"],
            "maintenance_type": "inspection",
            "status": "scheduled",
        },
    )
    assert maintenance.status_code == 200
    maintenance_id = maintenance.json()["id"]

    created_comment = client.post(
        f"/api/v1/inventory/maintenance/{maintenance_id}/comments",
        json={"comment": "  First maintenance note  "},
    )
    assert created_comment.status_code == 200
    comment_id = created_comment.json()["id"]
    assert created_comment.json()["comment"] == "First maintenance note"

    listed_comments = client.get(f"/api/v1/inventory/maintenance/{maintenance_id}/comments")
    assert listed_comments.status_code == 200
    assert [row["id"] for row in listed_comments.json()] == [comment_id]

    updated_comment = client.put(
        f"/api/v1/inventory/maintenance-comments/{comment_id}",
        json={"comment": "  Updated maintenance note  "},
    )
    assert updated_comment.status_code == 200
    assert updated_comment.json()["comment"] == "Updated maintenance note"

    invalid_update = client.put(
        f"/api/v1/inventory/maintenance-comments/{comment_id}",
        json={"comment": "   "},
    )
    assert invalid_update.status_code == 400

    deleted_comment = client.delete(f"/api/v1/inventory/maintenance-comments/{comment_id}")
    assert deleted_comment.status_code == 204

    listed_after_delete = client.get(f"/api/v1/inventory/maintenance/{maintenance_id}/comments")
    assert listed_after_delete.status_code == 200
    assert listed_after_delete.json() == []


def test_storage_upload_supports_defect_report_entity(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "DEF-UP-01", "name": "Defect Upload Product", "daily_rate": "20.00"},
    )
    assert product.status_code == 200

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product.json()["id"],
            "asset_tag": "DEF-UP-001",
            "status": "available",
            "condition": "good",
        },
    )
    assert device.status_code == 200

    report = client.post(
        "/api/v1/inventory/defect-reports",
        json={"device_id": device.json()["id"], "title": "Upload check"},
    )
    assert report.status_code == 200

    uploaded = client.post(
        "/api/v1/storage/files",
        data={
            "entity_type": "defect_report",
            "entity_id": str(report.json()["id"]),
            "category": "photo",
        },
        files={"file": ("defect.jpg", b"fake-image-bytes", "image/jpeg")},
    )
    assert uploaded.status_code == 201
    assert uploaded.json()["entity_type"] == "defect_report"
    assert uploaded.json()["entity_id"] == report.json()["id"]


def test_settings_version_check_updates_strips_single_v_prefix(client):
    payload = {
        "tag_name": "vv1.2.3",
        "body": "notes",
        "html_url": "https://example.com/release",
    }

    with patch("app.domain.settings.routes.system.build_opener") as mock_opener:
        response_context = mock_opener.return_value.open.return_value.__enter__.return_value
        response_context.read.return_value = json.dumps(payload).encode()
        response = client.get("/api/v1/settings/version", params={"check_updates": "true"})

    assert response.status_code == 200
    data = response.json()
    assert data.get("latest_version") == "v1.2.3"
    assert data.get("latest_release_url") is None


def test_settings_version_check_updates_single_v_prefix(client):
    payload = {
        "tag_name": "  v1.2.3  ",
        "body": "notes",
        "html_url": "https://github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3",
    }

    with patch("app.domain.settings.routes.system.build_opener") as mock_opener:
        response_context = mock_opener.return_value.open.return_value.__enter__.return_value
        response_context.read.return_value = json.dumps(payload).encode()
        response = client.get("/api/v1/settings/version", params={"check_updates": "true"})

    assert response.status_code == 200
    data = response.json()
    assert data.get("latest_version") == "1.2.3"
    assert data.get("latest_release_url") == "https://github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3"


def test_settings_version_check_updates_whitespace_without_prefix(client):
    payload = {
        "tag_name": "  1.2.3  ",
        "body": "notes",
        "html_url": "https://github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3",
    }

    with patch("app.domain.settings.routes.system.build_opener") as mock_opener:
        response_context = mock_opener.return_value.open.return_value.__enter__.return_value
        response_context.read.return_value = json.dumps(payload).encode()
        response = client.get("/api/v1/settings/version", params={"check_updates": "true"})

    assert response.status_code == 200
    data = response.json()
    assert data.get("latest_version") == "1.2.3"
    assert data.get("latest_release_url") == "https://github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3"


def test_settings_version_check_updates_rejects_unsafe_release_urls(client):
    for unsafe_url in [
        "http://github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3",
        "https://malicious-site.com/fake-release",
        "https://attacker@github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3",
        "https://user:pass@github.com/sj-tech-sweden/stockwire-rental/releases/tag/v1.2.3",
    ]:
        payload = {
            "tag_name": "v1.2.3",
            "body": "notes",
            "html_url": unsafe_url,
        }

        with patch("app.domain.settings.routes.system.build_opener") as mock_opener:
            response_context = mock_opener.return_value.open.return_value.__enter__.return_value
            response_context.read.return_value = json.dumps(payload).encode()
            response = client.get("/api/v1/settings/version", params={"check_updates": "true"})

        assert response.status_code == 200
        data = response.json()
        assert data.get("latest_version") == "1.2.3"
        assert data.get("latest_release_url") is None


def test_scan_operations_and_job_requirement_bulk(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "SCN-01", "name": "Scan Product", "daily_rate": "10.00"},
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "SCAN-ZONE", "name": "Scan Zone", "zone_type": "warehouse", "sort_order": 0, "is_active": True},
    )
    assert zone.status_code == 200

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "SCN-01-001",
            "barcode": "BC-SCN-01-001",
            "status": "available",
            "condition": "good",
        },
    )
    assert device.status_code == 200

    customer = client.post(
        "/api/v1/companies",
        json={"name": "Scan Customer", "email": "scan@example.com"},
    )
    assert customer.status_code == 200

    venue = client.post(
        "/api/v1/venues",
        json={"name": "Scan Venue", "city": "Stockholm"},
    )
    assert venue.status_code == 200

    job = client.post(
        "/api/v1/jobs",
        json={
            "job_code": "JOB-SCAN-001",
            "company_id": customer.json()["id"],
            "venue_id": venue.json()["id"],
            "status": "confirmed",
        },
    )
    assert job.status_code == 200

    lookup = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "lookup"},
    )
    assert lookup.status_code == 200
    assert lookup.json()["success"] is True

    moved = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "move", "zone_id": zone.json()["id"]},
    )
    assert moved.status_code == 200
    assert moved.json()["zone_id"] == zone.json()["id"]

    maintenance = client.post(
        "/api/v1/inventory/scan/process",
        json={
            "scan_code": "SCN-01-001",
            "action": "maintenance",
            "maintenance_type": "inspection",
            "interval_mode": "calendar",
            "interval_value": 90,
        },
    )
    assert maintenance.status_code == 200
    assert maintenance.json()["success"] is True

    outtake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "job_out", "job_code": "JOB-SCAN-001"},
    )
    assert outtake.status_code == 200
    assert outtake.json()["job_id"] == job.json()["id"]

    duplicate_outtake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "job_out", "job_code": "JOB-SCAN-001"},
    )
    assert duplicate_outtake.status_code == 409
    assert duplicate_outtake.json()["detail"] == "Device is already scanned out to job JOB-SCAN-001"

    intake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "job_in", "job_code": "JOB-SCAN-001"},
    )
    assert intake.status_code == 200

    second_outtake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "job_out", "job_code": "JOB-SCAN-001"},
    )
    assert second_outtake.status_code == 200

    invalid_zone_intake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-01-001", "action": "job_in", "job_code": "JOB-SCAN-001", "zone_id": 999999},
    )
    assert invalid_zone_intake.status_code == 404
    assert invalid_zone_intake.json()["detail"] == "Location not found"

    device_after_invalid_intake = client.get(f"/api/v1/inventory/devices/{device.json()['id']}")
    assert device_after_invalid_intake.status_code == 200
    assert device_after_invalid_intake.json()["status"] == "in_use"
    assert device_after_invalid_intake.json()["current_job_id"] == job.json()["id"]
    requirements_after_invalid_intake = client.get("/api/v1/jobs/requirements")
    assert requirements_after_invalid_intake.status_code == 200
    matching_requirement = next(
        row
        for row in requirements_after_invalid_intake.json()
        if row["job_id"] == job.json()["id"] and row["product_id"] == product_id
    )
    assert matching_requirement["quantity_picked"] == 1

    bulk_reqs = client.put(
        f"/api/v1/jobs/{job.json()['id']}/requirements/bulk",
        json={"items": [{"product_id": product_id, "quantity_required": 5, "quantity_picked": 1}]},
    )
    assert bulk_reqs.status_code == 200
    assert len(bulk_reqs.json()) == 1
    assert bulk_reqs.json()[0]["quantity_required"] == 5


def test_case_scan_out_marks_contained_device_as_checked_out(client):
    case_product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "SCN-CASE-01", "name": "Scan Case", "status": "active", "product_type": "case"},
    )
    assert case_product.status_code == 200

    child_product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "SCN-CASE-CHILD-01", "name": "Scan Child", "status": "active", "product_type": "equipment"},
    )
    assert child_product.status_code == 200

    case_device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": case_product.json()["id"],
            "asset_tag": "SCN-CASE-01-001",
            "barcode": "BC-SCN-CASE-01-001",
            "status": "available",
            "condition": "good",
        },
    )
    assert case_device.status_code == 200

    child_device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": child_product.json()["id"],
            "asset_tag": "SCN-CASE-CHILD-01-001",
            "barcode": "BC-SCN-CASE-CHILD-01-001",
            "status": "available",
            "condition": "good",
            "case_device_id": case_device.json()["id"],
        },
    )
    assert child_device.status_code == 200

    customer = client.post(
        "/api/v1/companies",
        json={"name": "Case Scan Customer", "email": "case-scan@example.com"},
    )
    assert customer.status_code == 200

    venue = client.post(
        "/api/v1/venues",
        json={"name": "Case Scan Venue", "city": "Stockholm"},
    )
    assert venue.status_code == 200

    job = client.post(
        "/api/v1/jobs",
        json={
            "job_code": "JOB-SCAN-CASE-001",
            "company_id": customer.json()["id"],
            "venue_id": venue.json()["id"],
            "status": "confirmed",
        },
    )
    assert job.status_code == 200

    case_outtake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-CASE-01-001", "action": "job_out", "job_code": "JOB-SCAN-CASE-001"},
    )
    assert case_outtake.status_code == 200

    duplicate_child_outtake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-CASE-CHILD-01-001", "action": "job_out", "job_code": "JOB-SCAN-CASE-001"},
    )
    assert duplicate_child_outtake.status_code == 409
    assert duplicate_child_outtake.json()["detail"] == "Device is already scanned out to job JOB-SCAN-CASE-001"

    case_intake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-CASE-01-001", "action": "job_in", "job_code": "JOB-SCAN-CASE-001"},
    )
    assert case_intake.status_code == 200

    second_child_outtake = client.post(
        "/api/v1/inventory/scan/process",
        json={"scan_code": "SCN-CASE-CHILD-01-001", "action": "job_out", "job_code": "JOB-SCAN-CASE-001"},
    )
    assert second_child_outtake.status_code == 200


def test_inventory_bulk_delete_locations(client):
    # Create parent zone
    parent = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BD-PARENT", "name": "Bulk Delete Parent", "zone_type": "room", "sort_order": 0, "is_active": True},
    )
    assert parent.status_code == 200
    parent_id = parent.json()["id"]

    # Create two child zones
    child1 = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BD-CHILD1", "name": "Bulk Delete Child 1", "zone_type": "rack", "parent_id": parent_id, "sort_order": 0, "is_active": True},
    )
    assert child1.status_code == 200
    child1_id = child1.json()["id"]

    child2 = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BD-CHILD2", "name": "Bulk Delete Child 2", "zone_type": "rack", "parent_id": parent_id, "sort_order": 1, "is_active": True},
    )
    assert child2.status_code == 200
    child2_id = child2.json()["id"]

    # Create a standalone zone to delete
    standalone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BD-STANDALONE", "name": "Bulk Delete Standalone", "zone_type": "room", "sort_order": 0, "is_active": True},
    )
    assert standalone.status_code == 200
    standalone_id = standalone.json()["id"]

    # Deleting parent when only one child is in the delete set should skip parent
    result = client.post(
        "/api/v1/inventory/locations/bulk-delete",
        json={"ids": [parent_id, child1_id]},
    )
    assert result.status_code == 200
    data = result.json()
    # parent is skipped because child2 is not in the delete set
    assert data["deleted"] == 1
    assert data["skipped"] == 1

    # Deleting parent together with ALL remaining children should succeed
    result2 = client.post(
        "/api/v1/inventory/locations/bulk-delete",
        json={"ids": [parent_id, child2_id]},
    )
    assert result2.status_code == 200
    data2 = result2.json()
    assert data2["deleted"] == 2
    assert data2["skipped"] == 0

    # Deleting a standalone zone succeeds
    result3 = client.post(
        "/api/v1/inventory/locations/bulk-delete",
        json={"ids": [standalone_id]},
    )
    assert result3.status_code == 200
    assert result3.json()["deleted"] == 1


def test_inventory_bulk_delete_locations_skips_zones_with_devices(client):
    # Create a zone
    zone = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BD-DEV-ZONE", "name": "Zone With Device", "zone_type": "rack", "sort_order": 0, "is_active": True},
    )
    assert zone.status_code == 200
    zone_id = zone.json()["id"]

    # Create a product and attach a device to the zone
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "BD-DEV-SKU", "name": "BD Test Product", "category": "audio", "product_type": "equipment"},
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    device = client.post(
        "/api/v1/inventory/devices",
        json={
            "product_id": product_id,
            "asset_tag": "BD-DEV-001",
            "location_zone_id": zone_id,
            "status": "available",
            "condition": "good",
        },
    )
    assert device.status_code == 200

    # Trying to bulk-delete the zone that has a linked device should skip it
    result = client.post(
        "/api/v1/inventory/locations/bulk-delete",
        json={"ids": [zone_id]},
    )
    assert result.status_code == 200
    data = result.json()
    assert data["deleted"] == 0
    assert data["skipped"] == 1


def test_inventory_bulk_create_subzones(client):
    # Create a parent zone
    parent = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BCS-PARENT", "name": "Bulk Create Subzones Parent", "zone_type": "room", "sort_order": 0, "is_active": True},
    )
    assert parent.status_code == 200
    parent_id = parent.json()["id"]

    # Bulk create subzones
    result = client.post(
        f"/api/v1/inventory/locations/{parent_id}/subzones/bulk",
        json=[
            {"code": "BCS-A", "name": "Subzone A", "zone_type": "rack", "sort_order": 0, "is_active": True},
            {"code": "BCS-B", "name": "Subzone B", "zone_type": "rack", "sort_order": 1, "is_active": True},
        ],
    )
    assert result.status_code == 200
    created = result.json()
    assert len(created) == 2
    codes = {z["code"] for z in created}
    assert codes == {"BCS-A", "BCS-B"}
    for zone in created:
        assert zone["parent_id"] == parent_id


def test_inventory_bulk_create_subzones_conflict_within_payload(client):
    # Create a parent zone
    parent = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BCS-DUP-PARENT", "name": "Bulk Create Dup Parent", "zone_type": "room", "sort_order": 0, "is_active": True},
    )
    assert parent.status_code == 200
    parent_id = parent.json()["id"]

    # Payload with duplicate codes should return 409
    result = client.post(
        f"/api/v1/inventory/locations/{parent_id}/subzones/bulk",
        json=[
            {"code": "BCS-DUP", "name": "Subzone Dup 1", "zone_type": "rack", "sort_order": 0, "is_active": True},
            {"code": "BCS-DUP", "name": "Subzone Dup 2", "zone_type": "rack", "sort_order": 1, "is_active": True},
        ],
    )
    assert result.status_code == 409
    detail = result.json()["detail"]
    assert detail["conflicts"] == ["BCS-DUP"]


def test_inventory_bulk_create_subzones_conflict_with_existing(client):
    # Create a parent zone
    parent = client.post(
        "/api/v1/inventory/zones",
        json={"code": "BCS-EX-PARENT", "name": "Bulk Create Existing Parent", "zone_type": "room", "sort_order": 0, "is_active": True},
    )
    assert parent.status_code == 200
    parent_id = parent.json()["id"]

    # Create an existing zone with a code that will conflict
    client.post(
        "/api/v1/inventory/zones",
        json={"code": "BCS-EXISTING", "name": "Existing Zone", "zone_type": "rack", "sort_order": 0, "is_active": True},
    )

    # Trying to bulk-create a subzone with the same code should return 409
    result = client.post(
        f"/api/v1/inventory/locations/{parent_id}/subzones/bulk",
        json=[
            {"code": "BCS-EXISTING", "name": "Conflicting Subzone", "zone_type": "rack", "sort_order": 0, "is_active": True},
        ],
    )
    assert result.status_code == 409
    detail = result.json()["detail"]
    assert "BCS-EXISTING" in detail["conflicts"]


def test_inventory_bulk_create_subzones_parent_not_found(client):
    result = client.post(
        "/api/v1/inventory/locations/999999/subzones/bulk",
        json=[
            {"code": "BCS-NOTFOUND", "name": "Subzone", "zone_type": "rack", "sort_order": 0, "is_active": True},
        ],
    )
    assert result.status_code == 404

def test_bulk_delete_products_skips_when_linked_devices_and_flag_false(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "BDP-SKIP-01", "name": "Bulk Delete Skip Product", "daily_rate": "10.00"},
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    device = client.post(
        "/api/v1/inventory/devices",
        json={"product_id": product_id, "asset_tag": "BDP-SKIP-01-001", "status": "available", "condition": "good"},
    )
    assert device.status_code == 200

    result = client.post(
        "/api/v1/inventory/products/bulk-delete",
        json={"ids": [product_id]},
    )
    assert result.status_code == 200
    assert result.json()["deleted"] == 0
    assert result.json()["skipped"] == 1

    # Verify product still exists in list
    products_list = client.get("/api/v1/inventory/products")
    assert any(p["id"] == product_id for p in products_list.json()["items"])


def test_bulk_delete_products_cascades_devices_and_requirements(client):
    product = client.post(
        "/api/v1/inventory/products",
        json={"sku": "BDP-CASCADE-01", "name": "Bulk Delete Cascade Product", "daily_rate": "10.00"},
    )
    assert product.status_code == 200
    product_id = product.json()["id"]

    device = client.post(
        "/api/v1/inventory/devices",
        json={"product_id": product_id, "asset_tag": "BDP-CASCADE-01-001", "status": "available", "condition": "good"},
    )
    assert device.status_code == 200
    device_id = device.json()["id"]

    customer = client.post("/api/v1/companies", json={"name": "Cascade Customer", "email": "cascade@example.com"})
    assert customer.status_code == 200
    venue = client.post("/api/v1/venues", json={"name": "Cascade Venue", "city": "Stockholm"})
    assert venue.status_code == 200
    job = client.post(
        "/api/v1/jobs",
        json={
            "job_code": "JOB-CASCADE-001",
            "company_id": customer.json()["id"],
            "venue_id": venue.json()["id"],
            "status": "confirmed",
        },
    )
    assert job.status_code == 200

    bulk_reqs = client.put(
        f"/api/v1/jobs/{job.json()['id']}/requirements/bulk",
        json={"items": [{"product_id": product_id, "quantity_required": 2, "quantity_picked": 0}]},
    )
    assert bulk_reqs.status_code == 200
    assert len(bulk_reqs.json()) == 1

    result = client.post(
        "/api/v1/inventory/products/bulk-delete?delete_linked_devices=true",
        json={"ids": [product_id]},
    )
    assert result.status_code == 200
    assert result.json()["deleted"] == 1
    assert result.json()["skipped"] == 0

    # Verify product and device are deleted (not present in list)
    products_list = client.get("/api/v1/inventory/products")
    assert not any(p["id"] == product_id for p in products_list.json()["items"])
    devices_list = client.get("/api/v1/inventory/devices")
    assert not any(d["id"] == device_id for d in devices_list.json()["items"])

    # Verify linked job requirements are also deleted
    reqs_list = client.get("/api/v1/jobs/requirements")
    assert not any(r["product_id"] == product_id for r in reqs_list.json())


def test_hirehop_preset_endpoint_returns_mapping(client):
    result = client.get("/api/v1/inventory/import/presets/hirehop")
    assert result.status_code == 200
    data = result.json()
    assert isinstance(data, dict)
    assert "product" in data, "Preset must contain a 'product' mapping"
    assert "device" in data, "Preset must contain a 'device' mapping"
    assert isinstance(data["product"], dict), "'product' mapping must be a dict"
    assert isinstance(data["device"], dict), "'device' mapping must be a dict"
    assert data["product"].get("daily_rate") == "PRICE1", "Product mapping must map daily_rate to PRICE1"
    assert data["product"].get("rental_price") == "PRICE2", "Product mapping must map rental_price to PRICE2"


def test_import_inventory_dry_run(client):
    hirehop_data = json.dumps([
        {
            "ID": 101,
            "TITLE": "Test Speaker",
            "REPLACE_COST": 1000,
            "PRICE1": 25.00,
            "PRICE2": 15.00,
            "serialnumbers": [
                {"id": 1, "cell": {"SERIAL": "SN-001", "QTY": 1}},
            ],
        }
    ]).encode()
    result = client.post(
        "/api/v1/inventory/import?preset=hirehop&dry_run=true",
        files={"file": ("test.json", hirehop_data, "application/json")},
    )
    assert result.status_code == 200
    data = result.json()
    assert "products" in data
    assert "devices" in data
    assert data["products"] >= 1
    sample = data["sample_products"][0]
    assert sample.get("daily_rate") == 25.00, "PRICE1 must map to daily_rate"
    assert sample.get("rental_price") == 15.00, "PRICE2 must map to rental_price"


def test_import_inventory_persist(client):
    hirehop_data = json.dumps([
        {
            "ID": 9901,
            "TITLE": "Imported Speaker",
            "REPLACE_COST": 500.567,
            "serialnumbers": [
                {"id": 11, "cell": {"SERIAL": "SN-IMP-001", "QTY": 1}},
            ],
        }
    ]).encode()
    result = client.post(
        "/api/v1/inventory/import?preset=hirehop&dry_run=false",
        files={"file": ("import.json", hirehop_data, "application/json")},
    )
    assert result.status_code == 200
    data = result.json()
    assert data["created_products"] == 1
    assert data["created_devices"] == 1
    assert float(data["products"][0]["replace_cost"]) == 500.57


def test_import_inventory_invalid_json(client):
    result = client.post(
        "/api/v1/inventory/import?preset=hirehop&dry_run=true",
        files={"file": ("bad.json", b"not valid json", "application/json")},
    )
    assert result.status_code == 400


def test_import_inventory_unsupported_preset(client):
    hirehop_data = json.dumps([{"ID": 1}]).encode()
    result = client.post(
        "/api/v1/inventory/import?preset=other&dry_run=true",
        files={"file": ("test.json", hirehop_data, "application/json")},
    )
    assert result.status_code == 400


def test_import_inventory_preserves_zero_dimensions(client):
    hirehop_data = json.dumps([
        {
            "ID": 1234,
            "TITLE": "Zero-Dimension Product",
            "HEIGHT": 0,
            "WIDTH": 0,
            "LENGTH": 0,
        }
    ]).encode()
    result = client.post(
        "/api/v1/inventory/import?preset=hirehop&dry_run=true",
        files={"file": ("zero-dimensions.json", hirehop_data, "application/json")},
    )
    assert result.status_code == 200
    sample = result.json()["sample_products"][0]
    assert sample["height_cm"] == 0.0
    assert sample["width_cm"] == 0.0
    assert sample["depth_cm"] == 0.0


def test_import_inventory_rejects_oversized_file(client):
    with patch.object(settings, "storage_max_upload_mb", 1):
        large_json = b'{"items": [' + (b'{"ID": 1},' * 120000) + b'{"ID": 2}]}'
        result = client.post(
            "/api/v1/inventory/import?preset=hirehop&dry_run=true",
            files={"file": ("large.json", large_json, "application/json")},
        )
    assert result.status_code == 413
    assert "File exceeds 1MB limit" in result.json()["detail"]


def test_sync_job_to_productionplanner(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    job = client.post(
        "/api/v1/jobs",
        json={"job_code": "PP-TEST-01", "status": "draft"},
    )
    assert job.status_code == 200
    job_id = job.json()["id"]
    assert job.json()["productionplanner_project_id"] is None

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.api_key = "test-api-key"
    mock_client.create_project = AsyncMock(return_value={"data": {"id": "pp-abc-123"}})

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=mock_client,
    ):
        result = client.post(f"/api/v1/jobs/{job_id}/sync-productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is True
    assert data["productionplanner_project_id"] == "pp-abc-123"
    assert "productionplanner_url" in data
    mock_client.create_project.assert_called_once()

    # Second sync should call update_project, not create_project
    mock_client.create_project.reset_mock()
    mock_client.update_project = AsyncMock(return_value={})
    mock_client.sync_project_dates = AsyncMock(return_value=None)

    update_job = client.put(
        f"/api/v1/jobs/{job_id}",
        json={"start_date": "2026-08-01", "end_date": "2026-08-03"},
    )
    assert update_job.status_code == 200

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=mock_client,
    ):
        result2 = client.post(f"/api/v1/jobs/{job_id}/sync-productionplanner")
    assert result2.status_code == 200
    data2 = result2.json()
    assert data2["success"] is True
    assert data2["productionplanner_project_id"] == "pp-abc-123"
    mock_client.create_project.assert_not_called()
    mock_client.update_project.assert_called_once()
    mock_client.sync_project_dates.assert_called_once_with(
        "pp-abc-123",
        [("2026-08-01", "Job Start"), ("2026-08-03", "Job End")],
    )


def test_sync_job_to_productionplanner_no_api_key(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    job = client.post(
        "/api/v1/jobs",
        json={"job_code": "PP-TEST-02", "status": "draft"},
    )
    assert job.status_code == 200
    job_id = job.json()["id"]

    mock_client = AsyncMock()
    mock_client.api_key = ""

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=mock_client,
    ):
        result = client.post(f"/api/v1/jobs/{job_id}/sync-productionplanner")
    assert result.status_code == 200
    assert result.json()["success"] is False
    assert "API key" in result.json()["message"]


def test_get_job_productionplanner_info_not_synced(client):
    job = client.post(
        "/api/v1/jobs",
        json={"job_code": "PP-TEST-03", "status": "draft"},
    )
    assert job.status_code == 200
    job_id = job.json()["id"]

    result = client.get(f"/api/v1/jobs/{job_id}/productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is False
    assert "not yet synced" in data["message"]


def test_get_job_productionplanner_info_synced(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    job = client.post(
        "/api/v1/jobs",
        json={"job_code": "PP-TEST-04", "status": "draft"},
    )
    assert job.status_code == 200
    job_id = job.json()["id"]

    mock_create_client = AsyncMock()
    mock_create_client.__aenter__ = AsyncMock(return_value=mock_create_client)
    mock_create_client.__aexit__ = AsyncMock(return_value=False)
    mock_create_client.api_key = "test-api-key"
    mock_create_client.create_project = AsyncMock(return_value={"data": {"id": "pp-info-456"}})

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=mock_create_client,
    ):
        client.post(f"/api/v1/jobs/{job_id}/sync-productionplanner")

    mock_info_client = AsyncMock()
    mock_info_client.__aenter__ = AsyncMock(return_value=mock_info_client)
    mock_info_client.__aexit__ = AsyncMock(return_value=False)
    mock_info_client.api_key = "test-api-key"
    mock_info_client.get_project = AsyncMock(return_value={"data": {"id": "pp-info-456", "name": "Test Project"}})

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=mock_info_client,
    ):
        result = client.get(f"/api/v1/jobs/{job_id}/productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is True
    assert data["productionplanner_project_id"] == "pp-info-456"
    assert "Test Project" in data["message"]


def test_get_job_productionplanner_info_disabled_integration(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    job = client.post(
        "/api/v1/jobs",
        json={"job_code": "PP-TEST-05", "status": "draft"},
    )
    assert job.status_code == 200
    job_id = job.json()["id"]

    mock_create_client = AsyncMock()
    mock_create_client.__aenter__ = AsyncMock(return_value=mock_create_client)
    mock_create_client.__aexit__ = AsyncMock(return_value=False)
    mock_create_client.api_key = "test-api-key"
    mock_create_client.create_project = AsyncMock(return_value={"data": {"id": "pp-disabled-001"}})

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=mock_create_client,
    ):
        client.post(f"/api/v1/jobs/{job_id}/sync-productionplanner")

    with mock_patch(
        "app.domain.jobs.router._get_productionplanner_client",
        return_value=None,
    ):
        result = client.get(f"/api/v1/jobs/{job_id}/productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is False
    assert "disabled" in data["message"].lower()
    assert data["productionplanner_project_id"] == "pp-disabled-001"


def test_sync_project_to_productionplanner(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    project = client.post(
        "/api/v1/projects",
        json={"name": "PP Project Test 01", "status": "active"},
    )
    assert project.status_code == 200
    project_id = project.json()["id"]
    assert project.json()["productionplanner_project_id"] is None

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.api_key = "test-api-key"
    mock_client.create_project = AsyncMock(return_value={"data": {"id": "pp-project-abc-123"}})

    with mock_patch(
        "app.domain.projects.router._get_productionplanner_client",
        return_value=mock_client,
    ):
        result = client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is True
    assert data["productionplanner_project_id"] == "pp-project-abc-123"
    assert "productionplanner_url" in data
    mock_client.create_project.assert_called_once()

    mock_client.create_project.reset_mock()
    mock_client.update_project = AsyncMock(return_value={})
    mock_client.sync_project_dates = AsyncMock(return_value=None)

    update_project = client.put(
        f"/api/v1/projects/{project_id}",
        json={"start_date": "2026-09-10", "end_date": "2026-09-12"},
    )
    assert update_project.status_code == 200

    with mock_patch(
        "app.domain.projects.router._get_productionplanner_client",
        return_value=mock_client,
    ):
        result2 = client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")
    assert result2.status_code == 200
    data2 = result2.json()
    assert data2["success"] is True
    assert data2["productionplanner_project_id"] == "pp-project-abc-123"
    mock_client.create_project.assert_not_called()
    mock_client.update_project.assert_called_once()
    mock_client.sync_project_dates.assert_called_once_with(
        "pp-project-abc-123",
        [("2026-09-10", "Project Start"), ("2026-09-12", "Project End")],
    )


def test_get_project_productionplanner_info_not_synced(client):
    project = client.post(
        "/api/v1/projects",
        json={"name": "PP Project Test 02", "status": "active"},
    )
    assert project.status_code == 200
    project_id = project.json()["id"]

    result = client.get(f"/api/v1/projects/{project_id}/productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is False
    assert "not yet synced" in data["message"]


def test_get_project_productionplanner_info_synced(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    project = client.post(
        "/api/v1/projects",
        json={"name": "PP Project Test 03", "status": "active"},
    )
    assert project.status_code == 200
    project_id = project.json()["id"]

    mock_create_client = AsyncMock()
    mock_create_client.__aenter__ = AsyncMock(return_value=mock_create_client)
    mock_create_client.__aexit__ = AsyncMock(return_value=False)
    mock_create_client.api_key = "test-api-key"
    mock_create_client.create_project = AsyncMock(return_value={"data": {"id": "pp-project-info-456"}})

    with mock_patch(
        "app.domain.projects.router._get_productionplanner_client",
        return_value=mock_create_client,
    ):
        client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")

    mock_info_client = AsyncMock()
    mock_info_client.__aenter__ = AsyncMock(return_value=mock_info_client)
    mock_info_client.__aexit__ = AsyncMock(return_value=False)
    mock_info_client.api_key = "test-api-key"
    mock_info_client.get_project = AsyncMock(return_value={"data": {"id": "pp-project-info-456", "name": "Project Test"}})

    with mock_patch(
        "app.domain.projects.router._get_productionplanner_client",
        return_value=mock_info_client,
    ):
        result = client.get(f"/api/v1/projects/{project_id}/productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is True
    assert data["productionplanner_project_id"] == "pp-project-info-456"
    assert "Project Test" in data["message"]


def test_get_project_productionplanner_info_disabled_integration(client):
    from unittest.mock import AsyncMock, patch as mock_patch

    project = client.post(
        "/api/v1/projects",
        json={"name": "PP Project Test 04", "status": "active"},
    )
    assert project.status_code == 200
    project_id = project.json()["id"]

    mock_create_client = AsyncMock()
    mock_create_client.__aenter__ = AsyncMock(return_value=mock_create_client)
    mock_create_client.__aexit__ = AsyncMock(return_value=False)
    mock_create_client.api_key = "test-api-key"
    mock_create_client.create_project = AsyncMock(return_value={"data": {"id": "pp-project-disabled-001"}})

    with mock_patch(
        "app.domain.projects.router._get_productionplanner_client",
        return_value=mock_create_client,
    ):
        client.post(f"/api/v1/projects/{project_id}/sync-productionplanner")

    with mock_patch(
        "app.domain.projects.router._get_productionplanner_client",
        return_value=None,
    ):
        result = client.get(f"/api/v1/projects/{project_id}/productionplanner")
    assert result.status_code == 200
    data = result.json()
    assert data["success"] is False
    assert "disabled" in data["message"].lower()
    assert data["productionplanner_project_id"] == "pp-project-disabled-001"


def test_twenty_config_sync_interval(client):
    """Test that Twenty CRM config handles sync_interval_minutes correctly."""
    # Create config with a valid sync interval
    resp = client.post(
        "/api/v1/integrations/twenty/config",
        json={
            "api_key": "test_key_123",
            "base_url": "https://api.twenty.com",
            "is_active": True,
            "sync_interval_minutes": 60,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["sync_interval_minutes"] == 60
    assert data["is_active"] is True

    # GET returns the stored interval
    resp = client.get("/api/v1/integrations/twenty/config")
    assert resp.status_code == 200
    assert resp.json()["sync_interval_minutes"] == 60

    # Update the interval via PUT
    resp = client.put(
        "/api/v1/integrations/twenty/config",
        json={"sync_interval_minutes": 240},
    )
    assert resp.status_code == 200
    assert resp.json()["sync_interval_minutes"] == 240

    # Status endpoint exposes next_sync_at when interval > 0
    resp = client.get("/api/v1/integrations/twenty/status")
    assert resp.status_code == 200
    status = resp.json()
    assert status["sync_interval_minutes"] == 240
    assert status["next_sync_at"] is not None

    # Disable auto-sync by setting interval to 0
    resp = client.put(
        "/api/v1/integrations/twenty/config",
        json={"sync_interval_minutes": 0},
    )
    assert resp.status_code == 200
    assert resp.json()["sync_interval_minutes"] == 0

    # With interval=0 no next_sync_at is returned
    resp = client.get("/api/v1/integrations/twenty/status")
    assert resp.status_code == 200
    status = resp.json()
    assert status["sync_interval_minutes"] == 0
    assert status["next_sync_at"] is None

    # Invalid interval should be rejected
    resp = client.put(
        "/api/v1/integrations/twenty/config",
        json={"sync_interval_minutes": 999},
    )
    assert resp.status_code == 422

    # Clean up
    client.delete("/api/v1/integrations/twenty/config")


def test_delete_product_removes_it_and_returns_404(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={"sku": "DEL-PRD-01", "name": "To Delete"},
    )
    assert created.status_code == 200
    pid = created.json()["id"]

    deleted = client.delete(f"/api/v1/inventory/products/{pid}")
    assert deleted.status_code == 204

    fetched = client.get(f"/api/v1/inventory/products/{pid}")
    assert fetched.status_code == 404


def test_delete_product_rejects_when_linked_devices(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={"sku": "DEL-PRD-02", "name": "Has Devices"},
    )
    assert created.status_code == 200
    pid = created.json()["id"]
    device = client.post(
        "/api/v1/inventory/devices",
        json={"product_id": pid, "asset_tag": "DL-001", "status": "available", "condition": "good"},
    )
    assert device.status_code == 200
    did = device.json()["id"]

    # Without the flag the delete is rejected because devices are linked.
    rejected = client.delete(f"/api/v1/inventory/products/{pid}")
    assert rejected.status_code == 409

    # With the flag the product and its devices are removed.
    ok = client.delete(f"/api/v1/inventory/products/{pid}", params={"delete_linked_devices": True})
    assert ok.status_code == 204
    assert client.get(f"/api/v1/inventory/products/{pid}").status_code == 404
    assert client.get(f"/api/v1/inventory/devices/{did}").status_code == 404


def test_delete_product_returns_404_for_missing_source(client):
    resp = client.delete("/api/v1/inventory/products/999999")
    assert resp.status_code == 404


def test_delete_device_removes_it(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={"sku": "DEL-PRD-03", "name": "Device Parent"},
    )
    assert created.status_code == 200
    pid = created.json()["id"]
    device = client.post(
        "/api/v1/inventory/devices",
        json={"product_id": pid, "asset_tag": "DD-001", "status": "available", "condition": "good"},
    )
    assert device.status_code == 200
    did = device.json()["id"]

    deleted = client.delete(f"/api/v1/inventory/devices/{did}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/inventory/devices/{did}").status_code == 404


def test_delete_device_returns_404_for_missing_source(client):
    resp = client.delete("/api/v1/inventory/devices/999999")
    assert resp.status_code == 404


def test_clone_product_copies_definition_and_specs(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "MIX-ORIG-01",
            "name": "Stagewise Mixer 32",
            "category": "audio",
            "brand": "Stagewise",
            "manufacturer": "Stagewise AB",
            "product_type": "equipment",
            "is_rental_product": True,
            "daily_rate": "450.00",
            "replace_cost": "3200.00",
            "weight_kg": "14.200",
            "power_consumption_watts": "120.00",
            "crew_skills": "audio",
            "barcode": "1234567890123",
            "external_source": "hirehop",
            "external_reference": "ext-987",
            "specs": {
                "inputs": 48,
                "outputs": 20,
                "power_inlet": "iec_c13",
                "mixer": {
                    "architecture": "digital_bus_pool",
                    "dsp_inputs": {"mono": 44, "stereo": 2},
                    "bus_pool": {"total_slots": 30, "max_mixes": 20},
                },
            },
        },
    )
    assert created.status_code == 200
    source_id = created.json()["id"]
    source_sku = created.json()["sku"]
    source_specs = created.json()["specs"]

    cloned = client.post(f"/api/v1/inventory/products/{source_id}/clone")
    assert cloned.status_code == 201
    body = cloned.json()

    # New identity, but same definition.
    assert body["id"] != source_id
    assert body["name"] == "Stagewise Mixer 32 (Copy)"
    # SKU is a fresh, normally-generated value (not derived from the source SKU).
    assert body["sku"] != source_sku
    assert body["sku"] != f"{source_sku}-copy"
    assert body["sku"].startswith("PRD-")
    assert body["brand"] == "Stagewise"
    assert body["manufacturer"] == "Stagewise AB"
    assert body["category"] == "audio"
    assert body["product_type"] == "equipment"
    assert body["is_rental_product"] is True
    assert float(body["daily_rate"]) == 450.00
    assert float(body["replace_cost"]) == 3200.00
    assert body["weight_kg"] == "14.200"
    assert body["power_consumption_watts"] == "120.00"
    assert body["crew_skills"] == "audio"

    # Specs deep-copied (equal, but independent).
    assert body["specs"] == source_specs

    # Stock reset; barcode and external linkage cleared.
    assert body["eventory_available_qty"] == 0
    assert body["barcode"] is None
    assert body["external_source"] is None
    assert body["external_reference"] is None

    # Editing the clone's specs must not mutate the source.
    mutated_specs = {**body["specs"], "outputs": 99}
    client.put(f"/api/v1/inventory/products/{body['id']}", json={"specs": mutated_specs})
    source_after = client.get(f"/api/v1/inventory/products/{source_id}")
    assert source_after.json()["specs"]["outputs"] == 20


def test_clone_product_generates_fresh_skus_and_copy_names(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={"sku": "DUP-SKU-01", "name": "Source Unit"},
    )
    assert created.status_code == 200
    source_id = created.json()["id"]
    source_sku = created.json()["sku"]

    first = client.post(f"/api/v1/inventory/products/{source_id}/clone")
    assert first.status_code == 201
    # A fresh, normally-generated SKU (independent of the source SKU).
    first_sku = first.json()["sku"]
    assert first_sku != source_sku
    assert first_sku.startswith("PRD-")
    # Name gets a "(Copy)" suffix.
    assert first.json()["name"] == "Source Unit (Copy)"

    second = client.post(f"/api/v1/inventory/products/{source_id}/clone")
    assert second.status_code == 201
    # Each clone gets its own freshly generated SKU.
    assert second.json()["sku"] != source_sku
    assert second.json()["sku"] != first_sku
    assert second.json()["sku"].startswith("PRD-")
    # The "(Copy)" name is taken, so the next clone increments to "(Copy-2)".
    assert second.json()["name"] == "Source Unit (Copy-2)"


def test_clone_product_accepts_overrides(client):
    created = client.post(
        "/api/v1/inventory/products",
        json={"sku": "OVR-01", "name": "Original"},
    )
    assert created.status_code == 200
    source_id = created.json()["id"]

    cloned = client.post(
        f"/api/v1/inventory/products/{source_id}/clone",
        json={"sku": "OVR-01-B", "name": "Custom Name"},
    )
    assert cloned.status_code == 201
    assert cloned.json()["sku"] == "OVR-01-B"
    assert cloned.json()["name"] == "Custom Name"


def test_clone_product_returns_404_for_missing_source(client):
    resp = client.post("/api/v1/inventory/products/999999/clone")
    assert resp.status_code == 404



def test_a_new_supplier_is_not_a_customer_unless_asked(client):
    def is_customer(**fields):
        response = client.post("/api/v1/companies", json={"name": "Default Type Ltd", **fields})
        assert response.status_code == 200, response.text
        return response.json()["is_customer"]

    assert is_customer() is True
    assert is_customer(is_product_supplier=True) is False
    assert is_customer(is_product_supplier=True, is_customer=True) is True
