"""Drop products.external_source/external_reference: external_links holds the product's ids

Eventory and partner products keep the instance in the link's ``instance_id`` and the remote id
in ``external_id`` (the old reference was "instance:id"); HireHop products keep the plain id.

Revision ID: 0133
Revises: 0132
Create Date: 2026-12-28
"""

import sqlalchemy as sa

from alembic import op

revision = "0133"
down_revision = "0132"
branch_labels = None
depends_on = None

INSTANCE_SYSTEMS = ("eventory", "stockwire")
COLUMNS = ("external_source", "external_reference")


def _link_for(source: str | None, reference: str | None) -> tuple[str, str, str] | None:
    """(system, instance_id, external_id) for an old source and reference, or None to drop it.

    A reference without a source that has the "instance:id" form is an Eventory rental (that is
    the only code that ever read such a product); anything else without a source is not a link.
    """
    source = (source or "").strip()
    reference = (reference or "").strip()
    if not reference:
        return None
    if not source:
        if ":" not in reference:
            return None
        source = "eventory"
    if source in INSTANCE_SYSTEMS and ":" in reference:
        instance_id, external_id = reference.split(":", 1)
        if not instance_id or not external_id:
            return None
        return source, instance_id, external_id
    return source, "", reference


def _backfill(conn) -> None:
    """Link every product whose id is only in the columns. Skips products already linked to the
    system and ids that belong to another product, so it can run twice."""
    rows = conn.execute(
        sa.text("SELECT id, external_source, external_reference FROM products WHERE external_reference IS NOT NULL ORDER BY id")
    ).fetchall()
    for product_id, source, reference in rows:
        link = _link_for(source, reference)
        if link is None:
            continue
        system, instance_id, external_id = link
        params = {"p": product_id, "s": system, "i": instance_id, "x": external_id}
        conn.execute(
            sa.text(
                "INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at) "
                # Typed: Postgres cannot tell text from varchar for a parameter used both in the select list and in a comparison.
                "SELECT 'product', CAST(:p AS INTEGER), CAST(:s AS VARCHAR), CAST(:i AS VARCHAR), CAST(:x AS VARCHAR), "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
                "WHERE NOT EXISTS (SELECT 1 FROM external_links WHERE entity_type = 'product' AND entity_id = :p "
                "AND system = :s AND instance_id = :i) "
                "AND NOT EXISTS (SELECT 1 FROM external_links WHERE entity_type = 'product' AND system = :s "
                "AND instance_id = :i AND external_id = :x)"
            ),
            params,
        )


def upgrade() -> None:
    _backfill(op.get_bind())
    inspector = sa.inspect(op.get_bind())
    for index in inspector.get_indexes("products"):
        if set(index["column_names"]) & set(COLUMNS):
            op.drop_index(index["name"], table_name="products")
    with op.batch_alter_table("products") as batch:
        for column in COLUMNS:
            batch.drop_column(column)


def downgrade() -> None:
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("external_source", sa.String(80), nullable=True))
        batch.add_column(sa.Column("external_reference", sa.String(120), nullable=True))
    op.create_index("ix_products_external_source", "products", ["external_source"])
    op.create_index("ix_products_external_reference", "products", ["external_reference"])
