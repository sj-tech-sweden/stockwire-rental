from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.cases.schemas import (
    CaseCoverage,
    CaseSuggestion,
    OverlappingJobRead,
    ReclaimableExcess,
)
from app.domain.inventory.availability import calculate_product_availability
from app.domain.inventory.sites import job_site_id
from app.domain.inventory.models import (
    Device,
    Product,
    ProductAccessory,
    ProductComponent,
)
from app.domain.jobs.models import Job, JobRequirement


def _name(product: Product | None) -> str:
    return product.name if product else "Unknown product"


def job_lines(db: Session, job_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(JobRequirement, Product)
        .join(Product, Product.id == JobRequirement.product_id)
        .where(JobRequirement.job_id == job_id)
        .order_by(JobRequirement.id)
    ).all()
    return [
        {
            "id": requirement.id,
            "requirement": requirement,
            "product": product,
            "product_id": product.id,
            "needed": max(int(requirement.quantity_required or 0), 0),
            "picked": max(int(requirement.quantity_picked or 0), 0),
        }
        for requirement, product in rows
    ]


def case_products(db: Session) -> list[Product]:
    return list(
        db.scalars(select(Product).where(Product.product_type == "case").order_by(Product.name)).all()
    )


def bom_units(db: Session, case_product_id: int, product_id: int) -> int:
    """Units declared on the case product's component/accessory BOM."""
    component_units = db.scalar(
        select(func.coalesce(func.sum(ProductComponent.quantity), 0)).where(
            ProductComponent.parent_product_id == case_product_id,
            ProductComponent.component_product_id == product_id,
        )
    )
    accessory_units = db.scalar(
        select(func.coalesce(func.sum(ProductAccessory.quantity), 0)).where(
            ProductAccessory.parent_product_id == case_product_id,
            ProductAccessory.accessory_product_id == product_id,
        )
    )
    return int(component_units or 0) + int(accessory_units or 0)


CASE_IN_STORE_STATUSES = ("available", "reserved")


def case_devices_for(db: Session, case_product_id: int) -> list[Device]:
    """Physical cases worth suggesting: never one in maintenance, and cases that
    are in store before ones that are out on another job right now."""
    devices = list(
        db.scalars(
            select(Device)
            .where(Device.product_id == case_product_id, Device.status != "maintenance")
            .order_by(Device.asset_tag)
        ).all()
    )
    in_store = [device for device in devices if device.status in CASE_IN_STORE_STATUSES]
    return in_store or devices


def physical_units(db: Session, case_device_id: int, product_id: int) -> int:
    return int(
        db.scalar(
            select(func.count()).select_from(Device).where(
                Device.case_device_id == case_device_id,
                Device.product_id == product_id,
            )
        )
        or 0
    )


def case_options(db: Session, case_product: Product, product_id: int) -> list[tuple[Device | None, int]]:
    """Capacity of each physical case device, not the sum across all cases."""
    bom = bom_units(db, case_product.id, product_id)
    devices = case_devices_for(db, case_product.id)
    if not devices:
        return [(None, bom)] if bom > 0 else []
    options: list[tuple[Device | None, int]] = []
    for device in devices:
        units = physical_units(db, device.id, product_id)
        if units <= 0 and bom > 0:
            units = bom
        if units > 0:
            options.append((device, units))
    return options


def pick_best_option(options: list[tuple[Device | None, int]], needed: int):
    if not options:
        return None
    return min(
        options,
        key=lambda item: (
            0 if item[1] >= needed else 1,
            max(item[1] - needed, 0),
            -min(needed, item[1]),
            item[0].asset_tag if item[0] else "",
        ),
    )


def _rule_matches(rule: dict[str, Any], line: dict[str, Any]) -> bool:
    if not rule.get("enabled", True):
        return False
    product: Product = line["product"]
    match_type = rule.get("matchType")
    value = str(rule.get("value") or "").strip()
    if not value:
        return False
    if match_type == "product":
        try:
            return line["product_id"] == int(value)
        except ValueError:
            return False
    if match_type == "product_type":
        return (product.product_type or "") == value.lower()
    category = f"{product.category or ''} {_name(product)}".lower()
    if match_type == "category":
        return value.lower() in category
    if match_type == "tag":
        specs = product.specs if isinstance(product.specs, dict) else {}
        tags = specs.get("tags")
        if isinstance(tags, list):
            tags = " ".join(str(tag) for tag in tags)
        return value.lower() in f"{tags or ''} {category}"
    return False


def _coverage_for(
    matched_lines: list[dict[str, Any]], option: tuple[Device | None, int]
) -> list[CaseCoverage]:
    """Split one case device's capacity across the lines it covers.

    Capacity is consumed line by line so several requirement lines for the same
    product cannot each claim the full case. The excess (capacity beyond the
    total need) is attributed to the first line so summed excess stays correct.
    """
    _device, units = option
    total_needed = sum(line["needed"] for line in matched_lines)
    remaining = units
    excess_left = max(units - total_needed, 0)
    coverage: list[CaseCoverage] = []
    for index, line in enumerate(matched_lines):
        needed = line["needed"]
        covered = min(needed, remaining)
        remaining -= covered
        coverage.append(
            CaseCoverage(
                requirement_id=line["requirement"].id,
                product_id=line["product_id"],
                product_name=_name(line["product"]),
                needed=needed,
                case_units=units,
                covered=covered,
                excess=excess_left if index == 0 else 0,
            )
        )
    return coverage


def _group_reason(coverage: list[CaseCoverage], case_name: str) -> str:
    parts = [
        f"{item.covered} of {item.needed} needed {item.product_name} "
        f"from {item.case_units} in {case_name}"
        for item in coverage
    ]
    excess = sum(item.excess for item in coverage)
    reason = "Covers " + "; ".join(parts)
    if excess:
        reason += f"; {excess} extra unit{'s' if excess != 1 else ''} carried as reclaimable excess"
    return reason


def build_suggestions(
    db: Session, job: Job, lines: list[dict[str, Any]], rules: list[dict[str, Any]]
) -> list[CaseSuggestion]:
    cases = case_products(db)
    cases_by_id = {case.id: case for case in cases}
    suggestions: list[CaseSuggestion] = []
    matched_ids: set[int] = set()

    for rule in rules:
        if not rule.get("enabled", True):
            continue
        matched = [line for line in lines if line["id"] not in matched_ids and _rule_matches(rule, line)]
        if not matched:
            continue
        case = cases_by_id.get(int(rule.get("caseProductId") or 0))
        if case is None:
            continue
        rule_coverage: list[CaseCoverage] = []
        chosen_device: Device | None = None
        by_product: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for line in matched:
            by_product[line["product_id"]].append(line)
        for product_id, product_lines in by_product.items():
            option = pick_best_option(
                case_options(db, case, product_id),
                sum(line["needed"] for line in product_lines),
            )
            if option is None:
                continue
            if chosen_device is None and option[0] is not None:
                chosen_device = option[0]
            rule_coverage.extend(_coverage_for(product_lines, option))
        if not rule_coverage:
            continue
        # Only consume lines the case could actually cover; unmatched products
        # stay available for the grouping tier.
        covered_ids = {item.requirement_id for item in rule_coverage}
        matched_ids.update(covered_ids)
        suggestions.append(
            CaseSuggestion(
                tier="rule",
                case_product_id=case.id,
                case_product_name=_name(case),
                case_device_id=chosen_device.id if chosen_device else None,
                case_asset_tag=chosen_device.asset_tag if chosen_device else None,
                reason=rule.get("reason") or f"Rule: {rule.get('matchType')} {rule.get('value')} → {_name(case)}",
                reason_code="explicit_rule",
                coverage=rule_coverage,
                excess_units=sum(item.excess for item in rule_coverage),
                match_ids=[line["id"] for line in matched if line["id"] in covered_ids],
            )
        )

    remaining = [line for line in lines if line["id"] not in matched_ids]
    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for line in remaining:
        groups[line["product_id"]].append(line)

    grouped: dict[tuple[int, int | None], list[CaseCoverage]] = defaultdict(list)
    chosen_devices: dict[tuple[int, int | None], Device | None] = {}
    for product_id, product_lines in groups.items():
        needed = sum(line["needed"] for line in product_lines)
        candidates: list[tuple[Product, tuple[Device | None, int]]] = []
        for case in cases:
            for option in case_options(db, case, product_id):
                candidates.append((case, option))
        if not candidates:
            continue
        best_case, best_option = min(
            candidates,
            key=lambda item: (
                0 if item[1][1] >= needed else 1,
                max(item[1][1] - needed, 0),
                -min(needed, item[1][1]),
                item[1][0].asset_tag if item[1][0] else "",
                item[0].name,
            ),
        )
        device = best_option[0]
        key = (best_case.id, device.id if device else None)
        chosen_devices[key] = device
        grouped[key].extend(_coverage_for(product_lines, best_option))

    for (case_id, _device_id), coverage in grouped.items():
        case = cases_by_id[case_id]
        device = chosen_devices.get((case_id, _device_id))
        suggestions.append(
            CaseSuggestion(
                tier="grouping",
                case_product_id=case.id,
                case_product_name=_name(case),
                case_device_id=device.id if device else None,
                case_asset_tag=device.asset_tag if device else None,
                reason=_group_reason(coverage, _name(case)),
                reason_code="pack_case_grouping",
                coverage=coverage,
                excess_units=sum(item.excess for item in coverage),
                match_ids=[item.requirement_id for item in coverage],
            )
        )

    suggestions.sort(
        key=lambda item: (
            0 if item.tier == "rule" else 1,
            -sum(coverage.covered for coverage in item.coverage),
            item.excess_units,
            item.case_product_name,
        )
    )
    return suggestions


def build_warnings(
    lines: list[dict[str, Any]], suggestions: list[CaseSuggestion]
) -> list[str]:
    covered_ids = {requirement_id for item in suggestions for requirement_id in item.match_ids}
    warnings: list[str] = []
    for line in lines:
        if line["id"] not in covered_ids:
            warnings.append(f"No case suggestion for {_name(line['product'])}")
    for suggestion in suggestions:
        if suggestion.excess_units:
            warnings.append(
                f"{suggestion.excess_units} extra unit{'s' if suggestion.excess_units != 1 else ''} "
                f"from {suggestion.case_product_name} will be carried and are reclaimable"
            )
    return warnings


def _overlaps(
    first_start: date | None,
    first_end: date | None,
    second_start: date | None,
    second_end: date | None,
    pre_days: int,
    post_days: int,
) -> bool:
    if not first_start or not first_end or not second_start or not second_end:
        return False
    return (
        first_start - timedelta(days=pre_days) <= second_end + timedelta(days=post_days)
        and second_start - timedelta(days=pre_days) <= first_end + timedelta(days=post_days)
    )


def reclaimable_excess(
    db: Session,
    job: Job,
    lines: list[dict[str, Any]],
    suggestions: list[CaseSuggestion],
    buffers: dict[str, int],
) -> list[ReclaimableExcess]:
    pre_days = int(buffers.get("pre_days", 0))
    post_days = int(buffers.get("post_days", 0))
    suggested_excess: dict[int, int] = {}
    for suggestion in suggestions:
        for coverage in suggestion.coverage:
            if coverage.product_id is None:
                continue
            suggested_excess[coverage.product_id] = (
                suggested_excess.get(coverage.product_id, 0) + coverage.excess
            )

    other_jobs = list(
        db.scalars(
            select(Job).where(
                Job.id != job.id,
                Job.status.notin_(["cancelled", "completed"]),
                Job.start_date.is_not(None),
                Job.end_date.is_not(None),
            )
        ).all()
    )
    result: list[ReclaimableExcess] = []
    for line in lines:
        product_id = line["product_id"]
        carried = max(line["picked"] - line["needed"], 0)
        excess = max(suggested_excess.get(product_id, 0), carried)
        # A case that gear is packed in goes along without being on the list. It is no spare unit.
        if excess <= 0 or (line["product"].product_type == "case" and line["needed"] == 0):
            continue
        overlaps: list[OverlappingJobRead] = []
        for other in other_jobs:
            if not _overlaps(job.start_date, job.end_date, other.start_date, other.end_date, pre_days, post_days):
                continue
            other_lines = [
                item for item in other.requirements if item.product_id == product_id
            ]
            if not other_lines:
                continue
            # Exclude the overlapping job's own demand: the shortfall is what it
            # cannot get from units held by other jobs, not from itself.
            availability = calculate_product_availability(
                db, [product_id], other.start_date, other.end_date, buffers=buffers, exclude_job_id=other.id,
                site_id=job_site_id(db, other),
            )
            available = int(availability[0]["available_quantity"]) if availability else 0
            for requirement in other_lines:
                needed = max(int(requirement.quantity_required or 0), 0)
                shortfall = max(needed - available, 0)
                if shortfall <= 0:
                    continue
                overlaps.append(
                    OverlappingJobRead(
                        job_id=other.id,
                        job_code=other.job_code,
                        needed=needed,
                        shortfall=shortfall,
                        reclaimable_units=min(excess, shortfall),
                    )
                )
        result.append(
            ReclaimableExcess(
                product_id=product_id,
                product_name=_name(line["product"]),
                excess_units=excess,
                carried_units=carried,
                overlapping_jobs=overlaps,
            )
        )
    return result
