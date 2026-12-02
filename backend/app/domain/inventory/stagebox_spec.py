"""Modeling support for digital/analog stageboxes in ``Product.specs``.

Stagewire reads flat ``specs.sb_inputs`` / ``specs.sb_outputs`` counts from stagebox
products, which works for analog boxes but fails to capture the real digital transport
of a modern stagebox (Allen & Heath AR2412 / AB168 / DX168 / GX4816, a Dante / AES50 /
AVB / MADI box) where the digital link is a protocol (dSnake, Dante, …) carrying a
separate in/out channel count, decoupled from the physical XLR socket inventory.

The existing ``specs.sb_inputs`` / ``specs.sb_outputs`` / ``specs.connectors`` keys are
left intact for backwards compatibility and catalog filtering. This module adds an
optional, structured ``specs.stagebox`` block carrying the digital I/O, mirroring the
``specs.mixer`` model in :mod:`app.domain.inventory.mixer_spec`.

The ``stagebox`` block is stored inside the existing free-form JSON ``specs`` blob, so no
database migration is required. All parsing here is intentionally lenient: malformed or
partial data yields ``None`` rather than raising, matching the defensive normalizers
already used for connectors / power inlet / mixer.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Shared digital-transport vocabulary. Kept identical to stagewire's digital-connector set
# ({dsnake, dante, aes50, avb, madi}) so import mapping between the two repos is stable.
# Mixer expansion cards (io_card / option_card / waves / other) are intentionally excluded
# here: a stagebox's digital links are point-to-point or network transports, not console cards.
DIGITAL_PROTOCOLS: frozenset[str] = frozenset({"dsnake", "dante", "aes50", "avb", "madi"})
DIGITAL_PROTOCOL_OPTIONS: list[str] = ["dsnake", "dante", "aes50", "avb", "madi"]


# What a digital link port does in a chain (consumed by stagewire's dSnake chain model, where
# a cable always joins a box's ``uplink`` to a parent's ``downlink`` or ``monitor`` port):
#   uplink   attaches the box to its parent (a stagebox's dSNAKE port, a personal monitor's input)
#   downlink offers a chain downstream (a console's dSNAKE/SLink port, a stagebox's EXPANDER port)
#   monitor  feeds a personal monitor system (a MONITOR port)
DIGITAL_PORT_ROLES: frozenset[str] = frozenset({"uplink", "downlink", "monitor"})
DIGITAL_PORT_ROLE_OPTIONS: list[str] = ["uplink", "downlink", "monitor"]
# The kind of device a product is for stagewire, so it does not have to guess from the name.
DEVICE_CLASSES: frozenset[str] = frozenset({"stagebox", "mixer", "personal_monitor"})
DEVICE_CLASS_OPTIONS: list[str] = ["stagebox", "mixer", "personal_monitor"]
# A typed cable length above this is a typo, not a long cable (matches stagewire's own bound).
MAX_CABLE_M = 1000.0


def clean_role(value: Any) -> str | None:
    """A known port role, else ``None``: an unknown or garbled role must not drop the whole port."""
    return value if isinstance(value, str) and value in DIGITAL_PORT_ROLES else None


def clean_cable_m(value: Any) -> float | None:
    """The per-hop cable length limit in metres, or ``None`` when absent or not a sane number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 < value <= MAX_CABLE_M else None


class StageboxDigitalPort(BaseModel):
    """A single digital transport on a stagebox (in/out channel counts kept separate)."""

    model_config = ConfigDict(extra="ignore")

    protocol: str | None = None
    channels_in: int | None = None
    channels_out: int | None = None
    # Optional interface name (e.g. "dSnake", "dSnake Expander"). Carried through to stagewire's
    # Port.label so an imported product's channels are labelled instead of a bare connector.
    name: str | None = None
    # Capabilities for chained links (dSnake): what the port does, and the longest cable the
    # manufacturer allows on this hop. Both optional; unknown values are dropped, not rejected.
    role: str | None = None
    max_cable_m: float | None = None

    @field_validator("role", mode="before")
    @classmethod
    def _role(cls, value: Any) -> str | None:
        return clean_role(value)

    @field_validator("max_cable_m", mode="before")
    @classmethod
    def _max_cable_m(cls, value: Any) -> float | None:
        return clean_cable_m(value)


class StageboxSpec(BaseModel):
    """Structured digital I/O for a stagebox, stored as ``specs.stagebox``."""

    model_config = ConfigDict(extra="ignore")

    digital_io: list[StageboxDigitalPort] = Field(default_factory=list)


def parse_stagebox_spec(specs: Any) -> StageboxSpec | None:
    """Extract and validate ``specs.stagebox``.

    Returns ``None`` when there is no stagebox block or when the data is malformed, so
    callers can safely treat the block as optional.
    """
    if not isinstance(specs, dict):
        return None
    stagebox = specs.get("stagebox")
    if stagebox is None or not isinstance(stagebox, dict):
        return None
    try:
        return StageboxSpec(**stagebox)
    except Exception:  # noqa: BLE001 - lenient: malformed stagebox data yields None
        return None


def normalize_stagebox_spec(specs: Any) -> dict | None:
    """Return a clean, JSON-serializable stagebox dict for API responses.

    Drops unset (``None``) fields so the payload stays compact. Returns ``None`` when no
    valid stagebox block is present.
    """
    stagebox = parse_stagebox_spec(specs)
    if stagebox is None:
        return None
    return stagebox.model_dump(exclude_none=True, mode="json")


def normalize_device_class(specs: Any) -> str | None:
    """``specs.device_class`` when it is one of the known classes, else ``None``."""
    if not isinstance(specs, dict):
        return None
    value = specs.get("device_class")
    return value if isinstance(value, str) and value in DEVICE_CLASSES else None
