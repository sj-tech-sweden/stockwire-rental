from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class HistoryEntryRead(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    actor_user_id: int | None = None
    actor_name: str = ""
    created_at: datetime
    summary: str = ""
    changes: dict = Field(default_factory=dict)
    before: dict = Field(default_factory=dict)
    after: dict = Field(default_factory=dict)
    source: str = "ui"
    action: str = "update"
    state: str = "applied"
    revision: int = 0
    reversible: bool = True
    side_effects: list[str] = Field(default_factory=list)
    undo_of_id: int | None = None
    can_undo: bool = True


class HistoryStateRead(BaseModel):
    entity_type: str
    entity_id: int
    revision: int = 0


class UndoRequest(BaseModel):
    expected_revision: int | None = None
    confirm_external: bool = False


class UndoResult(BaseModel):
    entry: HistoryEntryRead
    revision: int
    skipped_side_effects: list[str] = Field(default_factory=list)


class PendingEdit(BaseModel):
    entity_type: str
    entity_id: int
    patch: dict = Field(default_factory=dict)
    meta: dict = Field(default_factory=dict)


class FlushPendingRequest(BaseModel):
    edits: list[PendingEdit] = Field(default_factory=list)


class FlushPendingResult(BaseModel):
    applied: int = 0
    failed: list[str] = Field(default_factory=list)
