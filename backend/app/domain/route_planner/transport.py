"""How the routes and vehicles of a job go together with what is prepacked and loaded."""

from __future__ import annotations

from collections.abc import Collection
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.domain.inventory.models import Product
from app.domain.jobs import case_packing, prepacking, vehicle_loads
from app.domain.jobs.models import Job, JobRequirement
from app.domain.route_planner.models import DeliveryRoute, RouteStop, RouteVehicle, Vehicle

CLOSED_ROUTES = ("completed", "cancelled")


def effective_volume(vehicle: Vehicle) -> Decimal | None:
    """The room in a vehicle: what was entered, or from its inside measures."""
    if vehicle.max_volume_m3:
        return Decimal(str(vehicle.max_volume_m3))
    if vehicle.interior_length_cm and vehicle.interior_width_cm and vehicle.interior_height_cm:
        return (
            Decimal(str(vehicle.interior_length_cm))
            * Decimal(str(vehicle.interior_width_cm))
            * Decimal(str(vehicle.interior_height_cm))
            / Decimal(1000000)
        )
    return None


def max_load_kg(vehicle: Vehicle) -> Decimal | None:
    limit = vehicle.max_payload_kg if vehicle.vehicle_type == "trailer" else None
    limit = limit or vehicle.max_weight_kg
    return Decimal(str(limit)) if limit else None


def direction_of(route: DeliveryRoute, job: Job) -> str:
    """Whether a route takes the job's gear out or home: a route on or after the last day of a job goes home."""
    if job.start_date and job.end_date and job.end_date > job.start_date and route.start_date >= job.end_date:
        return vehicle_loads.HOME
    return vehicle_loads.OUT


def planned_vehicles(route: DeliveryRoute, stop: RouteStop) -> list[Vehicle]:
    """The vehicles meant for a stop: its own, or all of the route's when it has none."""
    if stop.vehicle is not None:
        return [stop.vehicle]
    return [row.vehicle for row in route.vehicle_assignments if row.vehicle is not None]


def unmeasured_products(db: Session, job_ids: Collection[int]) -> list[str]:
    """Products the jobs need that have no weight or size, so that a sum of those is too low."""
    products = db.scalars(
        select(Product).where(
            Product.id.in_(
                select(JobRequirement.product_id).where(
                    JobRequirement.job_id.in_(job_ids), JobRequirement.quantity_required > 0
                )
            )
        )
    ).all()
    return sorted(
        product.name
        for product in products
        if not (product.weight_kg and product.height_cm and product.width_cm and product.depth_cm)
    )


def busy_vehicles(db: Session, day: date | None, but_route_id: int | None) -> dict[int, list[str]]:
    """``{vehicle: names of the other routes it is on that day}``."""
    if day is None:
        return {}
    query = (
        select(DeliveryRoute)
        .options(selectinload(DeliveryRoute.vehicle_assignments), selectinload(DeliveryRoute.stops))
        .where(DeliveryRoute.start_date == day, DeliveryRoute.status.not_in(CLOSED_ROUTES))
        .order_by(DeliveryRoute.id)
    )
    if but_route_id is not None:
        query = query.where(DeliveryRoute.id != but_route_id)
    busy: dict[int, list[str]] = {}
    for route in db.scalars(query).all():
        ids = {row.vehicle_id for row in route.vehicle_assignments} | {stop.vehicle_id for stop in route.stops}
        for vehicle_id in ids - {None}:
            busy.setdefault(vehicle_id, []).append(route.name)
    return busy


def _loads_read(db: Session, totals: dict[int | None, dict], planned: dict[int, Vehicle]) -> list[dict]:
    """What is in each vehicle, and whether that is too much. The planned ones come first, also when empty."""
    others = set(totals) - set(planned) - {None}
    vehicles = dict(planned)
    if others:
        vehicles |= {row.id: row for row in db.scalars(select(Vehicle).where(Vehicle.id.in_(others)).order_by(Vehicle.name))}
    empty = {"units": 0, "weight_kg": Decimal(0), "volume_m3": Decimal(0), "unmeasured": set()}
    reads = []
    for vehicle_id, vehicle in [*vehicles.items(), *([(None, None)] if None in totals else [])]:
        total = totals.get(vehicle_id, empty)
        max_weight = max_load_kg(vehicle) if vehicle is not None else None
        max_volume = effective_volume(vehicle) if vehicle is not None else None
        reads.append(
            {
                "vehicle_id": vehicle_id,
                "vehicle_name": vehicle.name if vehicle is not None else None,
                "planned": vehicle_id in planned,
                "units": total["units"],
                "weight_kg": round(total["weight_kg"], 2),
                "volume_m3": round(total["volume_m3"], 3),
                "max_weight_kg": max_weight,
                "max_volume_m3": max_volume,
                "too_heavy": max_weight is not None and total["weight_kg"] > max_weight,
                "too_full": max_volume is not None and total["volume_m3"] > max_volume,
                "unmeasured": sorted(total["unmeasured"]),
            }
        )
    return reads


def job_transport(db: Session, job: Job) -> dict:
    """The Transport part of a job: its routes, and what is in which vehicle on the way out and home."""
    stops = db.scalars(
        select(RouteStop)
        .join(DeliveryRoute, DeliveryRoute.id == RouteStop.route_id)
        .options(
            selectinload(RouteStop.vehicle),
            selectinload(RouteStop.route).selectinload(DeliveryRoute.vehicle_assignments).selectinload(RouteVehicle.vehicle),
            selectinload(RouteStop.route).selectinload(DeliveryRoute.stops),
        )
        .where(RouteStop.job_id == job.id, DeliveryRoute.status != "cancelled")
        .order_by(DeliveryRoute.start_date, DeliveryRoute.id, RouteStop.stop_order)
    ).all()
    planned: dict[str, dict[int, Vehicle]] = {vehicle_loads.OUT: {}, vehicle_loads.HOME: {}}
    routes: dict[int, dict] = {}
    for stop in stops:
        route = stop.route
        direction = direction_of(route, job)
        vehicles = planned_vehicles(route, stop)
        planned[direction] |= {vehicle.id: vehicle for vehicle in vehicles}
        routes.setdefault(
            route.id,
            {
                "route_id": route.id,
                "name": route.name,
                "status": route.status,
                "start_date": route.start_date,
                "direction": direction,
                "stop_count": len(route.stops),
                "vehicles": [{"id": vehicle.id, "name": vehicle.name} for vehicle in vehicles],
            },
        )
    loads = vehicle_loads.job_loads(db, job)
    return {
        "job_id": job.id,
        **prepacking.progress(db, [job.id])[job.id],
        "routes": list(routes.values()),
        "out": _loads_read(db, vehicle_loads.vehicle_totals([loads], vehicle_loads.OUT), planned[vehicle_loads.OUT]),
        "home": _loads_read(db, vehicle_loads.vehicle_totals([loads], vehicle_loads.HOME), planned[vehicle_loads.HOME]),
        "left_at_venue": loads["left_at_venue"],
        "anything_loaded_home": loads["anything_loaded_home"],
    }


def route_loads(db: Session, route: DeliveryRoute) -> list[dict]:
    """What is really in each vehicle of a route, for all its jobs together."""
    planned = {row.vehicle_id: row.vehicle for row in route.vehicle_assignments if row.vehicle is not None}
    merged: dict[int | None, dict] = {}
    for job in {stop.job.id: stop.job for stop in route.stops if stop.job is not None}.values():
        for vehicle_id, total in vehicle_loads.vehicle_totals(
            [vehicle_loads.job_loads(db, job)], direction_of(route, job)
        ).items():
            into = merged.setdefault(
                vehicle_id, {"units": 0, "weight_kg": Decimal(0), "volume_m3": Decimal(0), "unmeasured": set()}
            )
            for key in ("units", "weight_kg", "volume_m3"):
                into[key] += total[key]
            into["unmeasured"] |= total["unmeasured"]
    return _loads_read(db, merged, planned)


def job_cases(db: Session, job: Job, direction: str) -> list[dict]:
    """The job's cases with what is in them, prepacked or loaded, and in which vehicle those are."""
    loads = {row["device_id"]: row for row in vehicle_loads.job_loads(db, job)["entries"] if row["device_id"]}
    vehicle_names = {}
    for row in loads.values():
        for share in row[direction]:
            if share["vehicle_id"] is not None and share["vehicle_id"] not in vehicle_names:
                vehicle = db.get(Vehicle, share["vehicle_id"])
                vehicle_names[share["vehicle_id"]] = vehicle.name if vehicle is not None else None

    def lines(rows: list[dict]) -> list[dict]:
        units: dict[str, int] = {}
        for row in rows:
            name = f"{row['product_name']} {row['asset_tag']}" if row.get("is_case") else row["product_name"]
            units[name] = units.get(name, 0) + row["quantity"]
        return [{"product_name": name, "quantity": quantity} for name, quantity in units.items()]

    result = []
    for case in case_packing.job_cases_view(db, job)["cases"]:
        if case["state"] != "out":
            continue
        share = (loads.get(case["case_device_id"]) or {}).get(direction) or []
        result.append(
            {
                "asset_tag": case["asset_tag"],
                "product_name": case["product_name"],
                "state": "loaded",
                "vehicle_name": vehicle_names.get(share[0]["vehicle_id"]) if share else None,
                "inside": case["parent_case_device_id"] is not None,
                "contents": lines(case["lines"]),
            }
        )
    packed = prepacking.job_view(db, job)["lines"]
    for case in packed:
        if case["is_case"]:
            result.append(
                {
                    "asset_tag": case["asset_tag"],
                    "product_name": case["product_name"],
                    "state": "prepacked",
                    "vehicle_name": None,
                    "inside": case["case_device_id"] is not None,
                    "contents": lines([row for row in packed if row["case_device_id"] == case["device_id"]]),
                }
            )
    return result
