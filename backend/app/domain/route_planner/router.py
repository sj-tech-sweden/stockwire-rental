from datetime import date
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.inventory.models import Device, Product, Zone
from app.domain.jobs import prepacking
from app.domain.jobs.models import Job, JobRequirement
from app.domain.realtime.events import emit_realtime_event
from app.domain.route_planner import routing, transport
from app.domain.route_planner.models import DeliveryRoute, RouteStop, RouteVehicle, Vehicle
from app.domain.route_planner.routing import StopAddress, compute_drive_times, geocode
from app.domain.route_planner.schemas import (
    DriveTimeResponse,
    GoogleMapsExportRequest,
    GoogleMapsExportResponse,
    JobStopRead,
    JobTransportRead,
    PackingListProduct,
    PackingListResponse,
    PackingListStop,
    RouteCreate,
    RouteLocation,
    RouteLocationsResponse,
    RoutePickupZone,
    RouteRead,
    RouteStopCreate,
    RouteStopRead,
    RouteStopReorder,
    RouteUpdate,
    RouteVehicleAssign,
    RouteVehicleRead,
    RouteVehicleReorder,
    StopDriveTime,
    SuggestVehiclesRequest,
    VehicleCreate,
    VehicleRead,
    VehicleStopRead,
    VehicleSuggestion,
    VehicleUpdate,
)

router = APIRouter(prefix="/route-planner", tags=["route-planner"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_route_or_404(route_id: int, db: Session) -> DeliveryRoute:
    route = db.execute(
        select(DeliveryRoute).where(DeliveryRoute.id == route_id)
    ).scalar_one_or_none()
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    return route


def _get_vehicle_or_404(vehicle_id: int, db: Session) -> Vehicle:
    vehicle = db.execute(
        select(Vehicle).where(Vehicle.id == vehicle_id)
    ).scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    return vehicle


def _route_volume_cm3(product: Product) -> Decimal:
    if product.height_cm and product.width_cm and product.depth_cm:
        return Decimal(str(product.height_cm)) * Decimal(str(product.width_cm)) * Decimal(str(product.depth_cm))
    return Decimal(0)


def _build_job_stop_read(job: Job) -> dict:
    venue = job.venue if hasattr(job, "venue") and job.venue else None
    customer = job.company if hasattr(job, "company") and job.company else None
    return {
        "id": job.id,
        "job_code": job.job_code,
        "customer_name": customer.name if customer else (job.company_name or None),
        "venue_name": venue.name if venue else (job.venue_name or None),
        "venue_address": venue.address if venue else None,
        "venue_city": venue.city if venue else None,
        "venue_country": venue.country if venue else None,
        "status": job.status,
        "start_date": job.start_date,
        "end_date": job.end_date,
    }


def _build_full_address(venue) -> str | None:
    """Build a single-line address string for geocoding/routing."""
    if not venue:
        return None
    parts = [venue.address, venue.city, venue.country]
    joined = ", ".join(p for p in parts if p)
    return joined or None


def _build_route_read(db: Session, route: DeliveryRoute) -> RouteRead:
    stops = []
    progress = prepacking.progress(db, {s.job_id for s in route.stops if s.job_id})
    for s in route.stops:
        done = progress.get(s.job_id, {})
        job_read = _build_job_stop_read(s.job) if s.job else None
        vehicle_read = VehicleStopRead(id=s.vehicle.id, name=s.vehicle.name, vehicle_type=s.vehicle.vehicle_type) if s.vehicle else None
        cargo_w, cargo_v = (Decimal(0), Decimal(0))
        if s.job_id:
            cargo_w, cargo_v = _calc_cargo(db, [s.job_id])
        stops.append(RouteStopRead(
            id=s.id, route_id=s.route_id, job_id=s.job_id,
            vehicle_id=s.vehicle_id,
            stop_order=s.stop_order, notes=s.notes,
            job=JobStopRead(**job_read) if job_read else None,
            vehicle=vehicle_read,
            cargo_weight_kg=cargo_w,
            cargo_volume_m3=cargo_v,
            units_needed=done.get("needed", 0),
            units_prepacked=done.get("prepacked", 0),
            units_loaded=done.get("loaded", 0),
        ))
    vehicles = []
    for va in route.vehicle_assignments:
        vehicles.append(RouteVehicleRead(
            vehicle_id=va.vehicle_id,
            vehicle_name=va.vehicle.name if va.vehicle else None,
            vehicle_type=va.vehicle.vehicle_type if va.vehicle else None,
            load_order=va.load_order,
            notes=va.notes,
        ))
    return RouteRead(
        id=route.id, name=route.name, status=route.status,
        start_date=route.start_date, notes=route.notes,
        created_by_id=route.created_by_id,
        created_at=route.created_at, updated_at=route.updated_at,
        stops=stops, vehicles=vehicles,
    )


def _load_route_with_joins(route_id: int, db: Session) -> DeliveryRoute | None:
    return db.execute(
        select(DeliveryRoute)
        .options(
            joinedload(DeliveryRoute.stops).joinedload(RouteStop.job).joinedload(Job.venue),
            joinedload(DeliveryRoute.stops).joinedload(RouteStop.job).joinedload(Job.company),
            joinedload(DeliveryRoute.stops).joinedload(RouteStop.vehicle),
            joinedload(DeliveryRoute.vehicle_assignments).joinedload(RouteVehicle.vehicle),
        )
        .where(DeliveryRoute.id == route_id)
    ).unique().scalar_one_or_none()


# ---------------------------------------------------------------------------
# Vehicles
# ---------------------------------------------------------------------------

@router.get("/vehicles", response_model=list[VehicleRead])
def list_vehicles(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    return db.execute(
        select(Vehicle).where(Vehicle.is_active.is_(True)).order_by(Vehicle.name)
    ).scalars().all()


@router.post("/vehicles", response_model=VehicleRead, status_code=201)
def create_vehicle(payload: VehicleCreate, db: Session = Depends(get_db), _user: User = Depends(require_editor)):
    existing = db.execute(select(Vehicle).where(Vehicle.name == payload.name)).scalar_one_or_none()
    if existing and existing.is_active:
        raise HTTPException(status_code=409, detail="Vehicle name already exists")
    # A deleted vehicle is only hidden and keeps its name: adding it again brings it back.
    vehicle = existing or Vehicle()
    for key, value in {"is_active": True, **payload.model_dump()}.items():
        setattr(vehicle, key, value)
    db.add(vehicle)
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "vehicle", "action": "create", "id": vehicle.id})
    db.refresh(vehicle)
    return vehicle


@router.put("/vehicles/{vehicle_id}", response_model=VehicleRead)
def update_vehicle(vehicle_id: int, payload: VehicleUpdate, db: Session = Depends(get_db), _user: User = Depends(require_editor)):
    vehicle = _get_vehicle_or_404(vehicle_id, db)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] != vehicle.name:
        existing = db.execute(select(Vehicle).where(Vehicle.name == data["name"])).scalar_one_or_none()
        if existing:
            raise HTTPException(status_code=409, detail="Vehicle name already exists")
    for k, v in data.items():
        setattr(vehicle, k, v)
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "vehicle", "action": "update", "id": vehicle_id})
    db.refresh(vehicle)
    return vehicle


@router.delete("/vehicles/{vehicle_id}", status_code=204)
def delete_vehicle(vehicle_id: int, db: Session = Depends(get_db), _user: User = Depends(require_editor)):
    vehicle = _get_vehicle_or_404(vehicle_id, db)
    vehicle.is_active = False
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "vehicle", "action": "delete", "id": vehicle_id})


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/routes", response_model=list[RouteRead])
def list_routes(
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    q = select(DeliveryRoute).options(
        joinedload(DeliveryRoute.stops).joinedload(RouteStop.job).joinedload(Job.venue),
        joinedload(DeliveryRoute.stops).joinedload(RouteStop.job).joinedload(Job.company),
        joinedload(DeliveryRoute.stops).joinedload(RouteStop.vehicle),
        joinedload(DeliveryRoute.vehicle_assignments).joinedload(RouteVehicle.vehicle),
    )
    if status:
        q = q.where(DeliveryRoute.status == status)
    if date_from:
        q = q.where(DeliveryRoute.start_date >= date_from)
    if date_to:
        q = q.where(DeliveryRoute.start_date <= date_to)
    q = q.order_by(DeliveryRoute.start_date.desc(), DeliveryRoute.id.desc())
    routes = db.execute(q).unique().scalars().all()
    return [_build_route_read(db, r) for r in routes]


@router.get("/routes/{route_id}", response_model=RouteRead)
def get_route(route_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    route = _load_route_with_joins(route_id, db)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    return _build_route_read(db, route)


@router.post("/routes", response_model=RouteRead, status_code=201)
def create_route(payload: RouteCreate, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    route = DeliveryRoute(
        name=payload.name,
        start_date=payload.start_date,
        notes=payload.notes,
        created_by_id=user.id,
    )
    db.add(route)
    db.flush()
    for i, stop_in in enumerate(payload.stops, 1):
        job = db.get(Job, stop_in.job_id)
        if not job:
            raise HTTPException(status_code=404, detail=f"Job {stop_in.job_id} not found")
        if stop_in.vehicle_id is not None:
            _get_vehicle_or_404(stop_in.vehicle_id, db)
        db.add(
            RouteStop(
                route_id=route.id, job_id=stop_in.job_id, stop_order=i, notes=stop_in.notes, vehicle_id=stop_in.vehicle_id
            )
        )
    for i, vid in enumerate(payload.vehicle_ids):
        _get_vehicle_or_404(vid, db)
        db.add(RouteVehicle(route_id=route.id, vehicle_id=vid, load_order=i))
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "create", "id": route.id})
    db.refresh(route)
    loaded = _load_route_with_joins(route.id, db)
    return _build_route_read(db, loaded)


@router.put("/routes/{route_id}", response_model=RouteRead)
def update_route(route_id: int, payload: RouteUpdate, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    route = _get_route_or_404(route_id, db)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(route, k, v)
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)


@router.delete("/routes/{route_id}", status_code=204)
def delete_route(route_id: int, db: Session = Depends(get_db), _user: User = Depends(require_editor)):
    route = _get_route_or_404(route_id, db)
    db.delete(route)
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "delete", "id": route_id})


# ---------------------------------------------------------------------------
# Route Vehicles (multi-vehicle assignment)
# ---------------------------------------------------------------------------

@router.post("/routes/{route_id}/vehicles", response_model=RouteRead)
def assign_vehicle(route_id: int, payload: RouteVehicleAssign, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    _get_route_or_404(route_id, db)
    _get_vehicle_or_404(payload.vehicle_id, db)
    existing = db.execute(
        select(RouteVehicle).where(RouteVehicle.route_id == route_id, RouteVehicle.vehicle_id == payload.vehicle_id)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Vehicle already assigned to this route")
    db.add(RouteVehicle(route_id=route_id, vehicle_id=payload.vehicle_id, load_order=payload.load_order, notes=payload.notes))
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)


@router.put("/routes/{route_id}/vehicles/reorder", response_model=RouteRead)
def reorder_vehicles(route_id: int, payload: RouteVehicleReorder, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    _get_route_or_404(route_id, db)
    assignments = db.execute(
        select(RouteVehicle).where(RouteVehicle.route_id == route_id)
    ).scalars().all()
    assign_map = {a.vehicle_id: a for a in assignments}
    for idx, vid in enumerate(payload.vehicle_ids):
        if vid not in assign_map:
            raise HTTPException(status_code=400, detail=f"Vehicle {vid} not assigned to route")
        assign_map[vid].load_order = idx
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)


@router.delete("/routes/{route_id}/vehicles/{vehicle_id}", status_code=204)
def remove_vehicle(route_id: int, vehicle_id: int, db: Session = Depends(get_db), _user: User = Depends(require_editor)):
    assignment = db.execute(
        select(RouteVehicle).where(RouteVehicle.route_id == route_id, RouteVehicle.vehicle_id == vehicle_id)
    ).scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Vehicle not assigned to this route")
    db.delete(assignment)
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})


# ---------------------------------------------------------------------------
# Route Stops
# ---------------------------------------------------------------------------

@router.post("/routes/{route_id}/stops", response_model=RouteRead)
def add_stop(route_id: int, payload: RouteStopCreate, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    _get_route_or_404(route_id, db)
    job = db.get(Job, payload.job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {payload.job_id} not found")
    existing = db.execute(
        select(RouteStop).where(RouteStop.route_id == route_id, RouteStop.job_id == payload.job_id)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Job already in route")
    max_order = db.execute(
        select(func.max(RouteStop.stop_order)).where(RouteStop.route_id == route_id)
    ).scalar() or 0
    db.add(RouteStop(route_id=route_id, job_id=payload.job_id, vehicle_id=payload.vehicle_id, stop_order=max_order + 1, notes=payload.notes))
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)


@router.put("/routes/{route_id}/stops/reorder", response_model=RouteRead)
def reorder_stops(route_id: int, payload: RouteStopReorder, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    _get_route_or_404(route_id, db)
    stops = db.execute(
        select(RouteStop).where(RouteStop.route_id == route_id)
    ).scalars().all()
    stop_map = {s.id: s for s in stops}
    for idx, stop_id in enumerate(payload.stop_ids):
        if stop_id not in stop_map:
            raise HTTPException(status_code=400, detail=f"Stop {stop_id} not in route")
        stop_map[stop_id].stop_order = idx
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)


@router.delete("/routes/{route_id}/stops/{stop_id}", status_code=204)
def remove_stop(route_id: int, stop_id: int, db: Session = Depends(get_db), _user: User = Depends(require_editor)):
    stop = db.execute(
        select(RouteStop).where(RouteStop.id == stop_id, RouteStop.route_id == route_id)
    ).scalar_one_or_none()
    if not stop:
        raise HTTPException(status_code=404, detail="Stop not found")
    db.delete(stop)
    db.flush()
    remaining = db.execute(
        select(RouteStop).where(RouteStop.route_id == route_id).order_by(RouteStop.stop_order)
    ).scalars().all()
    for idx, s in enumerate(remaining, 1):
        s.stop_order = idx
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})


@router.put("/routes/{route_id}/stops/{stop_id}/vehicle", response_model=RouteRead)
def assign_stop_vehicle(route_id: int, stop_id: int, vehicle_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(require_editor)):
    stop = db.execute(
        select(RouteStop).where(RouteStop.id == stop_id, RouteStop.route_id == route_id)
    ).scalar_one_or_none()
    if not stop:
        raise HTTPException(status_code=404, detail="Stop not found")
    stop.vehicle_id = vehicle_id
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

def _calc_cargo(db: Session, job_ids: list[int]) -> tuple[Decimal, Decimal]:
    """Calculate total weight and volume for a set of jobs."""
    total_weight = Decimal(0)
    total_volume = Decimal(0)
    for jid in job_ids:
        job = db.get(Job, jid)
        if not job:
            continue
        reqs = db.execute(
            select(JobRequirement).where(JobRequirement.job_id == jid)
        ).scalars().all()
        for req in reqs:
            product = db.get(Product, req.product_id)
            if not product:
                continue
            qty = Decimal(str(req.quantity_required))
            if product.weight_kg:
                total_weight += Decimal(str(product.weight_kg)) * qty
            v = _route_volume_cm3(product)
            if v > 0:
                total_volume += v * qty / Decimal(1000000)
    return total_weight, total_volume


def _make_suggestion(
    suggestion_id: str,
    vehicles: list[Vehicle],
    total_weight: Decimal,
    total_volume: Decimal,
    is_combo: bool = False,
    combo_description: str | None = None,
) -> VehicleSuggestion:
    """Build a VehicleSuggestion from a list of 1+ vehicles."""
    # For trailers use max_payload_kg (actual load capacity); for others use max_weight_kg
    combined_max_weight = Decimal(0)
    weight_known = False
    for v in vehicles:
        if v.vehicle_type == "trailer" and v.max_payload_kg:
            payload = Decimal(str(v.max_payload_kg))
            towing = next((t for t in vehicles if t.vehicle_type != "trailer" and t.max_tow_weight_kg), None)
            if towing is not None and v.curb_weight_kg:
                # The loaded trailer, not only the empty one, must be within what the vehicle can tow.
                payload = min(payload, Decimal(str(towing.max_tow_weight_kg)) - Decimal(str(v.curb_weight_kg)))
            combined_max_weight += payload
            weight_known = True
        elif v.max_weight_kg:
            combined_max_weight += Decimal(str(v.max_weight_kg))
            weight_known = True
    combined_max_volume: Decimal | None = None
    volumes = [transport.effective_volume(v) for v in vehicles]
    if any(v is not None for v in volumes):
        combined_max_volume = sum(v for v in volumes if v is not None)

    fits = True
    if weight_known and total_weight > combined_max_weight:
        fits = False
    if combined_max_volume is not None and total_volume > combined_max_volume:
        fits = False

    w_util = None
    v_util = None
    if combined_max_weight > 0:
        w_util = float(total_weight / combined_max_weight * 100)
    if combined_max_volume and combined_max_volume > 0:
        v_util = float(total_volume / combined_max_volume * 100)

    label = " + ".join(v.name for v in vehicles)
    return VehicleSuggestion(
        suggestion_id=suggestion_id,
        label=label,
        vehicles=[VehicleRead.model_validate(v) for v in vehicles],
        total_weight_kg=total_weight,
        total_volume_m3=total_volume,
        total_max_weight_kg=combined_max_weight,
        total_max_volume_m3=combined_max_volume,
        fits=fits,
        weight_utilization_pct=w_util,
        volume_utilization_pct=v_util,
        is_combo=is_combo,
        combo_description=combo_description,
    )


@router.post("/suggest-vehicles", response_model=list[VehicleSuggestion])
def suggest_vehicles(payload: SuggestVehiclesRequest, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    route = _load_route_with_joins(payload.route_id, db) if payload.route_id is not None else None
    if payload.route_id is not None and route is None:
        raise HTTPException(status_code=404, detail="Route not found")
    job_ids = list(dict.fromkeys(payload.job_ids))
    if route is not None:
        job_ids += [stop.job_id for stop in route.stops if stop.job_id is not None and stop.job_id not in job_ids]
    total_weight, total_volume = _calc_cargo(db, job_ids)
    vehicles = db.execute(
        select(Vehicle).where(Vehicle.is_active.is_(True)).order_by(Vehicle.name)
    ).scalars().all()

    suggestions: list[VehicleSuggestion] = []

    # --- Single vehicle suggestions ---
    for v in vehicles:
        suggestions.append(_make_suggestion(
            suggestion_id=f"single-{v.id}",
            vehicles=[v],
            total_weight=total_weight,
            total_volume=total_volume,
        ))

    # --- Combo suggestions: towing vehicles + trailers ---
    tow_vehicles = [v for v in vehicles if v.can_pull_trailer and v.vehicle_type in ("truck", "van", "car")]
    trailers = [v for v in vehicles if v.vehicle_type == "trailer"]

    for tow_v in tow_vehicles:
        for trailer in trailers:
            # Check if tow vehicle can pull this trailer (curb weight = trailer's own weight)
            trailer_weight = trailer.curb_weight_kg or trailer.max_weight_kg
            if trailer_weight and tow_v.max_tow_weight_kg:
                if Decimal(str(trailer_weight)) > Decimal(str(tow_v.max_tow_weight_kg)):
                    continue  # trailer too heavy to tow
            combo_id = f"combo-{tow_v.id}-{trailer.id}"
            # Build description with weight info
            parts = [f"{tow_v.name} pulls {trailer.name}"]
            if trailer.curb_weight_kg:
                parts.append(f"curb {trailer.curb_weight_kg}kg")
            if trailer.max_payload_kg:
                parts.append(f"payload {trailer.max_payload_kg}kg")
            desc = " · ".join(parts)
            suggestions.append(_make_suggestion(
                suggestion_id=combo_id,
                vehicles=[tow_v, trailer],
                total_weight=total_weight,
                total_volume=total_volume,
                is_combo=True,
                combo_description=desc,
            ))

    own = [row.vehicle for row in route.vehicle_assignments if row.vehicle is not None] if route is not None else []
    if own:
        together = _make_suggestion("route", own, total_weight, total_volume, is_combo=len(own) > 1)
        together.on_route = True
        suggestions = [together, *(s for s in suggestions if {v.id for v in s.vehicles} != {v.id for v in own})]
    busy = transport.busy_vehicles(
        db, payload.day or (route.start_date if route is not None else None), route.id if route is not None else None
    )
    unmeasured = transport.unmeasured_products(db, job_ids)
    for suggestion in suggestions:
        names = [name for vehicle in suggestion.vehicles for name in busy.get(vehicle.id, [])]
        suggestion.busy_on = list(dict.fromkeys(names))
        suggestion.unmeasured = unmeasured

    def rank(suggestion: VehicleSuggestion) -> tuple:
        # What is on the route already, if it is enough. Then the smallest that fits and is free. A trailer
        # doesn't drive by itself, and a vehicle that nobody measured can't be compared.
        return (
            not suggestion.fits,
            not suggestion.on_route,
            all(vehicle.vehicle_type == "trailer" for vehicle in suggestion.vehicles),
            bool(suggestion.busy_on),
            not suggestion.total_max_weight_kg and not suggestion.total_max_volume_m3,
            suggestion.total_max_weight_kg or Decimal("Infinity"),
            suggestion.total_max_volume_m3 or Decimal("Infinity"),
        )

    suggestions.sort(key=rank)
    return suggestions


@router.get("/jobs/{job_id}/transport", response_model=JobTransportRead)
def get_job_transport(job_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    """The routes and vehicles of a job, and what is loaded in each."""
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return transport.job_transport(db, job)


@router.post("/export-google-maps", response_model=GoogleMapsExportResponse)
def export_google_maps(payload: GoogleMapsExportRequest, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    route = db.execute(
        select(DeliveryRoute)
        .options(
            joinedload(DeliveryRoute.stops).joinedload(RouteStop.job).joinedload(Job.venue),
        )
        .where(DeliveryRoute.id == payload.route_id)
    ).unique().scalar_one_or_none()
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    parts: list[str] = []
    if payload.origin_address:
        parts.append(quote(payload.origin_address))
    for stop in sorted(route.stops, key=lambda s: s.stop_order):
        job = stop.job
        if not job:
            continue
        venue = job.venue if hasattr(job, "venue") and job.venue else None
        if venue and venue.address:
            addr_parts = [venue.address]
            if venue.city:
                addr_parts.append(venue.city)
            if venue.country:
                addr_parts.append(venue.country)
            parts.append(quote(", ".join(addr_parts)))
    if len(parts) < 2:
        raise HTTPException(status_code=400, detail="Route needs at least one stop with a venue address")
    url = "https://www.google.com/maps/dir/" + "/".join(parts)
    return GoogleMapsExportResponse(url=url, stop_count=len(route.stops))


@router.get("/routes/{route_id}/packing-list", response_model=PackingListResponse)
def get_packing_list(route_id: int, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    route = _load_route_with_joins(route_id, db)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    sorted_stops = sorted(route.stops, key=lambda s: s.stop_order)
    progress = prepacking.progress(db, {s.job_id for s in sorted_stops if s.job_id})
    total_weight = Decimal(0)
    total_volume = Decimal(0)
    packing_stops: list[PackingListStop] = []
    for idx, stop in enumerate(reversed(sorted_stops), 1):
        job = stop.job
        if not job:
            continue
        venue = job.venue if hasattr(job, "venue") and job.venue else None
        customer = job.company if hasattr(job, "company") and job.company else None
        products: list[PackingListProduct] = []
        stop_weight = Decimal(0)
        stop_volume = Decimal(0)
        for req in job.requirements:
            product = req.product
            if not product:
                continue
            qty = Decimal(str(req.quantity_required))
            pw = Decimal(str(product.weight_kg)) * qty if product.weight_kg else Decimal(0)
            pv = _route_volume_cm3(product) * qty / Decimal(1000000) if _route_volume_cm3(product) > 0 else Decimal(0)
            products.append(PackingListProduct(
                product_id=product.id, product_name=product.name,
                quantity=req.quantity_required, weight_kg=pw, volume_m3=pv,
            ))
            stop_weight += pw
            stop_volume += pv
        total_weight += stop_weight
        total_volume += stop_volume
        packing_stops.append(PackingListStop(
            stop_order=idx, drop_off_order=stop.stop_order,
            job_id=job.id, job_code=job.job_code,
            customer_name=customer.name if customer else (job.company_name or None),
            venue_name=venue.name if venue else (job.venue_name or None),
            venue_address=venue.address if venue else None,
            vehicle_name=stop.vehicle.name if stop.vehicle else None,
            products=products, stop_weight_kg=stop_weight, stop_volume_m3=stop_volume,
            units_needed=progress[job.id]["needed"],
            units_prepacked=progress[job.id]["prepacked"],
            units_loaded=progress[job.id]["loaded"],
            cases=transport.job_cases(db, job, transport.direction_of(route, job)),
        ))
    assigned_vehicles = [va.vehicle for va in route.vehicle_assignments if va.vehicle]
    return PackingListResponse(
        route_id=route.id, route_name=route.name,
        vehicles=[VehicleRead.model_validate(v) for v in assigned_vehicles],
        total_weight_kg=total_weight, total_volume_m3=total_volume,
        stops=packing_stops,
        vehicle_loads=transport.route_loads(db, route),
    )


# ---------------------------------------------------------------------------
# Drive time & optimization
# ---------------------------------------------------------------------------

def _route_stop_addresses(route: DeliveryRoute) -> list[StopAddress] | None:
    """Build stop addresses for routing; returns None if any stop lacks a venue.

    Prefers stored venue coordinates (latitude/longitude) and only falls back to
    live geocoding of the address when coordinates are absent.
    """
    sorted_stops = sorted(route.stops, key=lambda s: s.stop_order)
    out: list[StopAddress] = []
    for s in sorted_stops:
        venue = s.job.venue if s.job and getattr(s.job, "venue", None) else None
        address = _build_full_address(venue)
        if not address and (venue is None or venue.latitude is None or venue.longitude is None):
            return None
        out.append(StopAddress(
            stop_id=s.id,
            address=address or "",
            lat=venue.latitude if venue else None,
            lon=venue.longitude if venue else None,
        ))
    return out


def _route_stop_locations(route: DeliveryRoute) -> list[tuple[int, str | None, float | None, float | None, bool]]:
    """Resolve coordinates for each stop (stored coords first, then geocoding).

    Returns a list of (stop_id, address, latitude, longitude, resolved) so the
    frontend can preview where each stop lands and flag unresolved addresses.
    """
    out: list[tuple[int, str | None, float | None, float | None, bool]] = []
    for s in sorted(route.stops, key=lambda x: x.stop_order):
        venue = s.job.venue if s.job and getattr(s.job, "venue", None) else None
        address = _build_full_address(venue)
        lat = venue.latitude if venue else None
        lon = venue.longitude if venue else None
        resolved = lat is not None and lon is not None
        if not resolved and address:
            coords = geocode(address)
            if coords:
                lat, lon = coords
                resolved = True
        out.append((s.id, address, lat, lon, resolved))
    return out


def _zone_address_line(zone: Zone) -> str | None:
    return ", ".join(
        p for p in (zone.address_line1, zone.address_line2, zone.postal_code, zone.city, zone.country) if p
    ) or None


def _resolve_zone_effective(zone: Zone) -> tuple[float | None, float | None, str | None]:
    """Walk up the zone parent chain to find inherited coordinates."""
    cur: Zone | None = zone
    while cur is not None:
        if cur.latitude is not None and cur.longitude is not None:
            return cur.latitude, cur.longitude, _zone_address_line(cur)
        cur = cur.parent
    return None, None, None


def _route_pickup_zones(route: DeliveryRoute, db: Session) -> list[RoutePickupZone]:
    """Resolve the storage zones the route's equipment is picked up from.

    For each stop's job, the required products are collected; the storage zones of
    their devices (with a ``location_zone_id``) become pickup points. A zone with no
    own coordinates inherits them from its parent. Returns the de-duplicated, named
    pickup zones used as leading waypoints in drive-time / optimize calculations.
    """
    job_ids = {s.job_id for s in route.stops if s.job_id}
    if not job_ids:
        return []
    product_ids: set[int] = set()
    jobs = db.scalars(select(Job).where(Job.id.in_(job_ids))).all()
    for job in jobs:
        for req in job.requirements:
            if req.product_id:
                product_ids.add(req.product_id)
    if not product_ids:
        return []
    zone_ids: set[int] = set()
    devices = db.scalars(
        select(Device).where(
            Device.product_id.in_(product_ids),
            Device.location_zone_id.isnot(None),
        )
    ).all()
    for dev in devices:
        zone_ids.add(dev.location_zone_id)
    if not zone_ids:
        return []
    zones = db.scalars(select(Zone).where(Zone.id.in_(zone_ids))).all()
    out: list[RoutePickupZone] = []
    for z in zones:
        eff_lat, eff_lon, eff_addr = _resolve_zone_effective(z)
        out.append(RoutePickupZone(
            zone_id=z.id,
            name=z.name,
            latitude=z.latitude,
            longitude=z.longitude,
            address=_zone_address_line(z),
            effective_latitude=eff_lat,
            effective_longitude=eff_lon,
            effective_address=eff_addr,
            resolved=eff_lat is not None and eff_lon is not None,
        ))
    out.sort(key=lambda z: (z.name or ""))
    return out


@router.get("/routes/{route_id}/drive-times", response_model=DriveTimeResponse)
def get_drive_times(
    route_id: int,
    origin_address: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    route = _load_route_with_joins(route_id, db)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    stops = _route_stop_addresses(route)
    if not stops:
        return DriveTimeResponse(
            available=False,
            note="Some stops are missing a venue address and cannot be routed.",
            stops=[],
        )
    pickup_zones = _route_pickup_zones(route, db)
    pickup_points = [(z.effective_latitude, z.effective_longitude) for z in pickup_zones if z.resolved]
    result = compute_drive_times(origin_address, stops, pickup_points)
    return DriveTimeResponse(
        available=result.available,
        note=result.note,
        stops=[StopDriveTime(
            stop_id=leg.stop_id,
            leg_duration_s=leg.leg_duration_s,
            leg_distance_m=leg.leg_distance_m,
        ) for leg in result.legs],
        pickup_zones=pickup_zones,
        total_duration_s=result.total_duration_s,
        total_distance_m=result.total_distance_m,
    )


@router.get("/routes/{route_id}/locations", response_model=RouteLocationsResponse)
def get_route_locations(
    route_id: int,
    origin_address: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """Resolve coordinates for the optional origin and each stop.

    Used by the route preview to show where each point lands and to flag
    addresses that could not be geocoded.
    """
    route = _load_route_with_joins(route_id, db)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")

    pickup_zones = _route_pickup_zones(route, db)

    origin = None
    all_resolved = True
    if origin_address:
        coords = geocode(origin_address) if settings.routing_enabled else None
        origin = RouteLocation(
            address=origin_address,
            latitude=coords[0] if coords else None,
            longitude=coords[1] if coords else None,
            resolved=coords is not None,
        )
        if coords is None:
            all_resolved = False

    stops = []
    for stop_id, address, lat, lon, resolved in _route_stop_locations(route):
        stops.append(RouteLocation(
            stop_id=stop_id,
            address=address,
            latitude=lat,
            longitude=lon,
            resolved=resolved,
        ))
        if not resolved:
            all_resolved = False

    return RouteLocationsResponse(origin=origin, stops=stops, pickup_zones=pickup_zones, all_resolved=all_resolved)


@router.post("/routes/{route_id}/optimize", response_model=RouteRead)
def optimize_route(
    route_id: int,
    origin_address: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_editor),
):
    route = _load_route_with_joins(route_id, db)
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")
    if len(route.stops) < 2:
        raise HTTPException(status_code=400, detail="A route needs at least 2 stops to optimize.")

    stops = _route_stop_addresses(route)
    if not stops:
        raise HTTPException(
            status_code=400,
            detail="Some stops are missing a venue address and cannot be optimized.",
        )

    pickup_zones = _route_pickup_zones(route, db)
    pickup_points = [(z.effective_latitude, z.effective_longitude) for z in pickup_zones if z.resolved]
    optimized_ids = routing.optimize_stop_order(origin_address, stops, pickup_points)
    if not optimized_ids:
        raise HTTPException(
            status_code=409,
            detail=(
                "Route optimization unavailable. Each stop needs resolvable coordinates "
                "(set venue latitude/longitude or a geocodable address) and a reachable "
                "routing provider."
            ),
        )

    stop_map = {s.id: s for s in route.stops}
    for idx, sid in enumerate(optimized_ids):
        if sid not in stop_map:
            raise HTTPException(status_code=400, detail=f"Stop {sid} not part of this route.")
        stop_map[sid].stop_order = idx
    db.commit()
    emit_realtime_event("route_planner.updated", {"entity": "route", "action": "update", "id": route_id})
    loaded = _load_route_with_joins(route_id, db)
    return _build_route_read(db, loaded)
