"""Migration 0122 copies the ids kept in the old per-integration columns into external_links."""

import importlib.util
import json
from pathlib import Path

import sqlalchemy as sa

from app.domain.integrations.models import ExternalLink

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "20261218_0122_external_links_and_updated_at.py"


def _load():
    spec = importlib.util.spec_from_file_location("migration_0122", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _old_schema(conn):
    """The tables as they were before the migration, with only the columns it reads."""
    for table in ("companies", "persons", "products"):
        conn.execute(
            sa.text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, external_source TEXT, external_reference TEXT)")
        )
    conn.execute(
        sa.text(
            "CREATE TABLE jobs (id INTEGER PRIMARY KEY, external_source TEXT, external_reference TEXT, "
            "twenty_rental_job_id TEXT, productionplanner_project_id TEXT, eventory_job_ids TEXT)"
        )
    )
    conn.execute(sa.text("CREATE TABLE projects (id INTEGER PRIMARY KEY, productionplanner_project_id TEXT)"))
    conn.execute(sa.text("CREATE TABLE job_external_links (id INTEGER PRIMARY KEY, job_id INTEGER, source TEXT, reference TEXT)"))
    ExternalLink.__table__.create(conn)


def _links(conn):
    rows = conn.execute(
        sa.text("SELECT entity_type, entity_id, system, instance_id, external_id FROM external_links ORDER BY 1, 2, 3, 4")
    ).fetchall()
    return [tuple(row) for row in rows]


def test_the_backfill_copies_every_kind_of_old_link_and_skips_what_is_empty_or_taken():
    migration = _load()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        _old_schema(conn)
        conn.execute(sa.text("INSERT INTO companies VALUES (1, 'twenty', 'co-1'), (2, '', 'co-2'), (3, 'twenty', NULL)"))
        conn.execute(sa.text("INSERT INTO persons VALUES (1, 'twenty', 'pe-1')"))
        conn.execute(sa.text("INSERT INTO products VALUES (1, 'eventory', 'evs:r1')"))
        conn.execute(
            sa.text(
                "INSERT INTO jobs VALUES "
                "(1, 'twenty', 'opp-1', 'rental-1', 'pp-job-1', :ev1), "
                "(2, 'twenty', 'opp-1', NULL, NULL, :ev2), "  # the same Twenty id on another job: first wins
                "(3, NULL, NULL, '', '', 'not json'), "
                "(4, NULL, NULL, NULL, NULL, :ev4)"
            ),
            {
                "ev1": json.dumps({"evs": "ev-job-1", "other": "ev-job-2", "empty": ""}),
                "ev2": json.dumps({"evs": "ev-job-1"}),  # already linked to job 1
                "ev4": json.dumps(["a list"]),
            },
        )
        conn.execute(sa.text("INSERT INTO projects VALUES (1, 'pp-proj-1'), (2, NULL)"))
        conn.execute(
            sa.text(
                "INSERT INTO job_external_links (job_id, source, reference) VALUES "
                "(1, 'stagewire', 'sw-1'), (1, 'twenty', 'other-twenty')"  # the second: job 1 already has a twenty link
            )
        )

        migration._backfill_links(conn)
        links = _links(conn)

        assert links == [
            ("company", 1, "twenty", "", "co-1"),
            ("job", 1, "eventory", "evs", "ev-job-1"),
            ("job", 1, "eventory", "other", "ev-job-2"),
            ("job", 1, "productionplanner", "", "pp-job-1"),
            ("job", 1, "stagewire", "", "sw-1"),
            ("job", 1, "twenty", "", "opp-1"),
            ("job", 1, "twenty", "rental", "rental-1"),
            ("person", 1, "twenty", "", "pe-1"),
            ("product", 1, "eventory", "", "evs:r1"),
            ("project", 1, "productionplanner", "", "pp-proj-1"),
        ]

        # Running it again adds nothing.
        migration._backfill_links(conn)
        assert _links(conn) == links


def test_the_migration_is_a_single_head_after_0121():
    migration = _load()
    assert migration.revision == "0122" and migration.down_revision == "0121"


def test_the_drop_migration_keeps_ids_that_were_only_in_the_columns():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261225_0130_drop_job_eventory_and_twenty_rental_columns.py"
    spec = importlib.util.spec_from_file_location("migration_0130", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0130", "0129")

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE jobs (id INTEGER PRIMARY KEY, twenty_rental_job_id TEXT, eventory_job_ids TEXT)")
        ExternalLink.__table__.create(conn)
        conn.exec_driver_sql(
            "INSERT INTO jobs VALUES (1, 'r-1', '{\"a\": \"ev-1\", \"b\": \"ev-2\"}'), (2, NULL, 'not json'), "
            "(3, NULL, '[]'), (4, '  ', '{\"a\": \"ev-1\"}')"
        )
        migration._copy_ids(conn)
        migration._copy_ids(conn)  # twice: nothing doubles
        rows = conn.exec_driver_sql(
            "SELECT entity_id, system, instance_id, external_id FROM external_links ORDER BY entity_id, system, instance_id"
        ).fetchall()
    # Job 4's id belongs to job 1 already, so it is not linked twice.
    assert rows == [(1, "eventory", "a", "ev-1"), (1, "eventory", "b", "ev-2"), (1, "twenty", "rental", "r-1")]


def test_the_productionplanner_drop_migration_keeps_ids_that_were_only_in_the_columns():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261226_0131_drop_productionplanner_project_id_columns.py"
    spec = importlib.util.spec_from_file_location("migration_0131", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0131", "0130")

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        for table in ("jobs", "projects"):
            conn.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, productionplanner_project_id TEXT)")
        ExternalLink.__table__.create(conn)
        conn.exec_driver_sql("INSERT INTO jobs VALUES (1, 'pp-a'), (2, ''), (3, NULL), (4, 'pp-a'), (5, 'pp-linked')")
        conn.exec_driver_sql("INSERT INTO projects VALUES (1, 'pp-a'), (2, 'pp-b')")
        conn.exec_driver_sql(
            "INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at) "
            "VALUES ('job', 5, 'productionplanner', '', 'pp-newer', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        migration._backfill(conn)
        migration._backfill(conn)  # twice: nothing doubles
        rows = conn.exec_driver_sql(
            "SELECT entity_type, entity_id, external_id FROM external_links ORDER BY entity_type, entity_id"
        ).fetchall()
    # Job 4 repeats job 1's id and job 5 already has a link: neither is changed or doubled.
    assert rows == [
        ("job", 1, "pp-a"),
        ("job", 5, "pp-newer"),
        ("project", 1, "pp-a"),
        ("project", 2, "pp-b"),
    ]


def test_the_record_columns_drop_migration_keeps_ids_that_were_only_in_the_columns():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261227_0132_drop_record_external_source_reference.py"
    spec = importlib.util.spec_from_file_location("migration_0132", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0132", "0131")

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        for table in ("jobs", "companies", "persons"):
            conn.exec_driver_sql(
                f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, external_source TEXT, external_reference TEXT)"
            )
        ExternalLink.__table__.create(conn)
        conn.exec_driver_sql(
            "INSERT INTO jobs VALUES (1, 'twenty', 'opp-1'), (2, 'twenty', ''), (3, NULL, 'x'), "
            "(4, 'twenty', 'opp-1'), (5, 'stockwire_subrental', 'p:1')"
        )
        conn.exec_driver_sql("INSERT INTO companies VALUES (1, 'twenty', 'co-1'), (2, 'twenty', 'co-2')")
        conn.exec_driver_sql("INSERT INTO persons VALUES (1, 'twenty', 'pe-1')")
        conn.exec_driver_sql(
            "INSERT INTO external_links (entity_type, entity_id, system, instance_id, external_id, created_at, updated_at) "
            "VALUES ('company', 2, 'twenty', '', 'co-newer', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        migration._backfill(conn)
        migration._backfill(conn)  # twice: nothing doubles
        rows = conn.exec_driver_sql(
            "SELECT entity_type, entity_id, system, external_id FROM external_links ORDER BY entity_type, entity_id"
        ).fetchall()
    # Job 4 repeats job 1's id, job 2/3 are empty, and company 2 already has a Twenty link.
    assert rows == [
        ("company", 1, "twenty", "co-1"),
        ("company", 2, "twenty", "co-newer"),
        ("job", 1, "twenty", "opp-1"),
        ("job", 5, "stockwire_subrental", "p:1"),
        ("person", 1, "twenty", "pe-1"),
    ]


def test_the_product_drop_migration_keeps_every_kind_of_product_link():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "20261228_0133_drop_product_external_source_reference.py"
    spec = importlib.util.spec_from_file_location("migration_0133", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert (migration.revision, migration.down_revision) == ("0133", "0132")

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE products (id INTEGER PRIMARY KEY, external_source TEXT, external_reference TEXT)")
        ExternalLink.__table__.create(conn)
        conn.exec_driver_sql(
            "INSERT INTO products VALUES "
            "(1, 'eventory', 'ev-1:rental-9'), (2, 'stockwire', 'p-1:SKU-7'), (3, 'hirehop', '42'), "
            "(4, NULL, 'ev-2:rental-3'), (5, NULL, 'plain'), (6, NULL, NULL), (7, 'eventory', 'ev-1:rental-9'), "
            "(8, 'eventory', 'no-colon'), (9, 'eventory', ':x')"
        )
        migration._backfill(conn)
        migration._backfill(conn)  # twice: nothing doubles
        rows = conn.exec_driver_sql(
            "SELECT entity_id, system, instance_id, external_id FROM external_links ORDER BY entity_id"
        ).fetchall()
    assert rows == [
        (1, "eventory", "ev-1", "rental-9"),
        (2, "stockwire", "p-1", "SKU-7"),
        (3, "hirehop", "", "42"),
        (4, "eventory", "ev-2", "rental-3"),  # a reference with no source, in the Eventory form
        (8, "eventory", "", "no-colon"),
    ]
    # Product 5 (no source, not an instance reference), 6 (empty), 7 (repeats product 1's id)
    # and 9 (an empty instance) are not linked.


def test_the_later_backfills_type_their_parameters_so_postgres_accepts_them():
    """0130 and 0133 insert with SELECT :param: Postgres rejected an untyped parameter used both
    there and in a comparison ("inconsistent types deduced"). The casts keep the same rows."""
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    for name in (
        "20261225_0130_drop_job_eventory_and_twenty_rental_columns.py",
        "20261228_0133_drop_product_external_source_reference.py",
    ):
        assert "CAST(:s AS VARCHAR)" in (path / name).read_text()

    spec = importlib.util.spec_from_file_location("migration_0130", path / "20261225_0130_drop_job_eventory_and_twenty_rental_columns.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        ExternalLink.__table__.create(conn)
        module._link(conn, 20, "eventory", "lx", "abc")
        module._link(conn, 20, "eventory", "lx", "abc")
        rows = conn.execute(sa.text("SELECT entity_type, entity_id, system, instance_id, external_id FROM external_links")).fetchall()
    assert [tuple(row) for row in rows] == [("job", 20, "eventory", "lx", "abc")]
