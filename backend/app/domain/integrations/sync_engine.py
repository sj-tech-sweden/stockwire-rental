import logging
import os
import secrets
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.domain.customers.models import Company, Person
from app.domain.integrations import merge, sync_log
from app.domain.integrations.merge import Unit
from app.domain.integrations.twenty_client import TwentyClient
from app.domain.jobs.models import Job

logger = logging.getLogger(__name__)


class TwentyRecordNotFoundError(Exception):
    """Raised when a Twenty record referenced by external_reference no longer exists."""


def _links_field(url: str | None, label: str = "Stockwire") -> dict[str, str] | None:
    """Format a URL for Twenty LINKS typed fields."""
    if not url:
        return None
    return {"primaryLinkUrl": url, "primaryLinkLabel": label}

STAGE_MAP = {
    "draft": "NEW",
    "confirmed": "SCREENING",
    "in_progress": "MEETING",
    "completed": "CUSTOMER",
    "cancelled": "NEW",
}

SYNC_PAGE_SIZE = 50

# Fields that are custom-added via schema provisioning; may not exist on older records
_STOCKWIRE_FIELDS = {
    "stockwireUrl", "stockwireId", "stockwireNotes", "phoneSecondary",
    "stockwireJobCode", "stockwireStartDate", "stockwireEndDate", "stockwireStatus",
}


async def _safe_update(client: TwentyClient, object_name: str, record_id: str, data: dict) -> None:
    """Update a record, stripping fields that don't exist on the target object.

    Raises TwentyRecordNotFoundError when the target record no longer exists so
    callers can recreate it.
    """
    async def _try_stripped_update(exc: Exception) -> bool:
        err_str = str(exc)
        if "doesn't have any" in err_str or "400" in err_str:
            stripped = {k: v for k, v in data.items() if k not in _STOCKWIRE_FIELDS}
            if stripped != data:
                try:
                    await client.update_object(object_name, record_id, stripped)
                    return True
                except Exception:
                    pass
        return False

    try:
        await client.update_object(object_name, record_id, data)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise TwentyRecordNotFoundError(
                f"{object_name}/{record_id} not found in Twenty"
            ) from exc
        if not await _try_stripped_update(exc):
            raise
    except Exception as exc:
        if not await _try_stripped_update(exc):
            raise


def _extract_twenty_id(response: dict, object_name: str) -> str | None:
    data = response.get("data", {})
    create_map = {
        "companies": "createCompany",
        "people": "createPerson",
        "opportunities": "createOpportunity",
    }
    wrapper = data.get(create_map.get(object_name, ""), {})
    return wrapper.get("id")


def _reverse_stage_map() -> dict[str, str]:
    return {v: k for k, v in STAGE_MAP.items()}


def _log_sync(
    db: Session,
    direction: str,
    entity_type: str,
    entity_id: int | None,
    twenty_id: str | None,
    operation: str,
    status: str,
    error_message: str | None = None,
    payload: str | None = None,
) -> None:
    sync_log.record(
        db,
        "twenty",
        direction=direction,
        entity_type=entity_type,
        entity_id=entity_id,
        external_id=twenty_id,
        operation=operation,
        status=status,
        error_message=error_message,
        payload=payload,
    )



def _sanitize_phone(phone: str) -> str:
    """Return phone in E.164 format that Twenty CRM accepts.

    Returns empty string if the phone number cannot be reliably converted to E.164.
    """
    if not phone:
        return ""
    # Strip dashes, spaces, parentheses, and leading/trailing whitespace
    cleaned = "".join(c for c in phone if c.isdigit() or c == "+").strip()
    if not cleaned:
        return ""
    # Already E.164 (starts with + and has country code)
    if cleaned.startswith("+") and len(cleaned) >= 10:
        return cleaned
    # 00 prefix → +
    if cleaned.startswith("00"):
        result = "+" + cleaned[2:]
        if len(result) >= 10:
            return result
    # Swedish mobile/landline: 10 digits starting with 0 → +46
    if len(cleaned) == 10 and cleaned.startswith("0"):
        return "+46" + cleaned[1:]
    # Swedish numbers without leading 0: 9 digits → +46 0 + number
    if len(cleaned) == 9 and not cleaned.startswith("0"):
        return "+460" + cleaned
    # If it looks like it has a country code (10+ digits without +), add +
    if len(cleaned) >= 10:
        return "+" + cleaned
    # Cannot reliably convert - return empty to avoid Twenty validation errors
    logger.debug("Cannot convert a phone number to E.164 format, skipping it")
    return ""



def _customer_part_of_name(job_code: str | None, name: str | None) -> str:
    """The customer name in an opportunity name of the form ``"<job_code> - <customer>"``.

    The opportunity name is built from the job code and the customer, so reading it back
    must take the code off again, or the customer name grows by one prefix on every round
    trip. Repeated prefixes left by earlier round trips are removed too.
    """
    text = (name or "").strip()
    prefix = f"{job_code} - " if job_code else ""
    while prefix and text.startswith(prefix):
        text = text[len(prefix):].lstrip()
    if job_code and text == job_code:
        return ""
    return text


# -- the fields Stockwire and Twenty both edit, for the three-way merge (see merge.py) --------


def _conflict_note(conflicts: list[str], record: Any) -> str | None:
    if not conflicts:
        return None
    winner = record.external_origin or "stockwire"
    return f"Changed on both sides since the last sync: {', '.join(conflicts)}. {winner} wins."


def _remote_address(twenty_company: dict) -> tuple[str, str, str, str]:
    data = twenty_company.get("address") or {}
    if isinstance(data, dict):
        return (
            data.get("addressStreet1") or "",
            data.get("addressCity") or "",
            data.get("addressPostcode") or "",
            data.get("addressCountry") or "",
        )
    return (str(data) if data else "", twenty_company.get("city") or "", twenty_company.get("postalCode") or "", twenty_company.get("country") or "")


def _set_address(company: Company, value: tuple) -> None:
    for attr, part in zip(("address", "city", "postal_code", "country"), value, strict=True):
        if part:  # a part Twenty leaves empty is not cleared here
            setattr(company, attr, part)


def _company_units() -> list[Unit]:
    return [
        Unit("name", lambda c: c.name, lambda r: r.get("name"), lambda c, v: setattr(c, "name", v), ("name",)),
        Unit(
            "address",
            lambda c: (c.address, c.city, c.postal_code, c.country),
            _remote_address,
            _set_address,
            ("address",),
        ),
        Unit(
            "notes",
            lambda c: c.notes,
            lambda r: r.get("stockwireNotes") or r.get("notes"),
            lambda c, v: setattr(c, "notes", v),
            ("stockwireNotes",),
        ),
    ]


def _remote_phone(twenty_person: dict) -> str | None:
    data = twenty_person.get("phones") or {}
    phone = data.get("primaryPhoneNumber") if isinstance(data, dict) else None
    return _sanitize_phone(phone) if phone else None


def _remote_email(twenty_person: dict) -> str | None:
    data = twenty_person.get("emails") or {}
    return data.get("primaryEmail") if isinstance(data, dict) else None


def _person_units() -> list[Unit]:
    def set_name(person: Person, value: tuple) -> None:
        first, last = value
        if first:
            person.first_name = first
        if last:
            person.last_name = last

    return [
        Unit(
            "name",
            lambda p: (p.first_name, p.last_name),
            lambda r: ((r.get("name") or {}).get("firstName", ""), (r.get("name") or {}).get("lastName", "")),
            set_name,
            ("name",),
        ),
        Unit("email", lambda p: p.email, _remote_email, lambda p, v: setattr(p, "email", v), ("emails",)),
        # Compared in the form Twenty accepts, so a phone written as "070-123 45 67" here is
        # not seen as changed when Twenty holds "+46701234567".
        Unit(
            "phone",
            lambda p: _sanitize_phone(p.phone or ""),
            _remote_phone,
            lambda p, v: setattr(p, "phone", v),
            ("phones",),
        ),
    ]


def _remote_amount(opp: dict) -> float | None:
    raw = opp.get("amount")
    try:
        if isinstance(raw, dict):
            micros = raw.get("amountMicros")
            value = float(micros) / 1_000_000 if micros else 0
        else:
            value = float(raw) if raw else 0
    except (TypeError, ValueError):
        return None
    return round(value, 2) or None


def _job_units(db: Session, job_code: str | None) -> list[Unit]:
    reverse_stages = _reverse_stage_map()

    def set_status(job: Job, stage: str) -> None:
        status = reverse_stages.get(stage, "draft")
        if status in ("completed", "cancelled") and job.status not in ("completed", "cancelled"):
            # No one to ask here: gear still out stays on the job, on the follow-up list.
            from app.domain.jobs.returns import flag_return_later

            flag_return_later(db, job)
        job.status = status

    def date_of(value: Any) -> str | None:
        return str(value)[:10] if value else None

    def set_date(attr: str) -> Callable[[Job, str], None]:
        return lambda job, value: setattr(job, attr, datetime.fromisoformat(value).date())

    return [
        Unit(
            "customer",
            lambda j: _customer_part_of_name(j.job_code, j.company_name),
            lambda r: _customer_part_of_name(job_code, r.get("name")),
            lambda j, v: setattr(j, "company_name", str(v)[:255]),
            ("name",),
        ),
        # The opportunity name also carries the job code, so a new code is a change to send.
        Unit("code", lambda j: j.job_code, lambda r: None, lambda j, v: None, ("name", "stockwireJobCode")),
        Unit(
            "status",
            # Compared as stages: several statuses share one, so "cancelled" here and "NEW" there agree.
            lambda j: STAGE_MAP.get(j.status, "SCREENING"),
            lambda r: r.get("stage"),
            set_status,
            ("stage",),
        ),
        # The status itself, which can change within one stage.
        Unit("status_label", lambda j: j.status, lambda r: None, lambda j, v: None, ("stockwireStatus",)),
        Unit(
            "amount",
            lambda j: round(float(j.sales_price), 2) if j.sales_price else None,
            _remote_amount,
            lambda j, v: setattr(j, "sales_price", v),
            ("amount",),
        ),
        Unit(
            "end_date",
            lambda j: j.end_date.isoformat() if j.end_date else None,
            lambda r: date_of(r.get("closeDate")),
            set_date("end_date"),
            ("closeDate", "stockwireEndDate"),
        ),
        Unit(
            "start_date",
            lambda j: j.start_date.isoformat() if j.start_date else None,
            lambda r: date_of(r.get("stockwireStartDate")),
            set_date("start_date"),
            ("stockwireStartDate",),
        ),
        # Twenty's description is never sent back: Twenty owns it.
        Unit("description", lambda j: j.description, lambda r: r.get("description"), lambda j, v: setattr(j, "description", v)),
    ]



def _job_to_opportunity_payload(job: Job) -> dict:
    from app.config import settings

    customer = _customer_part_of_name(job.job_code, job.company_name)
    payload: dict = {
        "name": f"{job.job_code} - {customer}".strip(" -"),
        "stage": STAGE_MAP.get(job.status, "SCREENING"),
    }
    if job.sales_price:
        micros = int(round(float(job.sales_price) * 1_000_000))
        payload["amount"] = {"amountMicros": micros}
    if job.end_date:
        payload["closeDate"] = job.end_date.isoformat()
    if job.job_code:
        payload["stockwireJobCode"] = job.job_code
    if job.start_date:
        payload["stockwireStartDate"] = job.start_date.isoformat()
    if job.end_date:
        payload["stockwireEndDate"] = job.end_date.isoformat()
    payload["stockwireStatus"] = job.status or ""
    if job.id:
        payload["stockwireId"] = job.id
    frontend = settings.effective_frontend_base_url
    if frontend and job.id:
        links = _links_field(f"{frontend}/job/{job.id}")
        if links:
            payload["stockwireUrl"] = links
    return payload


async def _find_existing_person(
    client: TwentyClient, company_id: str, email: str | None, first_name: str | None = None, last_name: str | None = None
) -> str | None:
    """Search for an existing person in Twenty by email or name within a company."""
    logger.warning(
        "_find_existing_person: company_id=%s email=%s name=%s %s",
        company_id, email, first_name, last_name,
    )

    # Try searching by email first
    if email:
        try:
            people = await client.search_people(email=email)
            if people:
                logger.warning("search_people by email returned %d results", len(people))
                for person_edge in people:
                    person = person_edge.get("node", person_edge)
                    company_rel = person.get("company") or {}
                    logger.warning(
                        "  Found person: id=%s name=%s company_id=%s",
                        person.get("id"),
                        person.get("name"),
                        company_rel.get("id"),
                    )
                    if company_rel.get("id") == company_id:
                        logger.info("Found existing person by email: %s", person.get("id"))
                        return person.get("id")
            else:
                logger.warning("search_people by email returned no results")
        except Exception as e:
            logger.warning("Could not search for existing person with email %s: %s", email, e)

    # Try searching by name if email search didn't find anything
    if first_name:
        search_name = f"{first_name} {last_name or ''}".strip()
        try:
            people = await client.search_people(name=search_name)
            if people:
                logger.warning("search_people by name '%s' returned %d results", search_name, len(people))
                for person_edge in people:
                    person = person_edge.get("node", person_edge)
                    company_rel = person.get("company") or {}
                    logger.warning(
                        "  Found person: id=%s name=%s company_id=%s",
                        person.get("id"),
                        person.get("name"),
                        company_rel.get("id"),
                    )
                    if company_rel.get("id") == company_id:
                        logger.info("Found existing person by name: %s", person.get("id"))
                        return person.get("id")
            else:
                logger.warning("search_people by name '%s' returned no results", search_name)
        except Exception as e:
            logger.warning("Could not search for existing person with name %s: %s", search_name, e)

    logger.warning("_find_existing_person: no match found")
    return None



async def sync_job_outbound(
    db: Session, client: TwentyClient, job: Job, *, force: bool = False
) -> None:
    """Push a Stockwire job to Twenty CRM as an opportunity.

    By default, records that originated in Twenty (external_origin == "twenty")
    are not pushed back, to avoid overwriting data in Twenty.
    """
    if job.external_origin == "twenty" and not force:
        logger.debug("Skipping outbound sync for Twenty-originated job %s", job.id)
        return

    try:
        opp_data = _job_to_opportunity_payload(job)

        if job.company_id:
            company = db.query(Company).filter(Company.id == job.company_id).first()
            if company and company.external_source == "twenty" and company.external_reference:
                opp_data["companyId"] = company.external_reference

        twenty_opp_id = None
        units = _job_units(db, job.job_code)
        base = None
        sent: list[str] = []

        if job.external_source == "twenty" and job.external_reference:
            twenty_opp_id = job.external_reference
            base = merge.load_base(db, "job", job.id)
            update_data, sent = merge.outbound_payload(units, job, opp_data, base)
            try:
                await _safe_update(client, "opportunities", twenty_opp_id, update_data)
                _log_sync(db, "outbound", "job", job.id, twenty_opp_id, "update", "success")
            except TwentyRecordNotFoundError:
                logger.warning(
                    "Opportunity %s no longer exists in Twenty; recreating job %s",
                    twenty_opp_id, job.id,
                )
                job.external_source = None
                job.external_reference = None
                twenty_opp_id = None
                base = None

        if not twenty_opp_id:
            result = await client.create_object("opportunities", opp_data)
            twenty_opp_id = _extract_twenty_id(result, "opportunities")
            job.external_source = "twenty"
            job.external_reference = twenty_opp_id
            job.external_origin = job.external_origin or "stockwire"
            _log_sync(db, "outbound", "job", job.id, twenty_opp_id, "create", "success")

        merge.remember_outbound(db, "job", job, units, sent, base)
        db.commit()
    except Exception as e:
        logger.exception("Failed to sync job %s to Twenty", job.id)
        _log_sync(db, "outbound", "job", job.id, None, "update", "failed", str(e))
        db.commit()
        raise



async def sync_job_inbound(db: Session, client: TwentyClient, twenty_opp: dict) -> bool:
    """Sync a Twenty opportunity into an existing Stockwire job.

    Jobs are authoritative in Stockwire, so we only update jobs that were
    originally pushed from Stockwire (external_source == "twenty").
    We never create new jobs from Twenty opportunities.

    Returns True if the job was updated, False if no matching job was found.
    """
    opp_id = twenty_opp.get("id")

    existing = db.query(Job).filter(
        Job.external_source == "twenty",
        Job.external_reference == opp_id,
    ).first()

    if not existing:
        logger.warning("Ignoring Twenty opportunity %s: no matching Stockwire job", opp_id)
        return False

    base = merge.load_base(db, "job", existing.id)
    new_base, conflicts = merge.merge_inbound(
        _job_units(db, existing.job_code), existing, twenty_opp, base, existing.external_origin or "stockwire"
    )
    merge.save_base(db, "job", existing, new_base)
    if twenty_opp.get("stockwireJobCode") and not existing.job_code:
        existing.job_code = twenty_opp["stockwireJobCode"]
    logger.debug("Inbound job update: job_id=%s opp_id=%s conflicts=%s", existing.id, opp_id, conflicts)
    _log_sync(db, "inbound", "job", existing.id, opp_id, "update", "success", payload=_conflict_note(conflicts, existing))
    db.commit()
    return True


# ============================================================================
# New Company/Person Sync Functions
# ============================================================================


def _company_to_company_payload(company: Company) -> dict:
    """Convert a Stockwire Company to a Twenty Company payload."""
    from app.config import settings

    payload: dict = {"name": company.name or ""}
    if company.address or company.city or company.postal_code or company.country:
        payload["address"] = {
            "addressStreet1": company.address or "",
            "addressCity": company.city or "",
            "addressPostcode": company.postal_code or "",
            "addressCountry": company.country or "",
        }
    if company.notes:
        payload["stockwireNotes"] = company.notes
    if company.id:
        payload["stockwireId"] = company.id
    frontend = settings.effective_frontend_base_url
    if frontend and company.id:
        links = _links_field(f"{frontend}/companies/{company.id}")
        if links:
            payload["stockwireUrl"] = links
    return payload


def _person_to_person_payload(person: Person) -> dict:
    """Convert a Stockwire Person to a Twenty Person payload."""
    from app.config import settings

    payload: dict = {}
    if person.first_name or person.last_name:
        payload["name"] = {"firstName": person.first_name or "", "lastName": person.last_name or ""}
    if person.email:
        payload["emails"] = {"primaryEmail": person.email}
    if person.phone:
        payload["phones"] = {"primaryPhoneNumber": _sanitize_phone(person.phone)}
    if person.id:
        payload["stockwireId"] = person.id
    frontend = settings.effective_frontend_base_url
    if frontend and person.id:
        links = _links_field(f"{frontend}/persons/{person.id}")
        if links:
            payload["stockwireUrl"] = links
    return payload


async def sync_company_outbound(
    db: Session, client: TwentyClient, company: Company, *, force: bool = False
) -> None:
    """Push a Stockwire Company to Twenty CRM.

    By default, records that originated in Twenty (external_origin == "twenty")
    are not pushed back, to avoid overwriting data in Twenty. Use force=True to
    override (e.g. for the one-time stockwire-field write-back after inbound sync).
    """
    if company.external_origin == "twenty" and not force:
        logger.debug("Skipping outbound sync for Twenty-originated company %s", company.id)
        return

    try:
        company_data = _company_to_company_payload(company)

        twenty_company_id = None
        units = _company_units()
        base = None
        sent: list[str] = []

        if company.external_source == "twenty" and company.external_reference:
            twenty_company_id = company.external_reference
            base = merge.load_base(db, "company", company.id)
            update_data, sent = merge.outbound_payload(units, company, company_data, base)
            try:
                await _safe_update(client, "companies", twenty_company_id, update_data)
                _log_sync(db, "outbound", "company", company.id, twenty_company_id, "update", "success")
            except TwentyRecordNotFoundError:
                logger.warning(
                    "Company %s no longer exists in Twenty; recreating company %s",
                    twenty_company_id, company.id,
                )
                company.external_source = None
                company.external_reference = None
                twenty_company_id = None
                base = None

        if not twenty_company_id:
            result = await client.create_object("companies", company_data)
            twenty_company_id = _extract_twenty_id(result, "companies")
            company.external_source = "twenty"
            company.external_reference = twenty_company_id
            company.external_origin = company.external_origin or "stockwire"
            _log_sync(db, "outbound", "company", company.id, twenty_company_id, "create", "success")

        merge.remember_outbound(db, "company", company, units, sent, base)
        db.commit()
    except Exception as e:
        logger.exception("Failed to sync company %s to Twenty", company.id)
        _log_sync(db, "outbound", "company", company.id, None, "update", "failed", str(e))
        db.commit()
        raise


async def sync_person_outbound(
    db: Session, client: TwentyClient, person: Person, *, force: bool = False
) -> None:
    """Push a Stockwire Person to Twenty CRM.

    By default, records that originated in Twenty (external_origin == "twenty")
    are not pushed back, to avoid overwriting data in Twenty. Use force=True to
    override (e.g. for the one-time stockwire-field write-back after inbound sync).
    """
    logger.warning(
        "sync_person_outbound: person_id=%s external_origin=%r external_reference=%r force=%s",
        person.id, person.external_origin, person.external_reference, force,
    )
    if person.external_origin == "twenty" and not force:
        logger.debug("Skipping outbound sync for Twenty-originated person %s", person.id)
        return

    try:
        person_data = _person_to_person_payload(person)

        # Link to company in Twenty if person has company_id
        if person.company_id:
            company = db.get(Company, person.company_id)
            if company and company.external_reference:
                person_data["companyId"] = company.external_reference

        logger.warning("sync_person_outbound: person_id=%s person_data=%s", person.id, person_data)
        twenty_person_id = None
        units = _person_units()
        base = None
        sent: list[str] = []

        if person.external_source == "twenty" and person.external_reference:
            twenty_person_id = person.external_reference
            base = merge.load_base(db, "person", person.id)
            update_data, sent = merge.outbound_payload(units, person, person_data, base)
            logger.warning(
                "Attempting to UPDATE person %s in Twenty (twenty_id=%s)",
                person.id, twenty_person_id,
            )
            try:
                await _safe_update(client, "people", twenty_person_id, update_data)
                _log_sync(db, "outbound", "person", person.id, twenty_person_id, "update", "success")
                logger.warning("Successfully UPDATED person %s in Twenty", person.id)
            except (TwentyRecordNotFoundError, httpx.HTTPStatusError) as e:
                # Person doesn't exist in Twenty - clear reference and recreate
                is_404 = isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 404
                is_not_found = isinstance(e, TwentyRecordNotFoundError)
                if is_404 or is_not_found:
                    logger.warning(
                        "Person %s not found in Twenty, will recreate (reason=%s)",
                        person.id, "404" if is_404 else "not_found",
                    )
                    person.external_source = None
                    person.external_reference = None
                    twenty_person_id = None
                    base = None
                else:
                    raise

        if not twenty_person_id:
            logger.warning(
                "Attempting to CREATE person %s in Twenty",
                person.id,
            )
            try:
                result = await client.create_object("people", person_data)
                twenty_person_id = _extract_twenty_id(result, "people")
                person.external_source = "twenty"
                person.external_reference = twenty_person_id
                person.external_origin = person.external_origin or "stockwire"
                _log_sync(db, "outbound", "person", person.id, twenty_person_id, "create", "success")
                logger.warning("Successfully CREATED person %s in Twenty (twenty_id=%s)", person.id, twenty_person_id)
            except httpx.HTTPStatusError as e:
                # Handle duplicate entry - try to find existing person in Twenty
                if e.response.status_code == 400 and "duplicate" in str(e.response.text).lower():
                    logger.info("Person %s may already exist in Twenty, searching for existing", person.id)
                    name_data = person_data.get("name", {})
                    existing_twenty_id = await _find_existing_person(
                        client, person_data.get("companyId"), person.email,
                        name_data.get("firstName"), name_data.get("lastName")
                    )
                    if existing_twenty_id:
                        twenty_person_id = existing_twenty_id
                        person.external_source = "twenty"
                        person.external_reference = twenty_person_id
                        person.external_origin = person.external_origin or "stockwire"
                        _log_sync(db, "outbound", "person", person.id, twenty_person_id, "create", "success")
                        logger.info("Linked person %s to existing Twenty person %s", person.id, twenty_person_id)
                    else:
                        raise
                else:
                    raise

        merge.remember_outbound(db, "person", person, units, sent, base)
        db.commit()
    except Exception as e:
        logger.exception("Failed to sync person %s to Twenty", person.id)
        _log_sync(db, "outbound", "person", person.id, None, "update", "failed", str(e))
        db.commit()
        raise


async def sync_company_inbound(db: Session, client: TwentyClient, twenty_company: dict) -> bool:
    """Sync a Twenty Company into a Stockwire Company.

    Returns True if a new company was created, False if an existing one was updated.
    """
    company_id = twenty_company.get("id")
    company_name = twenty_company.get("name", "")

    existing = db.query(Company).filter(
        Company.external_source == "twenty",
        Company.external_reference == company_id,
    ).first()

    address_data = twenty_company.get("address") or {}
    if isinstance(address_data, dict):
        address = address_data.get("addressStreet1") or ""
        city = address_data.get("addressCity") or ""
        postal_code = address_data.get("addressPostcode") or ""
        country = address_data.get("addressCountry") or ""
    else:
        address = str(address_data) if address_data else ""
        city = twenty_company.get("city") or ""
        postal_code = twenty_company.get("postalCode") or ""
        country = twenty_company.get("country") or ""

    sw_notes = twenty_company.get("stockwireNotes") or twenty_company.get("notes")

    if existing:
        logger.debug("Inbound company update: company_id=%s twenty_id=%s", existing.id, company_id)
        base = merge.load_base(db, "company", existing.id)
        new_base, conflicts = merge.merge_inbound(
            _company_units(), existing, twenty_company, base, existing.external_origin or "stockwire"
        )
        merge.save_base(db, "company", existing, new_base)
        _log_sync(db, "inbound", "company", existing.id, company_id, "update", "success", payload=_conflict_note(conflicts, existing))
        db.commit()
        return False

    new_company = Company(
        name=company_name or None,
        address=address or None,
        city=city or None,
        postal_code=postal_code or None,
        country=country or None,
        notes=sw_notes,
        external_source="twenty",
        external_reference=company_id,
        external_origin="twenty",
    )
    db.add(new_company)
    db.flush()
    _log_sync(db, "inbound", "company", new_company.id, company_id, "create", "success")
    db.commit()
    return True


async def sync_person_inbound(db: Session, client: TwentyClient, twenty_person: dict) -> bool:
    """Sync a Twenty Person into a Stockwire Person.

    Returns True if a new person was created, False if an existing one was updated.
    """
    person_id = twenty_person.get("id")
    name_obj = twenty_person.get("name") or {}
    first_name = name_obj.get("firstName", "")
    last_name = name_obj.get("lastName", "")

    # Get company link
    twenty_company_id = twenty_person.get("companyId")
    company_id = None
    if twenty_company_id:
        company = db.query(Company).filter(
            Company.external_source == "twenty",
            Company.external_reference == str(twenty_company_id),
        ).first()
        if company:
            company_id = company.id

    existing = db.query(Person).filter(
        Person.external_source == "twenty",
        Person.external_reference == person_id,
    ).first()

    emails_data = twenty_person.get("emails") or {}
    email = emails_data.get("primaryEmail") if isinstance(emails_data, dict) else None
    phones_data = twenty_person.get("phones") or {}
    phone = phones_data.get("primaryPhoneNumber") if isinstance(phones_data, dict) else None

    if existing:
        logger.debug("Inbound person update: person_id=%s twenty_id=%s", existing.id, person_id)
        base = merge.load_base(db, "person", existing.id)
        new_base, conflicts = merge.merge_inbound(
            _person_units(), existing, twenty_person, base, existing.external_origin or "stockwire"
        )
        merge.save_base(db, "person", existing, new_base)
        if company_id is not None:
            existing.company_id = company_id
        _log_sync(db, "inbound", "person", existing.id, person_id, "update", "success", payload=_conflict_note(conflicts, existing))
        db.commit()
        return False

    new_person = Person(
        first_name=first_name or "",
        last_name=last_name or "",
        email=email,
        phone=phone,
        company_id=company_id,
        external_source="twenty",
        external_reference=person_id,
        external_origin="twenty",
    )
    db.add(new_person)
    db.flush()
    _log_sync(db, "inbound", "person", new_person.id, person_id, "create", "success")
    db.commit()
    return True


async def sync_quote_to_twenty(
    db: Session, client: TwentyClient, job: Job, *, public_base_url: str | None = None
) -> dict:
    """Generate the job's quote PDF, store it as a Stockwire asset, and post a
    Twenty activity note on the opportunity the job is linked to.

    Returns a small status dict. The job is only considered synced when the note
    is successfully posted, at which point ``job.quote_synced_at`` is updated.
    """
    if job.external_source != "twenty" or not job.external_reference:
        return {"synced": False, "reason": "job not linked to a Twenty opportunity"}

    from app.domain.quotes.templates import ensure_default_quote_template
    from app.domain.storage.models import AssetFile
    from app.domain.storage.service import StorageService
    from app.services.pdf_service import PDFService

    public_base_url = public_base_url or os.environ.get("PUBLIC_APP_URL")

    try:
        pdf_service = PDFService(db)
        ctx = pdf_service.resolve_context("job", job.id)
        quote = ctx.get("quote", {}) or {}
        template = ensure_default_quote_template(db)

        # Use the linked customer's preferred language, defaulting to English.
        language = "en"
        if job.company_id:
            from app.domain.customers.models import Company

            company = db.get(Company, job.company_id)
            if company and company.preferred_language:
                language = company.preferred_language

        pdf_bytes = pdf_service.generate_pdf(
            template_id=template.id, entity_type="job", entity_id=job.id, language=language
        )
        content_type = "application/pdf"
        filename = f"quote_{job.job_code or job.id}.pdf"
    except Exception as exc:
        logger.exception("Failed to generate quote for job %s", job.id)
        _log_sync(db, "outbound", "quote", job.id, job.external_reference, "update", "failed", str(exc))
        db.commit()
        return {"synced": False, "reason": f"generation failed: {exc}"}

    try:
        storage = StorageService()
        storage_key, stored_filename = storage.make_storage_key(
            entity_type="job", category="quote", original_filename=filename
        )
        storage.save_bytes(storage_key=storage_key, payload=pdf_bytes, content_type=content_type)
        public_token = secrets.token_urlsafe(24)
        asset = AssetFile(
            entity_type="job",
            entity_id=job.id,
            category="quote",
            original_filename=filename,
            stored_filename=stored_filename,
            content_type=content_type,
            size_bytes=len(pdf_bytes),
            storage_key=storage_key,
            public_token=public_token,
        )
        db.add(asset)
        db.flush()

        quote_no = quote.get("quote_no") or job.job_code or str(job.id)
        lines = [
            f"Quote {quote_no}",
            f"Subtotal: {float(quote.get('subtotal', 0)):.2f}",
            f"VAT ({float(quote.get('vat_rate', 0)) * 100:.0f}%): {float(quote.get('vat_amount', 0)):.2f}",
            f"Total: {float(quote.get('total', 0)):.2f}",
        ]
        if public_base_url:
            pdf_link = (
                f"{public_base_url.rstrip('/')}/api/v1/storage/public/files/{asset.id}?token={public_token}"
            )
            lines.append(f"Download quote (PDF): {pdf_link}")
        else:
            lines.append(f"View quote: {public_base_url or ''}/jobs/{job.id}")
        note_text = "\n".join(lines)

        await client.post_activity_note(job.external_reference, "opportunities", note_text)
        job.quote_synced_at = datetime.now(timezone.utc)
        db.commit()
        _log_sync(db, "outbound", "quote", job.id, job.external_reference, "update", "success")
        return {"synced": True, "quote_no": quote_no, "asset_id": asset.id}
    except Exception as exc:
        logger.exception("Failed to push quote note for job %s", job.id)
        db.rollback()
        _log_sync(db, "outbound", "quote", job.id, job.external_reference, "update", "failed", str(exc))
        db.commit()
        return {"synced": False, "reason": f"twenty push failed: {exc}"}


async def sync_quotes_to_twenty(db: Session, client: TwentyClient, *, public_base_url: str | None = None) -> list[dict]:
    """Sync all quotation-status jobs that are linked to Twenty opportunities."""
    jobs = (
        db.query(Job)
        .filter(
            Job.status == "quotation",
            Job.external_source == "twenty",
            Job.external_reference.isnot(None),
        )
        .all()
    )
    results: list[dict] = []
    for job in jobs:
        if job.quote_synced_at and (job.updated_at is None or job.quote_synced_at >= job.updated_at):
            continue
        results.append(await sync_quote_to_twenty(db, client, job, public_base_url=public_base_url))
    return results
