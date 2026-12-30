"""Bulk stock with several owners: who has what, and whose units are used when nobody says."""

import uuid
from datetime import date

import pytest
from sqlalchemy import select

from app.domain.auth.models import User
from app.domain.crew.models import CrewMember
from app.domain.inventory.models import Product, Site, StockLevel, StockMovement, Zone
from app.domain.jobs.models import Job, JobRequirement
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine
from app.domain.reports.warehouse import resolve_period, utilisation_report

API = "/api/v1"


def _tok():
    return uuid.uuid4().hex[:8]


class World:
    """A bulk product of A's, with 40 of A's units on one shelf and 20 of B's on another."""

    def __init__(self, client, db):
        self.client, self.db = client, db
        self.a, self.b, self.c = (self.crew(name) for name in ("Ann", "Bo", "Cat"))
        self.shelf_a, self.shelf_b = self.zone(), self.zone()
        self.product = self.make_product()
        self.receive(self.shelf_a, 40)
        self.receive(self.shelf_b, 20, self.b)

    def crew(self, name):
        user = User(email=f"{name}-{_tok()}@example.com", password_hash="x", full_name=name)
        self.db.add(user)
        self.db.flush()
        member = CrewMember(user_id=user.id)
        self.db.add(member)
        self.db.commit()
        return member.id

    def zone(self, **extra):
        code = f"Z-{_tok()}"
        zone = Zone(name=f"Shelf {code}", code=code, **extra)
        self.db.add(zone)
        self.db.commit()
        return zone.id

    def code_of(self, zone_id):
        return self.db.get(Zone, zone_id).code

    def make_product(self, product_type="equipment", owner="a"):
        product = Product(
            sku=f"OW-{_tok()}", name="Cable", product_type=product_type, tracking_mode="bulk",
            owner_crew_id=self.a if owner == "a" else owner, replace_cost=10,
        )
        self.db.add(product)
        self.db.commit()
        self.sku = product.sku
        return product.id

    def job(self, owner=None, required=10):
        job = Job(
            job_code=f"J-{_tok()}", start_date=date(2026, 12, 20), end_date=date(2026, 12, 21), status="confirmed",
            owner_id=self.db.get(CrewMember, owner).user_id if owner else None,
        )
        self.db.add(job)
        self.db.flush()
        self.db.add(
            JobRequirement(job_id=job.id, product_id=self.product, quantity_required=required, quantity_picked=0)
        )
        self.db.commit()
        return job

    def call(self, method, path, status=200, **json):
        response = self.client.request(method, f"{API}{path}", json=json or None)
        assert response.status_code == status, response.text
        return response.json()

    def stock_url(self, action=""):
        return f"/inventory/products/{self.product}/stock{action}"

    def receive(self, zone, quantity, owner=None):
        extra = {} if owner is None else {"owner_crew_id": owner}
        return self.call("POST", self.stock_url("/receive"), zone_id=zone, quantity=quantity, **extra)

    def scan(self, action, status=200, code=None, **extra):
        return self.call("POST", "/inventory/scan/process", status, scan_code=code or self.sku, action=action, **extra)

    def shelves(self):
        return {
            (level["zone_id"], row["owner_name"]): row["quantity"]
            for level in self.call("GET", self.stock_url())["levels"]
            for row in level["owners"]
        }

    def out(self, job):
        rows = self.call("GET", f"/inventory/jobs/{job.id}/bulk-stock")
        return {row["owner_name"]: row["quantity"] for line in rows for row in line["owners"]}


@pytest.fixture()
def world(client, db_session):
    return World(client, db_session)


# --- On the shelf -------------------------------------------------------------


def test_a_product_with_one_owner_shows_no_owners(world):
    world.product = world.make_product()
    stock = world.receive(world.shelf_a, 5)
    assert stock["levels"][0]["owners"] == []
    # The product's own owner, said out loud, is the same stock.
    assert world.receive(world.shelf_a, 5, world.a)["levels"][0]["on_hand"] == 10
    assert len(world.db.scalars(select(StockLevel).where(StockLevel.product_id == world.product)).all()) == 1
    job = world.job()
    assert world.scan("job_out", job_code=job.job_code)["owners"] == []


def test_two_owners_can_share_a_location(world):
    world.receive(world.shelf_a, 5, world.b)
    stock = world.call("GET", world.stock_url())
    assert stock["on_hand"] == 65
    assert [level["on_hand"] for level in stock["levels"]] == [45, 20]
    assert world.shelves() == {(world.shelf_a, "Ann"): 40, (world.shelf_a, "Bo"): 5, (world.shelf_b, "Bo"): 20}
    listed = [row for row in world.call("GET", "/inventory/stock-levels") if row["product_id"] == world.product]
    assert sorted(row["on_hand"] for row in listed) == [20, 45]


def test_an_unknown_owner_is_refused(world):
    refused = world.call("POST", world.stock_url("/receive"), 404, zone_id=world.shelf_a, quantity=1, owner_crew_id=999999)
    assert refused["message_code"] == "bulk_owner_not_found"


def test_a_move_needs_the_owner_when_there_are_several(world):
    world.receive(world.shelf_a, 5, world.b)
    move = {"from_zone_id": world.shelf_a, "to_zone_id": world.shelf_b, "quantity": 5}
    assert world.call("POST", world.stock_url("/move"), 400, **move)["message_code"] == "bulk_owner_required"
    world.call("POST", world.stock_url("/move"), **move, owner_crew_id=world.b)
    assert world.shelves() == {(world.shelf_a, "Ann"): 40, (world.shelf_b, "Bo"): 25}


def test_a_count_is_for_one_owner(world):
    # Everything on shelf B is Bo's, so nobody has to say so.
    world.call("POST", world.stock_url("/count"), zone_id=world.shelf_b, counted=18)
    assert world.shelves()[(world.shelf_b, "Bo")] == 18
    world.receive(world.shelf_b, 4)
    refused = world.call("POST", world.stock_url("/count"), 400, zone_id=world.shelf_b, counted=20)
    assert refused["message_code"] == "bulk_owner_required"
    world.call("POST", world.stock_url("/count"), zone_id=world.shelf_b, counted=0, owner_crew_id=0)
    assert world.shelves() == {(world.shelf_a, "Ann"): 40, (world.shelf_b, "Bo"): 18}


def test_units_can_get_another_owner(world):
    world.call(
        "POST", world.stock_url("/change-owner"), zone_id=world.shelf_a, quantity=15, to_owner_crew_id=world.c
    )
    assert world.shelves()[(world.shelf_a, "Ann")] == 25
    assert world.shelves()[(world.shelf_a, "Cat")] == 15
    rows = world.db.scalars(
        select(StockMovement).where(StockMovement.product_id == world.product, StockMovement.reason == "change_owner")
    ).all()
    assert [(row.owner_crew_id, row.quantity, row.from_zone_id, row.to_zone_id) for row in rows] == [
        (None, 15, world.shelf_a, None),
        (world.c, 15, None, world.shelf_a),
    ]
    same = world.call(
        "POST", world.stock_url("/change-owner"), 400,
        zone_id=world.shelf_b, quantity=1, from_owner_crew_id=world.b, to_owner_crew_id=world.b,
    )
    assert same["message_code"] == "bulk_owner_same"


def test_stock_follows_the_product_to_a_new_owner(world):
    world.call("PUT", f"/inventory/products/{world.product}", owner_crew_id=world.b)
    # Bo's own units and the product's are the same owner's now, also when both are taken at once.
    assert world.shelves() == {(world.shelf_a, "Bo"): 40, (world.shelf_b, "Bo"): 20}
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=50, owner_crew_id=world.b)
    assert world.out(job) == {"Bo": 50}
    world.scan("job_in", job_code=job.job_code, quantity=50)
    assert sum(world.shelves().values()) == 60


def test_deleting_an_owner_gives_the_units_to_the_product_owner(world):
    world.receive(world.shelf_a, 5, world.b)
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=3, owner_crew_id=world.b)
    deleted = world.client.delete(f"{API}/crew/members/{world.b}")
    assert deleted.status_code == 204
    stock = world.call("GET", world.stock_url())
    assert (stock["on_hand"], stock["out"]) == (62, 3)
    world.scan("job_in", job_code=job.job_code, quantity=3)
    assert world.call("GET", world.stock_url())["on_hand"] == 65


# --- Out on a job and back ----------------------------------------------------


def test_the_job_owners_units_go_first_then_the_product_owners(world):
    world.receive(world.shelf_a, 30, world.c)
    job = world.job(owner=world.b)
    asked = world.scan("job_out", job_code=job.job_code)
    assert asked["message_code"] == "bulk_quantity_required"
    assert {row["owner_name"]: row["quantity"] for row in asked["owners"]} == {"Ann": 40, "Cat": 30, "Bo": 20}
    world.scan("job_out", job_code=job.job_code, quantity=70)
    assert world.out(job) == {"Bo": 20, "Ann": 40, "Cat": 10}


def test_without_a_job_owner_the_product_owners_units_go_first(world):
    world.receive(world.shelf_b, 100, world.c)
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=40)
    assert world.out(job) == {"Ann": 40}


def test_a_chosen_owner_or_a_scanned_bin_wins(world):
    job = world.job(owner=world.a)
    world.scan("job_out", job_code=job.job_code, quantity=2, owner_crew_id=world.b)
    world.scan("job_out", code=world.code_of(world.shelf_b), job_code=job.job_code, quantity=3)
    assert world.out(job) == {"Bo": 5}
    too_many = world.scan("job_out", 409, code=world.code_of(world.shelf_b), job_code=job.job_code, quantity=30)
    assert too_many["message_code"] == "bulk_not_enough_in_zone"


def test_units_come_back_to_the_owner_and_place_they_left(world):
    job = world.job(owner=world.b)
    world.scan("job_out", job_code=job.job_code, quantity=30)
    asked = world.scan("job_in", job_code=job.job_code)
    assert {row["owner_name"]: row["quantity"] for row in asked["owners"]} == {"Bo": 20, "Ann": 10}
    world.scan("job_in", job_code=job.job_code, quantity=4, owner_crew_id=world.a)
    assert world.out(job) == {"Bo": 20, "Ann": 6}
    more = world.scan("job_in", 409, job_code=job.job_code, quantity=7, owner_crew_id=world.a)
    assert more["message_code"] == "bulk_more_than_out"
    # A scan that was made offline may not say whose they are. It is saved all the same.
    world.scan("job_in", job_code=job.job_code, quantity=26)
    assert world.out(job) == {}
    assert world.shelves() == {(world.shelf_a, "Ann"): 40, (world.shelf_b, "Bo"): 20}


def test_the_job_shows_whose_gear_went_out(world):
    job = world.job(owner=world.b)
    assert world.call("GET", f"/inventory/jobs/{job.id}/owners") == []
    world.scan("job_out", job_code=job.job_code, quantity=30)
    world.scan("job_in", job_code=job.job_code, quantity=5, owner_crew_id=world.b)
    rows = world.call("GET", f"/inventory/jobs/{job.id}/owners")
    assert [(r["owner_name"], r["went_out"], r["came_back"], r["still_out"]) for r in rows] == [
        ("Bo", 20, 5, 15),
        ("Ann", 10, 0, 10),
    ]


def test_missing_units_need_an_owner_and_are_found_as_theirs(world):
    job = world.job(owner=world.b)
    world.scan("job_out", job_code=job.job_code, quantity=30)
    url = f"/returns/jobs/{job.id}/exceptions"
    refused = world.call("POST", url, 400, kind="missing", product_id=world.product, quantity=3)
    assert refused["message_code"] == "bulk_owner_required"
    view = world.call("POST", url, kind="missing", product_id=world.product, quantity=3, owner_crew_id=world.a)
    assert {row["owner_name"]: row["quantity"] for row in view["product_lines"][0]["owners"]} == {"Bo": 20, "Ann": 7}
    row = view["exceptions"][0]
    assert (row["owner_name"], row["quantity"]) == ("Ann", 3)
    world.call("POST", f"/returns/follow-ups/{row['id']}/found", quantity=3)
    assert world.shelves()[(world.shelf_a, "Ann")] == 33


def test_closing_a_job_books_what_is_missing_on_each_owner(world):
    job = world.job(owner=world.b)
    world.scan("job_out", job_code=job.job_code, quantity=30)
    world.call("POST", f"/returns/jobs/{job.id}/close", outstanding="mark_missing")
    rows = [row for row in world.call("GET", "/returns/follow-ups") if row["job_id"] == job.id]
    assert {row["owner_name"]: row["quantity"] for row in rows} == {"Bo": 20, "Ann": 10}
    assert world.out(job) == {}


def test_consumables_are_settled_per_owner(world):
    world.product = world.make_product("consumable")
    world.receive(world.shelf_a, 10)
    world.receive(world.shelf_a, 10, world.b)
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=6, owner_crew_id=0)
    world.scan("job_out", job_code=job.job_code, quantity=4, owner_crew_id=world.b)
    url = f"/inventory/jobs/{job.id}/consumables/return"
    refused = world.call("POST", url, 400, items=[{"product_id": world.product, "returned_quantity": 5}])
    assert refused["message_code"] == "bulk_owner_required"
    result = world.call(
        "POST", url,
        items=[
            {"product_id": world.product, "returned_quantity": 5, "owner_crew_id": world.a},
            {"product_id": world.product, "returned_quantity": 1, "owner_crew_id": world.b},
        ],
    )
    assert [(line["returned_quantity"], line["consumed_quantity"]) for line in result["lines"]] == [(5, 1), (1, 3)]
    assert world.shelves() == {(world.shelf_a, "Ann"): 9, (world.shelf_a, "Bo"): 7}
    world.db.expire_all()
    assert world.db.scalar(select(JobRequirement.quantity_picked).where(JobRequirement.job_id == job.id)) == 0


def test_the_pick_list_takes_the_job_owners_units_first(world):
    job = world.job(owner=world.b, required=25)
    groups = world.call("GET", f"/warehouse/packing/jobs/{job.id}/pick-list")["groups"]
    picks = {(item["zone_id"], item["owner_name"]): item["quantity"] for group in groups for item in group["items"]}
    assert picks == {(world.shelf_b, "Bo"): 20, (world.shelf_a, "Ann"): 5}


def test_a_packing_scan_offers_and_takes_an_owner(world):
    job = world.job(owner=world.a)
    session = world.call("POST", f"/warehouse/packing/jobs/{job.id}/session")["session"]
    url = f"/warehouse/packing/sessions/{session['id']}/scans"
    asked = world.call("POST", url, scan_id=f"scan-{job.id}-1", scan_code=world.sku)
    assert {row["owner_name"] for row in asked["owners"]} == {"Ann", "Bo"}
    world.call("POST", url, scan_id=f"scan-{job.id}-1", scan_code=world.sku, quantity=2, owner_crew_id=world.b)
    assert world.out(job) == {"Bo": 2}


# --- Stocktake and transfers --------------------------------------------------


def test_a_stocktake_counts_each_owner(world):
    world.receive(world.shelf_a, 5, world.b)
    view = world.call("POST", "/stocktakes", 201, scope_zone_id=world.shelf_a)
    assert {row["owner_name"]: row["on_hand"] for row in view["expected_stock"]} == {"Ann": 40, "Bo": 5}
    assert view["bulk_products"][0]["has_owners"] is True
    url = f"/stocktakes/{view['id']}"
    count = {"product_id": world.product, "zone_id": world.shelf_a}
    assert world.call("PUT", f"{url}/quantities", 400, **count, counted=44)["message_code"] == "bulk_owner_required"
    world.call("PUT", f"{url}/quantities", **count, counted=40, owner_crew_id=0)
    world.call("PUT", f"{url}/quantities", **count, counted=4, owner_crew_id=world.b)
    view = world.call("POST", f"{url}/submit")
    assert {line["owner_name"]: line["variance"] for line in view["lines"]} == {"Ann": "match", "Bo": "quantity"}
    world.call("POST", f"{url}/apply")
    assert world.shelves() == {(world.shelf_a, "Ann"): 40, (world.shelf_a, "Bo"): 4, (world.shelf_b, "Bo"): 20}


def test_a_transfer_keeps_the_owners(world):
    sites = [
        world.call("POST", "/sites", code=f"S-{_tok()}", name=f"Site {_tok()}")["id"] for _ in range(2)
    ]
    source, target = world.zone(site_id=sites[0]), world.zone(site_id=sites[1])
    world.product = world.make_product()
    world.receive(source, 10)
    world.receive(source, 10, world.b)
    transfer = world.call(
        "POST", "/transfers", from_site_id=sites[0], to_site_id=sites[1],
        lines=[{"product_id": world.product, "quantity": 12}],
    )
    url = f"/transfers/{transfer['id']}"
    pack = {"product_id": world.product, "zone_id": source}
    assert world.call("POST", f"{url}/pack", 400, **pack, quantity=5)["message_code"] == "bulk_owner_required"
    world.call("POST", f"{url}/pack", **pack, quantity=5, owner_crew_id=0)
    packed = world.call("POST", f"{url}/pack", **pack, quantity=7, owner_crew_id=world.b)
    assert {item["owner_name"]: item["quantity"] for item in packed["items"]} == {"Ann": 5, "Bo": 7}
    world.call("POST", f"{url}/ship")
    take = {"product_id": world.product, "zone_id": target}
    assert world.call("POST", f"{url}/receive", 400, **take, quantity=6)["message_code"] == "bulk_owner_required"
    world.call("POST", f"{url}/receive", **take, quantity=6, owner_crew_id=world.b)
    world.call("POST", f"{url}/receive", **take, quantity=6)
    assert world.shelves() == {
        (source, "Ann"): 5, (source, "Bo"): 3, (target, "Ann"): 5, (target, "Bo"): 7,
    }


def test_the_product_says_who_owns_units_of_it(world):
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=20, owner_crew_id=world.b)
    listed = next(
        row for row in world.call("GET", "/inventory/products?limit=200")["items"] if row["id"] == world.product
    )
    single = world.call("GET", f"/inventory/products/{world.product}")
    for product in (listed, single):
        assert product["owner"]["id"] == world.a
        # All of Bo's are out, and still Bo's.
        assert [owner["name"] for owner in product["stock_owners"]] == ["Bo"]


def test_a_purchase_can_be_received_for_an_owner(world):
    order = PurchaseOrder(po_number=f"PO-{_tok()}", status="ordered")
    world.db.add(order)
    world.db.flush()
    line = PurchaseOrderLine(po_id=order.id, product_id=world.product, qty=5)
    world.db.add(line)
    world.db.commit()
    world.call(
        "POST", f"/purchasing/purchase-orders/{order.id}/receive",
        lines=[{
            "line_id": line.id, "received_qty": 5, "default_location_zone_id": world.shelf_b, "owner_crew_id": world.c,
        }],
    )
    assert world.shelves()[world.shelf_b, "Cat"] == 5


def test_found_units_go_back_after_the_product_got_their_owner(world):
    world.call("PUT", f"/inventory/products/{world.product}", owner_crew_id=world.b)
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=5, from_zone_id=world.shelf_b)
    view = world.call(
        "POST", f"/returns/jobs/{job.id}/exceptions", kind="missing", product_id=world.product, quantity=2
    )
    world.call("POST", f"/returns/follow-ups/{view['exceptions'][0]['id']}/found", quantity=2)
    assert world.shelves()[world.shelf_b, "Bo"] == 17


def test_the_product_owners_units_are_chosen_with_zero_after_a_change(world):
    levels = world.call("GET", world.stock_url())["levels"]
    assert [row["is_product_owner"] for level in levels for row in level["owners"]] == [True, False]
    world.call("PUT", f"/inventory/products/{world.product}", owner_crew_id=world.c)
    world.call("POST", world.stock_url("/count"), zone_id=world.shelf_a, counted=38, owner_crew_id=0)
    assert world.shelves() == {(world.shelf_a, "Cat"): 38, (world.shelf_b, "Bo"): 20}


def test_a_scanned_bin_can_be_left_for_any_shelf(world):
    job = world.job(required=30)
    code = world.code_of(world.shelf_b)
    asked = world.scan("job_out", code=code, job_code=job.job_code)
    assert asked["zone_id"] == world.shelf_b
    world.scan("job_out", 409, code=code, job_code=job.job_code, quantity=30)
    world.scan("job_out", code=code, job_code=job.job_code, quantity=30, from_zone_id=None)
    assert world.out(job) == {"Ann": 30}


def test_the_jobs_site_goes_before_the_owner(world):
    main = Site(code=_tok(), name="Main", is_default=True)
    other = Site(code=_tok(), name="Other")
    world.db.add_all([main, other])
    world.db.flush()
    world.db.get(Zone, world.shelf_a).site_id = main.id
    world.db.get(Zone, world.shelf_b).site_id = other.id
    world.db.commit()
    job = world.job(owner=world.b)
    job.site_id = main.id
    world.db.commit()
    world.scan("job_out", job_code=job.job_code, quantity=10)
    assert world.out(job) == {"Ann": 10}


def test_one_scan_is_one_trip_in_the_report(world):
    world.receive(world.shelf_a, 5, world.b)
    job = world.job()
    world.scan("job_out", job_code=job.job_code, quantity=45, from_zone_id=world.shelf_a)
    report = utilisation_report(world.db, resolve_period(None, None))
    assert [row["trips"] for row in report["products"] if row["product_id"] == world.product] == [1]
