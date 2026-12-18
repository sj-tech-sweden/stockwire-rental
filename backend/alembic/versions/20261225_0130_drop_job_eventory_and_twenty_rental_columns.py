"""Drop jobs.eventory_job_ids and jobs.twenty_rental_job_id: external_links holds those ids

Revision ID: 0130
Revises: 0129
Create Date: 2026-12-25
"""

import json

import sqlalchemy as sa

from alembic import op

revision = "0130"
down_revision = "0129"
branch_labels = None
depends_on = None


def _link(conn, job_id: int, system: str, instance_id: str, external_id: str) -> None:
    """Add the link unless the job already has one for this system or the id is taken."""
    params = {"j": job_id, "s": system, "i": instance_id, "x": external_id}
    conn.execute(
        sa.text(
            "INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at) "
            # Typed: Postgres cannot tell text from varchar for a parameter used both in the select list and in a comparison.
            "SELECT 'job', CAST(:j AS INTEGER), CAST(:s AS VARCHAR), CAST(:i AS VARCHAR), CAST(:x AS VARCHAR), "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
            "WHERE NOT EXISTS (SELECT 1 FROM external_links WHERE entity_type = 'job' AND entity_id = :j "
            "AND system = :s AND instance_id = :i) "
            "AND NOT EXISTS (SELECT 1 FROM external_links WHERE entity_type = 'job' AND system = :s "
            "AND instance_id = :i AND external_id = :x)"
        ),
        params,
    )


def _copy_ids(conn) -> None:
    """Keep any id that is only in the columns (written before they stopped being used)."""
    for job_id, ids in conn.execute(sa.text("SELECT id, eventory_job_ids FROM jobs WHERE eventory_job_ids IS NOT NULL")):
        try:
            mapping = json.loads(ids)
        except ValueError:
            continue
        if not isinstance(mapping, dict):
            continue
        for instance_id, external_id in mapping.items():
            if str(external_id or "").strip():
                _link(conn, job_id, "eventory", str(instance_id), str(external_id).strip())
    for job_id, rental_id in conn.execute(
        sa.text("SELECT id, twenty_rental_job_id FROM jobs WHERE twenty_rental_job_id IS NOT NULL")
    ):
        if str(rental_id or "").strip():
            _link(conn, job_id, "twenty", "rental", str(rental_id).strip())


def upgrade() -> None:
    _copy_ids(op.get_bind())
    op.drop_index("ix_jobs_twenty_rental_job_id", table_name="jobs")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("eventory_job_ids")
        batch.drop_column("twenty_rental_job_id")


def downgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("twenty_rental_job_id", sa.String(100), nullable=True))
        batch.add_column(sa.Column("eventory_job_ids", sa.Text(), nullable=True))
    op.create_index("ix_jobs_twenty_rental_job_id", "jobs", ["twenty_rental_job_id"])
