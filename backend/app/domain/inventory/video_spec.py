"""Modeling support for video devices in ``Product.specs``.

Stagewire's video side needs more than the flat ``specs.inputs`` / ``specs.outputs``
counts used for audio products: a switcher has a number of M/E buses, keyers and
auxiliary outputs, multiviewers with their own layouts, and a vendor-specific
tally/sync transport. This module adds an optional, structured ``specs.video``
block for that data, mirroring the ``specs.mixer`` / ``specs.stagebox`` models in
:mod:`app.domain.inventory.mixer_spec` and
:mod:`app.domain.inventory.stagebox_spec`.

The block lives in the existing free-form JSON ``specs`` column, so no database
migration is required and existing flat catalog fields stay untouched. Parsing is
deliberately lenient: a missing ``video`` block yields ``None``, and malformed or
unknown fields within it degrade to ``None`` / empty defaults instead of raising.
This lets a partially-filled vendor catalog entry still be imported.

Counts are clamped to documented maxima rather than rejected: a typo such as
``me_count=900`` becomes the maximum rather than dropping the whole block. Only
``role`` is a closed vocabulary; tally/sync protocols and system standards are
kept as open (normalized) strings because vendors keep adding new ones.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

# Closed role vocabulary shared with stagewire's video device roles. Anything
# outside this set is treated as unknown (None), rather than silently mapped to
# "other" - "other" is an explicit choice made by the catalog editor.
VIDEO_ROLES: frozenset[str] = frozenset(
    {"switcher", "recorder", "player", "encoder", "converter", "camera", "display", "other"}
)
VIDEO_ROLE_OPTIONS: list[str] = [
    "switcher",
    "recorder",
    "player",
    "encoder",
    "converter",
    "camera",
    "display",
    "other",
]

# Sane upper bounds. They are generous enough for real hardware but stop a bad
# catalog value from producing an absurd device configuration downstream.
_COUNT_MAXIMA: dict[str, int] = {
    "me_count": 16,
    "usk_per_me": 64,
    "dsk_count": 16,
    "media_players": 64,
    "aux_count": 256,
    "windows": 256,
    "id": 1024,
}


def _coerce_text(value: Any) -> str | None:
    """Lowercase/trim a string; non-strings and blanks become ``None``."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text or None


def _coerce_count(value: Any, maximum: int) -> int | None:
    """Coerce a numeric-ish value to ``0..maximum``; unusable values become ``None``.

    Negative numbers clamp to zero and oversized numbers clamp to ``maximum`` so
    a single bad count never invalidates the rest of the video block.
    """
    if value is None or isinstance(value, (dict, list, tuple)):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0, min(number, maximum))


def _coerce_bool(value: Any, default: bool = False) -> bool:
    """Coerce common JSON/string truthy spellings, falling back to ``default``."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "1", "yes", "y", "on"}:
            return True
        if text in {"false", "0", "no", "n", "off"}:
            return False
    return default


def _coerce_string_list(value: Any) -> list[str]:
    """Normalize a list of strings (or a single string) into a clean list."""
    values = value if isinstance(value, (list, tuple)) else [value]
    return [text for item in values if (text := _coerce_text(item)) is not None]


class MultiView(BaseModel):
    """One multiviewer output and the layouts it supports."""

    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    name: str | None = None
    windows: int | None = None
    supported_layouts: list[str] = Field(default_factory=list)
    configurable_layout: bool = False

    @field_validator("id", "windows", mode="before")
    @classmethod
    def _counts(cls, value: Any, info: ValidationInfo) -> int | None:
        return _coerce_count(value, _COUNT_MAXIMA[info.field_name])

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, value: Any) -> str | None:
        # Names are display labels: trim them, but preserve case/spacing.
        return value.strip() if isinstance(value, str) and value.strip() else None

    @field_validator("supported_layouts", mode="before")
    @classmethod
    def _layouts(cls, value: Any) -> list[str]:
        return _coerce_string_list(value)

    @field_validator("configurable_layout", mode="before")
    @classmethod
    def _configurable(cls, value: Any) -> bool:
        return _coerce_bool(value)


class VideoSpec(BaseModel):
    """Structured video capabilities, stored as ``specs.video``."""

    model_config = ConfigDict(extra="ignore")

    role: str | None = None
    system_standards: list[str] = Field(default_factory=list)
    per_input_scalers: bool = False
    me_count: int | None = None
    usk_per_me: int | None = None
    dsk_count: int | None = None
    media_players: int | None = None
    aux_count: int | None = None
    multiviews: list[MultiView] = Field(default_factory=list)
    tally_protocol: str | None = None
    sync_driver: str | None = None

    @field_validator("role", mode="before")
    @classmethod
    def _role(cls, value: Any) -> str | None:
        text = _coerce_text(value)
        return text if text in VIDEO_ROLES else None

    @field_validator(
        "me_count", "usk_per_me", "dsk_count", "media_players", "aux_count", mode="before"
    )
    @classmethod
    def _counts(cls, value: Any, info: ValidationInfo) -> int | None:
        return _coerce_count(value, _COUNT_MAXIMA[info.field_name])

    @field_validator("system_standards", mode="before")
    @classmethod
    def _standards(cls, value: Any) -> list[str]:
        return _coerce_string_list(value)

    @field_validator("per_input_scalers", mode="before")
    @classmethod
    def _scalers(cls, value: Any) -> bool:
        return _coerce_bool(value)

    @field_validator("multiviews", mode="before")
    @classmethod
    def _multiviews(cls, value: Any) -> list[Any]:
        # Skip junk entries rather than failing the whole block: catalog data is
        # often hand-entered and one bad row should not hide a valid device.
        if not isinstance(value, (list, tuple)):
            return []
        return [entry for entry in value if isinstance(entry, (dict, MultiView))]

    @field_validator("tally_protocol", "sync_driver", mode="before")
    @classmethod
    def _protocol(cls, value: Any) -> str | None:
        # Open vocabulary: keep vendor-specific protocols, only normalize casing.
        return _coerce_text(value)


def parse_video_spec(specs: Any) -> VideoSpec | None:
    """Extract and validate ``specs.video``.

    Returns ``None`` when there is no video block or when it is not a mapping, so
    callers can safely treat the block as optional. Fields inside a mapping are
    normalized leniently by :class:`VideoSpec` instead of raising.
    """
    if not isinstance(specs, dict):
        return None
    video = specs.get("video")
    if not isinstance(video, dict):
        return None
    try:
        return VideoSpec(**video)
    except Exception:  # noqa: BLE001 - lenient: malformed video data yields None
        return None


def normalize_video_spec(specs: Any) -> dict | None:
    """Return a clean, JSON-serializable video dict for API responses.

    Drops unset (``None``) fields so the payload stays compact. Returns ``None``
    when no valid video block is present.
    """
    video = parse_video_spec(specs)
    if video is None:
        return None
    return video.model_dump(exclude_none=True, mode="json")
