from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


class ToolUse(BaseModel):
    """A tool that was used for an earlier answer, and what it returned.

    In the last message it can be a change without a result: ``approved`` is then what the user chose.
    """

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: Any = None
    approved: bool | None = None


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    tool_calls: list[ToolUse] = Field(default_factory=list)


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    # The date where the user is. The server may be in another time zone.
    today: date | None = None


class LlmDraft(BaseModel):
    """The model settings as they are on the settings page. Blank means what is saved."""

    base_url: str = ""
    api_key: str = ""
    model: str = ""
