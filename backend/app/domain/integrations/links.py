"""One place for a record's ids in external systems (see ExternalLink).

The sync code reads and writes links through these functions. The legacy columns
(Job.external_reference, projects.productionplanner_project_id, ...) are still
written alongside them for one release.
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


def record_sync(link: ExternalLink, last_hash: str) -> None:
    """Remember what was last synced for this link."""
    link.last_hash = last_hash
    link.last_synced_at = datetime.now(UTC)


def payload_hash(payload: dict[str, Any]) -> str:
    """Stable hash of the fields that are synced. Equal payloads give equal hashes."""
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()
