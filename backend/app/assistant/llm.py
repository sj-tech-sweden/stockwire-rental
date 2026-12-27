"""The language models behind the assistant.

Two kinds of provider: Claude, through Anthropic's own library, and everything that speaks the
OpenAI format (Ollama, Gemini, OpenAI, OpenCode). Both get the same conversation and tools.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI

CLAUDE_HOST = "api.anthropic.com"
# Room for thinking and the answer. The answer is streamed, so a high limit costs nothing.
CLAUDE_MAX_TOKENS = 16_000


@dataclass(frozen=True)
class LlmSettings:
    base_url: str
    api_key: str
    model: str

    @property
    def is_claude(self) -> bool:
        return urlparse(self.base_url).hostname == CLAUDE_HOST


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


class LlmError(Exception):
    """Something the user can read and act on."""


def _openai_client(llm: LlmSettings) -> AsyncOpenAI:
    # The library refuses an empty key, but a local server may have none.
    return AsyncOpenAI(base_url=llm.base_url, api_key=llm.api_key or "none")


def _claude_client(llm: LlmSettings) -> AsyncAnthropic:
    if not llm.api_key:
        raise LlmError("Enter an API key for Claude in Settings > AI Assistant.")
    # The library adds /v1 itself.
    return AsyncAnthropic(base_url=llm.base_url.rstrip("/").removesuffix("/v1"), api_key=llm.api_key)


class OpenAiConversation:
    """``history`` is in the OpenAI format, see ``router._history``."""

    def __init__(self, llm: LlmSettings, system: str, context: str, history: list[dict], tools: list[dict]) -> None:
        self._client = _openai_client(llm)
        self._model = llm.model
        self._tools = tools
        self._messages = [{"role": "system", "content": f"{system}\n\n{context}"}, *history]
        self.tool_calls: list[ToolCall] = []

    async def answer(self) -> AsyncIterator[str]:
        """Yields the text as it is written. After it, ``tool_calls`` holds what the model wants to use."""
        text = ""
        parts: dict[int, dict[str, str]] = {}
        stream = await self._client.chat.completions.create(
            model=self._model, messages=self._messages, tools=self._tools, tool_choice="auto", stream=True
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta if chunk.choices else None
            if not delta:
                continue
            if delta.content:
                text += delta.content
                yield delta.content
            for piece in delta.tool_calls or []:
                part = parts.setdefault(piece.index, {"id": "", "name": "", "arguments": ""})
                part["id"] = piece.id or part["id"]
                if piece.function:
                    part["name"] = piece.function.name or part["name"]
                    part["arguments"] += piece.function.arguments or ""

        calls = [part for _, part in sorted(parts.items()) if part["name"]]
        self.tool_calls = [ToolCall(part["id"], part["name"], _arguments(part["arguments"])) for part in calls]
        message: dict[str, Any] = {"role": "assistant", "content": text or None}
        if calls:
            message["tool_calls"] = [
                {"id": part["id"], "type": "function", "function": {"name": part["name"], "arguments": part["arguments"]}}
                for part in calls
            ]
        self._messages.append(message)

    def add_results(self, results: list[tuple[ToolCall, str]]) -> None:
        self._messages.extend(
            {"role": "tool", "tool_call_id": call.id, "content": result} for call, result in results
        )


def _arguments(text: str) -> dict[str, Any]:
    try:
        arguments = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return arguments if isinstance(arguments, dict) else {}


class ClaudeConversation:
    def __init__(self, llm: LlmSettings, system: str, context: str, history: list[dict], tools: list[dict]) -> None:
        self._client = _claude_client(llm)
        self._model = llm.model
        self._tools = [
            {
                "name": tool["function"]["name"],
                "description": tool["function"]["description"],
                "input_schema": tool["function"]["parameters"],
            }
            for tool in tools
        ]
        self._system = [
            # The tools and this text are the same in every chat, so they are read from the cache.
            {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": context},
        ]
        self._messages = _claude_messages(history)
        self.tool_calls: list[ToolCall] = []

    async def answer(self) -> AsyncIterator[str]:
        async with self._client.messages.stream(
            model=self._model,
            max_tokens=CLAUDE_MAX_TOKENS,
            system=self._system,
            tools=self._tools,
            messages=self._messages,
            # The next round and the next question start with everything up to here.
            cache_control={"type": "ephemeral"},
        ) as stream:
            async for text in stream.text_stream:
                yield text
            message = await stream.get_final_message()

        if message.stop_reason == "refusal":
            raise LlmError("Claude declined to answer this. Try to ask in another way.")
        if message.stop_reason not in ("end_turn", "tool_use", "stop_sequence"):
            # Cut off, so a tool call in it may be incomplete.
            raise LlmError("The answer became too long and was cut off. Try a smaller question.")
        # Everything goes back as it came, also the thinking: Claude continues from it after a tool.
        self._messages.append({"role": "assistant", "content": message.content})
        self.tool_calls = [
            ToolCall(block.id, block.name, dict(block.input)) for block in message.content if block.type == "tool_use"
        ]

    def add_results(self, results: list[tuple[ToolCall, str]]) -> None:
        self._messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": call.id, "content": result} for call, result in results
                ],
            }
        )


def _claude_messages(history: list[dict]) -> list[dict]:
    messages: list[dict] = []
    for message in history:
        if message["role"] == "tool":
            role = "user"
            blocks = [{"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": message["content"]}]
        else:
            role = message["role"]
            blocks = [{"type": "text", "text": message["content"]}] if message["content"] else []
            blocks += [
                {
                    "type": "tool_use",
                    "id": call["id"],
                    "name": call["function"]["name"],
                    "input": json.loads(call["function"]["arguments"]),
                }
                for call in message.get("tool_calls", [])
            ]
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] += blocks
        else:
            messages.append({"role": role, "content": blocks})
    return messages


def start_conversation(
    llm: LlmSettings, system: str, context: str, history: list[dict], tools: list[dict]
) -> OpenAiConversation | ClaudeConversation:
    """``context`` is what differs between chats, such as the date."""
    kind = ClaudeConversation if llm.is_claude else OpenAiConversation
    return kind(llm, system, context, history, tools)


async def list_models(llm: LlmSettings) -> list[dict[str, str]]:
    if llm.is_claude:
        return [{"id": model.id, "name": model.display_name} async for model in _claude_client(llm).models.list(limit=100)]
    models = await _openai_client(llm).models.list()
    return [{"id": model.id, "name": model.id} for model in models.data]


async def say_hello(llm: LlmSettings) -> str:
    """The smallest question that shows whether the model works."""
    question = [{"role": "user", "content": "Say hello in one sentence."}]
    if llm.is_claude:
        # Thinking counts too, so a tighter limit could leave no text.
        message = await _claude_client(llm).messages.create(model=llm.model, max_tokens=1024, messages=question)
        return "".join(block.text for block in message.content if block.type == "text")
    response = await _openai_client(llm).chat.completions.create(model=llm.model, messages=question, max_tokens=50)
    return (response.choices[0].message.content if response.choices else "") or ""


def explain_error(error: Exception, llm: LlmSettings) -> str:
    """What an admin can do about it. Both libraries raise the same kinds of errors, with ``status_code``."""
    if isinstance(error, LlmError):
        return str(error)
    kind = type(error).__name__
    if kind == "APITimeoutError":
        return f"Connection to {llm.base_url} timed out."
    if kind == "APIConnectionError":
        return f"Cannot connect to {llm.base_url}. Is the server running?"
    status = getattr(error, "status_code", None)
    if status == 401:
        return f"Authentication failed. Check your API key for {llm.base_url}."
    if status == 404:
        return f"Model '{llm.model}' not found. Choose Test Connection in Settings > AI Assistant to see which there are."
    if status == 429:
        return "Rate limited by the LLM provider. Try again shortly."
    if status is not None and status >= 500:
        return "The LLM provider has a problem or is too busy. Try again shortly."
    if status is not None:
        # Such as no credits left, or a model that the key may not use.
        said = _what_the_provider_said(error)
        return f"The LLM provider refused the request: {said}" if said else "The LLM provider refused the request."
    if isinstance(error, AttributeError):
        # The OpenAI library gets a web page instead of an answer.
        return f"{llm.base_url} returned an unexpected answer. Check the address."
    return "An internal error occurred while talking to the LLM provider."


def _what_the_provider_said(error: Exception) -> str:
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        inner = body.get("error")
        message = inner.get("message") if isinstance(inner, dict) else body.get("message")
        return str(message or "")[:300]
    return ""
