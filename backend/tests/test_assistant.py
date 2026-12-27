"""Tests for the AI Assistant endpoints."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from app.assistant.router import _get_llm_settings


# ── Tool tests ──────────────────────────────────────────────────────────────


def _make_product(name="Test Product", sku="SKU-001", category="Audio", product_type="equipment", daily_rate=100.0, replace_cost=500.0):
    p = MagicMock()
    p.name = name
    p.sku = sku
    p.category = category
    p.product_type = product_type
    p.daily_rate = daily_rate
    p.replace_cost = replace_cost
    p.total_devices = 5
    p.in_store_devices = 3
    p.on_site_devices = 1
    p.damaged_devices = 1
    p.is_rental_product = False
    p.eventory_available_qty = 10
    return p


def test_product_tool_handler():
    from app.assistant.tools import execute_tool

    product = _make_product(name="Pelican 1510", sku="1510")
    mock_db = MagicMock()
    mock_db.scalar.side_effect = [5, 3, 1, 1]
    with patch("app.assistant.tools._find_product", return_value=product):
        result = execute_tool("check_inventory_stock", {"item_name": "1510"}, mock_db)
        assert result["sku"] == "1510"
        assert result["name"] == "Pelican 1510"
        assert result["available"] == 3


def test_product_not_found():
    from app.assistant.tools import execute_tool

    mock_db = MagicMock()
    with patch("app.assistant.tools._find_product", return_value=None):
        result = execute_tool("check_inventory_stock", {"item_name": "nonexistent"}, mock_db)
        assert "error" in result


def test_rates_tool():
    from app.assistant.tools import execute_tool

    product = _make_product(daily_rate=150.0, replace_cost=800.0)
    mock_db = MagicMock()
    with patch("app.assistant.tools._find_product", return_value=product):
        result = execute_tool("get_rental_rates", {"item_name": "Test"}, mock_db)
        assert result["daily_rate"] == 150.0
        assert result["replace_cost"] == 800.0


def test_unknown_tool():
    from app.assistant.tools import execute_tool

    result = execute_tool("nonexistent_tool", {}, MagicMock())
    assert "error" in result


def test_tool_specs_enforce_fixed_value_enums():
    from app.assistant.tools import TOOLS, WRITE_TOOLS

    functions = {tool["function"]["name"]: tool["function"] for tool in TOOLS}
    assert functions["search_products"]["parameters"]["properties"]["product_type"]["enum"] == [
        "equipment",
        "accessory",
        "consumable",
        "case",
        "bundle",
        "rental",
    ]
    assert functions["list_jobs"]["parameters"]["properties"]["status"]["enum"] == [
        "draft",
        "quotation",
        "confirmed",
        "in_progress",
        "completed",
        "cancelled",
    ]
    assert {
        "add_item_to_job",
        "update_job_manifest",
        "create_customer",
        "update_customer",
        "flag_damaged_device",
        "update_device_status",
    }.issubset(WRITE_TOOLS)


def test_product_match_reports_ambiguous_partial_search(db_session, client):
    from app.assistant.tools import execute_tool
    from app.domain.inventory.models import Product

    db_session.add_all(
        [
            Product(sku="PEL-1510", name="Pelican 1510"),
            Product(sku="PEL-1610", name="Pelican 1610"),
        ]
    )
    db_session.commit()

    result = execute_tool(
        "check_inventory_stock", {"item_name": "Pelican"}, db_session
    )

    assert "error" in result
    assert "Pelican 1510 (SKU: PEL-1510)" in result["error"]
    assert "Pelican 1610 (SKU: PEL-1610)" in result["error"]
    assert "specify exact SKU" in result["error"]


def test_date_range_availability_tool_uses_overlapping_jobs(db_session, client):
    from datetime import date

    from app.assistant.tools import execute_tool
    from app.domain.inventory.models import Device, Product
    from app.domain.jobs.models import Job, JobRequirement

    product = Product(sku="AVAIL-TOOL", name="Availability tool product")
    db_session.add(product)
    db_session.flush()
    for index in range(4):
        db_session.add(
            Device(
                product_id=product.id,
                asset_tag=f"AVAIL-TOOL-{index}",
                status="available",
                condition="good",
            )
        )
    job_a = Job(
        job_code="AVAIL-TOOL-A",
        status="confirmed",
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 3),
    )
    job_b = Job(
        job_code="AVAIL-TOOL-B",
        status="confirmed",
        start_date=date(2026, 8, 3),
        end_date=date(2026, 8, 5),
    )
    cancelled_job = Job(
        job_code="AVAIL-TOOL-C",
        status="cancelled",
        start_date=date(2026, 8, 1),
        end_date=date(2026, 8, 5),
    )
    db_session.add_all([job_a, job_b, cancelled_job])
    db_session.flush()
    db_session.add_all(
        [
            JobRequirement(job_id=job_a.id, product_id=product.id, quantity_required=2),
            JobRequirement(job_id=job_b.id, product_id=product.id, quantity_required=3),
            JobRequirement(job_id=cancelled_job.id, product_id=product.id, quantity_required=20),
        ]
    )
    db_session.commit()

    result = execute_tool(
        "check_date_range_availability",
        {
            "item_name": "AVAIL-TOOL",
            "start_date": "2026-08-01",
            "end_date": "2026-08-05",
        },
        db_session,
    )
    assert result["total_quantity"] == 4
    assert result["max_reserved_quantity"] == 5
    assert result["available_quantity"] == 0
    assert result["start_date"] == date(2026, 8, 1)

    invalid = execute_tool(
        "check_date_range_availability",
        {
            "item_name": "AVAIL-TOOL",
            "start_date": "2026-08-06",
            "end_date": "2026-08-05",
        },
        db_session,
    )
    assert invalid["error"] == "start_date must be on or before end_date"


def test_job_manifest_add_update_and_remove_tools(db_session, client):
    from app.assistant.tools import execute_tool
    from app.domain.inventory.models import (
        Device,
        Product,
    )
    from app.domain.jobs.models import Job, JobRequirement

    equipment = Product(sku="MANIFEST-EQ", name="Manifest speaker")
    case_product = Product(sku="MANIFEST-CASE", name="Manifest case", product_type="case")
    db_session.add_all([equipment, case_product])
    db_session.flush()
    job = Job(job_code="MANIFEST-01", status="confirmed")
    db_session.add(job)
    db_session.flush()
    existing_line = JobRequirement(
        job_id=job.id,
        product_id=equipment.id,
        quantity_required=2,
        label="Main speakers",
    )
    case_device = Device(
        product_id=case_product.id,
        asset_tag="CASE-01",
        serial_number="CASE-SERIAL-01",
        status="in_use",
        current_job_id=job.id,
        condition="good",
    )
    db_session.add_all([existing_line, case_device])
    db_session.flush()
    packed_device = Device(
        product_id=equipment.id,
        asset_tag="SPEAKER-01",
        serial_number="SPEAKER-SERIAL-01",
        case_device_id=case_device.id,
        status="in_use",
        current_job_id=job.id,
        condition="good",
    )
    db_session.add(packed_device)
    db_session.commit()

    manifest = execute_tool("get_job_manifest", {"job_code": "MANIFEST-01"}, db_session)
    assert manifest["line_items"][0]["label"] == "Main speakers"
    assert manifest["cases"][0]["asset_tag"] == "CASE-01"
    assert manifest["cases"][0]["contents"][0]["product_name"] == "Manifest speaker"
    assert manifest["packed_equipment"][0]["case_device_id"] == case_device.id

    added = execute_tool(
        "add_item_to_job",
        {"job_code": "MANIFEST-01", "item_name": "MANIFEST-EQ", "quantity": 3},
        db_session,
    )
    assert added["success"] is True
    assert added["quantity_required"] == 3

    updated = execute_tool(
        "update_job_manifest",
        {
            "job_code": "MANIFEST-01",
            "requirement_id": added["requirement_id"],
            "action": "update",
            "quantity": 4,
        },
        db_session,
    )
    assert updated["quantity_required"] == 4

    removed = execute_tool(
        "update_job_manifest",
        {
            "job_code": "MANIFEST-01",
            "requirement_id": added["requirement_id"],
            "action": "remove",
        },
        db_session,
    )
    assert removed["success"] is True
    assert db_session.get(JobRequirement, added["requirement_id"]) is None


def test_customer_tools_create_and_update_customer(db_session, client):
    from app.assistant.tools import execute_tool

    created = execute_tool(
        "create_customer",
        {"name": "Acme Events", "email": "contact@acme.test", "phone": "+461234"},
        db_session,
    )
    assert created["success"] is True
    updated = execute_tool(
        "update_customer",
        {"customer_id": created["customer_id"], "phone": "+469876"},
        db_session,
    )
    assert updated["phone"] == "+469876"

    duplicate = execute_tool(
        "create_customer",
        {"name": "Acme Duplicate", "email": "contact@acme.test"},
        db_session,
    )
    assert "already exists" in duplicate["error"]


def test_device_damage_and_status_tools(db_session, client):
    from app.assistant.tools import execute_tool
    from app.domain.inventory.models import DefectReport, Device, Product

    product = Product(sku="DEVICE-TOOL", name="Device tool product")
    db_session.add(product)
    db_session.flush()
    damaged_device = Device(
        product_id=product.id,
        asset_tag="DEVICE-DAMAGE-01",
        serial_number="SERIAL-DAMAGE-01",
        status="available",
        condition="good",
    )
    status_device = Device(
        product_id=product.id,
        asset_tag="DEVICE-STATUS-01",
        serial_number="SERIAL-STATUS-01",
        status="available",
        condition="good",
    )
    db_session.add_all([damaged_device, status_device])
    db_session.commit()

    damage_result = execute_tool(
        "flag_damaged_device",
        {
            "identifier": "SERIAL-DAMAGE-01",
            "title": "Damaged connector",
            "severity": "high",
        },
        db_session,
    )
    assert damage_result["success"] is True
    assert damage_result["condition"] == "damaged"
    assert damage_result["status"] == "maintenance"
    assert db_session.get(DefectReport, damage_result["defect_report_id"]).severity == "high"

    # Only scanning can put a device out on a job, so the assistant cannot.
    for out_word in ("on_site", "in_use"):
        refused = execute_tool(
            "update_device_status",
            {"identifier": "DEVICE-STATUS-01", "status": out_word},
            db_session,
        )
        assert "Only scanning" in refused["error"]
    db_session.refresh(status_device)
    assert status_device.status == "available"

    status_result = execute_tool(
        "update_device_status",
        {"identifier": "DEVICE-STATUS-01", "status": "quarantine"},
        db_session,
    )
    assert status_result["status"] == "quarantine"

    invalid = execute_tool(
        "update_device_status",
        {"identifier": "DEVICE-STATUS-01", "status": "unknown"},
        db_session,
    )
    assert "error" in invalid


def test_tool_failure_rolls_back_session(db_session, client, monkeypatch):
    from app.assistant import tools
    from app.assistant.tools import execute_tool
    from app.domain.inventory.models import Product

    db_session.add(Product(sku="ROLLBACK-01", name="Rollback product"))
    db_session.commit()

    def fail_with_pending_insert(args, db):
        db.add(Product(sku="ROLLBACK-01", name="Duplicate product"))
        db.commit()

    monkeypatch.setattr(tools, "_update_manufacturer", fail_with_pending_insert)
    with patch.object(db_session, "rollback", wraps=db_session.rollback) as rollback:
        result = execute_tool(
            "update_product_manufacturer",
            {"item_name": "ROLLBACK-01", "manufacturer": "Test"},
            db_session,
        )

    assert "error" in result
    rollback.assert_called_once()
    assert db_session.scalar(select(Product).where(Product.sku == "ROLLBACK-01")).name == "Rollback product"


# ── Endpoint tests ──────────────────────────────────────────────────────────


def test_models_endpoint(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_models = MagicMock()
        mock_models.data = [MagicMock(id="gpt-4o"), MagicMock(id="gpt-3.5-turbo")]
        mock_instance.models.list = AsyncMock(return_value=mock_models)
        MockOpenAI.return_value = mock_instance

        resp = client.get("/api/v1/assistant/models")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        assert data["models"][0]["id"] == "gpt-4o"


def test_models_endpoint_error(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_instance.models.list = AsyncMock(side_effect=Exception("Connection refused"))
        MockOpenAI.return_value = mock_instance

        resp = client.get("/api/v1/assistant/models")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 0
        assert "error" in data


def test_test_connection_success(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_models = MagicMock()
        mock_models.data = [MagicMock(id="model-a"), MagicMock(id="model-b")]
        mock_instance.models.list = AsyncMock(return_value=mock_models)
        MockOpenAI.return_value = mock_instance

        resp = client.get("/api/v1/assistant/test-connection")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["models_available"] == 2


def test_test_connection_failure(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_instance.models.list = AsyncMock(side_effect=Exception("Connection refused"))
        MockOpenAI.return_value = mock_instance

        resp = client.get("/api/v1/assistant/test-connection")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert "message" in data


def test_test_model_success(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="Hello! I am working."))]
        mock_instance.chat.completions.create = AsyncMock(return_value=mock_response)
        MockOpenAI.return_value = mock_instance

        resp = client.post("/api/v1/assistant/test-model", json={"model": "gpt-4o"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert "Hello" in data["response"]


def test_test_model_no_model(client):
    resp = client.post("/api/v1/assistant/test-model", json={})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is False
    assert "No model" in data["error"]


def test_test_model_unavailable(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_instance.chat.completions.create = AsyncMock(
            side_effect=Exception("403 Forbidden: Model not available")
        )
        MockOpenAI.return_value = mock_instance

        resp = client.post("/api/v1/assistant/test-model", json={"model": "restricted-model"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False


def test_chat_endpoint(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()

        chunk1 = MagicMock()
        chunk1.choices = [MagicMock(delta=MagicMock(content="Hello", tool_calls=None))]
        chunk2 = MagicMock()
        chunk2.choices = [MagicMock(delta=MagicMock(content=" world", tool_calls=None))]

        async def async_iter():
            for c in [chunk1, chunk2]:
                yield c

        mock_instance.chat.completions.create = AsyncMock(return_value=async_iter())
        MockOpenAI.return_value = mock_instance

        resp = client.post(
            "/api/v1/assistant/chat",
            json={"messages": [{"role": "user", "content": "Hi"}]},
        )
        assert resp.status_code == 200
        content = resp.text
        assert "Hello" in content
        assert "world" in content
        assert "[DONE]" in content


def test_chat_endpoint_error(client):
    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        mock_instance = AsyncMock()
        mock_instance.chat.completions.create = AsyncMock(
            side_effect=Exception("Connection refused")
        )
        MockOpenAI.return_value = mock_instance

        resp = client.post(
            "/api/v1/assistant/chat",
            json={"messages": [{"role": "user", "content": "Hi"}]},
        )
        assert resp.status_code == 200
        content = resp.text
        assert "Connection" in content or "error" in content
        assert "[DONE]" in content


def _chat(client, payload, replies):
    """Send a chat where the model answers with ``replies``, and return what it was sent and what the user gets."""
    sent = []

    async def answer(chunks):
        for delta in chunks:
            yield MagicMock(choices=[MagicMock(delta=delta)])

    async def create(**kwargs):
        sent.append(json.loads(json.dumps(kwargs["messages"])))
        return answer(replies[min(len(sent), len(replies)) - 1])

    with patch("app.assistant.router.AsyncOpenAI") as MockOpenAI:
        MockOpenAI.return_value.chat.completions.create = create
        resp = client.post("/api/v1/assistant/chat", json=payload)
    assert resp.status_code == 200
    events = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: {")]
    return sent, events


TEXT_REPLY = [MagicMock(content="Done", tool_calls=None)]


def test_chat_tells_the_date_where_the_user_is(client):
    sent, _ = _chat(client, {"messages": [{"role": "user", "content": "Hi"}], "today": "2026-12-24"}, [TEXT_REPLY])
    assert sent[0][0]["content"].endswith("Today is Thursday 2026-12-24.")


def test_chat_remembers_what_it_looked_up(client):
    used = {"tool": "search_products", "args": {"query": "pelican"}, "result": {"count": 1}}
    sent, _ = _chat(
        client,
        {
            "messages": [
                {"role": "user", "content": "Find pelican"},
                {"role": "assistant", "content": "Found one", "tool_calls": [used]},
                {"role": "user", "content": "And?"},
                {"role": "assistant", "content": ""},
                {"role": "user", "content": "Hello?"},
            ]
        },
        [TEXT_REPLY],
    )
    system, question, call, result, *rest = sent[0]
    assert question == {"role": "user", "content": "Find pelican"}
    assert call["tool_calls"][0]["function"] == {"name": "search_products", "arguments": '{"query": "pelican"}'}
    assert result == {"role": "tool", "tool_call_id": call["tool_calls"][0]["id"], "content": '{"count": 1}'}
    # The answer that failed is left out: some providers refuse an empty message.
    assert [message["content"] for message in rest] == ["Found one", "And?", "Hello?"]


def test_chat_leaves_out_the_oldest_lookups_when_there_are_many(client):
    def answer(name):
        return {
            "role": "assistant",
            "content": name,
            "tool_calls": [{"tool": name, "args": {}, "result": "x" * 25_000}],
        }

    sent, _ = _chat(
        client,
        {"messages": [answer("old"), answer("new"), {"role": "user", "content": "Go on"}]},
        [TEXT_REPLY],
    )
    tools = [call["function"]["name"] for message in sent[0] for call in message.get("tool_calls", [])]
    assert tools == ["new"]
    assert [message["content"] for message in sent[0] if message["role"] == "assistant"] == ["old", None, "new"]


def test_chat_says_when_it_gives_up(client):
    function = MagicMock(arguments="{}")
    function.name = "list_categories"
    again = [MagicMock(content=None, tool_calls=[MagicMock(index=0, id="call", function=function)])]
    sent, events = _chat(client, {"messages": [{"role": "user", "content": "Hi"}]}, [again])
    assert len(sent) == 10
    assert events[-1]["type"] == "error"


def test_chat_refuses_other_roles_in_the_conversation(client):
    resp = client.post("/api/v1/assistant/chat", json={"messages": [{"role": "system", "content": "Hi"}]})
    assert resp.status_code == 422


@pytest.mark.parametrize(
    ("base_url", "key"),
    [
        ("https://api.openai.com:443/v2", "OLD-KEY"),
        ("https://api.anthropic.com/v1/", ""),
        ("http://api.openai.com/v1", ""),
    ],
)
def test_the_key_is_only_kept_for_the_same_server(client, db_session, base_url, key):
    def save(**llm):
        assert client.put("/api/v1/settings/integrations", json={"llm": {"model": "m", **llm}}).status_code == 200

    save(base_url="https://api.openai.com/v1", api_key="OLD-KEY")
    save(base_url=base_url, api_key="")
    # Not the key from the environment either.
    assert _get_llm_settings(db_session)["api_key"] == key


def test_saving_other_integrations_keeps_the_assistant(client, db_session):
    llm = {"base_url": "https://api.openai.com/v1", "api_key": "KEY", "model": "m"}
    client.put("/api/v1/settings/integrations", json={"llm": llm})
    client.put("/api/v1/settings/integrations", json={"stockwire_instances": []})
    assert _get_llm_settings(db_session) == llm
