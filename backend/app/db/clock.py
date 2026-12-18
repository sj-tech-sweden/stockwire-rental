"""The current time as the database columns store it."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Now in UTC without a timezone: what the deprecated ``datetime.utcnow()`` returned.

    The columns that use this as a default store naive UTC, and the code that reads them compares
    with naive values, so the result has to stay naive.
    """
    return datetime.now(UTC).replace(tzinfo=None)
