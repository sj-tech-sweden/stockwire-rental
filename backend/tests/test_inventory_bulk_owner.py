"""Bulk and single product owner updates."""

from sqlalchemy import select

from app.domain.crew.models import CrewMember
from app.domain.customers.models import Person
from app.domain.inventory.models import Product


def _make_owner(db):
    person = Person(first_name="Ada", last_name="Owner")
    db.add(person)
    db.flush()
    owner = CrewMember(person_id=person.id, is_active=True)
    db.add(owner)
    db.commit()
    return owner


def _make_product(db, sku="OWN-1", owner_id=None):
    product = Product(
        sku=sku,
        name="Owned light",
        category="general",
        product_type="equipment",
        owner_crew_id=owner_id,
        daily_rate=10,
        rental_price=20,
    )
    db.add(product)
    db.commit()
    return product


def _product(db, product_id):
    db.expire_all()
    return db.scalar(select(Product).where(Product.id == product_id))


def test_bulk_update_sets_owner(client, db_session):
    owner = _make_owner(db_session)
    product = _make_product(db_session)

    response = client.post(
        "/api/v1/inventory/products/bulk-update",
        json={"ids": [product.id], "patch": {"owner_crew_id": owner.id}},
    )
    assert response.status_code == 200, response.text
    assert response.json()["updated"] == 1
    assert _product(db_session, product.id).owner_crew_id == owner.id


def test_bulk_update_clears_owner(client, db_session):
    owner = _make_owner(db_session)
    product = _make_product(db_session, owner_id=owner.id)

    response = client.post(
        "/api/v1/inventory/products/bulk-update",
        json={"ids": [product.id], "patch": {"owner_crew_id": None}},
    )
    assert response.status_code == 200, response.text
    assert _product(db_session, product.id).owner_crew_id is None


def test_bulk_update_rejects_unknown_owner(client, db_session):
    product = _make_product(db_session)

    response = client.post(
        "/api/v1/inventory/products/bulk-update",
        json={"ids": [product.id], "patch": {"owner_crew_id": 999999}},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Owner not found"
    assert _product(db_session, product.id).owner_crew_id is None


def test_single_product_update_rejects_unknown_owner(client, db_session):
    product = _make_product(db_session)

    response = client.put(
        f"/api/v1/inventory/products/{product.id}",
        json={"owner_crew_id": 999999},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Owner not found"
