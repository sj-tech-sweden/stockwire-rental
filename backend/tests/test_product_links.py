"""A product's Eventory, partner and HireHop ids live in external_links; the old names still read."""

import uuid

import pytest

from app.domain.integrations.links import ExternalLinkConflict, get_link, linked_to, set_product_link
from app.domain.inventory.models import Product
from app.domain.inventory.scan_lookup import _find_rental_product_by_scan_code


def _product(db, **extra):
    product = Product(sku=f"PL-{uuid.uuid4().hex[:8]}", name="Linked", **extra)
    db.add(product)
    db.commit()
    return product


def test_an_eventory_product_reads_back_its_instance_and_id_as_the_old_reference(db_session):
    product = _product(db_session)
    token = uuid.uuid4().hex[:6]
    set_product_link(db_session, product, "eventory", f"inst-{token}:rental-{token}")
    db_session.commit()

    link = get_link(db_session, "product", product.id, "eventory", f"inst-{token}")
    assert link.external_id == f"rental-{token}"
    assert (product.external_source, product.external_reference) == ("eventory", f"inst-{token}:rental-{token}")
    assert db_session.query(Product).filter(linked_to(Product, "product", "eventory", f"rental-{token}", f"inst-{token}")).one() is product
    assert db_session.query(Product).filter(linked_to(Product, "product", "eventory", instance_id=None), Product.id == product.id).one()


def test_a_hirehop_product_keeps_its_plain_id(db_session):
    product = _product(db_session)
    set_product_link(db_session, product, "hirehop", f"hh-{product.id}")
    db_session.commit()

    assert (product.external_source, product.external_reference) == ("hirehop", f"hh-{product.id}")


def test_an_unlinked_product_has_neither(db_session):
    product = _product(db_session)
    assert (product.external_source, product.external_reference) == (None, None)


def test_a_remote_id_belongs_to_one_product(db_session):
    token = uuid.uuid4().hex[:6]
    first, second = _product(db_session), _product(db_session)
    set_product_link(db_session, first, "eventory", f"i:{token}")
    db_session.commit()
    with pytest.raises(ExternalLinkConflict):
        set_product_link(db_session, second, "eventory", f"i:{token}")
    db_session.rollback()


def test_a_rental_scan_finds_a_product_by_its_remote_id_or_the_old_reference(db_session):
    token = uuid.uuid4().hex[:6].upper()
    product = _product(db_session, is_rental_product=True)
    set_product_link(db_session, product, "eventory", f"inst:RID-{token}")
    db_session.commit()

    assert _find_rental_product_by_scan_code(db_session, f"rid-{token}").id == product.id
    assert _find_rental_product_by_scan_code(db_session, f"INST:RID-{token}").id == product.id


def test_the_api_shows_the_link_but_does_not_take_it_from_a_request(client, db_session):
    token = uuid.uuid4().hex[:6]
    created = client.post(
        "/api/v1/inventory/products",
        json={"sku": f"API-{token}", "name": "Api", "external_source": "eventory", "external_reference": "x:y"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["external_source"] is None

    product = db_session.get(Product, created.json()["id"])
    set_product_link(db_session, product, "eventory", f"api:{token}")
    db_session.commit()

    shown = client.get(f"/api/v1/inventory/products/{product.id}").json()
    assert (shown["external_source"], shown["external_reference"]) == ("eventory", f"api:{token}")

    updated = client.put(
        f"/api/v1/inventory/products/{product.id}", json={"external_source": None, "external_reference": None}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["external_reference"] == f"api:{token}"

