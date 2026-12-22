"""Problems found while reviewing the 0.47.0 release, where two of its features meet."""

import uuid
from datetime import date

from app.domain.inventory import bulk_stock
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.models import Device, Product, StockLevel, Zone
from app.domain.jobs.models import Job, JobRequirement
from app.domain.warehouse.pick_list import build_pick_list

DAY = date(2027, 6, 1)
SCAN = "/api/v1/inventory/scan/process"


def _tok() -> str:
    return uuid.uuid4().hex[:6]


class World:
    """Two sites with a shelf each."""

    def __init__(self, client, db):
        self.client, self.db = client, db
        self.a = self._site(default=True)
        self.b = self._site()
        self.zone_a = self._zone(self.a)
        self.zone_b = self._zone(self.b)

    def _site(self, default=False):
        token = _tok()
        response = self.client.post(
            "/api/v1/sites", json={"code": f"S-{token}", "name": f"Site {token}", "is_default": default}
        )
        assert response.status_code == 200, response.text
        return response.json()["id"]

    def _add(self, row):
        self.db.add(row)
        self.db.commit()
        return row

    def _zone(self, site_id):
        return self._add(Zone(code=f"Z-{_tok()}", name=f"Shelf {_tok()}", site_id=site_id)).id

    def product(self, product_type="equipment", **extra):
        return self._add(Product(sku=f"P-{_tok()}", name=f"Item {_tok()}", product_type=product_type, **extra))

    def device(self, product, zone_id, **extra):
        return self._add(Device(product_id=product.id, asset_tag=f"D-{_tok()}", location_zone_id=zone_id, **extra))

    def job(self, product, quantity, site_id=None):
        job = self._add(Job(job_code=f"J-{_tok()}", start_date=DAY, end_date=DAY, status="confirmed", site_id=site_id))
        self._add(JobRequirement(job_id=job.id, product_id=product.id, quantity_required=quantity, quantity_picked=0))
        return job

    def transfer(self, *products):
        response = self.client.post(
            "/api/v1/transfers",
            json={
                "from_site_id": self.a,
                "to_site_id": self.b,
                "lines": [{"product_id": product.id, "quantity": 5} for product in products],
            },
        )
        assert response.status_code == 200, response.text
        return response.json()["id"]

    def step(self, transfer_id, action, **body):
        response = self.client.post(f"/api/v1/transfers/{transfer_id}/{action}", json=body)
        assert response.status_code == 200, response.text
        return response.json()


def test_a_site_only_counts_the_bulk_units_out_on_its_own_jobs(client, db_session):
    w = World(client, db_session)
    cable = w.product(tracking_mode="bulk")
    w._add(StockLevel(product_id=cable.id, zone_id=w.zone_a, on_hand=10))
    w._add(StockLevel(product_id=cable.id, zone_id=w.zone_b, on_hand=5))
    job = w.job(cable, 4, site_id=w.a)
    bulk_stock.send_out(db_session, cable, job, 4, from_zone_id=w.zone_a)
    db_session.commit()

    def total(site_id):
        return calculate_product_availability(db_session, [cable.id], DAY, DAY, site_id=site_id)[0]["total_quantity"]

    assert total(w.a) == 10
    assert total(w.b) == 5


def test_a_refused_move_into_a_case_at_another_site_changes_nothing(client, db_session):
    w = World(client, db_session)
    case = w.device(w.product("case"), w.zone_b)
    device = w.device(w.product(), w.zone_a)
    response = client.post(SCAN, json={"action": "move", "scan_code": device.asset_tag, "case_device_id": case.id})
    assert response.status_code == 409, response.text
    db_session.expire_all()
    assert device.case_device_id is None
    assert device.location_zone_id == w.zone_a


def test_a_pick_list_only_sends_you_to_the_site_that_supplies_the_job(client, db_session):
    w = World(client, db_session)
    lamp, cable = w.product(), w.product(tracking_mode="bulk")
    w.device(lamp, w.zone_a)
    there = w.device(lamp, w.zone_b)
    w._add(StockLevel(product_id=cable.id, zone_id=w.zone_a, on_hand=10))
    w._add(StockLevel(product_id=cable.id, zone_id=w.zone_b, on_hand=2))
    job = w.job(lamp, 2, site_id=w.b)
    w._add(JobRequirement(job_id=job.id, product_id=cable.id, quantity_required=3, quantity_picked=0))

    pick_list = build_pick_list(db_session, job)
    items = [item for group in pick_list.groups for item in group.items]
    assert {item.zone_id for item in items} == {w.zone_b}
    assert [item.device_id for item in items if item.kind == "device"] == [there.id]
    assert sorted(row.short for row in pick_list.shortages) == [1, 1]


def test_a_device_received_at_another_site_leaves_the_case_that_stayed_behind(client, db_session):
    w = World(client, db_session)
    lamp = w.product()
    case = w.device(w.product("case"), w.zone_a)
    device = w.device(lamp, w.zone_a, case_device_id=case.id)
    order = w.transfer(lamp)
    w.step(order, "pack", code=device.asset_tag)
    w.step(order, "ship")
    w.step(order, "receive", code=device.asset_tag, zone_id=w.zone_b)
    db_session.expire_all()
    assert device.case_device_id is None


def test_a_case_received_without_its_contents_no_longer_holds_them(client, db_session):
    w = World(client, db_session)
    case_product, lamp = w.product("case"), w.product()
    case = w.device(case_product, w.zone_a)
    device = w.device(lamp, w.zone_a, case_device_id=case.id)
    order = w.transfer(case_product)
    w.step(order, "pack", code=case.asset_tag)
    w.step(order, "ship")
    w.step(order, "receive", code=case.asset_tag, zone_id=w.zone_b)
    db_session.expire_all()
    assert device.case_device_id is None
    assert device.location_zone_id == w.zone_a


def test_a_case_and_its_contents_stay_together_when_both_are_transferred(client, db_session):
    w = World(client, db_session)
    case_product, lamp = w.product("case"), w.product()
    case = w.device(case_product, w.zone_a)
    device = w.device(lamp, w.zone_a, case_device_id=case.id)
    order = w.transfer(case_product, lamp)
    w.step(order, "pack", code=case.asset_tag)
    w.step(order, "pack", code=device.asset_tag)
    w.step(order, "ship")
    w.step(order, "receive", code=case.asset_tag, zone_id=w.zone_b)
    w.step(order, "receive", code=device.asset_tag, zone_id=w.zone_b)
    db_session.expire_all()
    assert device.case_device_id == case.id
