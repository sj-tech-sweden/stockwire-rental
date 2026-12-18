"""external links table and updated_at for incremental sync

Adds updated_at to jobs, companies, persons and products, so the Twenty outbound
sync can read only the records that changed. Adds twenty_config.outbound_synced_at,
the watermark of the last outbound run that finished.

Creates external_links, one row per record per external system, and copies the
existing per-integration ids into it: Job/Company/Person/Product external_source
and external_reference, Job.twenty_rental_job_id, the ProductionPlanner project
id on jobs and projects, Job.eventory_job_ids (one row per Eventory instance) and
job_external_links. The old columns are kept for one release.

Revision ID: 0122
Revises: 0121
Create Date: 2026-12-18
"""

import json

import sqlalchemy as sa

from alembic import op

revision = "0122"
down_revision = "0121"
branch_labels = None
depends_on = None

UPDATED_AT_TABLES = ("jobs", "companies", "persons", "products")

# (entity_type, table, id-bearing source column, external id column) for the
# external_source/external_reference pairs.
SOURCE_PAIRS = (
    ("job", "jobs"),
    ("company", "companies"),
    ("person", "persons"),
    ("product", "products"),
)

INSERT_LINK = """
INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at)
SELECT '{entity_type}', src.id, {system}, {instance}, {external}, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
FROM {table} src
WHERE {where}
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = '{entity_type}' AND e.entity_id = src.id
      AND e.system = {system} AND e.instance_id = {instance}
  )
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.system = {system} AND e.instance_id = {instance}
      AND e.entity_type = '{entity_type}' AND e.external_id = {external}
  )
  AND src.id = (
    SELECT MIN(s2.id) FROM {table} s2
    WHERE {where_s2} AND {system_s2} = {system} AND {external_s2} = {external}
  )
"""


def _insert_links(conn, *, entity_type, table, system, instance, external, where):
    conn.execute(
        sa.text(
            INSERT_LINK.format(
                entity_type=entity_type,
                table=table,
                system=system,
                instance=instance,
                external=external,
                where=where,
                # Two records with the same external id in one statement: only the first is linked.
                where_s2=where.replace("src.", "s2."),
                system_s2=system.replace("src.", "s2."),
                external_s2=external.replace("src.", "s2."),
            )
        )
    )


def upgrade() -> None:
    for table in UPDATED_AT_TABLES:
        op.add_column(
            table,
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )
    op.add_column("twenty_config", sa.Column("outbound_synced_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "external_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("system", sa.String(length=40), nullable=False),
        sa.Column("instance_id", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("entity_type", "entity_id", "system", "instance_id", name="uq_external_links_entity"),
        sa.UniqueConstraint(
            "system", "instance_id", "entity_type", "external_id", name="uq_external_links_external"
        ),
    )
    op.create_index("ix_external_links_entity_type", "external_links", ["entity_type"])
    op.create_index("ix_external_links_entity_id", "external_links", ["entity_id"])
    op.create_index("ix_external_links_system", "external_links", ["system"])

    _backfill_links(op.get_bind())


def _backfill_links(conn) -> None:
    """Copy the ids kept in the per-integration columns into external_links. Skips rows that
    are already linked and ids that already belong to another record, so it can run twice."""
    for entity_type, table in SOURCE_PAIRS:
        _insert_links(
            conn,
            entity_type=entity_type,
            table=table,
            system="src.external_source",
            instance="''",
            external="src.external_reference",
            where="src.external_source IS NOT NULL AND src.external_source <> ''"
            " AND src.external_reference IS NOT NULL AND src.external_reference <> ''",
        )

    _insert_links(
        conn,
        entity_type="job",
        table="jobs",
        system="'twenty'",
        instance="'rental'",
        external="src.twenty_rental_job_id",
        where="src.twenty_rental_job_id IS NOT NULL AND src.twenty_rental_job_id <> ''",
    )
    _insert_links(
        conn,
        entity_type="job",
        table="jobs",
        system="'productionplanner'",
        instance="''",
        external="src.productionplanner_project_id",
        where="src.productionplanner_project_id IS NOT NULL AND src.productionplanner_project_id <> ''",
    )
    _insert_links(
        conn,
        entity_type="project",
        table="projects",
        system="'productionplanner'",
        instance="''",
        external="src.productionplanner_project_id",
        where="src.productionplanner_project_id IS NOT NULL AND src.productionplanner_project_id <> ''",
    )

    # job_external_links already has one row per (job, source) with a unique reference.
    conn.execute(
        sa.text(
            """
            INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at)
            SELECT 'job', jel.job_id, jel.source, '', jel.reference, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM job_external_links jel
            WHERE NOT EXISTS (
              SELECT 1 FROM external_links e
              WHERE e.entity_type = 'job' AND e.entity_id = jel.job_id
                AND e.system = jel.source AND e.instance_id = ''
            )
            AND NOT EXISTS (
              SELECT 1 FROM external_links e
              WHERE e.system = jel.source AND e.instance_id = ''
                AND e.entity_type = 'job' AND e.external_id = jel.reference
            )
            """
        )
    )

    # Eventory keeps one id per instance as JSON: {"<instance id>": "<eventory job id>"}.
    rows = conn.execute(
        sa.text("SELECT id, eventory_job_ids FROM jobs WHERE eventory_job_ids IS NOT NULL AND eventory_job_ids <> ''")
    ).fetchall()
    for job_id, raw in rows:
        try:
            mapping = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(mapping, dict):
            continue
        for instance_id, external_id in mapping.items():
            if not external_id:
                continue
            exists = conn.execute(
                sa.text(
                    "SELECT 1 FROM external_links WHERE system = 'eventory' AND instance_id = :instance "
                    "AND entity_type = 'job' AND external_id = :external"
                ),
                {"instance": str(instance_id), "external": str(external_id)},
            ).first()
            if exists:
                continue
            conn.execute(
                sa.text(
                    "INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at) "
                    "VALUES ('job', :job_id, 'eventory', :instance, :external, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"job_id": job_id, "instance": str(instance_id), "external": str(external_id)},
            )


def downgrade() -> None:
    op.drop_index("ix_external_links_system", table_name="external_links")
    op.drop_index("ix_external_links_entity_id", table_name="external_links")
    op.drop_index("ix_external_links_entity_type", table_name="external_links")
    op.drop_table("external_links")
    with op.batch_alter_table("twenty_config") as batch:
        batch.drop_column("outbound_synced_at")
    for table in UPDATED_AT_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_column("updated_at")
