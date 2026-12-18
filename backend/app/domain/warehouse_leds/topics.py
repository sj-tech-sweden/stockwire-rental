"""The MQTT topic base of an LED controller: ``[<warehouse id>/]<topic suffix or controller id>``.

A controller works at the site its locations are in, and a site can carry its own warehouse id
(Settings > Sites). The id goes between the topic prefix and the controller, so two warehouses
can run on one broker with the same controller names. A site without a warehouse id keeps the
topics a controller has always had, so nothing already flashed changes. (The global
``MQTT_WAREHOUSE_ID`` setting was never put in a topic and still is not: using it would re-topic
every installed controller.)

A controller assigned to locations at several sites uses the site of its lowest-numbered location.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.models import Site
from app.domain.inventory.sites import site_of_zone_id
from app.domain.warehouse_leds.models import LEDController, LEDControllerZone

# One topic level: nothing that MQTT treats as a separator or wildcard.
WAREHOUSE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def warehouse_id_for(db: Session, controller: LEDController) -> str | None:
    """The warehouse id of the site a controller works at, or None when that site has none."""
    zone_id = db.scalar(
        select(LEDControllerZone.zone_id)
        .where(LEDControllerZone.controller_id == controller.id)
        .order_by(LEDControllerZone.zone_id)
        .limit(1)
    )
    site_id = site_of_zone_id(db, zone_id)
    if site_id is None:
        return None
    site = db.get(Site, site_id)
    value = (site.mqtt_warehouse_id or "").strip() if site is not None else ""
    return value or None


def topic_base(db: Session, controller: LEDController) -> str:
    """The part of a controller's topics after the prefix: what the publish helpers take."""
    suffix = controller.topic_suffix or controller.controller_id
    warehouse = warehouse_id_for(db, controller)
    return f"{warehouse}/{suffix}" if warehouse else suffix
