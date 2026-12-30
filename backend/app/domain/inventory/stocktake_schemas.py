from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class StocktakeCreate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    scope_zone_id: int | None = None
    product_ids: list[int] | None = None
    # Count every product counted by quantity that has never had stock.
    first_count: bool = False
    notes: str | None = None


class StocktakeScanRequest(BaseModel):
    code: str = Field(min_length=1, max_length=255)
    zone_id: int | None = None
    quantity: int | None = Field(default=None, ge=0)
    # Whose bulk units; 0 is the product's own owner. Needed when several owners have some there.
    owner_crew_id: int | None = Field(default=None, ge=0)


class StocktakeDeviceCount(BaseModel):
    device_id: int
    zone_id: int


class StocktakeBulkCount(BaseModel):
    product_id: int
    zone_id: int
    counted: int = Field(ge=0)
    # What the shelf held as the phone saw it (sent with counts queued offline).
    expected: int | None = Field(default=None, ge=0)
    # Whose units (see StocktakeScanRequest).
    owner_crew_id: int | None = Field(default=None, ge=0)


class StocktakeLineAccept(BaseModel):
    accepted: bool


class StocktakeSummary(BaseModel):
    id: int
    name: str
    status: str
    scope_zone_id: int | None = None
    scope_zone_name: str | None = None
    scope_product_ids: list[int] = []
    notes: str | None = None
    created_at: datetime | None = None
    submitted_at: datetime | None = None
    applied_at: datetime | None = None
    counted_lines: int = 0
    variances: dict[str, int] = {}


class StocktakeZone(BaseModel):
    id: int
    name: str
    code: str | None = None
    parent_id: int | None = None
    barcode: str | None = None
    qr_code: str | None = None


class StocktakeDevice(BaseModel):
    device_id: int
    asset_tag: str | None = None
    label: str
    codes: list[str] = []
    product_id: int | None = None
    product_name: str | None = None
    zone_id: int | None = None
    zone_name: str | None = None
    status: str | None = None
    is_case: bool = False
    case_device_id: int | None = None
    case_label: str | None = None


class StocktakeExpectedStock(BaseModel):
    product_id: int
    zone_id: int
    # Whose units, for products with has_owners.
    owner_crew_id: int | None = None
    owner_name: str | None = None
    is_product_owner: bool = False
    on_hand: int


class StocktakeBulkProduct(BaseModel):
    product_id: int
    product_name: str
    sku: str | None = None
    barcode: str | None = None
    consumable: bool = False
    # Some units have an owner of their own, so each owner's units are counted on their own.
    has_owners: bool = False


class StocktakeLineRead(BaseModel):
    id: int
    kind: str
    device_id: int | None = None
    device_label: str | None = None
    device_status: str | None = None
    product_id: int | None = None
    product_name: str | None = None
    sku: str | None = None
    zone_id: int | None = None
    zone_name: str | None = None
    expected_zone_id: int | None = None
    expected_zone_name: str | None = None
    owner_crew_id: int | None = None
    owner_name: str | None = None
    is_product_owner: bool = False
    expected_quantity: int | None = None
    counted_quantity: int | None = None
    counted_at: datetime | None = None
    variance: str | None = None
    accepted: bool = True
    actionable: bool = False
    outcome: str | None = None
    value: Decimal = Decimal(0)


class StocktakeView(StocktakeSummary):
    zones: list[StocktakeZone] = []
    expected_devices: list[StocktakeDevice] = []
    expected_stock: list[StocktakeExpectedStock] = []
    bulk_products: list[StocktakeBulkProduct] = []
    counted_devices: list[StocktakeDevice] = []
    lines: list[StocktakeLineRead] = []


class StocktakeScanResult(BaseModel):
    kind: str
    device_id: int | None = None
    product_id: int | None = None
    product_name: str | None = None
    counted_devices: int = 0
    view: StocktakeView | None = None


class StocktakeApplyResult(BaseModel):
    applied: int
    skipped: int
    view: StocktakeView


class CycleCountSuggestion(BaseModel):
    zone_id: int
    zone_name: str
    zone_code: str | None = None
    devices: int
    units: int
    value: Decimal
    last_counted_at: datetime | None = None
    count_open: bool = False


class FirstCountInfo(BaseModel):
    product_ids: list[int]


class ShrinkageBucket(BaseModel):
    lost: int
    found: int
    net: int
    lost_value: Decimal
    found_value: Decimal
    net_value: Decimal


class ShrinkagePeriod(ShrinkageBucket):
    period: str


class ShrinkageProduct(ShrinkageBucket):
    product_id: int
    product_name: str | None = None
    sku: str | None = None


class ShrinkageReport(BaseModel):
    periods: list[ShrinkagePeriod]
    products: list[ShrinkageProduct]
