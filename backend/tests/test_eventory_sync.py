"""The Eventory product sync and the API reads behind it (characterization of the moved code)."""

import json
from urllib.error import HTTPError

import pytest
from fastapi import HTTPException

from app.domain.customers.models import Company
from app.domain.integrations.eventory import client as eventory_client
from app.domain.integrations.eventory import sync as eventory_sync
from app.domain.inventory.models import Product, ProductSupplier
from app.domain.settings.models import AppSetting
from app.domain.settings.router import INTEGRATIONS_KEY

INSTANCE = {
    "id": "evs",
    "name": "Sync Eventory",
    "enabled": True,
    "api_url": "https://api.eventory.example",
    "api_key": "",
    "username": "",
    "password": "",
    "token_endpoint": "",
    "supplier_name": "Sync Supplier AB",
    "price_margin_percent": 0,
    "sync_interval_minutes": 0,
}


def _configure(db, **overrides):
    value = json.dumps({"eventory_instances": [{**INSTANCE, **overrides}]})
    setting = db.query(AppSetting).filter_by(key=INTEGRATIONS_KEY).first()
    if setting is None:
        db.add(AppSetting(key=INTEGRATIONS_KEY, value_json=value))
    else:
        setting.value_json = value
    db.commit()


def _stored_instance(db):
    db.expire_all()
    setting = db.query(AppSetting).filter_by(key=INTEGRATIONS_KEY).one()
    return json.loads(setting.value_json)["eventory_instances"][0]


@pytest.fixture(autouse=True)
def _no_dns(monkeypatch):
    """The router's URL check resolves the hostname; the tests use a made-up one."""
    monkeypatch.setattr("app.domain.settings.router._validate_integration_url", lambda *args, **kwargs: None)


@pytest.fixture
def events(monkeypatch):
    emitted = []
    monkeypatch.setattr(eventory_sync, "emit_realtime_event", lambda topic, payload=None, **kw: emitted.append((topic, payload)))
    return emitted


def _products(*items):
    return lambda config, on_progress=None: list(items)


# -- run_sync ----------------------------------------------------------------


def test_a_first_sync_imports_products_with_a_supplier_margin_and_packlists(db_session, monkeypatch, events):
    _configure(db_session, price_margin_percent=10)
    packlists = [{"pack_list_id": "pl-1", "quantity": 2, "out": 0, "source": "active"}]
    monkeypatch.setattr(
        eventory_sync,
        "fetch_products",
        _products(
            {"id": "r1", "name": "LED par", "category": "Lights", "price": 100.0, "quantity_available": 7, "packlists": packlists},
            {"id": "", "name": "No id", "price": 1},
            {"id": "r3", "name": "", "price": 1},
        ),
    )

    result = eventory_sync.run_sync(db_session, "evs")

    assert (result.imported, result.updated, result.skipped, result.total) == (1, 0, 2, 3)
    product = db_session.query(Product).filter_by(external_reference="evs:r1").one()
    assert product.sku == "EVT-EVS-r1"
    assert product.is_rental_product is True and product.external_source == "eventory"
    assert float(product.rental_price) == 100.0
    assert float(product.daily_rate) == 110.0  # the 10 % margin
    assert product.eventory_available_qty == 7
    assert json.loads(product.eventory_packlists_json) == packlists
    supplier = db_session.query(Company).filter_by(name="Sync Supplier AB").one()
    assert supplier.is_rental_supplier is True
    link = db_session.query(ProductSupplier).filter_by(product_id=product.id).one()
    assert link.supplier_id == supplier.id and link.is_primary is True


def test_the_sync_records_its_status_and_announces_it(db_session, monkeypatch, events):
    _configure(db_session)
    monkeypatch.setattr(eventory_sync, "fetch_products", _products({"id": "r-status", "name": "Par", "price": 5}))

    eventory_sync.run_sync(db_session, "evs")

    stored = _stored_instance(db_session)
    assert stored["last_sync_imported"] == 1 and stored["last_sync_total"] == 1
    assert stored["sync_running"] is False and stored["sync_progress_percent"] == 100
    assert stored["sync_message"] == "Sync complete: 1 imported, 0 updated, 0 skipped"
    topics = [topic for topic, _ in events]
    assert "inventory.updated" in topics and "settings.updated" in topics
    inventory = next(payload for topic, payload in events if topic == "inventory.updated")
    assert inventory["action"] == "eventory_sync" and inventory["imported"] == 1


def test_a_second_sync_updates_by_reference_and_keeps_the_rate_without_a_margin(db_session, monkeypatch, events):
    _configure(db_session)
    monkeypatch.setattr(eventory_sync, "fetch_products", _products({"id": "r2", "name": "Wash", "price": 50.0}))
    eventory_sync.run_sync(db_session, "evs")
    product = db_session.query(Product).filter_by(external_reference="evs:r2").one()
    product.daily_rate = 999  # a rate someone set by hand
    db_session.commit()

    monkeypatch.setattr(eventory_sync, "fetch_products", _products({"id": "r2", "name": "Wash 2", "price": 60.0}))
    result = eventory_sync.run_sync(db_session, "evs")

    assert (result.imported, result.updated) == (0, 1)
    db_session.refresh(product)
    assert product.name == "Wash 2" and float(product.rental_price) == 60.0
    assert float(product.daily_rate) == 999.0  # untouched: no margin configured
    assert db_session.query(ProductSupplier).filter_by(product_id=product.id).count() == 1


def test_a_product_already_known_by_sku_is_adopted_instead_of_duplicated(db_session, monkeypatch, events):
    _configure(db_session)
    db_session.add(Product(sku="EVT-EVS-r9", name="Old name", product_type="equipment"))
    db_session.commit()
    monkeypatch.setattr(eventory_sync, "fetch_products", _products({"id": "r9", "name": "Adopted", "price": 3}))

    result = eventory_sync.run_sync(db_session, "evs")

    assert (result.imported, result.updated) == (0, 1)
    row = db_session.query(Product).filter_by(sku="EVT-EVS-r9").one()
    assert row.external_reference == "evs:r9" and row.name == "Adopted" and row.product_type == "rental"


def test_the_background_run_reports_a_failure_and_releases_the_instance(db_session, monkeypatch):
    _configure(db_session)

    def boom(config, on_progress=None):
        raise RuntimeError("Eventory is down")

    monkeypatch.setattr(eventory_sync, "fetch_products", boom)
    eventory_sync.EVENTORY_SYNC_RUNNING.add("evs")

    eventory_sync.run_sync_in_background("evs")

    stored = _stored_instance(db_session)
    assert stored["sync_running"] is False
    assert stored["sync_message"] == "Sync failed: Eventory is down"
    assert "evs" not in eventory_sync.EVENTORY_SYNC_RUNNING


# -- get_instance_config ------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "instance", "status"),
    [
        ({}, "nope", 404),
        ({"enabled": False}, "evs", 409),
        ({"api_key": "k", "api_url": "http://api.eventory.example"}, "evs", 400),
        ({"sync_interval_minutes": 7}, "evs", 400),
    ],
)
def test_the_instance_config_is_validated(db_session, overrides, instance, status):
    _configure(db_session, **overrides)
    with pytest.raises(HTTPException) as caught:
        eventory_sync.get_instance_config(db_session, instance)
    assert caught.value.status_code == status


def test_an_instance_is_found_by_its_id_or_its_name(db_session):
    _configure(db_session)
    assert eventory_sync.get_instance_config(db_session, "evs")["supplier_name"] == "Sync Supplier AB"
    assert eventory_sync.get_instance_config(db_session, "Sync Eventory")["id"] == "evs"


# -- the API reads ------------------------------------------------------------


class _Response:
    def __init__(self, body, status=200):
        self._body = json.dumps(body).encode()
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._body


def _api(routes):
    """A fake opener: ``routes`` maps a path to a body, an int (HTTP error status) or an exception."""

    def opener(req, timeout, **kwargs):
        path = req.full_url.split("api.eventory.example", 1)[1]
        answer = routes[path]
        if isinstance(answer, int):
            raise HTTPError(req.full_url, answer, "err", {}, None)
        if isinstance(answer, Exception):
            raise answer
        return _Response(answer)

    return opener


def test_products_are_read_from_a_nested_inventory_with_their_details(monkeypatch):
    tree = [
        {"name": "Lights", "children": [
            {"name": "Moving", "children": [{"id": "m1", "name": "Spot", "stock": 4}]},
            {"id": "l1", "name": "Par"},
        ]},
        {"id": "", "name": "No id"},
    ]
    monkeypatch.setattr(
        eventory_client,
        "_open",
        _api({
            "/inventory-rentals": tree,
            "/rentals/m1": {"rental": {"description": "Moving head", "dailyRate": "120"}, "available": 2},
            "/rentals/l1": 404,
        }),
    )
    progress = []

    rows = eventory_client.fetch_products(
        {"api_url": "https://api.eventory.example", "api_key": "k"},
        on_progress=lambda current, total, message: progress.append((current, total)),
    )

    by_id = {row["id"]: row for row in rows}
    assert by_id["m1"]["category"] == "Lights > Moving"
    assert by_id["m1"]["price"] == 120.0 and by_id["m1"]["description"] == "Moving head"
    assert by_id["m1"]["quantity_available"] == 4  # the larger of the detail's 2 and the list's 4
    assert by_id["l1"]["category"] == "Lights"
    # a failed detail is not fatal, and its price is unknown rather than zero
    assert by_id["l1"]["price"] is None and by_id["l1"]["detail_failed"] is True
    assert progress[0] == (0, 2) and progress[-1] == (2, 2)


def test_a_missing_inventory_endpoint_falls_back_to_the_legacy_product_list(monkeypatch):
    monkeypatch.setattr(
        eventory_client,
        "_open",
        _api({
            "/inventory-rentals": 404,
            "/api/v1/products": 404,
            "/api/products": {"data": [{"id": 5, "name": "Old par", "price": "9.5", "qty": 3}, {"name": "x"}]},
        }),
    )

    rows = eventory_client.fetch_products({"api_url": "https://api.eventory.example"})

    assert rows == [
        {"id": "5", "name": "Old par", "description": None, "category": None, "price": 9.5, "quantity_available": 3}
    ]


def test_the_inventory_read_reports_a_bad_answer_as_a_502(monkeypatch):
    monkeypatch.setattr(eventory_client, "_open", _api({"/inventory-rentals": {"not": "a list"}}))
    with pytest.raises(HTTPException) as caught:
        eventory_client.fetch_products({"api_url": "https://api.eventory.example"})
    assert caught.value.status_code == 502

    monkeypatch.setattr(eventory_client, "_open", _api({"/inventory-rentals": 500}))
    with pytest.raises(HTTPException) as caught:
        eventory_client.fetch_products({"api_url": "https://api.eventory.example"})
    assert caught.value.status_code == 502 and "500" in caught.value.detail


def test_every_legacy_endpoint_failing_is_a_502(monkeypatch):
    monkeypatch.setattr(
        eventory_client, "_open", _api({"/api/v1/products": 404, "/api/products": 404, "/products": 404})
    )
    with pytest.raises(HTTPException) as caught:
        eventory_client.fetch_products_legacy("https://api.eventory.example", {})
    assert caught.value.status_code == 502


def test_packlists_are_read_from_both_shapes_and_both_sources():
    payload = {
        "activePackLists": [{"packListId": "a1", "packListName": "Main", "jobId": "j", "quantity": "3", "out": 1}],
        "archivedPackLists": [{"pack_list_id": "z9", "quantity": -4, "out": 0}],
        "data": {"activePackLists": [{"packListId": "a2", "quantity": 1}, {"quantity": 5}, "junk"]},
    }

    rows = eventory_client.parse_packlists(payload)

    assert [(r["pack_list_id"], r["source"], r["quantity"], r["out"]) for r in rows] == [
        ("a1", "active", 3, 1),
        ("z9", "archived", 0, 0),  # a negative quantity is clamped
        ("a2", "active", 1, 0),
    ]
    assert rows[0]["pack_list_name"] == "Main" and rows[0]["job_id"] == "j"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"rental": {"a": 1}, "x": 2}, {"a": 1}),
        ({"data": {"rental": {"b": 1}}}, {"b": 1}),
        ({"data": {"c": 1}}, {"c": 1}),
        ({"item": {"d": 1}}, {"d": 1}),
        ({"e": 1}, {"e": 1}),
    ],
)
def test_the_rental_payload_is_found_in_each_wrapping(data, expected):
    assert eventory_client.resolve_rental_payload(data) == expected


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"available": "5"}, 5),
        ({"quantity_available": 2.9}, 2),
        ({"stock": {"level": 8}}, 8),
        ({"inventory": {"qty": "6"}}, 6),
        ({"available": -3}, 0),
        ({"available": "abc", "qty": 4}, 4),
        ({}, 0),
        ("not a dict", 0),
    ],
)
def test_available_quantity_is_read_from_the_known_field_names(row, expected):
    assert eventory_client._parse_available_quantity(row) == expected


def test_daily_rate_prefers_the_first_readable_field_and_never_goes_negative():
    assert eventory_client._parse_daily_rate({"price": "9", "dailyRate": "12.5"}) == 12.5
    assert eventory_client._parse_daily_rate({"dailyRate": "n/a", "pricePerDay": 7}) == 7.0
    assert eventory_client._parse_daily_rate({"price": -5}) == 0.0
    assert eventory_client._parse_daily_rate({}) == 0.0


def test_the_margin_is_added_and_rounded_to_cents():
    assert eventory_client.apply_margin_price(100.0, 10) == 110.0
    assert eventory_client.apply_margin_price(33.33, 15) == 38.33


def test_an_unsupported_legacy_shape_is_a_502():
    for body in ({"nothing": []}, "text", 5):
        with pytest.raises(HTTPException) as caught:
            eventory_client._parse_legacy_products_response(body)
        assert caught.value.status_code == 502


def test_a_failed_background_sync_after_a_broken_transaction_is_still_recorded_and_announced(
    db_session, monkeypatch, events
):
    _configure(db_session)

    def break_the_session(db, instance_id):
        # Leave the run's own session in a failed state, as a failed commit would.
        db.add(Company(name=None))  # violates NOT NULL
        db.flush()

    monkeypatch.setattr(eventory_sync, "run_sync", break_the_session)
    eventory_sync.EVENTORY_SYNC_RUNNING.add("evs")

    eventory_sync.run_sync_in_background("evs")

    stored = _stored_instance(db_session)
    assert stored["sync_running"] is False and stored["sync_message"].startswith("Sync failed:")
    assert ("settings.updated", {"entity": "integration", "action": "eventory_sync_status", "instance_id": "evs", "running": False}) in events
    assert "evs" not in eventory_sync.EVENTORY_SYNC_RUNNING


def test_the_start_endpoint_releases_the_instance_when_the_first_status_write_fails(client, db_session, monkeypatch):
    _configure(db_session)

    def fail(*args, **kwargs):
        raise RuntimeError("database is locked")

    monkeypatch.setattr("app.domain.settings.router.set_runtime_status", fail)
    with pytest.raises(RuntimeError):
        client.post("/api/v1/settings/integrations/eventory/evs/sync")

    assert "evs" not in eventory_sync.EVENTORY_SYNC_RUNNING


# -- issues found while moving the code ---------------------------------------


def test_a_rental_whose_details_could_not_be_read_keeps_its_last_known_values(db_session, monkeypatch, events):
    _configure(db_session, price_margin_percent=10)
    packlists = [{"pack_list_id": "pl-9", "quantity": 1, "out": 0, "source": "active"}]
    monkeypatch.setattr(
        eventory_sync,
        "fetch_products",
        _products({"id": "r-keep", "name": "Keep", "price": 100.0, "quantity_available": 5, "packlists": packlists}),
    )
    eventory_sync.run_sync(db_session, "evs")
    product = db_session.query(Product).filter_by(external_reference="evs:r-keep").one()
    daily = float(product.daily_rate)

    monkeypatch.setattr(
        eventory_sync,
        "fetch_products",
        _products(
            {"id": "r-keep", "name": "Keep renamed", "price": None, "quantity_available": None, "packlists": None, "detail_failed": True},
            {"id": "r-new", "name": "New", "price": None, "quantity_available": None, "packlists": None, "detail_failed": True},
        ),
    )
    result = eventory_sync.run_sync(db_session, "evs")

    db_session.refresh(product)
    assert product.name == "Keep renamed"  # what the list does say is still applied
    assert float(product.rental_price) == 100.0 and float(product.daily_rate) == daily
    assert product.eventory_available_qty == 5 and json.loads(product.eventory_packlists_json) == packlists
    assert (result.imported, result.updated) == (1, 1)  # a new rental is still imported, with nothing known yet
    assert "2 rental details could not be read" in result.message


def test_a_failed_detail_request_is_reported_as_unknown_not_empty(monkeypatch):
    monkeypatch.setattr(eventory_client, "_open", _api({"/rentals/x": 500}))
    assert eventory_client.fetch_rental_detail("https://api.eventory.example", {}, "x") is None


def test_a_sync_started_by_the_instance_name_uses_the_stored_id_everywhere(client, db_session, monkeypatch, events):
    _configure(db_session)
    started = []
    monkeypatch.setattr(eventory_sync, "run_sync_in_background", lambda instance_id: started.append(instance_id))
    monkeypatch.setattr("app.domain.settings.router.run_sync_in_background", lambda instance_id: started.append(instance_id))

    response = client.post("/api/v1/settings/integrations/eventory/sync-eventory/sync")

    assert response.status_code == 200 and response.json()["started"] is True
    assert started == ["evs"]
    assert _stored_instance(db_session)["sync_running"] is True  # written on the stored id, not the alias
    eventory_sync.EVENTORY_SYNC_RUNNING.discard("evs")

    monkeypatch.setattr(eventory_sync, "fetch_products", _products({"id": "r-alias", "name": "Alias", "price": 1}))
    eventory_sync.run_sync(db_session, "sync-eventory")
    assert db_session.query(Product).filter_by(external_reference="evs:r-alias").count() == 1
    assert _stored_instance(db_session)["sync_running"] is False


def test_a_status_write_does_not_overwrite_a_settings_change_made_since_the_session_loaded_it(db_session):
    _configure(db_session)
    held = db_session.query(AppSetting).filter_by(key=INTEGRATIONS_KEY).one()  # this session now holds the row
    # another request saves the settings while this session still holds the old copy
    other = db_session.get_bind()
    with other.begin() as conn:
        from sqlalchemy import text

        conn.execute(
            text("UPDATE app_settings SET value_json = :v WHERE key = :k"),
            {"v": json.dumps({"eventory_instances": [{**INSTANCE, "supplier_name": "Changed AB"}]}), "k": INTEGRATIONS_KEY},
        )

    eventory_sync.update_instance_fields(db_session, "evs", {"sync_message": "two"})

    stored = _stored_instance(db_session)
    assert stored["supplier_name"] == "Changed AB" and stored["sync_message"] == "two"
    assert held is not None


def test_the_stagewire_customer_search_lists_customer_companies(client, db_session):
    setting = db_session.query(AppSetting).filter_by(key=INTEGRATIONS_KEY).first()
    value = json.dumps({"stagewire_instances": [{"id": "sw", "name": "Stagewire", "enabled": True, "api_url": "https://sw.example"}]})
    if setting is None:
        db_session.add(AppSetting(key=INTEGRATIONS_KEY, value_json=value))
    else:
        setting.value_json = value
    db_session.add_all(
        [
            Company(name="Zebra Stagewire Customer", is_customer=True, email="z@example.com"),
            Company(name="Zebra Stagewire Supplier", is_customer=False, is_product_supplier=True),
        ]
    )
    db_session.commit()

    response = client.get("/api/v1/settings/integrations/stagewire/sw/customers", params={"q": "zebra stagewire"})

    assert response.status_code == 200
    names = [row["name"] for row in response.json()["customers"]]
    assert names == ["Zebra Stagewire Customer"]
