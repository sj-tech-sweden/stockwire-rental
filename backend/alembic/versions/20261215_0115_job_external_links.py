"""job_external_links: app links (Stagewire) apart from the Twenty/subrental columns

Jobs had one external_source/external_reference pair, shared by the Twenty sync,
partner subrentals and API clients, so each overwrote the others' link. App links
now live in job_external_links. References that API clients already wrote to the
columns move there; when the same (source, reference) is on several jobs, the
oldest job keeps it.

Revision ID: 0115
Revises: 0114
Create Date: 2026-12-15
"""

import sqlalchemy as sa

from alembic import op

revision = "0115"
down_revision = "0114"
branch_labels = None
depends_on = None

SYSTEM_SOURCES = ("twenty", "stockwire_subrental")


def upgrade() -> None:
    op.create_table(
        "job_external_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("reference", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("source", "reference", name="uq_job_external_links_source_reference"),
        sa.UniqueConstraint("job_id", "source", name="uq_job_external_links_job_source"),
    )
    op.create_index("ix_job_external_links_job_id", "job_external_links", ["job_id"])

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, external_source, external_reference FROM jobs"
            " WHERE external_source IS NOT NULL AND external_reference IS NOT NULL"
            " AND external_source NOT IN :system ORDER BY id"
        ).bindparams(sa.bindparam("system", expanding=True)),
        {"system": list(SYSTEM_SOURCES)},
    ).fetchall()
    seen_pairs: set[tuple[str, str]] = set()
    seen_job_sources: set[tuple[int, str]] = set()
    for job_id, source, reference in rows:
        if (source, reference) in seen_pairs or (job_id, source) in seen_job_sources:
            continue
        seen_pairs.add((source, reference))
        seen_job_sources.add((job_id, source))
        bind.execute(
            sa.text("INSERT INTO job_external_links (job_id, source, reference) VALUES (:job_id, :source, :reference)"),
            {"job_id": job_id, "source": source, "reference": reference},
        )
    if rows:
        bind.execute(
            sa.text(
                "UPDATE jobs SET external_source = NULL, external_reference = NULL"
                " WHERE external_source IS NOT NULL AND external_source NOT IN :system"
            ).bindparams(sa.bindparam("system", expanding=True)),
            {"system": list(SYSTEM_SOURCES)},
        )


def downgrade() -> None:
    # Put each job's link back on the columns where they are free; a job linked to
    # Twenty or a subrental keeps that link and the app link is dropped.
    bind = op.get_bind()
    for job_id, source, reference in bind.execute(
        sa.text("SELECT job_id, source, reference FROM job_external_links ORDER BY id")
    ).fetchall():
        bind.execute(
            sa.text(
                "UPDATE jobs SET external_source = :source, external_reference = :reference"
                " WHERE id = :job_id AND external_source IS NULL"
            ),
            {"job_id": job_id, "source": source, "reference": reference},
        )
    op.drop_index("ix_job_external_links_job_id", table_name="job_external_links")
    op.drop_table("job_external_links")
