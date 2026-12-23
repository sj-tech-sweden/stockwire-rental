"""Keeps work that began before a restore, such as a long import, out of the restored data.

What it wants to save belongs to the earlier data, where the same id can mean something else.
"""

from __future__ import annotations

from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.pool import Pool

from app.domain.backups.folder import data_id

# None: not checked, such as for the restore itself.
_began_with: ContextVar[str | None] = ContextVar("began_with_data", default=None)


class StaleWork(RuntimeError):
    pass


def begin_work() -> None:
    """Called for each request and each round of the scheduler. Background tasks inherit it."""
    _began_with.set(data_id())


def stop_checking() -> None:
    _began_with.set(None)


@event.listens_for(Pool, "checkout")
def _refuse_stale_work(*_: object) -> None:
    began_with = _began_with.get()
    if began_with is not None and began_with != data_id():
        raise StaleWork("The data was replaced by a restore after this work began")
