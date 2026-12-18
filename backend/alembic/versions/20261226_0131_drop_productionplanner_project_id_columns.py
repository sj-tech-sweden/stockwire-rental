"""Drop jobs/projects.productionplanner_project_id: external_links holds those ids

Revision ID: 0131
Revises: 0130
Create Date: 2026-12-26
"""

import sqlalchemy as sa

from alembic import op

revision = "0131"
down_revision = "0130"
branch_labels = None
depends_on = None

_INSERT = """
INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at)
SELECT '{entity_type}', src.id, 'productionplanner', '', src.productionplanner_project_id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
FROM {table} src
WHERE src.productionplanner_project_id IS NOT NULL AND src.productionplanner_project_id <> ''
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = '{entity_type}' AND e.entity_id = src.id AND e.system = 'productionplanner' AND e.instance_id = ''
  )
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = '{entity_type}' AND e.system = 'productionplanner' AND e.instance_id = ''
      AND e.external_id = src.productionplanner_project_id
  )
  AND src.id = (
    SELECT MIN(s2.id) FROM {table} s2 WHERE s2.productionplanner_project_id = src.productionplanner_project_id
  )
"""


def _backfill(conn) -> None:
    """Link any id still only in a column. Skips records that are already linked and ids
    that belong to another record, so it can run twice."""
    for entity_type, table in (("job", "jobs"), ("project", "projects")):
        conn.execute(sa.text(_INSERT.format(entity_type=entity_type, table=table)))


def upgrade() -> None:
    _backfill(op.get_bind())
    for table in ("jobs", "projects"):
        op.drop_index(f"ix_{table}_productionplanner_project_id", table_name=table)
        with op.batch_alter_table(table) as batch:
            batch.drop_column("productionplanner_project_id")


def downgrade() -> None:
    for table in ("jobs", "projects"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("productionplanner_project_id", sa.String(100), nullable=True))
        op.create_index(f"ix_{table}_productionplanner_project_id", table, ["productionplanner_project_id"])
