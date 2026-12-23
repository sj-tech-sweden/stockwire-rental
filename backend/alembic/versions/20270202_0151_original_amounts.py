"""Keep the original amount of what is converted to the default currency

Revision ID: 0151
Revises: 0150
Create Date: 2027-02-02
"""

import json

import sqlalchemy as sa

from alembic import op

revision = "0151"
down_revision = "0150"
branch_labels = None
depends_on = None


def _default_currency() -> str:
    value = op.get_bind().scalar(sa.text("SELECT value_json FROM app_settings WHERE key = 'company.profile'"))
    try:
        return str((json.loads(value or "{}") or {}).get("currency") or "SEK").strip().upper()
    except (ValueError, AttributeError):
        return "SEK"


def upgrade() -> None:
    op.add_column(
        "financial_transactions",
        sa.Column("awaiting_rate", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # What is in another currency today is converted when the exchange rates are updated.
    op.get_bind().execute(
        sa.text("UPDATE financial_transactions SET awaiting_rate = true WHERE upper(currency) <> :currency"),
        {"currency": _default_currency()},
    )
    op.add_column("financial_transactions", sa.Column("original_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column("financial_transactions", sa.Column("original_currency", sa.String(10), nullable=True))
    op.add_column("financial_transactions", sa.Column("exchange_rate", sa.Numeric(20, 10), nullable=True))
    op.add_column("devices", sa.Column("purchase_price_original", sa.Numeric(12, 2), nullable=True))
    op.add_column("devices", sa.Column("purchase_price_original_currency", sa.String(10), nullable=True))
    op.add_column("devices", sa.Column("purchase_price_rate", sa.Numeric(20, 10), nullable=True))


def downgrade() -> None:
    # Amounts that were converted are put back, because the older version can't tell them apart.
    op.execute(
        "UPDATE financial_transactions SET amount = original_amount, currency = original_currency "
        "WHERE original_currency IS NOT NULL AND exchange_rate IS NOT NULL "
        "AND amount = ROUND(original_amount * exchange_rate, 2)"
    )
    op.drop_column("devices", "purchase_price_rate")
    op.drop_column("devices", "purchase_price_original_currency")
    op.drop_column("devices", "purchase_price_original")
    op.drop_column("financial_transactions", "exchange_rate")
    op.drop_column("financial_transactions", "original_currency")
    op.drop_column("financial_transactions", "original_amount")
    op.drop_column("financial_transactions", "awaiting_rate")
