from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.inventory.schemas import BulkJobOutRead, OwnerUnits, ScanCandidate, ScannedCase
from app.domain.jobs.schemas import UnitsOnJob

WIDGET_IDS = (
    "packing_today",
    "this_week",
    "case_alerts",
    "returns_due",
    "shortages",
    "live_activity",
    "system_health",
    "inventory_counts",
    "jobs_overview",
    "low_availability",
    "led_snapshot",
    "crew_availability",
    "offline_queue",
    "utilisation",
    "idle_stock",
    "shrinkage",
)
WidgetId = Literal[
    "packing_today",
    "this_week",
    "case_alerts",
    "returns_due",
    "shortages",
    "live_activity",
    "system_health",
    "inventory_counts",
    "jobs_overview",
    "low_availability",
    "led_snapshot",
    "crew_availability",
    "offline_queue",
    "utilisation",
    "idle_stock",
    "shrinkage",
]
WidgetSpan = Literal["compact", "wide", "full"]


class WidgetLayoutItem(BaseModel):
    id: WidgetId
    visible: bool = True
    span: WidgetSpan = "compact"


class SavedFilter(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    search: str = Field(default="", max_length=200)
    statuses: list[str] = Field(default_factory=list, max_length=10)


class WarehousePreferencesRead(BaseModel):
    layout: list[WidgetLayoutItem]
    saved_filters: list[SavedFilter] = Field(default_factory=list)
    active_filter_id: str | None = None
    updated_at: datetime | None = None


class WarehousePreferencesUpdate(BaseModel):
    layout: list[WidgetLayoutItem]
    saved_filters: list[SavedFilter] = Field(default_factory=list, max_length=20)
    active_filter_id: str | None = None

    @field_validator("layout")
    @classmethod
    def _unique_widgets(cls, value: list[WidgetLayoutItem]) -> list[WidgetLayoutItem]:
        ids = [item.id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("Each widget may appear only once in the layout")
        return value


class JobProgress(BaseModel):
    job_id: int
    job_code: str
    description: str | None = None
    venue_name: str | None = None
    status: str
    start_date: date
    end_date: date
    buffered_start: date
    buffered_end: date
    lines_total: int
    lines_complete: int
    units_needed: int
    units_packed: int


class CaseAlertOverlap(BaseModel):
    job_id: int
    job_code: str
    needed: int
    shortfall: int
    reclaimable_units: int


class CaseAlert(BaseModel):
    job_id: int
    job_code: str
    product_id: int
    product_name: str
    excess_units: int
    carried_units: int
    overlapping_jobs: list[CaseAlertOverlap]


class ReturnDue(BaseModel):
    job_id: int
    job_code: str
    description: str | None = None
    venue_name: str | None = None
    status: str
    end_date: date
    buffered_end: date
    units_out: int
    lines_out: int


class ShortageItem(BaseModel):
    job_id: int
    job_code: str
    start_date: date
    product_id: int
    product_name: str
    needed: int
    available: int
    shortfall: int


class ActivityItem(BaseModel):
    id: int
    created_at: datetime
    action: str
    success: bool
    message: str
    # Stable id and values for `message`, so the widget shows it in the
    # reader's language (see InventoryScanResponse).
    message_code: str | None = None
    message_params: dict = Field(default_factory=dict)
    scan_code: str | None = None
    job_id: int | None = None
    job_code: str | None = None


class WarehouseDashboardRead(BaseModel):
    today: date
    week_start: date
    week_end: date
    buffers: dict[str, int]
    generated_at: datetime
    packing_today: list[JobProgress]
    this_week: list[JobProgress]
    case_alerts: list[CaseAlert]
    returns_due: list[ReturnDue]
    shortages: list[ShortageItem]
    live_activity: list[ActivityItem]


class PackingScanRequest(BaseModel):
    scan_id: str = Field(min_length=8, max_length=64)
    scan_code: str = Field(min_length=1, max_length=255)
    client_id: str | None = Field(default=None, max_length=64)
    # Units of a bulk product. Left out, a bulk scan comes back as
    # "needs_quantity"; send the same scan_id again with the quantity.
    quantity: int | None = Field(default=None, ge=1, le=100000)
    # Whose units (see InventoryScanRequest).
    owner_crew_id: int | None = Field(default=None, ge=0)
    # The case that is open on this client, and whether this scan opens one (see InventoryScanRequest).
    into_case: str | None = Field(default=None, max_length=255)
    open_case: bool = False
    # The code of the job the gear comes straight from (see InventoryScanRequest).
    from_job: str | None = Field(default=None, max_length=50)


class CaseContentLine(BaseModel):
    """A device, or a number of units of a product without devices."""

    device_id: int | None = None
    asset_tag: str | None = None
    product_id: int
    product_name: str
    quantity: int = 1
    is_case: bool = False
    # "out", "returned" or "missing". Units are "out" as long as any of the product is out on the job.
    state: str = "out"
    # Set on something returned that went straight on to another job.
    moved_to_job_code: str | None = None


class PackedCase(BaseModel):
    case_device_id: int
    asset_tag: str
    product_name: str
    # The case this one is packed in.
    parent_case_device_id: int | None = None
    # As on a line, or "not_out" when things were packed in a case that isn't scanned out to the job.
    state: str
    moved_to_job_code: str | None = None
    # What is directly in it. Cases in it are here too, and have an entry of their own.
    lines: list[CaseContentLine]


class JobCasesRead(BaseModel):
    job_id: int
    cases: list[PackedCase]
    loose: list[CaseContentLine]


class CaseMoveRequest(BaseModel):
    """Put something that is out on the job in another case, or take it out (no ``to_case_id``).

    Give ``device_id``, or ``product_id`` with a quantity and the case the units are in now."""

    device_id: int | None = None
    product_id: int | None = None
    quantity: int | None = Field(default=None, ge=1, le=100000)
    from_case_id: int | None = None
    to_case_id: int | None = None


class PackingPresenceRequest(BaseModel):
    client_id: str = Field(min_length=1, max_length=64)


class PackingLine(BaseModel):
    # In a check-in (return) session there is no requirement: 0.
    requirement_id: int
    product_id: int | None
    product_name: str
    sku: str | None = None
    needed: int
    packed: int
    remaining: int
    over: int
    complete: bool
    # How many of the packed units came straight from other jobs. The rest came from the warehouse.
    from_jobs: list[UnitsOnJob] = Field(default_factory=list)


class PickItem(BaseModel):
    requirement_id: int
    product_id: int
    product_name: str
    sku: str | None = None
    # "device": one serialized unit. "bulk": a quantity taken from one zone.
    kind: Literal["device", "bulk"]
    quantity: int = 1
    device_id: int | None = None
    asset_tag: str | None = None
    zone_id: int | None = None
    zone_path: str | None = None
    # Bulk units that are not all the product owner's: whose to take.
    owner_crew_id: int | None = None
    owner_name: str | None = None
    usage_hours: float | None = None


class PickGroup(BaseModel):
    zone_id: int | None = None
    zone_path: str | None = None
    items: list[PickItem]


class PickShortage(BaseModel):
    requirement_id: int
    product_name: str
    short: int


class PickListRead(BaseModel):
    job_id: int
    job_code: str
    groups: list[PickGroup]
    next_item: PickItem | None = None
    shortages: list[PickShortage]


class PickLightRequest(BaseModel):
    count: int = Field(default=3, ge=0, le=10)
    # Bins this user lit on an earlier call (from PickLightRead.lit_mapping_ids).
    # Only these are switched off, so other users' highlights are left alone.
    previous_mapping_ids: list[int] = Field(default_factory=list, max_length=200)


class PickLightRead(BaseModel):
    lit_bins: int
    controllers_notified: int
    # Zone paths of the next items that have no LED bin mapped.
    unlit_zones: list[str]
    # The bins lit by this call; send them back as previous_mapping_ids next time.
    lit_mapping_ids: list[int] = Field(default_factory=list)


class PackingScanRecord(BaseModel):
    id: int
    scan_id: str
    scan_code: str
    result: str
    message: str
    device_id: int | None = None
    product_id: int | None = None
    created_at: datetime


class PackingSessionRead(BaseModel):
    id: int
    job_id: int
    job_code: str
    status: str
    # "pack" (scan out to the job) or "return" (check-in: scan back in).
    mode: str = "pack"
    version: int
    created_at: datetime
    closed_at: datetime | None = None


class PackingSnapshot(BaseModel):
    session: PackingSessionRead
    # Bulk-product scans still waiting for a quantity (send the scan_id again with one).
    waiting_for_quantity: list[PackingScanRecord] = Field(default_factory=list)
    venue_name: str | None = None
    description: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    lines: list[PackingLine]
    units_needed: int
    units_packed: int
    lines_complete: int
    lines_total: int
    suggestions: list[dict]
    reclaimable: list[dict]
    presence: list[str]
    recent_scans: list[PackingScanRecord]


class PackingScanResult(BaseModel):
    scan_id: str
    result: str
    duplicate: bool = False
    message: str
    # Stable id and values for `message` (see InventoryScanResponse), so clients
    # can show it in the user's language.
    message_code: str | None = None
    message_params: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    # Devices the scan changed, so clients refresh just those.
    device_ids: list[int] = Field(default_factory=list)
    # Devices an ambiguous code matched; pack again with one's asset tag.
    candidates: list[ScanCandidate] = Field(default_factory=list)
    # Set when a case was packed, so that the client can offer to pack in it.
    scanned_case: ScannedCase | None = None
    # Set when result is "needs_quantity": the bulk product, and how many are still needed.
    product_id: int | None = None
    suggested_quantity: int | None = None
    # Whose units it can be, when they are not all the product owner's.
    owners: list[OwnerUnits] = Field(default_factory=list)
    # Other jobs that units of it are out on: send the scan again with from_job to take them from there.
    out_on_jobs: list[BulkJobOutRead] = Field(default_factory=list)
    # Units of it on the shelves, when it asks for a quantity.
    on_hand: int | None = None
    snapshot: PackingSnapshot


class ActivePackingSession(BaseModel):
    session_id: int
    job_id: int
    job_code: str
    mode: str = "pack"
    version: int
    updated_at: datetime | None = None
