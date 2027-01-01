from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.domain.crew.schemas import CrewSummary
from app.domain.inventory.device_status import DeviceStatus
from app.domain.shared_schemas import NonNegative


class InventoryCategoryBase(BaseModel):
    name: str
    parent_id: int | None = None
    sort_order: int = 0
    is_active: bool = True


class InventoryCategoryCreate(InventoryCategoryBase):
    pass


class InventoryCategoryUpdate(BaseModel):
    name: str | None = None
    parent_id: int | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class InventoryCategoryMove(BaseModel):
    parent_id: int | None = None
    before_id: int | None = None


class InventoryCategoryRead(InventoryCategoryBase):
    id: int
    created_at: datetime
    # Names chosen for a language, such as {"sv": "Högtalare"}.
    translations: dict[str, str] = Field(default_factory=dict)

    model_config = {"from_attributes": True}

    @field_validator("translations", mode="before")
    @classmethod
    def _names_by_locale(cls, value: Any) -> Any:
        return value if isinstance(value, dict) else {item.locale: item.name for item in value or []}


class InventoryCategoryTreeRead(BaseModel):
    id: int
    name: str
    parent_id: int | None = None
    sort_order: int = 0
    is_active: bool = True
    translations: dict[str, str] = Field(default_factory=dict)
    children: list["InventoryCategoryTreeRead"] = Field(default_factory=list)

    model_config = {"from_attributes": True}


CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class CategoryPrefill(BaseModel):
    """Paths from the top category down, such as ["Audio", "Cables", "XLR"]."""

    paths: list[Annotated[list[CategoryName], Field(min_length=1, max_length=10)]] = Field(max_length=1000)


class CategoryTranslationCreate(BaseModel):
    locale: str
    name: str


class CategoryTranslationRead(BaseModel):
    id: int
    category_id: int
    locale: str
    name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ProductBase(BaseModel):
    sku: str
    name: str
    category: str = "general"
    category_id: int | None = None
    brand: str | None = None
    manufacturer: str | None = None
    product_type: str = "equipment"
    # "serialized" (one device per unit) or "bulk" (counted by quantity).
    # Consumables are always bulk; when left out the server picks it.
    tracking_mode: str | None = None
    # Returned devices go to quarantine until checked (PAT test, cleaning, ...).
    inspect_on_return: bool = False
    is_rental_product: bool = False
    supplier_name: str | None = None
    rental_price: Decimal = Decimal("0.00")
    eventory_available_qty: int = 0
    weight_kg: Decimal | None = None
    height_cm: Decimal | None = None
    width_cm: Decimal | None = None
    depth_cm: Decimal | None = None
    maintenance_interval_days: int | None = None
    power_consumption_watts: Decimal | None = None
    daily_rate: Decimal = Decimal("0.00")
    replace_cost: Decimal | None = None
    min_stock_level: int | None = None
    min_order_qty: int | None = None
    barcode: str | None = None
    crew_skills: str | None = None
    crew_certifications: str | None = None
    crew_rate_type: str | None = None
    crew_hourly_rate: Decimal | None = None
    is_public: bool = False
    specs: dict | list[object] | None = None
    owner_crew_id: int | None = None


class ProductCreate(ProductBase):
    # Not in ProductBase: a product read back must load whatever is stored.
    rental_price: NonNegative = Decimal("0.00")
    daily_rate: NonNegative = Decimal("0.00")
    replace_cost: NonNegative | None = None
    crew_hourly_rate: NonNegative | None = None


class CloneProduct(BaseModel):
    """Optional overrides for a product clone. When omitted, the name gets a
    " (Copy)" suffix and a fresh unique SKU is generated from the source."""

    sku: str | None = None
    name: str | None = None


class ProductUpdate(BaseModel):
    sku: str | None = None
    name: str | None = None
    category: str | None = None
    category_id: int | None = None
    brand: str | None = None
    manufacturer: str | None = None
    product_type: str | None = None
    tracking_mode: str | None = None
    inspect_on_return: bool | None = None
    is_rental_product: bool | None = None
    supplier_name: str | None = None
    rental_price: NonNegative | None = None
    barcode: str | None = None
    eventory_available_qty: int | None = None
    weight_kg: Decimal | None = None
    height_cm: Decimal | None = None
    width_cm: Decimal | None = None
    depth_cm: Decimal | None = None
    maintenance_interval_days: int | None = None
    power_consumption_watts: Decimal | None = None
    daily_rate: NonNegative | None = None
    replace_cost: NonNegative | None = None
    min_stock_level: int | None = None
    min_order_qty: int | None = None
    crew_skills: str | None = None
    crew_certifications: str | None = None
    crew_rate_type: str | None = None
    crew_hourly_rate: NonNegative | None = None
    is_public: bool | None = None
    specs: dict | list[object] | None = None
    owner_crew_id: int | None = None


class ProductModelChoice(BaseModel):
    """The 3D model that comes with the app to draw products with, or none to follow their category and type."""

    base_model: str | None = Field(pattern=r"^[a-z0-9_]{1,40}$")


class ProductBulkUpdateRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)
    patch: ProductUpdate = Field(default_factory=ProductUpdate)
    product_model: ProductModelChoice | None = None  # left out: every product keeps its own

    @model_validator(mode="after")
    def validate_ids(self):
        if not self.ids:
            raise ValueError("At least one id is required")
        return self


class VendorProductLinkRead(BaseModel):
    """Compact summary of the linked vendor catalog item for UI display."""

    id: int
    sku: str | None = None
    name: str
    brand: str | None = None
    unit_cost: Decimal | None = None
    currency: str | None = None
    stock_quantity: int | None = None
    availability: str | None = None
    product_url: str | None = None
    image_url: str | None = None

    model_config = {"from_attributes": True}


class ProductSupplierRead(BaseModel):
    id: int
    product_id: int
    supplier_id: int
    supplier_name: str | None = None
    vendor_product_id: int | None = None
    vendor_product: VendorProductLinkRead | None = None
    is_primary: bool = False
    lead_time_days: int | None = None
    unit_cost: Decimal | None = None
    notes: str | None = None
    created_at: datetime | None = None


class ProductSupplierUpsert(BaseModel):
    supplier_id: int
    vendor_product_id: int | None = None
    is_primary: bool = False
    lead_time_days: int | None = None
    unit_cost: Decimal | None = None
    notes: str | None = None


class ProductReorderRequest(BaseModel):
    """Reorder a warehouse product from its linked vendor catalog item.

    Adds a restock line to an existing draft/partial purchase order for the same
    vendor, or creates a new one when ``po_id`` is omitted.
    """

    po_id: int | None = None
    qty: int | None = None


class BulkDeleteRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_ids(self):
        if not self.ids:
            raise ValueError("At least one id is required")
        return self


class BulkOperationResult(BaseModel):
    updated: int = 0
    deleted: int = 0
    skipped: int = 0


class ProductRead(ProductBase):
    id: int
    created_at: datetime
    # The product's id in an external system (Eventory, a partner, HireHop), from its
    # external link. Read-only: links are made by the syncs.
    external_source: str | None = None
    external_reference: str | None = None
    total_devices: int = 0
    in_store_devices: int = 0
    on_site_devices: int = 0
    damaged_devices: int = 0
    # Bulk products: units on the shelf, and units out on jobs.
    on_hand_quantity: int = 0
    out_quantity: int = 0
    # Bulk products: units in cases in the warehouse, so neither on a shelf nor out.
    packed_quantity: int = 0
    eventory_packlists: list[dict[str, object]] = Field(default_factory=list)
    accessories: list["ProductAccessoryRead"] = Field(default_factory=list)
    components: list["ProductComponentRead"] = Field(default_factory=list)
    suppliers: list["ProductSupplierRead"] = Field(default_factory=list)
    owner_crew_id: int | None = None
    owner: CrewSummary | None = None
    # Who else owns units of a product counted by quantity.
    stock_owners: list[CrewSummary] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class ProductAvailabilityRead(ProductRead):
    start_date: date
    end_date: date
    total_quantity: int
    max_reserved_quantity: int
    available_quantity: int


class EventoryRentalSuggestion(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    available_quantity: int
    external_reference: str | None = None
    match_reason: str


class SiteAvailabilityRead(BaseModel):
    site_id: int
    site_name: str
    is_default: bool = False
    total_quantity: int
    max_reserved_quantity: int
    available_quantity: int
    incoming_quantity: int = 0  # packed in a transfer to this site, not yet received


class OtherSiteHint(BaseModel):
    site_id: int
    site_name: str
    available_quantity: int


class RentalShortageRead(BaseModel):
    job_id: int
    job_code: str
    product_id: int
    sku: str
    name: str
    category: str
    required_quantity: int
    available_quantity: int
    shortage_quantity: int
    start_date: date
    end_date: date
    buffered_start_date: date
    buffered_end_date: date
    eventory_suggestions: list[EventoryRentalSuggestion] = Field(default_factory=list)
    # Other sites that have some of it free over the same dates (only with more than one site).
    other_sites: list[OtherSiteHint] = Field(default_factory=list)


class DeviceBase(BaseModel):
    product_id: int
    asset_tag: str | None = None
    serial_number: str | None = None
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    location_zone_id: int | None = None
    case_device_id: int | None = None
    parent_component_device_id: int | None = None
    map_x: int | None = Field(default=None, ge=-100000, le=100000)
    map_y: int | None = Field(default=None, ge=-100000, le=100000)
    map_rotation: int | None = Field(default=None, ge=0, le=359)
    map_z: int | None = Field(default=None, ge=0, le=100000)
    map_on_device_id: int | None = None
    status: DeviceStatus = DeviceStatus.AVAILABLE
    condition: str = "good"
    purchase_date: date | None = None
    purchase_price: Decimal | None = None
    purchased_from: str | None = None
    supplier_id: int | None = None
    sold_price: Decimal | None = None
    finance_upto: str | None = None
    finance_company: str | None = None
    finance_ref: str | None = None
    pre_prep: str | None = None
    warranty_end_date: date | None = None
    retire_date: date | None = None
    usage_hours: Decimal | None = None
    notes: str | None = None
    owner_crew_id: int | None = None


class DeviceCreate(DeviceBase):
    purchase_price: NonNegative | None = None
    sold_price: NonNegative | None = None


class ProductDevicesBulkCreate(BaseModel):
    quantity: int = Field(default=1, ge=1, le=500)
    auto_generate: bool = True
    asset_tag: str | None = None
    asset_tag_prefix: str | None = None
    location_zone_id: int | None = None
    status: DeviceStatus = DeviceStatus.AVAILABLE
    condition: str = "good"
    notes: str | None = None


class DeviceUpdate(BaseModel):
    product_id: int | None = None
    asset_tag: str | None = None
    serial_number: str | None = None
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    location_zone_id: int | None = None
    case_device_id: int | None = None
    parent_component_device_id: int | None = None
    map_x: int | None = Field(default=None, ge=-100000, le=100000)
    map_y: int | None = Field(default=None, ge=-100000, le=100000)
    map_rotation: int | None = Field(default=None, ge=0, le=359)
    map_z: int | None = Field(default=None, ge=0, le=100000)
    map_on_device_id: int | None = None
    status: DeviceStatus | None = None
    condition: str | None = None
    purchase_date: date | None = None
    purchase_price: NonNegative | None = None
    purchased_from: str | None = None
    supplier_id: int | None = None
    sold_price: NonNegative | None = None
    finance_upto: str | None = None
    finance_company: str | None = None
    finance_ref: str | None = None
    pre_prep: str | None = None
    warranty_end_date: date | None = None
    retire_date: date | None = None
    usage_hours: Decimal | None = None
    notes: str | None = None
    owner_crew_id: int | None = None


class DeviceBulkUpdateRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)
    patch: DeviceUpdate

    @model_validator(mode="after")
    def validate_ids(self):
        if not self.ids:
            raise ValueError("At least one id is required")
        return self


class DeviceRead(DeviceBase):
    # Read back as stored, so a row from before the fixed status list still loads.
    status: str = DeviceStatus.AVAILABLE.value
    id: int
    created_at: datetime
    case_asset_tag: str | None = None
    parent_component_asset_tag: str | None = None
    # The price in the supplier's currency, when purchase_price was converted from it.
    purchase_price_original: Decimal | None = None
    purchase_price_original_currency: str | None = None
    purchase_price_rate: Decimal | None = None
    current_job_id: int | None = None
    current_job_code: str | None = None
    supplier_name: str | None = None
    owner_crew_id: int | None = None
    effective_owner: CrewSummary | None = None
    owner_source: str | None = None

    model_config = {"from_attributes": True}


class ProductAccessoryRead(BaseModel):
    id: int
    parent_product_id: int
    accessory_product_id: int
    accessory_sku: str | None = None
    accessory_name: str | None = None
    quantity: int = 1
    required: bool = False
    is_scannable: bool = True


class ProductAccessoryUpsertItem(BaseModel):
    accessory_product_id: int
    quantity: int = 1
    required: bool = False
    is_scannable: bool = True


class ProductAccessoryUpsertRequest(BaseModel):
    items: list[ProductAccessoryUpsertItem] = Field(default_factory=list)


class ProductComponentRead(BaseModel):
    id: int
    parent_product_id: int
    component_product_id: int
    component_sku: str | None = None
    component_name: str | None = None
    quantity: int = 1
    is_scannable: bool = False


class ProductComponentUpsertItem(BaseModel):
    component_product_id: int
    quantity: int = 1
    is_scannable: bool = False


class ProductComponentUpsertRequest(BaseModel):
    items: list[ProductComponentUpsertItem] = Field(default_factory=list)


MAINTENANCE_STATUSES = ["scheduled", "in_progress", "completed", "canceled"]
MAINTENANCE_INTERVAL_MODES = ["calendar", "runtime"]
MAINTENANCE_TYPES = ["inspection", "cleaning", "repair", "calibration", "pat_test", "scheduled", "modification"]
DEFECT_STATUSES = ["open", "in_progress", "resolved", "closed"]
DEFECT_SEVERITIES = ["low", "medium", "high", "critical"]


class DeviceMaintenanceBase(BaseModel):
    device_id: int
    maintenance_type: str = "inspection"
    status: str = "scheduled"
    interval_mode: str = "calendar"
    interval_value: int | None = None
    due_usage_hours: Decimal | None = None
    scheduled_date: date | None = None
    completed_date: date | None = None
    notes: str | None = None
    cost: Decimal | None = Field(default=None, ge=0)


class DeviceMaintenanceCreate(DeviceMaintenanceBase):
    pass


class DeviceMaintenanceUpdate(BaseModel):
    device_id: int | None = None
    maintenance_type: str | None = None
    status: str | None = None
    interval_mode: str | None = None
    interval_value: int | None = None
    due_usage_hours: Decimal | None = None
    scheduled_date: date | None = None
    completed_date: date | None = None
    notes: str | None = None
    cost: Decimal | None = Field(default=None, ge=0)


class DeviceMaintenanceBulkUpdateRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)
    patch: DeviceMaintenanceUpdate

    @model_validator(mode="after")
    def validate_ids(self):
        if not self.ids:
            raise ValueError("At least one id is required")
        return self


class DeviceMaintenanceComplete(BaseModel):
    completed_date: date | None = None
    notes: str | None = None
    cost: Decimal | None = Field(default=None, ge=0)


class DeviceMaintenanceRead(DeviceMaintenanceBase):
    id: int
    schedule_id: int | None = None
    created_at: datetime
    updated_at: datetime
    product_id: int | None = None
    product_name: str | None = None
    asset_tag: str | None = None

    model_config = {"from_attributes": True}


class MaintenanceBulkScheduleRequest(BaseModel):
    device_ids: list[int] = Field(default_factory=list)
    product_ids: list[int] = Field(default_factory=list)
    maintenance_type: str = "inspection"
    interval_mode: str = "calendar"
    interval_value: int | None = None
    scheduled_date: date | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_targets(self):
        if not self.device_ids and not self.product_ids:
            raise ValueError("At least one device or product target is required")
        return self


class MaintenanceScheduleRead(BaseModel):
    id: int
    maintenance_type: str
    interval_mode: str
    interval_value: int | None = None
    scheduled_date: date | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class MaintenanceScheduleUpdate(BaseModel):
    maintenance_type: str | None = None
    interval_mode: str | None = None
    interval_value: int | None = None
    scheduled_date: date | None = None
    notes: str | None = None


class MaintenanceScheduleBulkUpdateRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)
    patch: MaintenanceScheduleUpdate

    @model_validator(mode="after")
    def validate_ids(self):
        if not self.ids:
            raise ValueError("At least one id is required")
        return self


class DefectReportBase(BaseModel):
    device_id: int
    maintenance_id: int | None = None
    title: str
    description: str | None = None
    status: str = "open"
    severity: str = "medium"


class DefectReportCreate(DefectReportBase):
    pass


class DefectReportUpdate(BaseModel):
    device_id: int | None = None
    maintenance_id: int | None = None
    title: str | None = None
    description: str | None = None
    status: str | None = None
    severity: str | None = None


class DefectReportRead(DefectReportBase):
    id: int
    created_by_user_id: int | None = None
    created_at: datetime
    updated_at: datetime
    asset_tag: str | None = None
    product_id: int | None = None
    product_name: str | None = None
    maintenance_type: str | None = None

    model_config = {"from_attributes": True}


class DefectCommentBase(BaseModel):
    comment: str


class DefectCommentCreate(DefectCommentBase):
    pass


class DefectCommentUpdate(BaseModel):
    comment: str | None = None


class DefectCommentRead(DefectCommentBase):
    id: int
    defect_report_id: int
    created_by_user_id: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MaintenanceCommentBase(BaseModel):
    comment: str


class MaintenanceCommentCreate(MaintenanceCommentBase):
    pass


class MaintenanceCommentUpdate(BaseModel):
    comment: str | None = None


class MaintenanceCommentRead(MaintenanceCommentBase):
    id: int
    maintenance_id: int
    created_by_user_id: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DefectTimelineEntry(BaseModel):
    id: str
    entry_type: str
    created_at: datetime
    updated_at: datetime
    defect_report_id: int
    device_id: int
    maintenance_id: int | None = None
    status: str | None = None
    severity: str | None = None
    title: str | None = None
    description: str | None = None
    comment: str | None = None
    created_by_user_id: int | None = None


class InventoryScanRequest(BaseModel):
    scan_code: str
    action: str = "lookup"
    zone_id: int | None = None
    case_device_id: int | None = None
    parent_component_device_id: int | None = None
    job_code: str | None = None
    maintenance_type: str | None = None
    interval_mode: str | None = None
    interval_value: int | None = None
    notes: str | None = None
    defect_title: str | None = None
    defect_description: str | None = None
    defect_severity: str | None = None
    # Bulk (quantity-tracked) products: how many units the scan is for, and for
    # a move or job_out, the zone to take them from.
    quantity: int | None = Field(default=None, ge=1, le=100000)
    from_zone_id: int | None = None
    # Bulk products: whose units. 0 is the product's own owner. Without it the job owner's units go
    # first, then the product owner's, so a scan never fails because nobody said whose they are.
    owner_crew_id: int | None = Field(default=None, ge=0)
    # Scans out to a job: the code of the case that is being packed. What is scanned goes in it,
    # for this job only.
    into_case: str | None = Field(default=None, max_length=255)
    # The scan is for a case that is about to be packed: fine when it is already out on the job,
    # refused when it isn't a case.
    open_case: bool = False
    # Scans that load something: the vehicle it goes in.
    vehicle_id: int | None = None
    # Take it although it is packed for another job, or lies in a case that isn't unpacked.
    # Without this, the scan is refused and says which job.
    take_prepacked: bool = False
    # Check-in: the case comes back with all that was packed in it, to unpack later.
    unload_only: bool = False


class ScannedCase(BaseModel):
    device_id: int
    asset_tag: str
    product_name: str | None = None


class ScanCandidate(BaseModel):
    """One of several devices a scanned code matched, for the user to choose."""

    device_id: int
    asset_tag: str
    product_name: str | None = None
    status: str | None = None


class InventoryScanResponse(BaseModel):
    success: bool
    # English text, kept for the scan audit log and API clients.
    message: str
    # Stable id and values for `message`, so clients can show it in the user's
    # language instead of the English text.
    message_code: str | None = None
    message_params: dict = Field(default_factory=dict)
    action: str
    device_id: int | None = None
    asset_tag: str | None = None
    product_id: int | None = None
    product_name: str | None = None
    job_id: int | None = None
    zone_id: int | None = None
    device_details: dict | None = None
    product_details: dict | None = None
    location_details: dict | None = None
    maintenance_details: list[dict] | None = None
    # Every device a job scan changed (a case and its contents), so clients can
    # refresh just those instead of reloading the whole inventory.
    affected_device_ids: list[int] = Field(default_factory=list)
    # Every job whose picked counts the scan changed.
    affected_job_ids: list[int] = Field(default_factory=list)
    # Set when the code matched several devices: scan again with one's asset tag.
    candidates: list[ScanCandidate] = Field(default_factory=list)
    # Set when a case was scanned out to a job, so that the client can offer to pack in it.
    scanned_case: ScannedCase | None = None
    # Bulk products. A scan without a quantity comes back with
    # message_code "bulk_quantity_required" and a suggested quantity to confirm.
    tracking_mode: str | None = None
    quantity: int | None = None
    suggested_quantity: int | None = None
    on_hand: int | None = None
    stock_levels: list["BulkZoneLevelRead"] = Field(default_factory=list)
    # Whose units the scan can be for: on the shelf, or for a check-in, out on the job. Empty when
    # everything is the product owner's.
    owners: list["OwnerUnits"] = Field(default_factory=list)


class InventoryAuditRead(BaseModel):
    id: int
    created_at: datetime
    user_id: int | None = None
    source: str
    action: str
    success: bool
    message: str
    scan_code: str | None = None
    device_id: int | None = None
    product_id: int | None = None
    product_name: str | None = None
    zone_id: int | None = None
    zone_name: str | None = None
    job_id: int | None = None
    job_code: str | None = None
    details: dict | None = None
    # Stable id and values for `message` (see InventoryScanResponse); set for
    # scan rows recorded after message codes were introduced.
    message_code: str | None = None
    message_params: dict = Field(default_factory=dict)


class InventoryCheckedOutDeviceRead(BaseModel):
    device_id: int
    asset_tag: str | None = None
    serial_number: str | None = None
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    product_id: int
    product_name: str | None = None
    location_zone_id: int | None = None
    location_name: str | None = None
    condition: str | None = None
    status: str
    job_id: int | None = None
    job_code: str | None = None


class InventoryDeviceCheckoutRead(BaseModel):
    device_id: int
    status: str
    job_id: int | None = None
    job_code: str | None = None
    last_action: str | None = None


_SHAPE_LIMIT_CM = 1_000_000
_SHAPE_MAX_POINTS = 200


def _check_ring(ring: list[list[int]]) -> list[list[int]]:
    if not 3 <= len(ring) <= _SHAPE_MAX_POINTS:
        raise ValueError(f"A shape needs 3 to {_SHAPE_MAX_POINTS} points")
    for point in ring:
        if len(point) != 2 or any(abs(value) > _SHAPE_LIMIT_CM for value in point):
            raise ValueError("A point is two whole numbers of centimetres")
    return ring


class MapOpening(BaseModel):
    """A door, window or opening in a wall: its middle on the wall, in cm from the box corner."""

    kind: Literal["door", "window", "opening"] = "door"
    x: int = Field(ge=-_SHAPE_LIMIT_CM, le=_SHAPE_LIMIT_CM)
    y: int = Field(ge=-_SHAPE_LIMIT_CM, le=_SHAPE_LIMIT_CM)
    width: int = Field(ge=1, le=_SHAPE_LIMIT_CM)
    height: int = Field(default=210, ge=1, le=_SHAPE_LIMIT_CM)
    sill: int = Field(default=0, ge=0, le=_SHAPE_LIMIT_CM)


class MapShape(BaseModel):
    """The outline of a room that is not a rectangle, the holes in it and the openings in its walls, in cm from the box corner."""

    outline: list[list[int]]
    holes: list[list[list[int]]] = Field(default_factory=list, max_length=20)
    openings: list[MapOpening] = Field(default_factory=list, max_length=60)

    @field_validator("outline")
    @classmethod
    def _outline(cls, value: list[list[int]]) -> list[list[int]]:
        return _check_ring(value)

    @field_validator("holes")
    @classmethod
    def _holes(cls, value: list[list[list[int]]]) -> list[list[list[int]]]:
        for ring in value:
            _check_ring(ring)
        return value


class FloorPlan(BaseModel):
    """The reference image: where its top-left corner sits in the plan, how wide it is in real life."""

    file_id: int
    x: float = 0
    y: float = 0
    width: float = Field(default=1000, gt=0, le=1_000_000)  # cm
    rotation: float = Field(default=0, ge=-360, le=360)
    opacity: float = Field(default=0.6, ge=0.05, le=1)
    locked: bool = False


class ZoneBase(BaseModel):
    code: str
    name: str
    zone_type: str = "rack"
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    parent_id: int | None = None
    site_id: int | None = None
    sort_order: int = 0
    is_active: bool = True
    pos_x: int | None = None
    pos_y: int | None = None
    pos_z: int | None = None
    map_width: int | None = None
    map_depth: int | None = None
    map_height: int | None = None
    color: str | None = None
    rotation: int = 0
    map_shape: MapShape | None = None
    latitude: float | None = None
    longitude: float | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country: str | None = None


class ZoneCreate(ZoneBase):
    pass


class ZoneUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    zone_type: str | None = None
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    parent_id: int | None = None
    site_id: int | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    pos_x: int | None = None
    pos_y: int | None = None
    pos_z: int | None = None
    map_width: int | None = None
    map_depth: int | None = None
    map_height: int | None = None
    color: str | None = None
    rotation: int | None = None
    map_shape: MapShape | None = None
    latitude: float | None = None
    longitude: float | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country: str | None = None


class ZoneMove(BaseModel):
    parent_id: int | None = None
    before_id: int | None = None


class ZoneRead(ZoneBase):
    id: int
    effective_latitude: float | None = None
    effective_longitude: float | None = None
    effective_address: str | None = None
    effective_address_line1: str | None = None
    effective_address_line2: str | None = None
    effective_postal_code: str | None = None
    effective_city: str | None = None
    effective_country: str | None = None
    effective_site_id: int | None = None
    floor_plan: FloorPlan | None = None

    model_config = {"from_attributes": True}


class ZoneTreeRead(BaseModel):
    id: int
    code: str
    name: str
    zone_type: str = "rack"
    barcode: str | None = None
    qr_code: str | None = None
    rfid: str | None = None
    parent_id: int | None = None
    site_id: int | None = None
    sort_order: int = 0
    is_active: bool = True
    pos_x: int | None = None
    pos_y: int | None = None
    pos_z: int | None = None
    map_width: int | None = None
    map_depth: int | None = None
    map_height: int | None = None
    color: str | None = None
    rotation: int = 0
    map_shape: MapShape | None = None
    latitude: float | None = None
    longitude: float | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country: str | None = None
    effective_latitude: float | None = None
    effective_longitude: float | None = None
    effective_address: str | None = None
    effective_address_line1: str | None = None
    effective_address_line2: str | None = None
    effective_postal_code: str | None = None
    effective_city: str | None = None
    effective_country: str | None = None
    effective_site_id: int | None = None
    children: list["ZoneTreeRead"] = Field(default_factory=list)

    model_config = {"from_attributes": True}


_Cm = Annotated[int, Field(ge=-_SHAPE_LIMIT_CM, le=_SHAPE_LIMIT_CM)]
_SizeCm = Annotated[int, Field(ge=0, le=_SHAPE_LIMIT_CM)]
_Degrees = Annotated[int, Field(ge=-3600, le=3600)]
_Colour = Annotated[str, Field(max_length=20)]


class ZoneLayoutUpdate(BaseModel):
    pos_x: _Cm | None = None
    pos_y: _Cm | None = None
    pos_z: _Cm | None = None
    map_width: _SizeCm | None = None
    map_depth: _SizeCm | None = None
    map_height: _SizeCm | None = None
    color: _Colour | None = None
    rotation: _Degrees | None = None
    map_shape: MapShape | None = None


class ZoneLayoutBulkItem(BaseModel):
    id: int
    pos_x: _Cm | None = None
    pos_y: _Cm | None = None
    pos_z: _Cm | None = None
    map_width: _SizeCm | None = None
    map_depth: _SizeCm | None = None
    map_height: _SizeCm | None = None
    color: _Colour | None = None
    rotation: _Degrees | None = None
    map_shape: MapShape | None = None


class ZoneLayoutBulkUpdate(BaseModel):
    items: list[ZoneLayoutBulkItem] = Field(default_factory=list, max_length=500)


class ZoneLayoutCreateItem(BaseModel):
    """A location drawn in the layout editor. `temp_id` (negative) names it inside the request so
    that a new location can be the parent of another new one; `parent_ref` is an existing
    location id, or the `temp_id` of another new one, or empty for a top-level location."""

    temp_id: int = Field(lt=0)
    parent_ref: int | None = None
    code: str = Field(max_length=50)
    name: str = Field(max_length=255)
    zone_type: str = Field(default="rack", max_length=50)
    site_id: int | None = None
    pos_x: _Cm | None = None
    pos_y: _Cm | None = None
    pos_z: _Cm | None = None
    map_width: _SizeCm | None = None
    map_depth: _SizeCm | None = None
    map_height: _SizeCm | None = None
    color: _Colour | None = None
    rotation: _Degrees = 0
    map_shape: MapShape | None = None
    sort_order: int = 0
    # A new top-level location is at the address of the map it was drawn on.
    latitude: float | None = None
    longitude: float | None = None
    address_line1: str | None = Field(default=None, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    postal_code: str | None = Field(default=None, max_length=20)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)


class ZoneLayoutBatch(BaseModel):
    """New locations and layout changes to existing ones, saved together or not at all."""

    create: list[ZoneLayoutCreateItem] = Field(default_factory=list, max_length=500)
    update: list[ZoneLayoutBulkItem] = Field(default_factory=list, max_length=500)


class ZoneLayoutCreated(BaseModel):
    temp_id: int
    id: int


class ZoneLayoutBatchResult(BaseModel):
    created: list[ZoneLayoutCreated] = Field(default_factory=list)
    zones: list[ZoneRead] = Field(default_factory=list)


class ZoneBulkUpdate(BaseModel):
    ids: list[int] = Field(default_factory=list)
    zone_type: str | None = None
    parent_id: int | None = None
    is_active: bool | None = None
    map_width: int | None = None
    map_depth: int | None = None
    map_height: int | None = None
    color: str | None = None
    rotation: int | None = None


class GenerateShelvesRequest(BaseModel):
    rack_ids: list[int] = Field(default_factory=list)
    count: int = Field(default=5, ge=1, le=50)
    shelf_width: int = Field(default=115, ge=1)
    shelf_depth: int = Field(default=75, ge=1)
    shelf_height: int = Field(default=3, ge=1)
    prefix: str = Field(default="Shelf")
    child_type: str = Field(default="shelf")
    naming_format: str = Field(default="numeric", pattern="^(numeric|alphabetic)$")


class PublicProductImage(BaseModel):
    id: int
    url: str
    content_type: str | None = None
    original_filename: str | None = None

    model_config = {"from_attributes": True}


class PublicProductRead(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    brand: str | None = None
    product_type: str
    daily_rate: Decimal
    rental_price: Decimal
    weight_kg: Decimal | None = None
    height_cm: Decimal | None = None
    width_cm: Decimal | None = None
    depth_cm: Decimal | None = None
    images: list[PublicProductImage] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class VendorProductBase(BaseModel):
    sku: str | None = None
    name: str
    barcode: str | None = None
    brand: str | None = None
    category: str | None = None
    description: str | None = None
    dimensions: str | None = None
    image_url: str | None = None
    unit_cost: Decimal | None = None
    currency: str | None = None
    stock_quantity: int | None = None
    availability: str | None = None
    vendor_id: int | None = None
    external_reference: str | None = None
    vendor_item_number: str | None = None
    supplier_item_number: str | None = None
    product_url: str | None = None
    weight: Decimal | None = None
    country_of_origin: str | None = None
    intrastat_code: str | None = None
    pieces_per_carton: int | None = None
    expected_delivery_date: date | None = None
    incoming_quantity: int | None = None
    incoming_deliveries: list | None = None
    source_plugin: str | None = None
    is_active: bool = True


class VendorProductCreate(VendorProductBase):
    pass


class VendorProductUpdate(BaseModel):
    sku: str | None = None
    name: str | None = None
    barcode: str | None = None
    brand: str | None = None
    category: str | None = None
    description: str | None = None
    dimensions: str | None = None
    image_url: str | None = None
    unit_cost: Decimal | None = None
    currency: str | None = None
    stock_quantity: int | None = None
    availability: str | None = None
    vendor_id: int | None = None
    external_reference: str | None = None
    vendor_item_number: str | None = None
    supplier_item_number: str | None = None
    source_plugin: str | None = None
    is_active: bool | None = None


class VendorProductRead(VendorProductBase):
    id: int
    raw_payload: dict | None = None
    last_synced_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class VendorProductClusterMember(VendorProductRead):
    vendor_name: str | None = None


class VendorProductClusterRead(BaseModel):
    """A group of vendor products that represent the same physical item."""

    id: int
    name: str
    member_count: int
    keys: list[str] = []
    members: list[VendorProductClusterMember] = []


class BulkDeleteVendorProductsRequest(BaseModel):
    """Delete many vendor products at once.

    Filters are combined with AND; at least one must be provided. ``ids`` takes
    precedence (an explicit list), otherwise rows matching any of the other
    filters are removed. Useful for cleaning up everything a scraper/integration
    imported after the source itself is removed.
    """

    ids: list[int] | None = None
    vendor_id: int | None = None
    source_plugin: str | None = None
    name_contains: str | None = None


ProductRead.model_rebuild()


# --- Bulk (quantity-tracked) stock ------------------------------------------------


class OwnerUnits(BaseModel):
    """Units of a bulk product that one crew member owns, or nobody (null)."""

    owner_crew_id: int | None = None
    owner_name: str | None = None
    # These follow the owner of the product: choose them with 0, also after it gets another owner.
    is_product_owner: bool = False
    quantity: int


class BulkZoneLevelRead(BaseModel):
    zone_id: int
    zone_name: str
    zone_code: str | None = None
    on_hand: int
    # The units in one location have one owner. Empty when no units of the product have their own.
    owner: OwnerUnits | None = None


class BulkJobOutRead(BaseModel):
    job_id: int
    job_code: str
    job_status: str | None = None
    quantity: int
    owners: list[OwnerUnits] = Field(default_factory=list)


class ProductStockRead(BaseModel):
    product_id: int
    tracking_mode: str
    consumable: bool = False
    on_hand: int = 0
    out: int = 0
    # In cases in the warehouse: packed for a job, or back from one and not unpacked.
    packed: int = 0
    levels: list[BulkZoneLevelRead] = Field(default_factory=list)
    out_on_jobs: list[BulkJobOutRead] = Field(default_factory=list)


class StockLevelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    zone_id: int
    on_hand: int
    # Where the 3D map draws the pile (cm from the centre of the location); empty is a place it finds.
    map_x: int | None = None
    map_y: int | None = None
    map_rotation: int | None = None


class StockPositionUpdate(BaseModel):
    zone_id: int
    map_x: int | None = Field(default=None, ge=-100000, le=100000)
    map_y: int | None = Field(default=None, ge=-100000, le=100000)
    map_rotation: int | None = Field(default=None, ge=0, le=359)


# In these requests owner_crew_id 0 is the product's own owner. Units that come to a location with
# units get their owner, and another owner is refused. In an empty one the default is the product's.


class BulkReceiveRequest(BaseModel):
    zone_id: int
    quantity: int = Field(ge=1, le=1000000)
    owner_crew_id: int | None = Field(default=None, ge=0)


class BulkCountRequest(BaseModel):
    zone_id: int
    counted: int = Field(ge=0, le=1000000)
    owner_crew_id: int | None = Field(default=None, ge=0)


class BulkMoveRequest(BaseModel):
    from_zone_id: int
    to_zone_id: int
    quantity: int = Field(ge=1, le=1000000)


class BulkChangeOwnerRequest(BaseModel):
    zone_id: int
    owner_crew_id: int = Field(ge=0)


class JobBulkLineRead(BaseModel):
    product_id: int
    product_name: str
    sku: str | None = None
    consumable: bool
    out_quantity: int
    consumed_quantity: int
    last_zone_id: int | None = None
    # Whose units are still out.
    owners: list[OwnerUnits] = Field(default_factory=list)


class JobOwnerRead(BaseModel):
    """What one owner's gear did on a job: devices and counted units together."""

    owner_crew_id: int | None = None
    owner_name: str | None = None
    # Left on the job, whether it came back or not.
    went_out: int
    came_back: int
    still_out: int


class ConsumableReturnItem(BaseModel):
    product_id: int
    returned_quantity: int = Field(ge=0, le=1000000)
    zone_id: int | None = None
    # Settle only this owner's units. Needed when several owners' are out and only some come back.
    owner_crew_id: int | None = Field(default=None, ge=0)


class ConsumableReturnRequest(BaseModel):
    items: list[ConsumableReturnItem] = Field(min_length=1)


class ConsumableReturnResultLine(BaseModel):
    product_id: int
    returned_quantity: int
    consumed_quantity: int


class ConsumableReturnResult(BaseModel):
    job_id: int
    lines: list[ConsumableReturnResultLine]


InventoryScanResponse.model_rebuild()
