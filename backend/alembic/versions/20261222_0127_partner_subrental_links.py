"""external_links: link a job to the partner job of its accepted outbound subrental

One row per (job, partner instance), the latest accepted request, for the requests that
were accepted before the links were written.

Revision ID: 0127
Revises: 0126
Create Date: 2026-12-22
"""

import sqlalchemy as sa

from alembic import op

revision = "0127"
down_revision = "0126"
branch_labels = None
depends_on = None

ACCEPTED = "r.direction = 'outbound' AND r.status = 'accepted' AND r.remote_job_id IS NOT NULL AND r.remote_job_id <> ''"
ACCEPTED_2 = ACCEPTED.replace("r.", "r2.")
ACCEPTED_3 = ACCEPTED.replace("r.", "r3.")


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            f"""
INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at)
SELECT 'job', r.job_id, 'partner', r.partner_instance_id, r.remote_job_id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
FROM partner_subrental_requests r
WHERE {ACCEPTED}
  AND r.id = (
    SELECT MAX(r2.id) FROM partner_subrental_requests r2
    WHERE {ACCEPTED_2} AND r2.job_id = r.job_id AND r2.partner_instance_id = r.partner_instance_id
  )
  AND NOT EXISTS (
    SELECT 1 FROM partner_subrental_requests r3
    WHERE {ACCEPTED_3} AND r3.partner_instance_id = r.partner_instance_id
      AND r3.remote_job_id = r.remote_job_id AND r3.id > r.id
  )
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = 'job' AND e.entity_id = r.job_id
      AND e.system = 'partner' AND e.instance_id = r.partner_instance_id
  )
  AND NOT EXISTS (
    SELECT 1 FROM external_links e
    WHERE e.entity_type = 'job' AND e.system = 'partner'
      AND e.instance_id = r.partner_instance_id AND e.external_id = r.remote_job_id
  )
"""
        )
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM external_links WHERE system = 'partner'"))
