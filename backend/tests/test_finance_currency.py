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


def _create(client, **values):
    response = client.post("/api/v1/finance/transactions", json={"status": "completed", **values})
    assert response.status_code == 200, response.text
    return response.json()


def _listed(client):
    return client.get("/api/v1/finance/transactions").json()


def _new_rates(client, **rates):
    response = client.put("/api/v1/settings/fx-rates", json={"base": "SEK", "rates": rates})
    assert response.status_code == 200, response.text


def _original(tx):
    if tx["original_amount"] is None:
        return (tx["original_amount"], tx["original_currency"], tx["exchange_rate"])
    return (Decimal(tx["original_amount"]), tx["original_currency"], Decimal(tx["exchange_rate"]))


NOTHING = (None, None, None)


def test_a_transaction_is_converted_once_when_it_is_added(client, world, settings):
    settings()
    created = _create(client, amount=100, currency="EUR")
    assert (Decimal(created["amount"]), created["currency"]) == (1100, "SEK")
    assert _original(created) == (100, "EUR", 11)
    assert _original(_create(client, amount=100, currency="SEK")) == NOTHING

    _new_rates(client, EUR=12)
    assert [Decimal(tx["amount"]) for tx in _listed(client)] == [100, 1100]
    summary = _summary(client)
    assert Decimal(summary["completed_amount"]) == 1200
    assert summary["rates_updated_at"] is None


def test_a_transaction_without_a_rate_waits_for_one_and_then_stays(client, world, settings):
    settings()
    waiting = _create(client, amount=50, currency="NOK")
    assert (Decimal(waiting["amount"]), waiting["currency"]) == (50, "NOK")

    _new_rates(client, NOK=2)
    _new_rates(client, NOK=3)
    [saved] = _listed(client)
    assert (Decimal(saved["amount"]), saved["currency"]) == (100, "SEK")
    assert _original(saved) == (50, "NOK", 2)


def test_changing_a_transaction(client, world, settings):
    settings()
    created = _create(client, amount=100, currency="EUR")
    url = f"/api/v1/finance/transactions/{created['id']}"
    _new_rates(client, EUR=12, USD=10)

    # What the dialog sends when only the status was changed.
    same = client.put(url, json={"amount": 1100, "currency": "SEK", "status": "pending"}).json()
    assert (Decimal(same["amount"]), _original(same)) == (1100, (100, "EUR", 11))

    by_hand = client.put(url, json={"amount": 1000, "currency": "SEK"}).json()
    assert (Decimal(by_hand["amount"]), _original(by_hand)) == (1000, NOTHING)

    again = client.put(url, json={"amount": 7, "currency": "USD"}).json()
    assert (Decimal(again["amount"]), again["currency"], _original(again)) == (70, "SEK", (7, "USD", 10))


def test_changing_the_default_currency_and_back_loses_nothing(client, db_session, world, settings):
    settings()
    _create(client, amount=100, currency="EUR")
    _create(client, amount=110, currency="SEK")
    before = _listed(client)

    _setting(db_session, "company.profile", {"currency": "EUR"})
    _new_rates(client, EUR=12)
    summary = _summary(client)
    assert (summary["currency"], Decimal(summary["completed_amount"])) == ("EUR", Decimal("100.84"))

    _setting(db_session, "company.profile", {"currency": "SEK"})
    _new_rates(client, EUR=12)
    assert _listed(client) == before


def test_an_edit_from_before_the_conversion_keeps_it(client, world, settings):
    settings()
    waiting = _create(client, amount=50, currency="NOK")
    _new_rates(client, NOK=2)
    _new_rates(client, NOK=3)
    url = f"/api/v1/finance/transactions/{waiting['id']}"
    saved = client.put(url, json={"amount": 50, "currency": "NOK", "status": "pending"}).json()
    assert (Decimal(saved["amount"]), saved["currency"], saved["status"]) == (100, "SEK", "pending")
    assert _original(saved) == (50, "NOK", 2)


def test_an_amount_too_large_to_convert_is_left_as_it_is(client, world, settings):
    settings()
    assert _create(client, amount=9999999999, currency="EUR")["currency"] == "EUR"


def test_old_rates_are_not_used_when_new_ones_are_due(client, db_session, world, settings, monkeypatch):
    settings()
    _transaction(world, 100, "EUR", awaiting_rate=True)
    saved = db_session.scalar(select(AppSetting).where(AppSetting.key == "fx_rates"))
    saved.updated_at = datetime.now(UTC) - timedelta(days=60)
    db_session.commit()
    monkeypatch.setattr(fx_sync, "fetch_fx_rates", lambda base: {"base": "SEK", "rates": {"EUR": 12.0}})
    fx_sync.run_fx_refresh_if_due()
    [converted] = _listed(client)
    assert (Decimal(converted["amount"]), _original(converted)) == (1200, (100, "EUR", 12))


def test_the_daily_job_converts_older_transactions(client, world, settings, monkeypatch):
    monkeypatch.setenv("FX_AUTO_SYNC", "false")
    settings()
    _transaction(world, 100, "EUR", awaiting_rate=True)
    fx_sync.run_fx_refresh_if_due()
    [saved] = _listed(client)
    assert (Decimal(saved["amount"]), _original(saved)) == (1100, (100, "EUR", 11))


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

    # The price is filled in when there is a rate, and then stays the same.
    _new_rates(client, NOK=2, EUR=99, USD=99)
    _new_rates(client, NOK=3, EUR=99, USD=99)
    shown = next(d for d in client.get("/api/v1/inventory/devices", params={"product_id": product.id}).json()["items"] if d["id"] == device.id)
    assert Decimal(shown["purchase_price"]) == (price or 200)
    assert Decimal(shown["purchase_price_original"]) == 100
    assert shown["purchase_price_original_currency"] == (currency or "USD")

    changed = client.put(f"/api/v1/inventory/devices/{device.id}", json={"purchase_price": 5}).json()
    assert (changed["purchase_price"], changed["purchase_price_original"]) == ("5.00", None)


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
