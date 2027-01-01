from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


# ---------- Vehicle ----------

class VehicleBase(BaseModel):
    name: str
    vehicle_type: Literal["truck", "van", "trailer", "car"]
    license_plate: str | None = None
    max_weight_kg: Decimal | None = None
    max_volume_m3: Decimal | None = None
    interior_length_cm: Decimal | None = None
    interior_width_cm: Decimal | None = None
    interior_height_cm: Decimal | None = None
    can_pull_trailer: bool = False
    max_tow_weight_kg: Decimal | None = None
    curb_weight_kg: Decimal | None = None
    max_payload_kg: Decimal | None = None
    notes: str | None = None
    is_active: bool = True


class VehicleCreate(VehicleBase):
    pass


class VehicleUpdate(BaseModel):
    name: str | None = None
    vehicle_type: Literal["truck", "van", "trailer", "car"] | None = None
    license_plate: str | None = None
    max_weight_kg: Decimal | None = None
    max_volume_m3: Decimal | None = None
    interior_length_cm: Decimal | None = None
    interior_width_cm: Decimal | None = None
    interior_height_cm: Decimal | None = None
    can_pull_trailer: bool | None = None
    max_tow_weight_kg: Decimal | None = None
    curb_weight_kg: Decimal | None = None
    max_payload_kg: Decimal | None = None
    notes: str | None = None
    is_active: bool | None = None


class VehicleRead(BaseModel):
    id: int
    name: str
    vehicle_type: str
    license_plate: str | None = None
    max_weight_kg: Decimal | None = None
    max_volume_m3: Decimal | None = None
    interior_length_cm: Decimal | None = None
    interior_width_cm: Decimal | None = None
    interior_height_cm: Decimal | None = None
    can_pull_trailer: bool
    max_tow_weight_kg: Decimal | None = None
    curb_weight_kg: Decimal | None = None
    max_payload_kg: Decimal | None = None
    notes: str | None = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Route Vehicle ----------

class RouteVehicleRead(BaseModel):
    vehicle_id: int
    vehicle_name: str | None = None
    vehicle_type: str | None = None
    load_order: int = 0
    notes: str | None = None

    model_config = {"from_attributes": True}


class RouteVehicleAssign(BaseModel):
    vehicle_id: int
    load_order: int = 0
    notes: str | None = None


class RouteVehicleReorder(BaseModel):
    vehicle_ids: list[int]  # ordered list of vehicle IDs


# ---------- Route Stop ----------

class JobStopRead(BaseModel):
    id: int
    job_code: str | None = None
    customer_name: str | None = None
    venue_name: str | None = None
    venue_address: str | None = None
    venue_city: str | None = None
    venue_country: str | None = None
    status: str | None = None
    start_date: date | None = None
    end_date: date | None = None

    model_config = {"from_attributes": True}


class VehicleStopRead(BaseModel):
    id: int
    name: str | None = None
    vehicle_type: str | None = None
    model_config = {"from_attributes": True}

class RouteStopRead(BaseModel):
    id: int
    route_id: int
    job_id: int
    vehicle_id: int | None = None
    stop_order: int
    notes: str | None = None
    job: JobStopRead | None = None
    vehicle: VehicleStopRead | None = None
    cargo_weight_kg: Decimal | None = None
    cargo_volume_m3: Decimal | None = None
    # Of what the job needs: in a case in the warehouse, and loaded.
    units_needed: int = 0
    units_prepacked: int = 0
    units_loaded: int = 0

    model_config = {"from_attributes": True}


class StopDriveTime(BaseModel):
    stop_id: int
    leg_duration_s: float | None = None
    leg_distance_m: float | None = None


class RoutePickupZone(BaseModel):
    zone_id: int
    name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    address: str | None = None
    effective_latitude: float | None = None
    effective_longitude: float | None = None
    effective_address: str | None = None
    resolved: bool = False


class DriveTimeResponse(BaseModel):
    available: bool
    note: str | None = None
    stops: list[StopDriveTime] = []
    pickup_zones: list[RoutePickupZone] = []
    total_duration_s: float | None = None
    total_distance_m: float | None = None


class RouteLocation(BaseModel):
    stop_id: int | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    resolved: bool = False


class RouteLocationsResponse(BaseModel):
    origin: RouteLocation | None = None
    stops: list[RouteLocation] = []
    pickup_zones: list[RoutePickupZone] = []
    all_resolved: bool = False


class RouteStopCreate(BaseModel):
    job_id: int
    vehicle_id: int | None = None
    notes: str | None = None


class RouteStopReorder(BaseModel):
    stop_ids: list[int]


# ---------- Route ----------

class RouteBase(BaseModel):
    name: str
    start_date: date
    notes: str | None = None


class RouteCreate(RouteBase):
    stops: list[RouteStopCreate] = []
    vehicle_ids: list[int] = []


class RouteUpdate(BaseModel):
    name: str | None = None
    status: Literal["planned", "in_progress", "completed", "cancelled"] | None = None
    start_date: date | None = None
    notes: str | None = None


class RouteRead(BaseModel):
    id: int
    name: str
    status: str
    start_date: date
    notes: str | None = None
    created_by_id: int | None = None
    created_at: datetime
    updated_at: datetime
    stops: list[RouteStopRead] = []
    vehicles: list[RouteVehicleRead] = []

    model_config = {"from_attributes": True}


# ---------- Planning ----------

class VehicleSuggestion(BaseModel):
    suggestion_id: str  # unique ID for this suggestion
    label: str  # human-readable label e.g. "Truck 1" or "Car 1 + Trailer 1"
    vehicles: list[VehicleRead]
    total_weight_kg: Decimal
    total_volume_m3: Decimal
    total_max_weight_kg: Decimal
    total_max_volume_m3: Decimal | None = None
    fits: bool
    weight_utilization_pct: float | None = None
    volume_utilization_pct: float | None = None
    is_combo: bool = False
    combo_description: str | None = None  # e.g. "Car pulls trailer"
    # The vehicles that are on the route already, together.
    on_route: bool = False
    # Other routes that one of these vehicles is on that day.
    busy_on: list[str] = []
    # Products without a weight or size: the real load is bigger than the sum.
    unmeasured: list[str] = []


class SuggestVehiclesRequest(BaseModel):
    job_ids: list[int]
    # The route it is for: its other stops count too, and its own vehicles come first when they are enough.
    route_id: int | None = None
    # Look for other routes on this day. Left out, it is the day of the route.
    day: date | None = None


# ---------- Transport of a job ----------

class VehicleLoadRead(BaseModel):
    """What is in a vehicle. No vehicle is what was loaded without saying in which."""

    vehicle_id: int | None = None
    vehicle_name: str | None = None
    planned: bool
    units: int
    weight_kg: Decimal
    volume_m3: Decimal
    max_weight_kg: Decimal | None = None
    max_volume_m3: Decimal | None = None
    too_heavy: bool
    too_full: bool
    unmeasured: list[str] = []


class TransportVehicle(BaseModel):
    id: int
    name: str


class TransportRoute(BaseModel):
    route_id: int
    name: str
    status: str
    start_date: date
    direction: Literal["out", "home"]
    stop_count: int
    vehicles: list[TransportVehicle] = []


class JobTransportRead(BaseModel):
    job_id: int
    needed: int
    prepacked: int
    loaded: int
    routes: list[TransportRoute] = []
    out: list[VehicleLoadRead] = []
    home: list[VehicleLoadRead] = []
    left_at_venue: int = 0
    anything_loaded_home: bool = False


class GoogleMapsExportRequest(BaseModel):
    route_id: int
    origin_address: str | None = None


class GoogleMapsExportResponse(BaseModel):
    url: str
    stop_count: int


class PackingListStop(BaseModel):
    stop_order: int
    drop_off_order: int
    job_id: int
    job_code: str | None = None
    customer_name: str | None = None
    venue_name: str | None = None
    venue_address: str | None = None
    vehicle_name: str | None = None
    products: list["PackingListProduct"] = []
    stop_weight_kg: Decimal = Decimal("0")
    stop_volume_m3: Decimal = Decimal("0")
    units_needed: int = 0
    units_prepacked: int = 0
    units_loaded: int = 0
    cases: list["PackingListCase"] = []


class PackingListCaseLine(BaseModel):
    product_name: str
    quantity: int


class PackingListCase(BaseModel):
    asset_tag: str
    product_name: str
    state: Literal["prepacked", "loaded"]
    vehicle_name: str | None = None
    # It is in another case.
    inside: bool = False
    contents: list[PackingListCaseLine] = []


class PackingListProduct(BaseModel):
    product_id: int
    product_name: str | None = None
    quantity: int
    weight_kg: Decimal | None = None
    volume_m3: Decimal | None = None


class PackingListResponse(BaseModel):
    route_id: int
    route_name: str
    vehicles: list[VehicleRead] = []
    total_weight_kg: Decimal = Decimal("0")
    total_volume_m3: Decimal = Decimal("0")
    stops: list[PackingListStop] = []
    vehicle_loads: list["VehicleLoadRead"] = []
