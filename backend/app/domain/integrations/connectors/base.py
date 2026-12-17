"""The interface an external system's connector implements.

A connector knows three things for each entity type it syncs: which of our
models it is (``model``), how a record maps to the system's payload (``payload``,
which is map_out), and how to push one record there (``push``). The shared
outbound stage in auto_sync does the rest: which records to read since the last
run, the change hash, the link row and the sync log.

Pull and inbound mapping are still per system; they move here in a later step.
"""

from __future__ import annotations

from typing import Any, Protocol

from sqlalchemy.orm import Session


class SyncBusy(Exception):
    """Another sync of this same record is running. Not a failure: skip it now, the next
    run picks it up."""


class OutboundConnector(Protocol):
    system: str
    entity_types: tuple[str, ...]

    def model(self, entity_type: str) -> type:
        """The SQLAlchemy model of this entity type. Needs ``id`` and ``updated_at``."""

    # Optional: ``scope(entity_type, query)`` narrows which records are synced (a
    # connector that syncs only opted-in records), and ``logs_itself = True`` says the
    # connector writes its own sync log rows, so the stage does not.

    def payload(self, entity_type: str, record: Any) -> dict[str, Any]:
        """The fields that are synced for this record. Equal fields give equal payloads."""

    async def push(self, db: Session, entity_type: str, record: Any) -> str | None:
        """Send the record to the system. Returns its id there, or None if it has none yet."""
