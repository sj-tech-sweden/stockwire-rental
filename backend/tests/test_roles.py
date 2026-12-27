"""What the warehouse and viewer roles may do, and that neither sees money."""

import asyncio
import re
from types import SimpleNamespace
import typing
from decimal import Decimal

import pytest
from pydantic import BaseModel

from app.assistant import mcp_server
from app.assistant.mcp_oauth import StockwireTokenVerifier, get_mcp_claims
from app.domain.auth.deps import get_current_user, require_admin, require_editor, require_warehouse
from app.domain.auth.finance_access import (
    MONEY_FIELDS,
    REPORT_MONEY_FIELDS,
    redact,
    require_finance,
)
from app.domain.auth.models import User
from app.domain.auth.security import create_access_token, hash_password
from app.domain.customers.models import Company
from app.domain.inventory.models import Device, Product, VendorProduct, Zone
from app.domain.jobs.models import Job
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.domain.reports.models import ReportTemplate
from app.domain.reports.seed import seed_report_templates
from app.domain.storage.models import AssetFile
from app.main import app
from app.services.pdf_service import PDFService, _render_jinja

HIDDEN = ("viewer", "warehouse")


@pytest.fixture()
def as_role(client, db_session):
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)

    def call(role, method, path, **kwargs):
        user = db_session.query(User).filter_by(email=f"{role}@example.com").first()
        if user is None:
            user = User(
                email=f"{role}@example.com",
                password_hash=hash_password("long-enough"),
                full_name=role,
                role=role,
                is_active=True,
                is_admin=role == "admin",
            )
            db_session.add(user)
            db_session.commit()
        token = create_access_token(user.id, user.email, role)
        return client.request(
            method, f"/api/v1{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs
        )

    return call


@pytest.fixture()
def gear(db_session):
    product = Product(
        sku="R-1",
        name="Speaker",
        rental_price=Decimal("111.00"),
        daily_rate=Decimal("222.00"),
        replace_cost=Decimal("333.00"),
    )
    job = Job(job_code="R-J1", status="confirmed", sales_price=Decimal("4444.00"))
    db_session.add_all([product, job])
    db_session.flush()
    device = Device(product_id=product.id, asset_tag="R-A1", purchase_price=Decimal("555.00"))
    db_session.add(device)
    db_session.commit()
    return product, device, job


@pytest.mark.parametrize("role", HIDDEN)
def test_money_pages_are_refused(as_role, gear, role):
    for path in (
        "/finance/summary",
        "/finance/transactions",
        "/finance/job-insights",
        "/finance/bootstrap",
        "/quotes/settings",
        "/reports/warehouse/payback",
        "/purchasing/purchase-orders/1/pdf",
    ):
        assert as_role(role, "GET", path).status_code == 403, path
    assert as_role("manager", "GET", "/finance/summary").status_code == 200


def test_amounts_are_blank_for_other_roles(as_role, gear):
    product, device, job = gear
    paths = {
        f"/inventory/products/{product.id}": {"rental_price": "111.00", "daily_rate": "222.00"},
        f"/inventory/devices/{device.id}": {"purchase_price": "555.00"},
        f"/jobs/{job.id}": {"sales_price": "4444.00"},
    }
    for path, amounts in paths.items():
        seen = as_role("manager", "GET", path).json()
        assert {key: seen[key] for key in amounts} == amounts
        for role in HIDDEN:
            response = as_role(role, "GET", path)
            assert response.status_code == 200
            assert int(response.headers["content-length"]) == len(response.content)
            hidden = response.json()
            assert {key: hidden[key] for key in amounts} == dict.fromkeys(amounts)
            assert hidden["id"] == seen["id"]
    page = as_role("viewer", "GET", "/inventory/products").json()
    assert page["total"] == 1 and page["items"][0]["name"] == "Speaker"
    assert page["items"][0]["daily_rate"] is None


def test_amounts_named_value_are_blank_too(as_role, gear, db_session):
    _, device, _ = gear
    zone = Zone(code="R-Z", name="Shelf", zone_type="shelf")
    db_session.add(zone)
    db_session.flush()
    device.location_zone_id = zone.id
    db_session.commit()
    for path in ("/stocktakes/suggestions", "/reports/warehouse/idle?months=1"):
        assert as_role("manager", "GET", path).status_code == 200
        text = as_role("viewer", "GET", path).text
        assert '"value":null' in text, path
        assert "555" not in text, path


def test_old_prices_are_not_in_the_change_history(as_role, gear):
    product, _, _ = gear
    edit = {"daily_rate": 987654.32, "name": "Loudspeaker"}
    assert (
        as_role("manager", "PUT", f"/inventory/products/{product.id}", json=edit).status_code == 200
    )
    path = f"/history/entries?entity_type=product&entity_id={product.id}"
    assert "987654.32" in as_role("manager", "GET", path).text
    entries = as_role("viewer", "GET", path)
    # The whole amounts: a short number can turn up in a timestamp.
    assert "987654.32" not in entries.text and "222.0" not in entries.text
    assert "Loudspeaker" in entries.text


def test_reports_leave_amounts_out(as_role, gear, db_session):
    _, _, job = gear
    seed_report_templates(db_session)
    service = PDFService(db_session, hide_finances=True)
    for template in db_session.query(ReportTemplate).all():
        source = template.data_source_type or "job"
        html = service.generate_html(template.id, source, job.id)[0].decode()
        assert "4444" not in html, template.name
        assert service.generate_pdf(template.id, source, job.id)
    template = db_session.query(ReportTemplate).filter_by(name="Job Summary Card").one()
    path = f"/reports/templates/{template.id}/preview?entity_type=job&entity_id={job.id}"
    assert "4444" in as_role("manager", "GET", path).text
    assert "4444" not in as_role("viewer", "GET", path).text


def test_files_about_money_are_hidden(as_role, gear, db_session):
    def add(entity_type, category):
        row = AssetFile(
            entity_type=entity_type,
            entity_id=1,
            category=category,
            original_filename=f"{category}.pdf",
            stored_filename="x.pdf",
            size_bytes=1,
            storage_key=f"x/{entity_type}/{category}.pdf",
        )
        db_session.add(row)
        db_session.commit()
        return row.id

    quote, report, rider = add("job", "quote"), add("report", "job"), add("job", "document")
    typed = [add("job", category) for category in ("supplier invoices", "faktura", "inköpsorder")]
    listed = {row["id"] for row in as_role("viewer", "GET", "/storage/files").json()}
    assert listed == {rider}
    for file_id in (quote, report, *typed):
        assert as_role("viewer", "GET", f"/storage/files/{file_id}").status_code == 404
        assert as_role("warehouse", "GET", f"/storage/files/{file_id}/download").status_code == 404
        assert as_role("manager", "GET", f"/storage/files/{file_id}").status_code == 200


def test_warehouse_role_scans_but_does_not_manage(as_role, gear):
    product, device, job = gear
    scan = {"scan_code": "R-A1", "action": "lookup"}
    result = as_role("warehouse", "POST", "/inventory/scan/process", json=scan)
    assert result.status_code == 200, result.text
    # The time of day can hold the same digits, so leave it out
    text = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "", result.text)
    assert "222" not in text and "555" not in text
    assert as_role("viewer", "POST", "/inventory/scan/process", json=scan).status_code == 403
    assert (
        as_role("warehouse", "POST", f"/warehouse/packing/jobs/{job.id}/session").status_code == 200
    )

    for method, path, body in (
        ("PUT", f"/inventory/products/{product.id}", {"daily_rate": 1}),
        ("DELETE", f"/inventory/products/{product.id}", None),
        ("PUT", f"/inventory/devices/{device.id}", {"purchase_price": 1}),
        ("DELETE", f"/inventory/devices/{device.id}", None),
        ("PUT", f"/jobs/{job.id}", {"status": "cancelled"}),
        ("POST", f"/returns/jobs/{job.id}/close", {"status": "cancelled"}),
        ("DELETE", f"/jobs/{job.id}", None),
        ("POST", f"/quotes/jobs/{job.id}/generate", None),
        ("POST", "/stocktakes/1/apply", None),
        ("POST", "/returns/follow-ups/1/write-off", {"notes": "x"}),
        ("POST", "/returns/exceptions/1/charge-back", {}),
        ("GET", "/auth/api-keys", None),
        ("POST", "/history/flush-pending", {"edits": []}),
    ):
        assert as_role("warehouse", method, path, json=body).status_code == 403, (method, path)


def _routes(routes):
    for route in routes:
        if hasattr(route, "dependant"):
            yield route
        elif hasattr(route, "original_router"):
            yield from _routes(route.original_router.routes)


def _guards(dependant) -> set:
    found = {dependant.call}
    for child in dependant.dependencies:
        found |= _guards(child)
    return found


def test_warehouse_endpoints():
    """Every endpoint opened to the warehouse role. Add to this list on purpose, not by accident."""
    opened = {
        f"{method} {route.path}"
        for route in _routes(app.routes)
        if require_warehouse in _guards(route.dependant)
        for method in getattr(route, "methods", None) or ()
    }
    assert opened == {
        "POST /inventory/scan/process",
        "POST /inventory/products/{product_id}/stock/receive",
        "POST /inventory/products/{product_id}/stock/count",
        "POST /inventory/products/{product_id}/stock/move",
        "POST /inventory/jobs/{job_id}/consumables/return",
        "POST /inventory/defect-reports",
        "POST /inventory/defect-reports/{report_id}/comments",
        "POST /transfers",
        "PUT /transfers/{transfer_id}",
        "POST /transfers/{transfer_id}/pack",
        "POST /transfers/{transfer_id}/ship",
        "POST /transfers/{transfer_id}/receive",
        "POST /warehouse/packing/jobs/{job_id}/pick-list/light",
        "POST /stocktakes",
        "POST /stocktakes/{session_id}/scan",
        "PUT /stocktakes/{session_id}/devices",
        "DELETE /stocktakes/{session_id}/devices/{device_id}",
        "PUT /stocktakes/{session_id}/quantities",
        "POST /stocktakes/{session_id}/submit",
        "POST /stocktakes/{session_id}/reopen",
        "POST /returns/jobs/{job_id}/exceptions",
        "POST /returns/jobs/{job_id}/close",
        "POST /returns/follow-ups/{exception_id}/found",
        "POST /returns/devices/{device_id}/release-quarantine",
        "POST /purchasing/purchase-orders/{po_id}/receive",
        "POST /warehouse-leds/highlight",
        "POST /warehouse-leds/locate/{device_id}",
        "POST /warehouse-leds/return/{zone_id}",
        "POST /warehouse-leds/highlight-job/{job_id}",
        "POST /warehouse-leds/clear",
        "POST /warehouse-leds/identify",
        "PUT /settings/label-templates/{template_id}",
        "DELETE /settings/label-templates/{template_id}",
        "POST /warehouse/packing/jobs/{job_id}/session",
        "POST /warehouse/packing/sessions/{session_id}/scans",
        "POST /warehouse/packing/sessions/{session_id}/close",
    }


MONEY_NAME = re.compile(r"price|cost|charge|amount|revenue|_value$|rate$|profit|invoice|total_base", re.I)
NOT_MONEY = {
    "interval_value",  # maintenance interval
    # A return charge without its amount
    "chargeable",
    "charge_status",
    "charge_currency",
    "charge_transaction_id",
    "price_margin_percent",  # an integration setting, not an amount
}


def _model_fields(annotation, seen):
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if annotation not in seen:
            seen.add(annotation)
            for name, field in annotation.model_fields.items():
                yield name
                yield from _model_fields(field.annotation, seen)
    for part in typing.get_args(annotation):
        yield from _model_fields(part, seen)


def test_every_price_field_is_covered():
    missing = {}
    for route in _routes(app.routes):
        guards = _guards(route.dependant)
        if get_current_user not in guards or guards & {
            require_admin,
            require_editor,
            require_finance,
        }:
            continue
        for name in _model_fields(getattr(route, "response_model", None), set()):
            if MONEY_NAME.search(name) and name not in MONEY_FIELDS | NOT_MONEY:
                missing.setdefault(name, route.path)
    assert not missing, f"Add to MONEY_FIELDS in finance_access.py, or to NOT_MONEY here: {missing}"


def test_redact():
    data = {
        "cost": 5,
        "items": [{"unit_cost": 1, "qty": 2}],
        "changes": {"cost": {"before": 1, "after": 2}},
    }
    assert redact(data) == {"cost": None, "items": [{"unit_cost": None, "qty": 2}], "changes": {}}
    assert redact({"value": 3}) == {"value": 3}
    assert redact({"value": 3}, REPORT_MONEY_FIELDS) == {"value": None}


def test_quote_markup_stays_out_of_the_change_history(as_role):
    changed = as_role("admin", "PUT", "/quotes/settings", json={"default_markup_pct": 47.5})
    assert changed.status_code == 200, changed.text
    path = "/history/entries?entity_type=quote_settings&entity_id=1"
    assert "47.5" in as_role("manager", "GET", path).text
    assert "47.5" not in as_role("viewer", "GET", path).text


def test_warehouse_can_edit_a_label_template_shared_with_the_role(as_role):
    body = {"name": "Case", "entity_type": "case", "canvas": {}, "elements": []}
    for roles, expected in ((["admin", "warehouse"], 200), (["admin"], 403)):
        made = as_role(
            "admin", "POST", "/settings/label-templates", json=body | {"edit_roles": roles}
        )
        assert made.status_code in (200, 201), made.text
        path = f"/settings/label-templates/{made.json()['id']}"
        saved = as_role("warehouse", "PUT", path, json=body | {"edit_roles": roles})
        assert saved.status_code == expected, saved.text


def test_mcp_shows_amounts_only_to_a_trusted_or_finance_caller(monkeypatch):
    monkeypatch.setattr(mcp_server.db_session, "SessionLocal", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(mcp_server, "execute_tool", lambda *_: {"daily_rate": 222})
    spec = {"name": "get_rental_rates", "parameters": None}
    assert "222" in mcp_server._build_handler(spec, trusted=True)()
    assert "222" not in mcp_server._build_handler(spec)()
    monkeypatch.setattr(mcp_server, "get_mcp_claims", lambda: {"role": "manager"})
    assert "222" in mcp_server._build_handler(spec)()


def test_prices_cannot_be_read_some_other_way(as_role, db_session):
    order = {"job_ids": [], "include_restock": False}
    for role in ("viewer", "warehouse"):
        preview = as_role(role, "POST", "/purchasing/purchase-orders/preview", json=order)
        assert preview.status_code == 403
    supplier = Company(name="Supplier")
    db_session.add(supplier)
    db_session.flush()
    for name, cost in (("A", 10), ("B", 30), ("C", 20)):
        db_session.add(VendorProduct(vendor_id=supplier.id, name=name, unit_cost=cost))
    db_session.commit()
    path = "/vendor-products?sort_by=unit_cost"
    names = {r: [row["name"] for row in as_role(r, "GET", path).json()] for r in ("manager", "viewer")}
    assert names == {"manager": ["A", "C", "B"], "viewer": ["A", "B", "C"]}


def test_mcp_uses_the_role_the_user_has_now(as_role, db_session):
    as_role("manager", "GET", "/auth/me")
    user = db_session.query(User).filter_by(email="manager@example.com").one()
    token = create_access_token(user.id, user.email, "manager")
    user.role = "viewer"
    db_session.commit()

    async def role():
        await StockwireTokenVerifier().verify_token(token)
        return get_mcp_claims()["role"]

    assert asyncio.run(role()) == "viewer"


def test_hidden_amounts_do_not_break_a_report_template():
    price = "Price: {{ '%.2f'|format(job.sales_price) }}"
    shown = {"job": {"sales_price": 12.5, "code": "J1"}}
    hidden = {"job": {"sales_price": None, "code": "J1"}, "_hide_amounts": True}
    assert _render_jinja(price, shown) == "Price: 12.50"
    assert _render_jinja(price, hidden) == "—"
    assert _render_jinja("{{ job.code }}: {{ job.sales_price }}", hidden) == "J1: —"


def test_receiving_refuses_an_asset_tag_that_is_in_use(as_role, gear, db_session):
    product, _, _ = gear
    order = PurchaseOrder(po_number="PO-1", status="ordered")
    line = PurchaseOrderLine(product_id=product.id, name="Speaker", qty=2, unit_cost=5)
    order.lines.append(line)
    db_session.add(order)
    db_session.commit()

    def receive(*tags):
        units = [{"asset_tag": tag, "serial_number": f"S-{tag}", "condition": "good"} for tag in tags]
        body = {"lines": [{"line_id": line.id, "received_qty": len(tags), "devices": units}]}
        path = f"/purchasing/purchase-orders/{order.id}/receive"
        return as_role("warehouse", "POST", path, json=body)

    assert receive("NEW-1", "R-A1").status_code == 400
    assert receive("NEW-1", "NEW-1").status_code == 400
    assert receive("NEW-1", "NEW-2").status_code == 200
    db_session.expire_all()
    assert db_session.query(Device).filter_by(asset_tag="NEW-2").one().serial_number == "S-NEW-2"


@pytest.mark.parametrize(("role", "status"), [("manager", 200), ("warehouse", 403), ("viewer", 403)])
def test_managers_can_fill_in_custom_fields_but_not_define_them(as_role, db_session, role, status):
    company = Company(name="Acme")
    db_session.add(company)
    db_session.commit()
    definitions = "/custom-fields/definitions"
    field = {"entity_type": "customer", "key": "segment", "label": "Segment"}
    field_id = as_role("admin", "post", definitions, json=field).json()["id"]
    assert as_role(role, "post", definitions, json={**field, "key": "x"}).status_code == 403

    url = f"/custom-fields/values/customer/{company.id}"
    values = {"values": [{"field_definition_id": field_id, "value": "Theatre"}]}
    assert as_role(role, "put", url, json=values).status_code == status
    saved = as_role(role, "get", url).json()["values"][0]["value"]
    assert saved == ("Theatre" if status == 200 else None)
