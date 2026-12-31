"""Location types for floors, stairs and elevators

An installation keeps its own list of location types, so the new ones are added to it. A list that was
never saved gets them from the defaults.

Revision ID: 0159
Revises: 0158
Create Date: 2027-02-10
"""

import json

import sqlalchemy as sa

from alembic import op

revision = "0159"
down_revision = "0158"
branch_labels = None
depends_on = None

NEW_TYPES = ["floor", "stairs", "elevator"]


def _change(change) -> None:
    bind = op.get_bind()
    raw = bind.scalar(sa.text("SELECT value_json FROM app_settings WHERE key = 'inventory.location_types'"))
    try:
        types = json.loads(raw) if raw else None
    except ValueError:
        types = None
    if not isinstance(types, list) or not types:
        return
    bind.execute(
        sa.text("UPDATE app_settings SET value_json = :value WHERE key = 'inventory.location_types'"),
        {"value": json.dumps(change(types))},
    )


def upgrade() -> None:
    _change(lambda types: types + [name for name in NEW_TYPES if name not in {str(item).strip().lower() for item in types}])


def downgrade() -> None:
    # Types that are in use stay available: the app adds those to the list by itself.
    _change(lambda types: [item for item in types if item not in NEW_TYPES])
