"""The finance totals are in the company's default currency."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.domain.finance.models import FinancialTransaction
from app.domain.inventory.models import Device
from app.domain.purchasing import fx_sync
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.domain.purchasing.service import convert
from app.domain.settings.models import AppSetting
from test_release_047_review import World

RATES = {"base": "SEK", "rates": {"EUR": 11.0, "USD": 10.0}}


@pytest.fixture()
def world(client, db_session):
    db_session.query(FinancialTransaction).delete()
    db_session.commit()
    return World(client, db_session)


def _setting(db, key, value):
    db.query(AppSetting).filter_by(key=key).delete()
    if value is not None:
        db.add(AppSetting(key=key, value_json=json.dumps(value)))
    db.commit()


@pytest.fixture()
def settings(db_session):
    keys = ("company.profile", "fx_rates")
    before = {key: db_session.scalar(select(AppSetting.value_json).where(AppSetting.key == key)) for key in keys}

    def save(currency="SEK", rates=RATES):
        _setting(db_session, "company.profile", {"currency": currency})
        _setting(db_session, "fx_rates", rates)

    yield save
    db_session.rollback()
    for key, value in before.items():
        _setting(db_session, key, None if value is None else json.loads(value))


def _transaction(world, amount, currency, status="completed", **values):
    return world._add(FinancialTransaction(amount=amount, currency=currency, status=status, **values))


def _summary(client):
    response = client.get("/api/v1/finance/summary")
    assert response.status_code == 200, response.text
    return response.json()


def test_totals_are_converted_to_the_default_currency(client, world, settings):
    settings()
    yesterday = datetime.now(UTC) - timedelta(days=2)
    _transaction(world, 100, "SEK")
    _transaction(world, 100, "EUR")
    _transaction(world, 10, "USD", transaction_type="refund")
    _transaction(world, 5, "EUR", status="pending", transaction_date=yesterday, due_date=yesterday)

    summary = _summary(client)
    assert summary["currency"] == "SEK"
    assert Decimal(summary["completed_amount"]) == Decimal("1100.00")
    assert Decimal(summary["pending_amount"]) == Decimal(summary["overdue_amount"]) == Decimal("55.00")
    assert summary["missing_rates"] == []
    assert summary["rates_updated_at"]


def test_the_default_currency_can_be_another_than_the_base_of_the_rates(client, world, settings):
    settings(currency="EUR")
    _transaction(world, 110, "SEK")
    _transaction(world, 11, "USD")
    _transaction(world, 1, "EUR")

    summary = _summary(client)
    assert summary["currency"] == "EUR"
    assert Decimal(summary["completed_amount"]) == Decimal("21.00")


@pytest.mark.parametrize("rates", [None, RATES, {"base": "SEK", "rates": {"NOK": 0}}])
def test_a_missing_rate_leaves_the_amount_out_and_is_named(client, world, settings, rates):
    settings(rates=rates)
    job = world.job(world.product(), 1)
    _transaction(world, 100, "SEK", job_id=job.id)
    _transaction(world, 999, "NOK", job_id=job.id)
    _transaction(world, 999, "PLN", status="cancelled", job_id=job.id)

    summary = _summary(client)
    assert Decimal(summary["completed_amount"]) == Decimal("100.00")
    assert summary["completed_count"] == 2
    assert summary["missing_rates"] == ["NOK"]
    assert summary["rates_updated_at"] is None

    insights = client.get("/api/v1/finance/job-insights").json()
    assert Decimal(insights["collected_total"]) == Decimal("100.00")
    assert insights["missing_rates"] == ["NOK"]


def test_job_totals_are_converted_and_a_refund_is_counted_once(client, world, settings):
    settings()
    job = world.job(world.product(), 1)
    _transaction(world, 200, "EUR", job_id=job.id)
    _transaction(world, 100, "EUR", status="refunded", job_id=job.id)
    _transaction(world, 1100, "SEK", transaction_type="refund", job_id=job.id)

    insights = client.get("/api/v1/finance/job-insights").json()
    assert insights["currency"] == "SEK"
    assert Decimal(insights["collected_total"]) == Decimal("2200.00")
    assert Decimal(_summary(client)["completed_amount"]) == Decimal("2200.00")


def test_a_refunded_payment_that_is_in_no_total_needs_no_rate(client, world, settings):
    settings()
    job = world.job(world.product(), 1)
    _transaction(world, 100, "NOK", status="refunded", job_id=job.id)
    _transaction(world, 100, "EUR", status="refunded")
    summary = _summary(client)
    assert (summary["missing_rates"], summary["rates_updated_at"]) == ([], None)


def test_a_default_currency_that_is_no_currency_is_not_saved_on_a_transaction(client, world, settings):
    settings(currency="EURO")
    created = client.post("/api/v1/finance/transactions", json={"amount": 10})
    assert created.status_code == 422
    assert client.get("/api/v1/finance/transactions").json() == []


def test_a_transaction_without_a_currency_gets_the_default_one(client, world, settings):
    settings(currency="EUR")
    created = client.post("/api/v1/finance/transactions", json={"amount": 10})
    assert created.status_code == 200, created.text
    assert created.json()["currency"] == "EUR"


@pytest.mark.parametrize(("currency", "price"), [("EUR", Decimal("1100.00")), ("NOK", None), (None, Decimal("1000.00"))])
def test_a_received_device_gets_its_price_in_the_default_currency(client, db_session, world, settings, currency, price):
    settings()
    product = world.product()
    order = world._add(PurchaseOrder(po_number=f"PO-CUR-{currency}", status="ordered", report_currency="USD"))
    line = world._add(
        PurchaseOrderLine(po_id=order.id, product_id=product.id, name="Lamp", qty=1, unit_cost=100, currency=currency)
    )
    response = client.post(
        f"/api/v1/purchasing/purchase-orders/{order.id}/receive",
        json={"lines": [{"line_id": line.id, "received_qty": 1}]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["missing_rates"] == ([] if price else [currency])
    device = db_session.scalar(select(Device).where(Device.product_id == product.id))
    assert device.purchase_price == price


@pytest.mark.parametrize("rate", [0, -1, "x", None, float("nan")])
def test_a_rate_that_is_no_rate_counts_as_missing(rate):
    assert convert(5, "EUR", {"base": "SEK", "rates": {"EUR": rate}}, "SEK") == (None, True)
    assert convert(5, "SEK", {"base": "SEK", "rates": {"EUR": rate}}, "EUR") == (None, True)


def test_unchanged_rates_still_count_as_refreshed(db_session, settings, monkeypatch):
    settings()
    monkeypatch.setattr(fx_sync, "fetch_fx_rates", lambda base: json.loads(json.dumps(RATES)))
    events = []
    monkeypatch.setattr(fx_sync, "emit_realtime_event", lambda topic, payload: events.append((topic, payload["entity"])))
    saved = db_session.scalar(select(AppSetting).where(AppSetting.key == "fx_rates"))
    saved.updated_at = datetime.now(UTC) - timedelta(days=2)
    db_session.commit()
    assert fx_sync.fx_refresh_due(db_session) is True

    fx_sync.refresh_fx_rates(db_session)
    db_session.expire_all()
    assert fx_sync.fx_refresh_due(db_session) is False
    assert events == [("settings.updated", "fx_rates")]
