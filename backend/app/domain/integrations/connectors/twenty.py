"""Twenty CRM connector: companies, persons and jobs (as opportunities)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.orm import Session

from app.domain.customers.models import Company, Person
from app.domain.integrations.connectors.base import ApplyResult
from app.domain.integrations.links import linked_to
from app.domain.integrations.twenty_client import TwentyClient
from app.domain.jobs.models import Job

logger = logging.getLogger(__name__)

# Twenty's name for each of our entity types.
REMOTE_OBJECTS = {"company": "companies", "person": "people", "job": "opportunities"}


class TwentyConnector:
    system = "twenty"
    entity_types = ("company", "person", "job")
    # The Twenty outbound functions write their own sync log rows.
    logs_itself = True

    def __init__(self, client: TwentyClient) -> None:
        self.client = client

    def model(self, entity_type: str) -> type:
        return {"company": Company, "person": Person, "job": Job}[entity_type]

    def payload(self, entity_type: str, record: Any) -> dict[str, Any]:
        from app.domain.integrations import sync_engine

        mapping = {
            "company": sync_engine._company_to_company_payload,
            "person": sync_engine._person_to_person_payload,
            "job": sync_engine._job_to_opportunity_payload,
        }
        return mapping[entity_type](record)

    async def push(self, db: Session, entity_type: str, record: Any) -> str | None:
        from app.domain.integrations import sync_engine

        outbound = {
            "company": sync_engine.sync_company_outbound,
            "person": sync_engine.sync_person_outbound,
            "job": sync_engine.sync_job_outbound,
        }[entity_type]
        await outbound(db, self.client, record)
        return record.external_reference if record.external_source == "twenty" else None

    # -- inbound ---------------------------------------------------------------

    async def pull_changes(self, entity_type: str, since: Any = None) -> AsyncIterator[list[dict[str, Any]]]:
        """Pages of Twenty records of this type. The REST read used here cannot filter by change
        time, so ``since`` is not used and every record is read each run."""
        from app.domain.integrations.sync_engine import SYNC_PAGE_SIZE

        object_name = REMOTE_OBJECTS[entity_type]
        offset = 0
        while True:
            data = await self.client.list_objects(object_name, limit=SYNC_PAGE_SIZE, offset=offset)
            records = [edge.get("node", edge) for edge in _page(data, object_name)]
            if not records:
                return
            yield records
            if len(records) < SYNC_PAGE_SIZE:
                return
            offset += SYNC_PAGE_SIZE

    async def apply(self, db: Session, entity_type: str, remote: dict[str, Any]) -> ApplyResult:
        """Store one Twenty record. A company or person that Twenty created here is written back
        once, so Twenty gets our own fields too; a failed write-back does not undo the import."""
        from app.domain.integrations import sync_engine

        if entity_type == "job":
            # Jobs are ours: only an opportunity that matches a job is applied, none is created.
            return "updated" if await sync_engine.sync_job_inbound(db, self.client, remote) else "ignored"

        inbound, outbound = {
            "company": (sync_engine.sync_company_inbound, sync_engine.sync_company_outbound),
            "person": (sync_engine.sync_person_inbound, sync_engine.sync_person_outbound),
        }[entity_type]
        created = await inbound(db, self.client, remote)
        if not created:
            return "updated"
        try:
            model = self.model(entity_type)
            entity = db.query(model).filter(linked_to(model, entity_type, "twenty", str(remote.get("id")))).first()
            if entity:
                await outbound(db, self.client, entity, force=True)
        except Exception:
            # The import is already committed. Clear a failed session so the next record is not hit by it.
            db.rollback()
            logger.warning(
                "Write-back of stockwire fields failed for %s %s (inbound sync succeeded)",
                entity_type,
                remote.get("id"),
                exc_info=True,
            )
        return "created"


def _page(data: dict[str, Any], object_name: str) -> list[dict[str, Any]]:
    """The records of one Twenty list response, whichever shape it came in."""
    value = data.get("data", [])
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        inner = value.get(object_name, value)
        if isinstance(inner, dict):
            inner = inner.get("edges", inner)
        return inner if isinstance(inner, list) else []
    return []
