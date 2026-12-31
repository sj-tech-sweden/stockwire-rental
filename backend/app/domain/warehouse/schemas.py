from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.inventory.schemas import OwnerUnits, ScanCandidate, ScannedCase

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
    # The vehicle that this client is loading.
    vehicle_id: int | None = None
    # Take it although it is packed for another job, after the scan was refused for that.
    take_prepacked: bool = False
    # Check-in: a case comes back with all that is in it, to unpack later.
    unload_only: bool = False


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


class PackedCase(BaseModel):
    case_device_id: int
    asset_tag: str
    product_name: str
    # The case this one is packed in.
    parent_case_device_id: int | None = None
    # As on a line, or "not_out" when things were packed in a case that isn't scanned out to the job.
    state: str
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


class PrepackedLine(BaseModel):
    """Something prepacked: a device, or units of a product. Its case can have a line of its own."""

    id: int
    device_id: int | None = None
    asset_tag: str | None = None
    product_id: int
    product_name: str
    quantity: int
    is_case: bool
    case_device_id: int | None = None
    case_tag: str | None = None
    case_name: str | None = None
    # Whether the job asks for the product.
    needed: bool = True
    # The status that keeps it from going out, such as "maintenance".
    problem: str | None = None
    waiting_zone_id: int | None = None
    waiting_place: str | None = None


class TakenLine(PrepackedLine):
    """Something that was prepacked, and that another job took."""

    taken_by_job_id: int | None = None
    taken_by_job_code: str


class PrepackedRead(BaseModel):
    job_id: int
    job_code: str
    job_status: str
    needed: int
    prepacked: int
    loaded: int
    lines: list[PrepackedLine]
    taken: list[TakenLine]


class PrepackedItemsRequest(BaseModel):
    """Rows of the prepacked view, by id. A case stands for all that is in it."""

    item_ids: list[int] = Field(min_length=1, max_length=5000)


class WaitingPlaceRequest(BaseModel):
    zone_id: int | None = None


class UnpackRequest(PrepackedItemsRequest):
    # Counted units go here. Left out, they go back to the shelf they came from.
    zone_id: int | None = None


class UnpackScanRequest(BaseModel):
    scan_code: str = Field(min_length=1, max_length=255)


class ToUnpackLine(BaseModel):
    id: int
    device_id: int | None = None
    asset_tag: str | None = None
    product_id: int
    product_name: str
    quantity: int
    # Where it goes: the path of a location, or the case it normally is in.
    place: str | None = None
    place_kind: Literal["zone", "case"] | None = None


class ToUnpackCase(BaseModel):
    # Null for gear that was set aside without a case.
    case_device_id: int | None = None
    case_tag: str | None = None
    case_name: str | None = None
    # Where the case itself belongs.
    case_place: str | None = None
    job_id: int | None = None
    job_code: str | None = None
    # "unloaded", or what happened to the job: "cancelled", "completed" or "deleted".
    reason: str
    # Sorted by where things go.
    lines: list[ToUnpackLine]


class UnpackResult(BaseModel):
    """The answer to a scan while unpacking: what it was, and where it goes."""

    message: str
    message_code: str
    message_params: dict = Field(default_factory=dict)
    product_name: str | None = None


class VehicleShare(BaseModel):
    vehicle_id: int | None = None
    quantity: int


class JobLoadEntry(BaseModel):
    """A case, a loose device or a number of loose units that is out on the job."""

    device_id: int | None = None
    asset_tag: str | None = None
    product_id: int
    product_name: str
    quantity: int
    is_case: bool
    # Units in it, for a case.
    contents: int
    weight_kg: float
    volume_m3: float
    # Products whose weight or size isn't known, so that the figures are too low.
    unmeasured: list[str]
    # In which vehicle, from the warehouse and on the way home. Units can be in several.
    out: list[VehicleShare]
    home: list[VehicleShare]


class JobLoadsRead(BaseModel):
    job_id: int
    entries: list[JobLoadEntry]
    # Cases, loose devices and loose units that nobody loaded for the way home.
    left_at_venue: int
    anything_loaded_home: bool


class VehicleChangeRequest(BaseModel):
    """Say in which vehicle something is. Give ``device_id``, or ``product_id`` for its loose units."""

    direction: Literal["out", "home"]
    device_id: int | None = None
    product_id: int | None = None
    vehicle_id: int | None = None
    # On the way home: it isn't loaded after all.
    unload: bool = False


class PackingPresenceRequest(BaseModel):
    client_id: str = Field(min_length=1, max_length=64)


class PackingLine(BaseModel):
    # In a check-in (return) session there is no requirement: 0.
    requirement_id: int
    product_id: int | None
    product_name: str
    sku: str | None = None
    needed: int
    # Loaded (out on the job), or in a check-in back again.
    packed: int
    # In a case in the warehouse, and not loaded yet.
    prepacked: int = 0
    # Neither loaded nor prepacked.
    remaining: int
    over: int
    complete: bool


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
    # The case it still lies in after another job, when it isn't on its shelf.
    packed_in: str | None = None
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
    # "pack" (scan out to the job), "prepack" (pack it in the warehouse), "load_home" (load at the
    # venue) or "return" (check-in: scan back in).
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
    units_prepacked: int = 0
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
    snapshot: PackingSnapshot


class ActivePackingSession(BaseModel):
    session_id: int
    job_id: int
    job_code: str
    mode: str = "pack"
    version: int
    updated_at: datetime | None = None
