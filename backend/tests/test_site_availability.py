"""Availability per site: a site counts the stock located at it against the jobs it supplies,
stock in transit is at neither, and a shortage says which other site has some free."""

import importlib.util
import uuid
from datetime import date
from pathlib import Path

import sqlalchemy as sa

from app.domain.inventory.availability import availability_by_site, calculate_product_availability
from app.domain.inventory.models import Device, Product, Site, StockLevel, Zone
from app.domain.jobs.models import Job, JobRequirement

DAY = date(2027, 5, 10)


def _tok() -> str:
    return uuid.uuid4().hex[:6]


class World:
    def __init__(self, client, db):
        self.client, self.db = client, db
        self.a = self._site(default=True)
        self.b = self._site()
        self.zone_a = self._zone(self.a)
        self.zone_b = self._zone(self.b)

    def _site(self, default=False):
        token = _tok()
        r = self.client.post("/api/v1/sites", json={"code": f"S-{token}", "name": f"Site {token}", "is_default": default})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    def _zone(self, site_id):
        zone = Zone(code=f"Z-{_tok()}", name="Shelf", site_id=site_id)
        self.db.add(zone)
        self.db.commit()
        return zone.id

    def product(self, **extra):
        product = Product(sku=f"P-{_tok()}", name=f"Item {_tok()}", product_type="equipment", **extra)
        self.db.add(product)
        self.db.commit()
        return product.id

    def devices(self, product_id, zone_id, count):
        for _ in range(count):
            self.db.add(Device(product_id=product_id, asset_tag=f"D-{_tok()}", location_zone_id=zone_id))
        self.db.commit()

    def job(self, product_id, quantity, site_id=None):
        job = Job(job_code=f"J-{_tok()}", start_date=DAY, end_date=DAY, status="confirmed", site_id=site_id)
        self.db.add(job)
        self.db.flush()
        self.db.add(JobRequirement(job_id=job.id, product_id=product_id, quantity_required=quantity, quantity_picked=0))
        self.db.commit()
        return job

    def avail(self, product_id, site_id=None):
        self.db.expire_all()
        return calculate_product_availability(self.db, [product_id], DAY, DAY, site_id=site_id)[0]


def test_each_site_counts_its_own_stock_against_its_own_jobs_and_the_global_figure_is_unchanged(client, db_session):
    w = World(client, db_session)
    product = w.product()
    w.devices(product, w.zone_a, 3)
    w.devices(product, w.zone_b, 2)
    w.job(product, 2, site_id=w.a)
    w.job(product, 1, site_id=w.b)

    assert w.avail(product)["available_quantity"] == 2  # global: 5 - 3
    a, b = w.avail(product, w.a), w.avail(product, w.b)
    assert (a["total_quantity"], a["max_reserved_quantity"], a["available_quantity"]) == (3, 2, 1)
    assert (b["total_quantity"], b["max_reserved_quantity"], b["available_quantity"]) == (2, 1, 1)


def test_a_job_with_no_site_draws_on_the_default_site_and_a_device_with_no_zone_is_the_default_sites(client, db_session):
    w = World(client, db_session)
    product = w.product()
    w.devices(product, None, 1)
    w.devices(product, w.zone_a, 1)
    w.devices(product, w.zone_b, 1)
    w.job(product, 1)  # no site

    assert w.avail(product, w.a)["total_quantity"] == 2 and w.avail(product, w.a)["available_quantity"] == 1
    assert w.avail(product, w.b)["total_quantity"] == 1 and w.avail(product, w.b)["available_quantity"] == 1


def test_a_sub_zone_counts_as_its_sites_and_stock_in_transit_is_at_neither(client, db_session):
    w = World(client, db_session)
    product = w.product()
    shelf = Zone(code=f"Z-{_tok()}", name="Sub", parent_id=w.zone_b)
    db_session.add(shelf)
    db_session.commit()
    w.devices(product, shelf.id, 1)
    w.devices(product, w.zone_a, 1)
    assert w.avail(product, w.b)["total_quantity"] == 1

    device = db_session.query(Device).filter_by(product_id=product, location_zone_id=w.zone_a).one()
    transfer = client.post(
        "/api/v1/transfers",
        json={"from_site_id": w.a, "to_site_id": w.b, "lines": [{"product_id": product, "quantity": 1}]},
    ).json()
    resp = client.post(f"/api/v1/transfers/{transfer['id']}/pack", json={"device_id": device.id})
    assert resp.status_code == 200
    assert (w.avail(product, w.a)["total_quantity"], w.avail(product, w.b)["total_quantity"]) == (0, 1)

    rows = {r["site_id"]: r for r in availability_by_site(db_session, [product], DAY, DAY)[product]}
    assert rows[w.b]["incoming_quantity"] == 1 and rows[w.a]["incoming_quantity"] == 0


def test_bulk_stock_is_counted_by_shelf_level_and_the_jobs_of_the_site(client, db_session):
    w = World(client, db_session)
    product = w.product(tracking_mode="bulk")
    db_session.add_all([StockLevel(product_id=product, zone_id=w.zone_a, on_hand=10), StockLevel(product_id=product, zone_id=w.zone_b, on_hand=4)])
    db_session.commit()
    w.job(product, 3, site_id=w.b)

    assert w.avail(product)["available_quantity"] == 11
    assert (w.avail(product, w.a)["total_quantity"], w.avail(product, w.a)["available_quantity"]) == (10, 10)
    assert (w.avail(product, w.b)["total_quantity"], w.avail(product, w.b)["available_quantity"]) == (4, 1)


def test_with_one_site_a_site_filter_changes_nothing(client, db_session):
    product = Product(sku=f"P-{_tok()}", name="x", product_type="equipment")
    db_session.add(product)
    db_session.commit()
    db_session.add(Device(product_id=product.id, asset_tag=f"D-{_tok()}"))  # no zone
    db_session.commit()
    token = _tok()
    only = client.post("/api/v1/sites", json={"code": f"S-{token}", "name": "Only", "is_default": True}).json()
    assert calculate_product_availability(db_session, [product.id], DAY, DAY, site_id=only["id"])[0]["total_quantity"] == 1
    assert availability_by_site(db_session, [product.id], DAY, DAY) == {}


def test_the_availability_endpoints_take_a_site_and_list_every_site(client, db_session):
    w = World(client, db_session)
    product = w.product()
    w.devices(product, w.zone_a, 2)
    w.devices(product, w.zone_b, 1)
    params = {"start_date": DAY.isoformat(), "end_date": DAY.isoformat()}

    one = client.get(f"/api/v1/inventory/products/{product}/availability", params={**params, "site_id": w.b}).json()
    assert one["total_quantity"] == 1
    many = client.get("/api/v1/inventory/products/availability", params={**params, "product_ids": product, "site_id": w.a}).json()
    assert many[0]["total_quantity"] == 2
    resp = client.get(f"/api/v1/inventory/products/{product}/availability", params={**params, "site_id": 999999})
    assert resp.status_code == 404

    sites = client.get(f"/api/v1/inventory/products/{product}/availability/sites", params=params).json()
    by_site = {row["site_id"]: row for row in sites}
    assert by_site[w.a]["available_quantity"] == 2 and by_site[w.b]["available_quantity"] == 1
    assert next(r for r in sites if r["is_default"])["site_id"] == w.a


def test_a_shortage_names_the_other_sites_that_have_some_free(client, db_session):
    w = World(client, db_session)
    product = w.product()
    w.devices(product, w.zone_a, 1)
    w.devices(product, w.zone_b, 3)
    job = w.job(product, 3, site_id=w.a)

    shortages = [s for s in client.get("/api/v1/inventory/rental-shortages").json() if s["job_id"] == job.id]
    assert len(shortages) == 1
    shortage = shortages[0]
    assert (shortage["available_quantity"], shortage["shortage_quantity"]) == (1, 2)
    assert [(h["site_id"], h["available_quantity"]) for h in shortage["other_sites"]] == [(w.b, 3)]

    # The same job supplied from the site that has the stock: no shortage.
    ok = w.job(product, 3, site_id=w.b)
    after = client.get("/api/v1/inventory/rental-shortages").json()
    assert not [s for s in after if s["job_id"] == ok.id]


def test_a_new_job_takes_its_creators_default_site_and_an_unknown_site_is_refused(client, db_session):
    w = World(client, db_session)
    explicit = client.post("/api/v1/jobs", json={"job_code": f"J-{_tok()}", "site_id": w.b})
    assert explicit.status_code == 200 and explicit.json()["site_id"] == w.b
    resp = client.post("/api/v1/jobs", json={"job_code": f"J-{_tok()}", "site_id": 999999})
    assert resp.status_code == 404
    moved = client.put(f"/api/v1/jobs/{explicit.json()['id']}", json={"site_id": w.a})
    assert moved.json()["site_id"] == w.a


def test_the_job_site_migration_adds_and_drops_the_column():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261231_0136_job_site.py"
    spec = importlib.util.spec_from_file_location("migration_0136", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0136", "0135")

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE sites (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("CREATE TABLE jobs (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO jobs VALUES (1)")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        assert conn.exec_driver_sql("SELECT site_id FROM jobs").scalar() is None
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert "site_id" not in [c["name"] for c in sa.inspect(conn).get_columns("jobs")]


def test_the_assistant_can_check_availability_for_one_site(client, db_session):
    from app.assistant.tools import _check_date_range_availability

    w = World(client, db_session)
    product = w.product()
    w.devices(product, w.zone_a, 1)
    w.devices(product, w.zone_b, 3)
    site_b = db_session.get(Site, w.b)
    args = {"item_name": f"{db_session.get(Product, product).sku}", "start_date": DAY.isoformat(), "end_date": DAY.isoformat()}

    everywhere = _check_date_range_availability(args, db_session)
    at_b = _check_date_range_availability({**args, "site": site_b.name}, db_session)
    unknown = _check_date_range_availability({**args, "site": "Nowhere"}, db_session)
    assert (everywhere["total_quantity"], at_b["total_quantity"]) == (4, 3)
    assert "error" in unknown
