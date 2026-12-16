"""device_status_values: a fixed list of device statuses, enforced by a check constraint

Device.status was a free string. Existing values are mapped onto the fixed list:
old words the app and the assistant used (on_site, in_store, damaged, lost) map to
their status, and anything else that is not on the list goes to quarantine so
someone checks the device before it goes out again.

Revision ID: 0116
Revises: 0115
Create Date: 2026-12-16
"""

import sqlalchemy as sa

from alembic import op

revision = "0116"
down_revision = "0115"
branch_labels = None
depends_on = None

# Kept here, not imported from the app, so this migration does not change if the
# list in app/domain/inventory/device_status.py changes later.
STATUSES = (
    "available",
    "reserved",
    "in_use",
    "maintenance",
    "quarantine",
    "missing",
    "retired",
    "sold",
)

LEGACY_TO_STATUS = {
    "": "available",
    "in_store": "available",
    "on_site": "in_use",
    "out": "in_use",
    "checked_out": "in_use",
    "damaged": "maintenance",
    "broken": "maintenance",
    "repair": "maintenance",
    "in_repair": "maintenance",
    "lost": "missing",
}
DAMAGED_LEGACY = ("damaged", "broken")


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("UPDATE devices SET status = 'available' WHERE status IS NULL"))
    bind.execute(sa.text("UPDATE devices SET status = LOWER(TRIM(status))"))
    bind.execute(
        sa.text("UPDATE devices SET condition = 'damaged' WHERE status IN :damaged").bindparams(
            sa.bindparam("damaged", expanding=True)
        ),
        {"damaged": list(DAMAGED_LEGACY)},
    )
    for legacy, status in LEGACY_TO_STATUS.items():
        bind.execute(
            sa.text("UPDATE devices SET status = :status WHERE status = :legacy"),
            {"status": status, "legacy": legacy},
        )
    bind.execute(
        sa.text("UPDATE devices SET status = 'quarantine' WHERE status NOT IN :statuses").bindparams(
            sa.bindparam("statuses", expanding=True)
        ),
        {"statuses": list(STATUSES)},
    )

    allowed = ", ".join(f"'{value}'" for value in STATUSES)
    with op.batch_alter_table("devices") as batch:
        batch.create_check_constraint("ck_devices_status", f"status IN ({allowed})")


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.drop_constraint("ck_devices_status", type_="check")
