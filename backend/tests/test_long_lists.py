"""Lists that the app reads page by page."""

from datetime import datetime, timezone

from sqlalchemy import event

from app.domain.customers.models import Company, Person
from app.domain.projects.models import Project


def _pages(client, url, size):
    rows, skip = [], 0
    while True:
        page = client.get(url, params={"skip": skip, "limit": size}).json()
        rows += page["items"]
        if not page["has_more"]:
            return rows
        skip += size


def test_projects_created_at_the_same_time_keep_one_order_over_the_pages(client, db_session):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    db_session.add_all(Project(name=f"P{i}", created_at=now) for i in range(7))
    db_session.commit()
    ids = [row["id"] for row in _pages(client, "/api/v1/projects", 3)]
    assert len(ids) == 7 and ids == sorted(ids, reverse=True)


def test_persons_load_their_company_names_in_one_query(client, db_session):
    for i in range(8):
        db_session.add(Person(first_name="A", last_name=f"{i}", company=Company(name=f"Company {i}")))
    db_session.add(Person(first_name="B", last_name="Alone"))
    db_session.commit()
    statements = []

    def count(conn, cursor, statement, *args):
        statements.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        rows = client.get("/api/v1/persons").json()["items"]
    finally:
        event.remove(engine, "before_cursor_execute", count)
    names = {row["last_name"]: row["company_name"] for row in rows}
    assert names == {**{str(i): f"Company {i}" for i in range(8)}, "Alone": None}
    assert sum("companies" in statement for statement in statements) == 1, statements
