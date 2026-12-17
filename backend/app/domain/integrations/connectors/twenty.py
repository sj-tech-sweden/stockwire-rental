"""Twenty CRM connector: companies, persons and jobs (as opportunities)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.domain.customers.models import Company, Person
from app.domain.integrations.twenty_client import TwentyClient
from app.domain.jobs.models import Job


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
