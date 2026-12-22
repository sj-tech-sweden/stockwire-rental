"""Make the database match the models

The models have promised for a long time that these columns are never empty. An empty value, which
only something other than the app could have written, gets the default that the app uses. No other
data is changed, and nothing is removed.

The old outside measurements of vehicles (length_cm, width_cm and height_cm) are not used by the
app. They are kept, because they can hold data. See LEGACY_COLUMNS in alembic/env.py.

Revision ID: 0148
Revises: 0147
Create Date: 2027-01-30
"""

import sqlalchemy as sa

from alembic import op

revision = "0148"
down_revision = "0147"
branch_labels = None
depends_on = None

# table -> column -> what an empty value becomes
NOT_NULL = {
    "companies": {"created_at": "now()"},
    "delivery_routes": {"created_at": "coalesce(updated_at, now())", "updated_at": "created_at"},
    "equipment_required_certifications": {"created_at": "now()"},
    "generated_report_logs": {"created_at": "now()"},
    "job_role_required_certifications": {"created_at": "now()"},
    "led_bin_mappings": {
        "pixel_start": "0",
        "pixel_end": "0",
        "default_color": "'#FF6600'",
        "created_at": "coalesce(updated_at, now())",
        "updated_at": "created_at",
    },
    "led_controller_zones": {"created_at": "now()"},
    "led_controllers": {
        "led_count": "300",
        "status": "'offline'",
        "is_active": "true",
        "created_at": "coalesce(updated_at, now())",
        "updated_at": "created_at",
    },
    "letterheads": {"created_at": "now()"},
    "notification_logs": {"sent_at": "now()"},
    "notification_preferences": {"updated_at": "coalesce(created_at, now())"},
    "notification_templates": {
        "created_at": "coalesce(updated_at, now())",
        "updated_at": "created_at",
    },
    "persons": {"created_at": "now()"},
    "product_type_translations": {"created_at": "now()"},
    "projects": {"name": "'Project ' || id", "status": "'active'", "created_at": "now()"},
    "push_subscriptions": {"created_at": "now()"},
    "report_templates": {
        "created_at": "coalesce(updated_at, now())",
        "updated_at": "created_at",
    },
    "return_exceptions": {"created_at": "now()"},
    "route_stops": {"created_at": "now()"},
    "route_vehicles": {"load_order": "0"},
    "stocktake_sessions": {"created_at": "now()"},
    "twenty_config": {
        "base_url": "'https://api.twenty.com'",
        "is_active": "false",
        "created_at": "coalesce(updated_at, now())",
        "updated_at": "created_at",
    },
    "twenty_sync_log": {"status": "'pending'", "created_at": "now()"},
    "vehicles": {"can_pull_trailer": "false", "is_active": "true", "created_at": "now()"},
}


def upgrade() -> None:
    for table, columns in NOT_NULL.items():
        # In this order, so that updated_at can use a created_at that was just filled in.
        for column, value in columns.items():
            op.execute(f"UPDATE {table} SET {column} = {value} WHERE {column} IS NULL")
            op.alter_column(table, column, nullable=False)

    # A certificate expires on a day. The app stored that day as midnight in the time zone of the
    # database, so read it back in the same one.
    op.alter_column(
        "crew_member_certifications",
        "expiry_date",
        type_=sa.Date(),
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=True,
        postgresql_using="expiry_date::date",
    )

    # The unique index ix_asset_files_storage_key does the same.
    op.drop_constraint("asset_files_storage_key_key", "asset_files", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint("asset_files_storage_key_key", "asset_files", ["storage_key"])
    op.alter_column(
        "crew_member_certifications",
        "expiry_date",
        type_=sa.DateTime(timezone=True),
        existing_type=sa.Date(),
        existing_nullable=True,
        postgresql_using="expiry_date::timestamptz",
    )
    for table, columns in NOT_NULL.items():
        for column in columns:
            op.alter_column(table, column, nullable=True)
