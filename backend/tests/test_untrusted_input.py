"""What people, files and other systems send in must not reach further than it should."""

import hashlib
import hmac
import json
import uuid
from datetime import date
from pathlib import Path

import pytest

from app.assistant.tools import execute_tool
from app.config import settings
from app.domain.customers.models import Company
from app.domain.integrations import twenty_webhook
from app.domain.integrations.models import TwentyConfig
from app.domain.inventory.models import Product
from app.domain.jobs.models import Job, JobRequirement
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.domain.purchasing.pdf import generate_purchase_order_pdf
from app.domain.reports.models import ReportTemplate
from app.domain.reports.seed import seed_report_templates
from app.domain.storage.service import StorageService
from app.services.pdf_service import _render_jinja

NAME = 'R&D <Ljud> <img src=x onerror=alert(1)> <b> & Co'


def test_a_category_cannot_lead_to_another_folder(client, monkeypatch, tmp_path):
    root = tmp_path / "uploads"
    monkeypatch.setattr(settings, "storage_local_path", str(root))
    uploaded = client.post(
        "/api/v1/storage/files",
        files={"file": ("x.pth", b"hello")},
        data={"entity_type": "device", "entity_id": "1", "category": "../../outside"},
    )
    assert uploaded.status_code == 201, uploaded.text
    saved = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(saved) == 1 and root in saved[0].parents
    assert client.get(uploaded.json()["download_url"]).content == b"hello"


def test_ordinary_categories_keep_their_folder():
    key, _ = StorageService().make_storage_key(
        entity_type="job", category="Loan Contract", original_filename="a.PDF"
    )
    assert Path(key).parent == Path("job/loan_contract")
    assert key.endswith(".pdf")


@pytest.fixture
def twenty(db_session, monkeypatch):
    """Twenty with a webhook secret, and one company that it really has."""
    record = {"id": str(uuid.uuid4()), "name": "Real AB"}
    config = TwentyConfig(
        base_url="https://twenty.example.com", api_key="k", webhook_secret="s3cret", is_active=True
    )
    db_session.add(config)
    db_session.commit()
    seen = []

    async def get_object(self, name, record_id):
        assert (name, record_id) == ("companies", record["id"])
        return {"data": {"company": record}}

    async def handle(db, client, event_type, received):
        seen.append(received)

    monkeypatch.setattr(twenty_webhook.TwentyClient, "get_object", get_object)
    monkeypatch.setattr(twenty_webhook, "_handle_company_event", handle)
    twenty_webhook._unsigned_events.clear()
    yield record, seen
    db_session.delete(config)
    db_session.commit()


def _post_event(client, record, headers=None):
    body = json.dumps({"eventName": "company.updated", "record": record}, separators=(",", ":"))
    answer = client.post("/api/v1/integrations/twenty/webhook", content=body, headers=headers or {})
    return answer, body


def test_unsigned_event_only_says_which_record_to_read(client, twenty):
    record, seen = twenty
    answer, _ = _post_event(client, {"id": record["id"], "name": "Forged"})
    assert answer.json() == {"status": "ok"}
    assert seen == [record]

    # An id that is not one cannot steer the request to another address.
    answer, _ = _post_event(client, {"id": "../../metadata", "name": "Forged"})
    assert answer.json()["status"] == "error"
    assert len(seen) == 1


def test_a_flood_of_unsigned_events_is_stopped(client, twenty, monkeypatch):
    monkeypatch.setattr(twenty_webhook, "UNSIGNED_EVENTS_PER_MINUTE", 1)
    record, seen = twenty
    assert _post_event(client, record)[0].status_code == 200
    assert _post_event(client, record)[0].status_code == 429
    assert len(seen) == 1


def test_signed_event_is_used_as_it_is(client, twenty):
    record, seen = twenty
    changed = {**record, "name": "New name"}
    _, body = _post_event(client, changed, {"x-twenty-webhook-signature": "wrong"})
    assert seen == []
    signature = hmac.new(b"s3cret", body.encode(), hashlib.sha256).hexdigest()
    _post_event(client, changed, {"x-twenty-webhook-signature": signature})
    assert seen == [changed]


def _job_with_odd_names(db):
    code = f"R&D<{uuid.uuid4().hex[:6]}"
    company = Company(name=NAME, is_customer=True)
    product = Product(sku=f"<{uuid.uuid4().hex[:6]}&", name=NAME, category="A<b")
    db.add_all([company, product])
    db.flush()
    job = Job(
        job_code=code,
        description="<para> unclosed <b & </i>",
        company_id=company.id,
        status="confirmed",
        start_date=date(2027, 3, 1),
        end_date=date(2027, 3, 2),
    )
    db.add(job)
    db.flush()
    db.add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=2))
    db.commit()
    return job, product, company


def test_names_are_text_in_every_job_report(client, db_session):
    seed_report_templates(db_session)
    job, _, _ = _job_with_odd_names(db_session)
    templates = db_session.query(ReportTemplate).filter(ReportTemplate.data_source_type == "job").all()
    assert templates
    for template in templates:
        for kind in ("pdf", "html"):
            answer = client.post(
                "/api/v1/reports/preview",
                json={"template_id": template.id, "entity_type": "job", "entity_id": job.id, "format": kind},
            )
            assert answer.status_code == 200, (template.name, kind, answer.text[:300])
            if kind == "html":
                assert "<img" not in answer.text, template.name
            else:
                assert answer.content.startswith(b"%PDF")


def test_tags_in_a_template_stay_tags():
    notes = {"notes": "a <b>\nc", "paid": True}
    line_breaks = "{{ notes | replace('\\n', '<br/>') }}"
    assert _render_jinja(line_breaks, notes) == "a &lt;b&gt;<br/>c"
    assert _render_jinja("<i>{{ '<b>Paid</b>' if paid else notes }}</i>", notes) == "<i><b>Paid</b></i>"


def test_purchase_order_pdf_takes_any_name(db_session):
    _, product, company = _job_with_odd_names(db_session)
    po = PurchaseOrder(
        po_number=f"PO-{uuid.uuid4().hex[:6]}", supplier_company_id=company.id, status="draft", report_currency="SEK"
    )
    po.lines = [PurchaseOrderLine(product_id=product.id, name=NAME, sku=product.sku, qty=1)]
    db_session.add(po)
    db_session.commit()
    assert generate_purchase_order_pdf(db_session, po).startswith(b"%PDF")


def test_assistant_changes_reach_other_screens(client, db_session, realtime_events):
    job, product, company = _job_with_odd_names(db_session)

    def run(tool, **arguments):
        result = execute_tool(tool, arguments, db_session)
        assert "error" not in result, result
        return result, realtime_events.pop()

    added, event = run("add_item_to_job", job_code=job.job_code, item_name=product.sku, quantity=1)
    row = {"entity": "requirement", "id": added["requirement_id"], "job_id": job.id}
    assert event == ("jobs.updated", {**row, "action": "create"})
    change = {"job_code": job.job_code, "requirement_id": added["requirement_id"]}
    assert run("update_job_manifest", action="update", quantity=3, **change)[1][1] == {**row, "action": "update"}
    assert run("update_job_manifest", action="remove", **change)[1][1] == {**row, "action": "delete"}
    _, event = run("update_customer", customer_id=company.id, city="Umeå")
    assert event == ("companies.updated", {"entity": "company", "action": "update", "id": company.id})
    _, event = run("update_product_category", item_name=product.sku, category="Ljud")
    assert event == ("inventory.updated", {"entity": "product", "action": "update", "id": product.id})


def test_values_the_database_cannot_take_are_refused_with_a_reason(client, db_session):
    if db_session.get_bind().dialect.name != "postgresql":
        pytest.skip("SQLite stores any value and does not check references")
    odd = client.post("/api/v1/inventory/products", json={"sku": uuid.uuid4().hex, "name": "a\x00b"})
    assert (odd.status_code, odd.json().get("message_code")) == (422, "value_not_storable")
    feed = {"name": "x", "feed_type": "crew", "crew_member_id": 999999}
    nowhere = client.post("/api/v1/calendar/feeds", json=feed)
    assert (nowhere.status_code, nowhere.json().get("message_code")) == (422, "reference_missing")


def test_order_from_job_needs_complete_selections(client, db_session):
    job, _, _ = _job_with_odd_names(db_session)
    answer = client.post(f"/api/v1/purchasing/purchase-orders/from-job/{job.id}", json=[{}])
    assert answer.status_code == 400
    assert "requirement_id" in answer.json()["detail"]


def test_specs_of_products_that_are_not_public_need_a_sign_in(client, db_session):
    _, product, _ = _job_with_odd_names(db_session)
    paths = [f"/api/v1/{path}" for path in (
        f"stockwire/products/{product.id}/device-specs",
        f"stockwire/products/{product.id}/video-specs",
        f"public/products/{product.id}/video-specs",
    )]
    for path in paths:
        assert client.get(path).status_code == 200
        for value in ("", "Bearer nonsense"):
            assert client.get(path, headers={"Authorization": value}).status_code == 404
    product.is_public = True
    db_session.commit()
    for path in paths:
        assert client.get(path, headers={"Authorization": ""}).status_code == 200
