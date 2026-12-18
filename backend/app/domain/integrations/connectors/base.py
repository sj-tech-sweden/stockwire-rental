"""The interface an external system's connector implements.

A connector knows these things for each entity type it syncs.

Outbound (``OutboundConnector``): which of our models it is (``model``), how a record
maps to the system's payload (``payload``, which is map_out), and how to push one record
there (``push``). The shared outbound stage in auto_sync does the rest: which records to
read since the last run, the change hash, the link row and the sync log.

Inbound (``InboundConnector``): how to read the system's records (``pull_changes``), and
how one is mapped to ours and stored (``apply``, which is map_in plus the upsert and the
merge with local edits). The shared inbound stage in auto_sync pages through the pull,
isolates a failing record, and keeps the counts.

Not every integration is a connector. Eventory's product sync, the partner catalog sync
and the vendor catalog sync are *importers*: they read a catalog and upsert products, they
do not exchange edits of one record both ways, and each keeps its own run loop, claim and
sync log rows (see docs/INTEGRATION_FIELD_OWNERSHIP.md).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Literal, Protocol

from sqlalchemy.orm import Session


class SyncBusy(Exception):
    """Another sync of this same record is running. Not a failure: skip it now, the next
    run picks it up."""


# What applying one remote record did: made a record, changed one, or left everything alone
# (for example an opportunity with no matching job).
ApplyResult = Literal["created", "updated", "ignored"]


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


class InboundConnector(Protocol):
    system: str
    entity_types: tuple[str, ...]

    def pull_changes(self, entity_type: str, since: Any = None) -> AsyncIterator[list[dict[str, Any]]]:
        """Pages of the system's records of this type. ``since`` limits them to records changed
        after that time when the system can say so; one that cannot returns them all."""

    async def apply(self, db: Session, entity_type: str, remote: dict[str, Any]) -> ApplyResult:
        """Map one remote record to ours (map_in) and store it, merging with local edits.
        Anything that must follow a created record (such as writing our own fields back) is
        done here too. Raises when the record could not be stored."""
