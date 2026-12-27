"""Tests for the AI Assistant endpoints."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx2
import openai
import pytest
from sqlalchemy import select

from app.assistant import llm
from app.assistant.router import _get_llm_settings
from app.assistant.tools import TOOLS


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


OPENAI = {"base_url": "https://api.openai.com/v1", "api_key": "KEY", "model": "gpt-4o"}
CLAUDE = {"base_url": "https://api.anthropic.com/v1/", "api_key": "KEY", "model": "claude-opus-5-6"}


@pytest.fixture
def provider(monkeypatch):
    """Stands in for the servers of the providers: ``provider(answer, ...)`` gives the answers, in order.

    The real libraries make the requests, so the tests show what is sent. Returns the list of requests.
    """

    def start(*answers):
        requests, left = [], list(answers)

        def respond(request):
            requests.append(SimpleNamespace(
                url=str(request.url),
                headers=request.headers,
                json=json.loads(request.content) if request.content else None,
            ))
            status, body = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(body, list):
                text = "".join(f"event: {event.get('type')}\ndata: {json.dumps(event)}\n\n" for event in body)
                return httpx2.Response(status, text=text, headers={"content-type": "text/event-stream"})
            return httpx2.Response(status, json=body)

        def use(library, name):
            real = getattr(library, name)
            monkeypatch.setattr(llm, name, lambda **options: real(
                **options,
                max_retries=0,
                http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(respond)),
            ))

        use(openai, "AsyncOpenAI")
        use(anthropic, "AsyncAnthropic")
        return requests

    return start


@pytest.mark.parametrize(
    ("settings", "answer"),
    [
        (OPENAI, {"object": "list", "data": [{"id": "gpt-4o", "object": "model"}]}),
        (CLAUDE, {"data": [{"id": "claude-opus-5-6", "display_name": "Claude Opus 5.6"}], "has_more": False}),
    ],
)
def test_models_of_what_is_on_the_page(client, provider, settings, answer):
    requests = provider((200, answer))
    result = client.post("/api/v1/assistant/models", json=settings).json()
    assert result["ok"] is True
    assert [model["id"] for model in result["models"]] == [settings["model"]]
    assert requests[0].url.startswith(settings["base_url"].rstrip("/") + "/models")
    assert requests[0].headers["authorization"] == "Bearer KEY"


def test_a_blank_key_is_the_saved_one_but_only_for_its_server(client, provider):
    client.put("/api/v1/settings/integrations", json={"llm": OPENAI})
    requests = provider((200, {"object": "list", "data": []}))
    assert client.post("/api/v1/assistant/models", json={**OPENAI, "api_key": ""}).json()["ok"] is True
    assert requests[0].headers["authorization"] == "Bearer KEY"
    refused = client.post("/api/v1/assistant/models", json={**CLAUDE, "api_key": ""}).json()
    assert "Enter an API key" in refused["error"]
    assert len(requests) == 1


@pytest.mark.parametrize("settings", [OPENAI, CLAUDE])
@pytest.mark.parametrize(
    ("status", "message", "shown"),
    [
        (400, "Your credit balance is too low", "Your credit balance is too low"),
        (401, "invalid x-api-key", "Check your API key"),
        (403, "Not allowed for this key", "Not allowed for this key"),
        (404, "model: x", "not found"),
        (429, "Too many", "Rate limited"),
        (529, "Overloaded", "too busy"),
    ],
)
def test_errors_say_what_to_do(client, provider, settings, status, message, shown):
    provider((status, {"type": "error", "error": {"type": "some_error", "message": message}}))
    result = client.post("/api/v1/assistant/test-model", json=settings).json()
    assert result["ok"] is False
    assert shown in result["error"]


def test_a_server_that_does_not_answer(client):
    result = client.post("/api/v1/assistant/models", json={**OPENAI, "base_url": "http://127.0.0.1:1/v1"}).json()
    assert "Cannot connect" in result["error"]


@pytest.mark.parametrize(
    ("settings", "answer"),
    [
        (OPENAI, {"id": "1", "object": "chat.completion", "choices": [{"index": 0, "message": {"role": "assistant", "content": "Hello!"}}]}),
        (CLAUDE, {"id": "1", "type": "message", "role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "Hello!"}]}),
    ],
)
def test_test_model(client, provider, settings, answer):
    provider((200, answer))
    result = client.post("/api/v1/assistant/test-model", json=settings).json()
    assert result == {"ok": True, "model": settings["model"], "response": "Hello!"}


def _claude_stream(*blocks, stop_reason="end_turn"):
    """The events that Claude sends for an answer with these blocks."""
    events = [{"type": "message_start", "message": {
        "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
    }}]
    for index, block in enumerate(blocks):
        if block["type"] == "text":
            start, delta = {**block, "text": ""}, {"type": "text_delta", "text": block["text"]}
        elif block["type"] == "tool_use":
            start, delta = {**block, "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        else:
            start, delta = {**block, "signature": ""}, {"type": "signature_delta", "signature": block["signature"]}
        events += [
            {"type": "content_block_start", "index": index, "content_block": start},
            {"type": "content_block_delta", "index": index, "delta": delta},
            {"type": "content_block_stop", "index": index},
        ]
    return (200, [
        *events,
        {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    ])


def _events(resp):
    assert resp.status_code == 200
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: {")]


def test_claude_uses_a_tool_and_answers(client, provider):
    client.put("/api/v1/settings/integrations", json={"llm": CLAUDE})
    thinking = {"type": "thinking", "thinking": "", "signature": "signed"}
    call = {"type": "tool_use", "id": "toolu_1", "name": "search_products", "input": {"query": "pelican"}}
    requests = provider(
        _claude_stream(thinking, call, stop_reason="tool_use"),
        _claude_stream({"type": "text", "text": "None found"}),
    )
    earlier = {"tool": "list_categories", "args": {}, "result": {"count": 0}}
    events = _events(client.post("/api/v1/assistant/chat", json={
        "today": "2026-12-24",
        "messages": [
            {"role": "user", "content": "Which categories?"},
            {"role": "assistant", "content": "None", "tool_calls": [earlier]},
            {"role": "user", "content": "Find pelican"},
        ],
    }))
    assert [event["type"] for event in events] == ["tool_call", "tool_result", "text"]
    assert events[2]["content"] == "None found"

    first, second = (request.json for request in requests)
    assert requests[0].url == "https://api.anthropic.com/v1/messages"
    assert first["model"] == "claude-opus-5-6"
    assert {tool["name"] for tool in first["tools"]} == {tool["function"]["name"] for tool in TOOLS}
    # The date comes after the part that is cached.
    assert "cache_control" in first["system"][0]
    assert first["system"][1]["text"] == "Today is Thursday 2026-12-24."
    assert [message["role"] for message in first["messages"]] == ["user", "assistant", "user", "assistant", "user"]
    used, result = first["messages"][1]["content"][0], first["messages"][2]["content"][0]
    assert (used["type"], result["type"]) == ("tool_use", "tool_result")
    assert used["id"] == result["tool_use_id"]

    # Claude gets its own thinking back unchanged, and then the result.
    *_, answer, results = second["messages"]
    assert answer["content"][0] == thinking
    assert results["content"][0]["tool_use_id"] == "toolu_1"
    assert json.loads(results["content"][0]["content"])["count"] == 0


@pytest.mark.parametrize(("stop_reason", "shown"), [("refusal", "declined"), ("max_tokens", "cut off")])
def test_claude_does_not_run_a_tool_when_it_was_stopped(client, provider, stop_reason, shown):
    client.put("/api/v1/settings/integrations", json={"llm": CLAUDE})
    call = {"type": "tool_use", "id": "toolu_1", "name": "create_customer", "input": {"name": "Acme"}}
    provider(_claude_stream(call, stop_reason=stop_reason))
    events = _events(client.post("/api/v1/assistant/chat", json={"messages": [{"role": "user", "content": "Hi"}]}))
    assert [event["type"] for event in events] == ["error"]
    assert shown in events[0]["content"]


def test_chat_endpoint(client):
    with patch("app.assistant.llm.AsyncOpenAI") as MockOpenAI:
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
    with patch("app.assistant.llm.AsyncOpenAI") as MockOpenAI:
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

    with patch("app.assistant.llm.AsyncOpenAI") as MockOpenAI:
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
    assert _get_llm_settings(db_session).api_key == key


def test_saving_other_integrations_keeps_the_assistant(client, db_session):
    saved = {"base_url": "https://api.openai.com/v1", "api_key": "KEY", "model": "m"}
    client.put("/api/v1/settings/integrations", json={"llm": saved})
    client.put("/api/v1/settings/integrations", json={"stockwire_instances": []})
    assert _get_llm_settings(db_session) == llm.LlmSettings(**saved)
