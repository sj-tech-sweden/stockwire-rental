"""Refusals of what someone typed in, with a code the app can translate.

They answer in the same shape as scan errors: English ``detail`` plus ``message_code`` and
``message_params``. The frontend turns the code into text in ``utils/api-errors.js``.
"""

import logging
import re
from datetime import date

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError

from app.domain.inventory.scan_errors import ScanError, scan_error_handler

logger = logging.getLogger(__name__)


class InputError(ScanError):
    """A value the server cannot accept. Handled like a ScanError."""


# Unique columns people fill in themselves. Every other broken constraint stays a server
# error: a race on a stock row, for example, must be retried and not shown as a wrong value.
UNIQUE_INPUTS = {
    ("jobs", "job_code"): "Job code",
    ("products", "sku"): "SKU",
    ("devices", "asset_tag"): "Asset tag",
    ("zones", "code"): "Location code",
}


def taken_input(exc: IntegrityError) -> str | None:
    """The column of UNIQUE_INPUTS whose value was already in use, or None for another failure."""
    diag = getattr(exc.orig, "diag", None)
    if diag is not None:  # Postgres: 'Key (job_code)=(JOB-1) already exists.'
        match = re.search(r"\((\w+)\)=", diag.message_detail or "")
        found = (diag.table_name, match.group(1)) if match and diag.sqlstate == "23505" else None
    else:  # SQLite: 'UNIQUE constraint failed: jobs.job_code'
        match = re.search(r"UNIQUE constraint failed: (\w+)\.(\w+)$", str(exc.orig))
        found = match.groups() if match else None
    return found[1] if found in UNIQUE_INPUTS else None


def _points_nowhere(exc: IntegrityError) -> bool:
    """True when a row was saved with a reference to something that does not exist."""
    diag = getattr(exc.orig, "diag", None)
    return diag is not None and diag.sqlstate == "23503" and "is not present in table" in (diag.message_detail or "")


def _empty_column(exc: IntegrityError) -> str | None:
    """The column that was left empty although it needs a value, or None for another failure."""
    diag = getattr(exc.orig, "diag", None)
    if diag is not None:
        return diag.column_name if diag.sqlstate == "23502" else None
    match = re.search(r"NOT NULL constraint failed: \w+\.(\w+)$", str(exc.orig))
    return match.group(1) if match else None


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    field = taken_input(exc)
    if field is None and _points_nowhere(exc):
        logger.warning("Refused a reference to a missing row: %s", exc.orig)
        gone = InputError(422, "Something this refers to does not exist, or was just deleted", "reference_missing")
        return await scan_error_handler(request, gone)
    if field is None and (empty := _empty_column(exc)):
        logger.warning("Refused an empty value: %s", exc.orig)
        error = InputError(422, f"{empty} cannot be empty", "value_missing", {"field": empty})
        return await scan_error_handler(request, error)
    if field is None:
        raise exc
    label = next(text for (_, column), text in UNIQUE_INPUTS.items() if column == field)
    error = InputError(409, f"{label} is already in use", "value_taken", {"field": field})
    return await scan_error_handler(request, error)


async def data_error_handler(request: Request, exc: DataError) -> JSONResponse:
    """The database could not store a value: a number out of range, too long a text or a NUL character."""
    logger.warning("Refused a value the database cannot store: %s", exc.orig)
    error = InputError(422, "A value is too large, too long or has a character that cannot be saved", "value_not_storable")
    return await scan_error_handler(request, error)


def check_date_order(updates: dict, start: date | None = None, end: date | None = None) -> None:
    """Refuse an end date before the start date.

    ``start`` and ``end`` are the stored dates. A record that already has them the wrong way
    round can still be edited, as long as the dates themselves are left alone.
    """
    new_start, new_end = updates.get("start_date", start), updates.get("end_date", end)
    if (new_start, new_end) == (start, end) or new_start is None or new_end is None:
        return
    if new_end < new_start:
        raise InputError(422, "The end date is before the start date", "dates_reversed")
