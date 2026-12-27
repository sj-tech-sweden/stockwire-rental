"""
AI Assistant chat endpoint with SSE streaming and tool calling.

The models are in ``llm.py``: Claude and OpenAI-compatible APIs (Ollama, Gemini, OpenAI, OpenCode).
"""

import json
import logging
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import require_admin
from app.domain.settings.models import AppSetting
from app.domain.settings.store import INTEGRATIONS_KEY, _parse_integrations, same_server
from app.assistant.llm import LlmSettings, explain_error, list_models, say_hello, start_conversation
from app.assistant.schemas import ChatMessage, ChatRequest, LlmDraft
from app.assistant.tools import TOOLS, WRITE_TOOLS, execute_tool

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/assistant", tags=["assistant"])

SYSTEM_PROMPT = """You are Stockwire Assistant, an AI helper for the Stockwire Rental inventory management system.

You can help users with:
- Checking inventory stock and date-range availability
- Looking up rental rates and pricing
- Searching for customers and suppliers
- Finding products by name, category, or type
- Listing jobs and inspecting their gear manifests
- Browsing product categories
- Managing job manifest line items and customer records
- Reporting damaged equipment and updating device status

IMPORTANT RULES:
- When users ask about a product by number (e.g., "1510"), first search for it using search_products to find the full name. Then use check_inventory_stock with the full product name (e.g., "Pelican 1510").
- Always use full product names or SKU codes when calling tools, never just numbers.
- When users ask about availability for a vague date (e.g., "next weekend"), ASK them to clarify which specific dates they mean. For example: "Do you mean this weekend (Aug 2-3) or next weekend (Aug 9-10)?" Then use the clarified dates.
- For date-range availability, always request exact start and end dates if the user's dates are vague.
- When a tool call fails, explain what went wrong and suggest alternatives.
- For batch operations (like updating multiple products), use batch_update_manufacturers instead of calling update_product_manufacturer multiple times.

Be concise and helpful. Always ask clarifying questions when the user's request is ambiguous."""


MAX_TOOL_ROUNDS = 10
# What the model gets to see of earlier lookups, newest first.
MAX_HISTORY_CHARS = 40_000


def _context(today: date | None) -> str:
    day = today or date.today()
    return f"Today is {day:%A} {day.isoformat()}."


def _history(messages: list[ChatMessage]) -> list[dict]:
    """The conversation for the model, with what was looked up for the earlier answers."""
    history: list[dict] = []
    chars_left = MAX_HISTORY_CHARS
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        used = []
        for number, call in reversed(list(enumerate(message.tool_calls))):
            arguments = json.dumps(call.args, default=str)
            result = json.dumps(call.result, default=str)
            chars_left -= len(arguments) + len(result)
            if chars_left < 0:
                break
            used.insert(0, (f"call_{index}_{number}", call.tool, arguments, result))
        entries: list[dict] = []
        if used:
            entries.append({
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": call_id, "type": "function", "function": {"name": tool, "arguments": arguments}}
                    for call_id, tool, arguments, _ in used
                ],
            })
            entries.extend({"role": "tool", "tool_call_id": call_id, "content": result} for call_id, _, _, result in used)
        # Some providers refuse an empty message, which is what a failed answer leaves.
        if message.content.strip():
            entries.append({"role": message.role, "content": message.content})
        history = entries + history
    return history


def _get_llm_settings(db) -> LlmSettings:
    """The saved settings, or those from the environment when nothing is saved."""
    default = LlmSettings(settings.llm_base_url, settings.llm_api_key, settings.llm_model)
    setting = db.execute(select(AppSetting).where(AppSetting.key == INTEGRATIONS_KEY)).scalar_one_or_none()
    saved = _parse_integrations(setting.value_json).get("llm") if setting and setting.value_json else None
    if not isinstance(saved, dict) or not str(saved.get("base_url") or "").strip():
        return default
    base_url = str(saved["base_url"]).strip()
    # The key from the environment belongs to the server from the environment.
    fallback_key = default.api_key if same_server(base_url, default.base_url) else ""
    return LlmSettings(
        base_url=base_url,
        api_key=str(saved.get("api_key") or "").strip() or fallback_key,
        model=str(saved.get("model") or "").strip() or default.model,
    )


def _with_draft(db, draft: LlmDraft) -> LlmSettings:
    """What the settings page shows, so that it can be tried before it is saved."""
    saved = _get_llm_settings(db)
    base_url = draft.base_url.strip() or saved.base_url
    # The page never gets the saved key. A blank one means that key, but only for its own server.
    kept_key = saved.api_key if same_server(base_url, saved.base_url) else ""
    return LlmSettings(base_url, draft.api_key.strip() or kept_key, draft.model.strip() or saved.model)


def _event(**event) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


@router.post("/chat")
async def chat(request: ChatRequest, db=Depends(get_db), _user=Depends(require_admin)):
    """Stream a chat response with optional tool calling."""
    llm = _get_llm_settings(db)

    async def event_stream():
        try:
            conversation = start_conversation(
                llm, SYSTEM_PROMPT, _context(request.today), _history(request.messages), TOOLS
            )
            for _ in range(MAX_TOOL_ROUNDS):
                async for text in conversation.answer():
                    yield _event(type="text", content=text)
                if not conversation.tool_calls:
                    break

                results = []
                for call in conversation.tool_calls:
                    yield _event(type="tool_call", tool=call.name, args=call.args)
                    if call.name in WRITE_TOOLS and getattr(_user, "role", None) != "admin":
                        result = {"error": "Admin privileges required for this tool"}
                    else:
                        result = execute_tool(call.name, call.args, db)
                    results.append((call, json.dumps(result, default=str)))
                    yield _event(type="tool_result", tool=call.name, result=result)
                conversation.add_results(results)
            else:
                yield _event(type="error", content="I stopped because this took too many steps. Try a smaller question.")
        except Exception as error:
            logger.exception("Assistant chat error")
            yield _event(type="error", content=explain_error(error, llm))
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/models")
async def get_models(draft: LlmDraft, db=Depends(get_db), _user=Depends(require_admin)):
    """The models that the key can use. Also shows whether the address and the key work."""
    llm = _with_draft(db, draft)
    try:
        return {"ok": True, "models": await list_models(llm)}
    except Exception as error:
        logger.exception("Failed to list models")
        return {"ok": False, "models": [], "error": explain_error(error, llm)}


@router.post("/test-model")
async def test_model(draft: LlmDraft, db=Depends(get_db), _user=Depends(require_admin)):
    """Ask the model for a short answer."""
    llm = _with_draft(db, draft)
    try:
        return {"ok": True, "model": llm.model, "response": await say_hello(llm)}
    except Exception as error:
        logger.exception("Failed to test the model")
        return {"ok": False, "model": llm.model, "error": explain_error(error, llm)}
