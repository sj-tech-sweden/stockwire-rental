"""Eventory connector: a job as a booking (job, pack list and rentals) on one Eventory instance.

Eventory has several instances, so a connector is built for one of them (``instance_id``) and
the link it records carries that id. ``create_booking`` and ``update_booking`` are what the job
endpoints call, in the same order of checks and with the same errors as before; ``push`` is the
connector-interface entry that does one or the other, under a per-job lock.

The booking id is stored as soon as Eventory has created the job, so a create that fails part
way is finished by the next ``update_booking`` (it adds the missing pack list and rentals)
instead of creating a second job. The auto-sync outbound stage is not used with this connector
yet: it does not know about instances.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin
from urllib.request import Request

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.domain.integrations.connectors.base import SyncBusy
from app.domain.integrations.eventory import protocol
from app.domain.integrations.eventory.instance import InstanceConnection, find_instance
from app.domain.integrations.job_runner import job_lock
from app.domain.integrations.links import (
    ExternalLinkConflict,
    get_link,
    payload_hash,
    record_sync,
    set_link,
)
from app.domain.integrations.models import ExternalLink
from app.domain.jobs.models import Job, JobRequirement

SYSTEM = "eventory"


def legacy_booking_ids(job: Job) -> dict[str, str]:
    """The legacy ``eventory_job_ids`` column as a dict, or {} when it is empty or unreadable."""
    if not job.eventory_job_ids:
        return {}
    try:
        value = json.loads(job.eventory_job_ids)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


class EventoryConnector:
    system = SYSTEM
    entity_types = ("job",)

    def __init__(self, db: Session, instance_id: str) -> None:
        self.db = db
        self.instance_id = instance_id

    # -- the connector interface ------------------------------------------------

    def model(self, entity_type: str) -> type:
        return {"job": Job}[entity_type]

    def payload(self, entity_type: str, record: Any) -> dict[str, Any]:
        """What a booking sends for this instance: the job's name and dates and its Eventory rentals."""
        if entity_type != "job":
            raise KeyError(entity_type)
        quantities: dict[str, int] = {}
        for req in self.rental_requirements(record):
            rental_id = self.rental_id(req)
            if rental_id:  # a line without an Eventory rental id is never sent
                quantities[rental_id] = quantities.get(rental_id, 0) + (req.quantity_required or 0)
        rentals = sorted(quantities.items())
        return {
            "name": record.job_code,
            "start_date": record.start_date.isoformat() if record.start_date else None,
            "end_date": record.end_date.isoformat() if record.end_date else None,
            "rentals": rentals,
        }

    async def push(self, db: Session, entity_type: str, record: Any) -> str | None:
        """Create the booking, or update it when the job already has one on this instance."""
        if entity_type != "job":
            raise KeyError(entity_type)

        def run() -> str:
            with job_lock(f"eventory-job-{record.id}-{self.instance_id}") as claimed:
                if not claimed:
                    raise SyncBusy(f"job {record.id} is already being synced to Eventory")
                if self.booking_id(record):
                    return self.update_booking(record)
                return self.create_booking(record)

        return await run_in_threadpool(run)

    # -- helpers ---------------------------------------------------------------

    def _instance(self) -> dict[str, Any]:
        instance = find_instance(self.db, self.instance_id)
        if instance is None:
            raise HTTPException(status_code=404, detail="Eventory instance not found")
        return instance

    def rental_requirements(self, job: Job) -> list[JobRequirement]:
        """The job's requirements for rental products that belong to this instance."""
        requirements = list(
            self.db.scalars(
                select(JobRequirement)
                .where(JobRequirement.job_id == job.id)
                .options(selectinload(JobRequirement.product))
            ).all()
        )
        return [
            r
            for r in requirements
            if r.product
            and r.product.is_rental_product
            and r.product.external_reference
            and r.product.external_reference.startswith(f"{self.instance_id}:")
        ]

    @staticmethod
    def rental_id(requirement: JobRequirement) -> str:
        external_ref = requirement.product.external_reference or ""
        return external_ref.split(":", 1)[1] if ":" in external_ref else ""

    def booking_id(self, job: Job) -> str | None:
        """The Eventory job id on this instance: the link row first, then the legacy JSON column."""
        link = get_link(self.db, "job", job.id, SYSTEM, self.instance_id)
        if link is not None:
            return link.external_id
        return legacy_booking_ids(job).get(self.instance_id) or None

    def _check_link_free(self, job: Job, eventory_job_id: str) -> None:
        """Refuse before calling Eventory when this booking id is already linked to another job."""
        owner = self.db.scalar(
            select(ExternalLink).where(
                ExternalLink.system == SYSTEM,
                ExternalLink.instance_id == self.instance_id,
                ExternalLink.entity_type == "job",
                ExternalLink.external_id == eventory_job_id,
            )
        )
        if owner is not None and owner.entity_id != job.id:
            raise HTTPException(
                status_code=409,
                detail=f"{SYSTEM} id {eventory_job_id} is already linked to job {owner.entity_id}",
            )

    def _remember_booking(self, job: Job, eventory_job_id: str) -> None:
        """Store the booking id in the legacy column and in external_links, with the sync time."""
        ids = legacy_booking_ids(job)
        ids[self.instance_id] = eventory_job_id
        job.eventory_job_ids = json.dumps(ids)
        try:
            link = set_link(self.db, "job", job.id, SYSTEM, eventory_job_id, instance_id=self.instance_id)
        except ExternalLinkConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        record_sync(link, payload_hash(self.payload("job", job)))

    # -- the booking flows -----------------------------------------------------

    def create_booking(self, job: Job) -> str:
        """Create the booking on this instance. The caller commits."""
        instance = self._instance()
        if not instance.get("create_jobs"):
            raise HTTPException(status_code=400, detail="Job creation is disabled for this Eventory instance")

        rental_customer_id = str(instance.get("rental_customer_id") or "").strip()
        if not rental_customer_id:
            raise HTTPException(
                status_code=400, detail="Rental customer ID is not configured for this Eventory instance"
            )

        connection = InstanceConnection.from_instance(instance)
        headers = connection.headers()

        rental_reqs = self.rental_requirements(job)
        if not rental_reqs:
            raise HTTPException(status_code=400, detail="No Eventory rental products found for this instance")

        if not job.start_date or not job.end_date:
            raise HTTPException(
                status_code=400,
                detail="Job must have start and end dates to create an Eventory booking. Please set dates on the job first.",
            )

        eventory_job_id = protocol.create_job(connection.api_url, headers, job, rental_customer_id)
        # Keep the id now: if the pack list or a rental fails, the next update_booking finishes
        # the booking instead of a retry creating a second Eventory job.
        self._remember_booking(job, eventory_job_id)
        self.db.commit()

        pack_list_id = protocol.create_pack_list(connection.api_url, headers, eventory_job_id, job.job_code)
        for req in rental_reqs:
            eventory_rental_id = self.rental_id(req)
            if not eventory_rental_id:
                continue
            protocol.add_pack_list_rental(
                connection.api_url, headers, pack_list_id, eventory_rental_id, req.quantity_required
            )

        self._remember_booking(job, eventory_job_id)  # refreshes the payload hash and sync time
        return eventory_job_id

    def update_booking(self, job: Job) -> str:
        """Update the existing booking on this instance. The caller commits."""
        if not job.start_date or not job.end_date:
            raise HTTPException(
                status_code=400,
                detail="Job must have start and end dates to update an Eventory booking.",
            )

        eventory_job_id = self.booking_id(job)
        if not eventory_job_id:
            raise HTTPException(
                status_code=400, detail="No Eventory booking found for this instance. Create one first."
            )

        self._check_link_free(job, eventory_job_id)
        connection = InstanceConnection.from_instance(self._instance())
        headers = connection.headers()

        rental_reqs = self.rental_requirements(job)
        protocol.update_job(connection.api_url, headers, eventory_job_id, job)
        pack_list_id = protocol.get_or_create_pack_list(connection.api_url, headers, eventory_job_id, job.job_code)
        protocol.sync_pack_list_rentals(connection.api_url, headers, pack_list_id, rental_reqs, self.instance_id)

        self._remember_booking(job, eventory_job_id)
        return eventory_job_id

    def job_exists(self, eventory_job_id: str) -> bool:
        """Whether this Eventory job id exists on the instance. Any problem counts as not found."""
        instance = find_instance(self.db, self.instance_id)
        if instance is None:
            return False
        connection = InstanceConnection.from_instance(instance)
        try:
            headers = connection.headers(content_type=False)
        except Exception:  # noqa: BLE001 - a token failure means we cannot confirm it
            return False

        job_url = urljoin(connection.api_url.rstrip("/") + "/", f"jobs/{eventory_job_id}")
        req = Request(job_url, headers=headers, method="GET")
        try:
            with protocol._open(req, timeout=10) as resp:
                if getattr(resp, "status", 200) != 200:
                    return False
                data = json.loads(resp.read().decode("utf-8") or "{}")
                return bool(data.get("id"))
        except Exception:  # noqa: BLE001 - network or parsing error: treat as not found
            return False
