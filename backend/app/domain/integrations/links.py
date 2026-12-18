"""One place for a record's ids in external systems (see ExternalLink).

The sync code reads and writes links through these functions. Some per-integration
columns remain (Job/Company/Person.external_source and external_reference for Twenty,
productionplanner_project_id); the Eventory and Twenty-rental job columns are gone.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.integrations.models import ExternalLink


class ExternalLinkConflict(ValueError):
    """The external id already belongs to another record of the same type."""


def get_link(
    db: Session, entity_type: str, entity_id: int, system: str, instance_id: str = ""
) -> ExternalLink | None:
    return db.scalar(
        select(ExternalLink).where(
            ExternalLink.entity_type == entity_type,
            ExternalLink.entity_id == entity_id,
            ExternalLink.system == system,
            ExternalLink.instance_id == instance_id,
        )
    )


def links_for(db: Session, entity_type: str, entity_id: int) -> list[ExternalLink]:
    return list(
        db.scalars(
            select(ExternalLink)
            .where(ExternalLink.entity_type == entity_type, ExternalLink.entity_id == entity_id)
            .order_by(ExternalLink.system, ExternalLink.instance_id)
        ).all()
    )


def unified_job_links(job: Any) -> list[dict[str, Any]]:
    """Every external id of a job in one list, for the job page.

    Writers do not all go through ``external_links`` yet: Eventory ids, the Twenty rental
    job, the ProductionPlanner project and a job's Twenty/subrental link still live in
    their own columns, and other apps' ids in ``job_external_links``. This reads them all,
    so the list is complete for jobs created after the links migration too. A row in
    ``external_links`` wins over a column for the same (system, instance). Read-only.

    Each item: system, instance_id, external_id, last_synced_at, origin ("sync" for the
    systems this app syncs with, "app" for another app's id for the job).
    """
    items: dict[tuple[str, str], dict[str, Any]] = {}

    def add(system: str, instance_id: str, external_id: Any, origin: str, last_synced_at: Any = None) -> None:
        value = str(external_id or "").strip()
        if not system or not value:
            return
        items.setdefault(
            (system, instance_id),
            {
                "system": system,
                "instance_id": instance_id,
                "external_id": value,
                "last_synced_at": last_synced_at,
                "origin": origin,
            },
        )

    for link in job.links:
        add(link.system, link.instance_id or "", link.external_id, "sync", link.last_synced_at)

    add(job.external_source or "", "", job.external_reference, "sync")
    add("productionplanner", "", job.productionplanner_project_id, "sync")
    for link in job.external_links:
        add(link.source, "", link.reference, "app")

    return sorted(items.values(), key=lambda item: (item["origin"], item["system"], item["instance_id"]))


def set_link(
    db: Session,
    entity_type: str,
    entity_id: int,
    system: str,
    external_id: str,
    instance_id: str = "",
) -> ExternalLink:
    """Create or update the link. Raises ExternalLinkConflict when the external id
    already points at a different record."""
    owner = db.scalar(
        select(ExternalLink).where(
            ExternalLink.system == system,
            ExternalLink.instance_id == instance_id,
            ExternalLink.entity_type == entity_type,
            ExternalLink.external_id == external_id,
        )
    )
    if owner is not None and owner.entity_id != entity_id:
        raise ExternalLinkConflict(
            f"{system} id {external_id} is already linked to {entity_type} {owner.entity_id}"
        )
    link = get_link(db, entity_type, entity_id, system, instance_id)
    if link is None:
        link = ExternalLink(
            entity_type=entity_type,
            entity_id=entity_id,
            system=system,
            instance_id=instance_id,
            external_id=external_id,
        )
        db.add(link)
    else:
        link.external_id = external_id
    db.flush()
    return link


def linked_id(record: Any, system: str, instance_id: str = "") -> str | None:
    """The record's id in ``system``, from its loaded links (None when it has no link)."""
    for link in record.links:
        if link.system == system and (link.instance_id or "") == instance_id:
            return link.external_id
    return None


def remember_link(
    db: Session, entity_type: str, record: Any, system: str, external_id: str, instance_id: str = ""
) -> ExternalLink:
    """set_link for a loaded record, refreshing its ``links`` so the new id reads back at once."""
    link = set_link(db, entity_type, record.id, system, external_id, instance_id)
    db.expire(record, ["links"])
    return link


def forget_link(db: Session, entity_type: str, record: Any, system: str, instance_id: str = "") -> None:
    """Remove the record's link to ``system`` (for example after the other side deleted it)."""
    link = get_link(db, entity_type, record.id, system, instance_id)
    if link is not None:
        db.delete(link)
        db.flush()
    db.expire(record, ["links"])


def linked_to(
    model: Any, entity_type: str, system: str, external_id: str | None = None, instance_id: str | None = ""
):
    """A filter for records of ``model`` linked to ``system`` (to this id when given; to any
    instance of it when ``instance_id`` is None)."""
    conditions = [ExternalLink.entity_type == entity_type, ExternalLink.system == system]
    if instance_id is not None:
        conditions.append(ExternalLink.instance_id == instance_id)
    if external_id is not None:
        conditions.append(ExternalLink.external_id == str(external_id))
    return model.id.in_(select(ExternalLink.entity_id).where(*conditions))


# Systems whose link a product shows as its external source. Eventory and partner products are
# per instance: the link's instance_id is the instance and external_id the remote id, and the
# old "instance:id" reference is rebuilt from the two.
PRODUCT_SYSTEMS = ("eventory", "stockwire", "hirehop")
INSTANCE_SYSTEMS = ("eventory", "stockwire")


def split_product_reference(source: str, reference: str) -> tuple[str, str]:
    """(instance_id, external_id) for an old-style source and reference."""
    if source in INSTANCE_SYSTEMS and ":" in reference:
        instance_id, external_id = reference.split(":", 1)
        return instance_id, external_id
    return "", reference


def product_reference(system: str, instance_id: str, external_id: str) -> str:
    return f"{instance_id}:{external_id}" if system in INSTANCE_SYSTEMS and instance_id else external_id


def set_product_link(db: Session, product: Any, source: str, reference: str) -> ExternalLink:
    """Link a product to its record in ``source``, given the old-style "instance:id" reference."""
    instance_id, external_id = split_product_reference(source, reference)
    return remember_link(db, "product", product, source, external_id, instance_id)


def record_sync(link: ExternalLink, last_hash: str) -> None:
    """Remember what was last synced for this link."""
    link.last_hash = last_hash
    link.last_synced_at = datetime.now(UTC)


def payload_hash(payload: dict[str, Any]) -> str:
    """Stable hash of the fields that are synced. Equal payloads give equal hashes."""
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()
