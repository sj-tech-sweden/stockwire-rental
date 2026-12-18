"""Drop external_source/external_reference from jobs, companies and persons: external_links holds them

Revision ID: 0132
Revises: 0131
Create Date: 2026-12-27
"""

import sqlalchemy as sa

from alembic import op

revision = "0132"
down_revision = "0131"
branch_labels = None
depends_on = None

TABLES = (("job", "jobs"), ("company", "companies"), ("person", "persons"))
COLUMNS = ("external_source", "external_reference")

_INSERT = """
INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at)
SELECT '{entity_type}', src.id, src.external_source, '', src.external_reference, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
FROM {table} src
WHERE src.external_source IS NOT NULL AND src.external_source <> ''
  AND src.external_reference IS NOT NULL AND src.external_reference <> ''
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = '{entity_type}' AND e.entity_id = src.id
      AND e.system = src.external_source AND e.instance_id = ''
  )
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = '{entity_type}' AND e.system = src.external_source AND e.instance_id = ''
      AND e.external_id = src.external_reference
  )
  AND src.id = (
    SELECT MIN(s2.id) FROM {table} s2
    WHERE s2.external_source = src.external_source AND s2.external_reference = src.external_reference
  )
"""


def _backfill(conn) -> None:
    """Link any record whose id is only in the columns. Skips records already linked to the
    system and ids that belong to another record, so it can run twice."""
    for entity_type, table in TABLES:
        conn.execute(sa.text(_INSERT.format(entity_type=entity_type, table=table)))


def _drop_indexes(table: str) -> None:
    inspector = sa.inspect(op.get_bind())
    for index in inspector.get_indexes(table):
        if set(index["column_names"]) & set(COLUMNS):
            op.drop_index(index["name"], table_name=table)


def upgrade() -> None:
    _backfill(op.get_bind())
    for _, table in TABLES:
        _drop_indexes(table)
        with op.batch_alter_table(table) as batch:
            for column in COLUMNS:
                batch.drop_column(column)


def downgrade() -> None:
    for _, table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("external_source", sa.String(80), nullable=True))
            batch.add_column(sa.Column("external_reference", sa.String(120), nullable=True))
        op.create_index(f"ix_{table}_external_source", table, ["external_source"])
        op.create_index(f"ix_{table}_external_reference", table, ["external_reference"])
