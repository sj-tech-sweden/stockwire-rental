"""Three-way merge of the fields Stockwire and Twenty both edit.

A sync that just overwrites in both directions lets the later one win, and a local edit made
since the last push is lost to the next pull. Here each shared field (a *unit*) is compared
with the value both sides last agreed on, the *base*, kept in ``external_links.last_snapshot``:

- only Twenty changed it: take Twenty's value;
- only Stockwire changed it: keep ours, and the next push sends it;
- both changed it to different values: the side that created the record wins (a conflict);
- neither changed it, or both to the same value: nothing to do.

Pushes send only the units that changed here since the base, so a field someone edited in
Twenty is not overwritten by an unrelated change of ours. A link with no base yet (made
before this existed) behaves as before once: Twenty's non-empty values are taken, and the
base is kept from then on.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.domain.integrations.links import get_link, set_link

logger = logging.getLogger(__name__)

SYSTEM = "twenty"


@dataclass(frozen=True)
class Unit:
    """One shared field, or a group that is compared and sent as one (an address)."""

    name: str
    local: Callable[[Any], Any]  # the value on our record
    remote: Callable[[dict], Any]  # the value in Twenty's record; None when it has none
    apply: Callable[[Any, Any], None]  # set our record from a Twenty value
    keys: tuple[str, ...] = ()  # the payload keys a push sends for it ((): never pushed)


def norm(value: Any) -> Any:
    """Compare-friendly form: blanks are None, tuples are normalised member by member."""
    if isinstance(value, tuple):
        members = tuple(norm(item) for item in value)
        return None if all(item is None for item in members) else members
    if isinstance(value, str):
        value = value.strip()
    return None if value in ("", None) else value


def load_base(db: Session, entity_type: str, entity_id: int) -> dict[str, Any] | None:
    link = get_link(db, entity_type, entity_id, SYSTEM)
    if link is None or not link.last_snapshot:
        return None
    try:
        data = json.loads(link.last_snapshot)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def save_base(db: Session, entity_type: str, record: Any, base: dict[str, Any]) -> None:
    """Store the base on the record's Twenty link. The caller commits."""
    reference = getattr(record, "external_reference", None)
    if not reference or getattr(record, "external_source", None) != SYSTEM:
        return  # not linked to Twenty
    try:
        link = set_link(db, entity_type, record.id, SYSTEM, str(reference))
    except ValueError:  # the Twenty id belongs to another record: leave the link alone
        logger.warning("Not storing a merge base for %s %s: its Twenty id is linked elsewhere", entity_type, record.id)
        return
    link.last_snapshot = json.dumps(base, sort_keys=True, default=str)


def _jsonable(value: Any) -> Any:
    return [_jsonable(v) for v in value] if isinstance(value, tuple) else value


def current(units: list[Unit], record: Any) -> dict[str, Any]:
    return {unit.name: _jsonable(norm(unit.local(record))) for unit in units}


def merge_inbound(
    units: list[Unit], record: Any, remote: dict, base: dict[str, Any] | None, owner: str
) -> tuple[dict[str, Any], list[str]]:
    """Apply Twenty's changes to ``record`` and return (the new base, the conflicting units).

    ``owner`` is who created the record (``"stockwire"`` or ``"twenty"``) and so wins a conflict.
    """
    new_base = dict(base or {})
    conflicts: list[str] = []
    for unit in units:
        theirs = norm(unit.remote(remote))
        if theirs is None:
            continue  # Twenty has no value: nothing to take (a cleared field is not copied)
        ours = norm(unit.local(record))
        theirs_json = _jsonable(theirs)
        if not unit.keys:
            # Never sent to Twenty, so Twenty owns it: take its value.
            if theirs != ours:
                unit.apply(record, theirs)
            new_base[unit.name] = theirs_json
            continue
        if base is None:
            # No base for this link yet: as before, take Twenty's value.
            if theirs != ours:
                unit.apply(record, theirs)
            new_base[unit.name] = theirs_json
            continue
        was = _norm_json(base.get(unit.name))  # a field Twenty had no value for was agreed empty
        if theirs == was:
            continue  # Twenty did not change it; a local edit stays and is pushed later
        if ours == was or ours == theirs:
            if ours != theirs:
                unit.apply(record, theirs)
            new_base[unit.name] = theirs_json
            continue
        # Both changed it, to different values.
        conflicts.append(unit.name)
        if owner == "twenty":
            unit.apply(record, theirs)
            new_base[unit.name] = theirs_json
        # else: ours wins and stays different from the base, so the next push sends it
    return new_base, conflicts


def _norm_json(value: Any) -> Any:
    return norm(tuple(value)) if isinstance(value, list) else norm(value)


def outbound_payload(
    units: list[Unit], record: Any, payload: dict, base: dict[str, Any] | None
) -> tuple[dict, list[str]]:
    """The payload for updating an existing Twenty record, and the units it carries.

    Without a base everything is sent. With one, a unit that did not change here since the
    base is left out, so an edit made in Twenty meanwhile is not overwritten.
    """
    if base is None:
        return payload, [unit.name for unit in units if unit.keys]
    out = dict(payload)
    sent: list[str] = []
    unchanged_keys: set[str] = set()
    sent_keys: set[str] = set()
    for unit in units:
        if not unit.keys:
            continue
        if unit.name in base and norm(unit.local(record)) == _norm_json(base[unit.name]):
            unchanged_keys.update(unit.keys)
        else:
            sent.append(unit.name)
            sent_keys.update(unit.keys)
    # A key two units share (the opportunity name) goes when either of them changed.
    for key in unchanged_keys - sent_keys:
        out.pop(key, None)
    return out, sent


def remember_outbound(
    db: Session, entity_type: str, record: Any, units: list[Unit], sent: list[str], base: dict[str, Any] | None
) -> None:
    """After a push, what was sent is agreed; what was held back keeps its old base."""
    new_base = dict(base or {})
    now = current(units, record)
    # A field emptied here is not sent (the payload leaves out empty fields), so it is not agreed
    # either: it keeps its old base, and Twenty's unchanged value does not overwrite the edit.
    for name in sent:
        if now[name] is not None:
            new_base[name] = now[name]
    if base is None:  # first push or no base yet: everything the payload carried is agreed
        for unit in units:
            if unit.keys and now[unit.name] is not None:
                new_base[unit.name] = now[unit.name]
    save_base(db, entity_type, record, new_base)
