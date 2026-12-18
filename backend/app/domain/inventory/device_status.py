"""The fixed list of device statuses and the changes allowed between them.

Every writer of ``Device.status`` goes through :func:`transition_device`, so an
unknown status or a change the table does not allow never reaches the database.

``in_use`` means "scanned out to a job". Only scanning sets it: a person, an
integration or the assistant cannot put a device out on a job by hand, because
that left the device counted as picked without a job scan behind it.

``in_transit`` means "packed for a transfer to another site and not yet received". Only the
transfer functions set it. A device in transit is available at neither site.

``condition`` (good, damaged, ...) is a separate field and is not handled here.
"""

from enum import StrEnum


class DeviceStatus(StrEnum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    IN_USE = "in_use"  # scanned out to a job
    IN_TRANSIT = "in_transit"  # packed for a transfer between sites, not yet received
    MAINTENANCE = "maintenance"
    QUARANTINE = "quarantine"  # held back for a check before it can go out again
    MISSING = "missing"
    RETIRED = "retired"
    SOLD = "sold"


DEVICE_STATUS_VALUES: tuple[str, ...] = tuple(status.value for status in DeviceStatus)

# Statuses a device in the warehouse can move between freely.
_AT_HOME = frozenset(
    {
        DeviceStatus.AVAILABLE,
        DeviceStatus.RESERVED,
        DeviceStatus.MAINTENANCE,
        DeviceStatus.QUARANTINE,
    }
)

ALLOWED_TRANSITIONS: dict[DeviceStatus, frozenset[DeviceStatus]] = {
    DeviceStatus.AVAILABLE: _AT_HOME
    | {
        DeviceStatus.IN_USE,
        DeviceStatus.IN_TRANSIT,
        DeviceStatus.MISSING,
        DeviceStatus.RETIRED,
        DeviceStatus.SOLD,
    },
    DeviceStatus.RESERVED: _AT_HOME
    | {
        DeviceStatus.IN_USE,
        DeviceStatus.IN_TRANSIT,
        DeviceStatus.MISSING,
        DeviceStatus.RETIRED,
        DeviceStatus.SOLD,
    },
    # Received (or the transfer was cancelled), held for a check on arrival, or lost on the way.
    DeviceStatus.IN_TRANSIT: frozenset({DeviceStatus.AVAILABLE, DeviceStatus.QUARANTINE, DeviceStatus.MISSING}),
    # Back from a job: checked in, sent to repair or held, or never came back.
    DeviceStatus.IN_USE: frozenset(
        {
            DeviceStatus.AVAILABLE,
            DeviceStatus.MAINTENANCE,
            DeviceStatus.QUARANTINE,
            DeviceStatus.MISSING,
        }
    ),
    DeviceStatus.MAINTENANCE: _AT_HOME
    | {DeviceStatus.MISSING, DeviceStatus.RETIRED, DeviceStatus.SOLD},
    DeviceStatus.QUARANTINE: _AT_HOME
    | {DeviceStatus.MISSING, DeviceStatus.RETIRED, DeviceStatus.SOLD},
    # Found again, or written off.
    DeviceStatus.MISSING: _AT_HOME | {DeviceStatus.RETIRED},
    # Back into service, or sold off.
    DeviceStatus.RETIRED: frozenset(
        {DeviceStatus.AVAILABLE, DeviceStatus.QUARANTINE, DeviceStatus.SOLD}
    ),
    # A sold device has left the company for good.
    DeviceStatus.SOLD: frozenset(),
}

# Statuses only scanning may set: a job scan for in_use, a transfer pack scan for in_transit.
SCAN_ONLY_STATUSES = frozenset({DeviceStatus.IN_USE, DeviceStatus.IN_TRANSIT})


def _scan_only_detail(status: DeviceStatus) -> str:
    if status == DeviceStatus.IN_TRANSIT:
        return "Only packing a transfer order can set a device in transit; pack it on the transfer instead"
    return "Only scanning can set a device out on a job; scan it out to the job instead"

# Statuses a new device may start in when created by hand, import or receiving.
INITIAL_STATUSES = frozenset(DeviceStatus) - SCAN_ONLY_STATUSES


class DeviceStatusError(ValueError):
    """A status that is unknown, or a change the table does not allow."""

    def __init__(self, detail: str, code: str) -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code


def parse_device_status(value: str | DeviceStatus | None) -> DeviceStatus:
    try:
        return DeviceStatus(str(value or "").strip().lower())
    except ValueError:
        raise DeviceStatusError(
            f"Unknown device status {value!r}; use one of: {', '.join(DEVICE_STATUS_VALUES)}",
            "device_status_unknown",
        ) from None


def check_initial_status(value: str | DeviceStatus | None) -> DeviceStatus:
    """The status a new device starts in, refusing ``in_use`` (only scanning sets that)."""
    status = parse_device_status(value or DeviceStatus.AVAILABLE)
    if status not in INITIAL_STATUSES:
        raise DeviceStatusError(
            f"A new device cannot start as {status.value}; it is set by scanning (out to a job, or packing a transfer)",
            "device_status_scan_only",
        )
    return status


def check_transition(
    current: str | DeviceStatus | None,
    target: str | DeviceStatus,
    *,
    by_scan: bool = False,
) -> DeviceStatus:
    """Return the target status when moving ``current`` to it is allowed, else raise."""
    to = parse_device_status(target)
    try:
        frm = parse_device_status(current)
    except DeviceStatusError:
        # A stored value from before the fixed list: let any known status replace it.
        frm = None
    if frm == to:
        return to
    if to in SCAN_ONLY_STATUSES and not by_scan:
        raise DeviceStatusError(
            _scan_only_detail(to),
            "device_status_scan_only",
        )
    if frm is not None and to not in ALLOWED_TRANSITIONS[frm]:
        raise DeviceStatusError(
            f"A device cannot go from {frm.value} to {to.value}",
            "device_status_transition_forbidden",
        )
    return to


def transition_device(device, target: str | DeviceStatus, *, by_scan: bool = False) -> bool:
    """Move ``device`` to ``target`` if allowed. Returns True when the status changed.

    The caller commits and emits the realtime event, as it does for its other changes.
    """
    to = check_transition(device.status, target, by_scan=by_scan)
    if device.status == to.value:
        return False
    device.status = to.value
    return True
