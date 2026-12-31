"""The assistant asks before it changes something, follows the role, and looks things up."""

import json
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy.exc import OperationalError

from app.assistant.llm import ToolCall
from app.assistant.tools import INTERNAL_ERROR, TOOLS, WRITE_TOOLS, execute_tool, may_use
from app.domain.auth.models import User
from app.domain.crew.models import CrewMember, JobCrewAssignment, JobCrewRequirement
from app.domain.customers.models import Company, Person
from app.domain.inventory.models import DefectReport, Device, DeviceMaintenance, Product, Site, Zone
from app.domain.jobs.models import Job, JobRequirement
from app.domain.purchasing.models import PurchaseOrder, PurchaseOrderLine

START, END = date(2027, 3, 1), date(2027, 3, 3)
DATES = {"start_date": "2027-03-01", "end_date": "2027-03-03"}


@pytest.fixture
def stock(client, db_session):
    """Two speakers of one kind in a rack and three of another, a job, and a customer."""
    site = Site(code="S", name="Malmö")
    hall = Zone(code="HALL", name="Hall")
    db_session.add_all([site, hall])
    db_session.flush()
    hall.site_id = site.id
    rack = Zone(code="RACK", name="Rack 1", parent_id=hall.id)
    small = Product(sku="K10", name="K10 speaker", category="Speakers", product_type="equipment", daily_rate=100)
    large = Product(sku="K12", name="K12 speaker", category="Speakers", product_type="equipment", daily_rate=120)
    job = Job(job_code="J-1", company_name="Acme", venue_name="Arena", start_date=START, end_date=END, status="confirmed")
    db_session.add_all([rack, small, large, job, Company(name="Acme", is_customer=True, email="a@acme.example")])
    db_session.flush()
    db_session.add_all(Device(product_id=small.id, asset_tag=f"S{n}", location_zone_id=rack.id) for n in range(2))
    db_session.add_all(Device(product_id=large.id, asset_tag=f"L{n}", location_zone_id=rack.id) for n in range(3))
    db_session.commit()


class Model:
    """Stands in for a model: each answer is a text and the tools it wants."""

    def __init__(self, *answers):
        self.answers, self.seen, self.results = list(answers), [], []
        self.tool_calls = []

    def start(self, _llm, _system, context, history, tools):
        self.seen.append({"context": context, "history": history, "tools": {t["function"]["name"] for t in tools}})
        return self

    async def answer(self):
        text, calls = self.answers.pop(0)
        self.tool_calls = [ToolCall(f"c{n}", name, args) for n, (name, args) in enumerate(calls)]
        if text:
            yield text

    def add_results(self, results):
        self.results += [json.loads(result) for _, result in results]


@pytest.fixture
def ask(as_role):
    def send(role, model, *messages):
        with patch("app.assistant.router.start_conversation", model.start):
            answer = as_role(role, "POST", "/assistant/chat", json={"messages": list(messages)})
        assert answer.status_code == 200, answer.text
        return [json.loads(line[6:]) for line in answer.text.splitlines() if line.startswith("data: {")]

    return send


HELLO = {"role": "user", "content": "Do it"}
ADD = ("add_item_to_job", {"job_code": "J-1", "item_name": "K10", "quantity": 2})


def _lines(db_session):
    db_session.expire_all()
    return db_session.query(JobRequirement).count()


def test_nothing_is_saved_before_the_user_allows_it(ask, stock, db_session):
    events = ask("admin", Model(("I'll add it.", [ADD])), HELLO)
    assert [event["type"] for event in events] == ["text", "confirm"]
    assert events[1]["subject"] == ["K10 speaker (K10)"]
    assert _lines(db_session) == 0

    asked = {"tool": ADD[0], "args": ADD[1]}
    model = Model(("Added", []))
    events = ask("admin", model, HELLO, {"role": "assistant", "content": "I'll add it.", "tool_calls": [asked | {"approved": True}]})
    assert [event["type"] for event in events] == ["tool_result", "text"]
    assert events[0]["result"]["success"] is True
    assert _lines(db_session) == 1
    # The model goes on from the result, not from its own text.
    *_, asked_for, result = model.seen[0]["history"]
    assert asked_for["content"] == "I'll add it."
    assert result["role"] == "tool"


def test_a_no_and_a_missing_answer_save_nothing(ask, stock, db_session):
    for answer in ({"approved": False}, {}):
        change = {"tool": ADD[0], "args": ADD[1], **answer}
        ask("admin", Model(("Fine", [])), HELLO, {"role": "assistant", "content": "", "tool_calls": [change]})
    assert _lines(db_session) == 0


def test_an_earlier_yes_is_not_used_again(ask, stock, db_session):
    done = {"tool": ADD[0], "args": ADD[1], "approved": True, "result": {"success": True}}
    ask("admin", Model(("Fine", [])), HELLO, {"role": "assistant", "content": "Added", "tool_calls": [done]}, HELLO)
    ask("admin", Model(("Fine", [])), HELLO, {"role": "assistant", "content": "Added", "tool_calls": [done]})
    assert _lines(db_session) == 0


def test_a_change_that_cannot_be_made_is_not_asked_about(ask, stock):
    model = Model(("", [("add_item_to_job", {"job_code": "J-1", "item_name": "Nothing", "quantity": 1})]), ("Not found", []))
    events = ask("admin", model, HELLO)
    assert "confirm" not in [event["type"] for event in events]
    assert "Product not found" in model.results[0]["error"]


def test_an_unexpected_error_is_logged_and_not_shown(ask, stock, caplog):
    call = ("list_customers", {})
    failure = OperationalError("SELECT secret_column FROM companies", {"email": "a@acme.example"}, Exception("db.internal"))
    model = Model(("", [call]), ("Sorry", []))
    with patch("app.assistant.tools._list_customers", side_effect=failure):
        events = ask("viewer", model, HELLO)
    assert model.results == [{"error": INTERNAL_ERROR}]
    shown = json.dumps(events)
    assert not any(text in shown for text in ("secret_column", "acme.example", "db.internal"))
    assert "secret_column" in caplog.text


@pytest.mark.parametrize("role", ["viewer", "warehouse"])
def test_other_roles_cannot_change_and_see_no_prices(ask, stock, db_session, role):
    model = Model(("", [("get_rental_rates", {"item_name": "K10"}), ADD]), ("Done", []))
    events = ask(role, model, HELLO)
    assert "100" not in json.dumps(events)
    assert "may not see prices" in model.seen[0]["context"]
    assert "add_item_to_job" not in model.seen[0]["tools"]
    assert "get_payback_report" not in model.seen[0]["tools"]
    assert ("flag_damaged_device" in model.seen[0]["tools"]) == (role == "warehouse")
    # Also when the app says that it was allowed.
    change = {"tool": ADD[0], "args": ADD[1], "approved": True}
    ask(role, Model(("", [])), HELLO, {"role": "assistant", "content": "", "tool_calls": [change]})
    assert _lines(db_session) == 0


def test_a_manager_sees_prices(ask, stock):
    events = ask("manager", Model(("", [("get_rental_rates", {"item_name": "K10"})]), ("Done", [])), HELLO)
    assert events[1]["result"]["daily_rate"] == 100


def test_each_change_needs_a_role():
    assert WRITE_TOOLS <= {tool["function"]["name"] for tool in TOOLS}
    assert not any(may_use("viewer", name) or may_use(None, name) for name in WRITE_TOOLS)


def test_create_job(stock, db_session):
    user = User(email="m@example.com", password_hash="x", full_name="M", role="manager")
    db_session.add(user)
    db_session.commit()
    args = {**DATES, "customer": "acme", "description": "Gala", "items": [{"item_name": "K10", "quantity": 3}]}
    made = execute_tool("create_job", args, db_session, user)
    assert made["success"] is True, made
    assert made["short"] == [{"item": "K10 speaker", "needed": 3, "available": 2}]
    job = db_session.query(Job).filter_by(job_code=made["job_code"]).one()
    assert (job.status, job.company_name, job.owner_id, job.description) == ("draft", "Acme", user.id, "Gala")
    assert [(line.product.sku, line.quantity_required) for line in job.requirements] == [("K10", 3)]


@pytest.mark.parametrize(
    "wrong",
    [
        {"items": [{"item_name": "K10", "quantity": 1}, {"item_name": "Nothing", "quantity": 1}]},
        {"items": [{"item_name": "K10", "quantity": 0}]},
        {"items": ["K10"]},
        {"customer": "Nobody"},
        {"start_date": "2027-03-09"},
        {"end_date": "soon"},
    ],
)
def test_a_mistake_leaves_no_half_job(stock, db_session, wrong):
    assert "error" in execute_tool("create_job", {**DATES, **wrong}, db_session)
    assert db_session.query(Job).count() == 1


def test_suggest_replacements(stock, db_session):
    found = execute_tool("suggest_replacements", {"item_name": "K10", "quantity": 3, **DATES}, db_session)
    assert found["available"] == 2
    assert [(row["sku"], row["available"], row["enough"]) for row in found["replacements"]] == [("K12", 3, True)]


@pytest.mark.parametrize(
    ("args", "found"),
    [
        ({"query": "acme"}, 1),
        ({"query": "arena"}, 1),
        ({"query": "100%"}, 0),
        ({"from_date": "2027-03-03"}, 1),
        ({"from_date": "2027-03-04"}, 0),
        ({"to_date": "2027-03-01"}, 1),
        ({"to_date": "2027-02-28"}, 0),
    ],
)
def test_find_jobs(stock, db_session, args, found):
    assert execute_tool("list_jobs", args, db_session)["count"] == found


def test_find_a_device(stock, db_session):
    one = execute_tool("find_device", {"query": "s0"}, db_session)["devices"][0]
    assert (one["zone"], one["site"], one["status"]) == ("Hall > Rack 1", "Malmö", "available")
    # What is in a case is where the case is.
    case, inside = (db_session.query(Device).filter_by(asset_tag=tag).one() for tag in ("L0", "S1"))
    inside.case_device_id, inside.location_zone_id = case.id, None
    db_session.commit()
    inside = execute_tool("find_device", {"query": "S1"}, db_session)["devices"][0]
    assert (inside["case"], inside["zone"]) == ("L0", "Hall > Rack 1")
    assert execute_tool("find_device", {"query": "K12"}, db_session)["count"] == 3
    assert "error" in execute_tool("find_device", {"query": "Nothing"}, db_session)


def test_defects_and_maintenance(stock, db_session):
    device = db_session.query(Device).filter_by(asset_tag="S0").one()
    today = date.today()
    db_session.add_all([
        DefectReport(device_id=device.id, title="Broken cone", status="open"),
        DefectReport(device_id=device.id, title="Old", status="closed"),
        DeviceMaintenance(device_id=device.id, scheduled_date=today, status="scheduled"),
        DeviceMaintenance(device_id=device.id, scheduled_date=today + timedelta(days=9), status="scheduled"),
        DeviceMaintenance(device_id=device.id, scheduled_date=today, status="completed"),
    ])
    db_session.commit()
    assert [row["title"] for row in execute_tool("list_defects", {}, db_session)["defects"]] == ["Broken cone"]
    assert execute_tool("list_defects", {"include_solved": True, "query": "k10"}, db_session)["count"] == 2
    assert execute_tool("list_maintenance", {}, db_session)["count"] == 2
    assert execute_tool("list_maintenance", {"until_date": today.isoformat()}, db_session)["count"] == 1


def test_packing_orders_and_crew(stock, db_session):
    job = db_session.query(Job).one()
    small = db_session.query(Product).filter_by(sku="K10").one()
    person = Person(first_name="Kim", last_name="Berg")
    db_session.add_all([JobRequirement(job_id=job.id, product_id=small.id, quantity_required=3, quantity_picked=1), person])
    order = PurchaseOrder(po_number="PO-1", supplier_name="Shop", status="partial", total_base=500)
    order.lines = [PurchaseOrderLine(name="Cable", qty=5, received_qty=2)]
    db_session.add_all([order, PurchaseOrder(po_number="PO-2", supplier_name="Shop", status="received")])
    db_session.flush()
    member = CrewMember(person_id=person.id)
    need = JobCrewRequirement(job_id=job.id, custom_role_name="Rigger", quantity=2)
    db_session.add_all([member, need])
    db_session.flush()
    db_session.add(JobCrewAssignment(job_crew_requirement_id=need.id, crew_member_id=member.id))
    db_session.commit()

    packing = execute_tool("get_packing_status", {"job_code": "J-1"}, db_session)
    assert (packing["units_needed"], packing["units_packed"]) == (3, 1)
    assert packing["still_to_pack"] == [{"item": "K10 speaker", "left": 2, "needed": 3}]

    assert execute_tool("list_purchase_orders", {"query": "shop"}, db_session)["count"] == 2
    waiting = execute_tool("list_purchase_orders", {"waiting_only": True}, db_session)["purchase_orders"]
    assert waiting[0]["not_received"] == [{"item": "Cable", "left": 3, "ordered": 5}]

    for args in ({"job_code": "J-1"}, {"person": "kim"}, {"from_date": "2027-03-01", "to_date": "2027-03-01"}):
        crew = execute_tool("list_crew", args, db_session)["crew"]
        assert [(row["role"], row["people_needed"], row["people"][0]["name"]) for row in crew] == [("Rigger", 2, "Kim Berg")]
    assert execute_tool("list_crew", {"from_date": "2027-04-01"}, db_session)["count"] == 0


@pytest.mark.parametrize("report", ["utilisation", "idle", "shrinkage", "maintenance"])
def test_warehouse_reports(stock, db_session, report):
    result = execute_tool("get_warehouse_report", {"report": report}, db_session)
    assert "error" not in result
    json.dumps(result, default=str)
    assert "error" not in execute_tool("get_payback_report", {}, db_session)


def test_viewers_get_reports_without_amounts(ask, stock):
    model = Model(("", [("get_warehouse_report", {"report": "shrinkage"})]), ("Done", []))
    totals = ask("viewer", model, HELLO)[1]["result"]["totals"]
    assert totals["lost"] == 0
    assert totals["lost_value"] is None


def test_the_question_shows_the_customer_that_was_found(ask, stock, db_session):
    events = ask("admin", Model(("", [("create_job", {**DATES, "customer": "acm"})])), HELLO)
    assert events[0]["args"]["customer"] == "Acme"
    model = Model(("", [("create_job", {**DATES, "customer": "Nobody"})]), ("Who?", []))
    assert "confirm" not in [event["type"] for event in ask("admin", model, HELLO)]
