"""3D models for the warehouse view: per product, category and product type, with checks on uploaded files (#1079)."""

import json
import struct
import uuid

import pytest

from app.config import settings
from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.domain.inventory import model_files
from app.domain.inventory.model_files import ModelProblem, inspect_model
from app.domain.inventory.models import InventoryCategory, Product, ProductModel
from app.domain.inventory.routes import models3d
from app.domain.storage.models import AssetFile
from app.main import app

URL = "/api/v1/inventory/models"


@pytest.fixture(autouse=True)
def local_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path))
    return tmp_path


def glb(document=None, binary=b"", **changes):
    """A minimal GLB: one triangle, with parts of the document replaced."""
    base = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
        "bufferViews": [{"buffer": 0, "byteLength": 36}],
        "buffers": [{"byteLength": 36}],
    }
    text = json.dumps(document if document is not None else {**base, **changes}).encode()
    text += b" " * (-len(text) % 4)
    body = binary or struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    body += b"\0" * (-len(body) % 4)
    chunks = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(body), 0x004E4942) + body
    return b"glTF" + struct.pack("<II", 2, 12 + len(chunks)) + chunks


def png(width, height):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height)


def jpeg(width, height):
    return b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x0b\x08" + struct.pack(">HH", height, width) + b"\x01\x01\x11\x00"


def with_picture(data):
    return glb(images=[{"bufferView": 0, "mimeType": "image/png"}], bufferViews=[{"buffer": 0, "byteLength": len(data)}], binary=data)


def problem_of(payload):
    with pytest.raises(ModelProblem) as caught:
        inspect_model(payload)
    return caught.value.code


# --- The file check ---------------------------------------------------------------------


def test_counts_triangles_once_for_every_node_that_draws_them():
    assert inspect_model(glb()).triangles == 1
    twice = glb(scenes=[{"nodes": [0]}], nodes=[{"mesh": 0, "children": [1]}, {"mesh": 0}])
    assert inspect_model(twice).triangles == 2
    strip = glb(
        meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "mode": 5}]}],
        accessors=[{"count": 10}],
    )
    assert inspect_model(strip).triangles == 8


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"not a model at all, just text",
        glb()[:-10],
        glb(document=[1, 2]),
        glb(asset={"version": "1.0"}),
        glb(nodes=[{"mesh": 7}]),
        glb(nodes=[{"mesh": 0, "children": [0]}]),
        glb(meshes="nonsense"),
        glb(accessors=[{"count": float("inf")}]),
        b"glTF" + struct.pack("<II", 2, 20) + struct.pack("<II", 0, 0x4E4F534A),
    ],
)
def test_refuses_what_is_not_a_readable_glb(payload):
    assert problem_of(payload) == "invalid"


def test_refuses_files_that_fetch_something_or_need_a_decoder():
    assert problem_of(glb(buffers=[{"uri": "https://example.com/x.bin", "byteLength": 36}])) == "external"
    assert problem_of(glb(images=[{"uri": "wood.png"}])) == "external"
    assert problem_of(glb(extensionsRequired=["KHR_draco_mesh_compression"])) == "extension"
    assert inspect_model(glb(extensionsRequired=["KHR_materials_unlit"])).triangles == 1
    assert inspect_model(glb(extensionsUsed=["EXT_meshopt_compression"])).triangles == 1
    # The browser's loader wants a Draco decoder as soon as the file mentions it.
    assert problem_of(glb(extensionsUsed=["KHR_draco_mesh_compression"])) == "extension"
    assert problem_of(glb(nodes=[{"mesh": 0, "skin": 0}], skins=[{"joints": [0]}])) == "skeleton"


def test_limits_detail_and_picture_size(monkeypatch):
    assert problem_of(glb(accessors=[{"count": 3 * (model_files.MAX_TRIANGLES + 1)}])) == "triangles"
    assert problem_of(glb(accessors=[{"count": 3}, {"count": 2_000_000_000}])) == "triangles"
    assert problem_of(glb(accessors=[{"count": 0}])) == "empty"
    assert problem_of(glb(scenes=[])) == "empty"
    for picture in (png, jpeg):
        assert inspect_model(with_picture(picture(1024, 2048))).triangles == 1
        assert problem_of(with_picture(picture(4096, 16))) == "picture_large"
    assert problem_of(with_picture(b"RIFF....WEBPVP8 ")) == "picture"
    monkeypatch.setattr(model_files, "MAX_BYTES", 100)
    assert problem_of(glb()) == "large"


# --- The endpoints ----------------------------------------------------------------------


@pytest.fixture()
def product(client, db_session):
    category = InventoryCategory(name=f"Speakers {uuid.uuid4().hex[:6]}")
    db_session.add(category)
    db_session.flush()
    row = Product(sku=f"SP-{uuid.uuid4().hex[:8]}", name="Speaker", category_id=category.id)
    db_session.add(row)
    db_session.commit()
    return row


def upload(client, scope, ref, payload=None):
    files = {"file": ("speaker.glb", payload or glb(), "application/octet-stream")}
    return client.post(f"{URL}/{scope}/{ref}/file", files=files)


def stored(root):
    return [path for path in root.rglob("*") if path.is_file()]


def test_choosing_a_base_model_for_each_scope(client, product, realtime_events):
    assert client.get(URL).json() == []
    for scope, ref in (("product", product.id), ("category", product.category_id), ("product_type", "case")):
        response = client.put(f"{URL}/{scope}/{ref}", json={"base_model": "speaker", "turn": 90})
        assert response.status_code == 200, response.text
        assert response.json() | {"updated_at": None} == {
            "scope": scope, "ref": str(ref), "source": "base", "base_model": "speaker", "file_id": None, "file_name": None,
            "size_bytes": None, "triangles": None, "fit": "contain", "turn": 90, "color": None, "updated_at": None,
        }
        assert realtime_events[-1] == ("inventory.updated", {"entity": "product_model", "action": "set", "scope": scope, "ref": str(ref)})
    assert len(client.get(URL).json()) == 3

    removed = client.delete(f"{URL}/product/{product.id}")
    assert removed.status_code == 204
    assert realtime_events[-1][1]["action"] == "delete"
    count = len(realtime_events)
    again = client.delete(f"{URL}/product/{product.id}")
    assert again.status_code == 204
    assert len(realtime_events) == count
    assert len(client.get(URL).json()) == 2


def test_the_colour_belongs_to_the_model_it_was_chosen_for(client, product):
    def put(**settings):
        return client.put(f"{URL}/product/{product.id}", json=settings)

    assert put(base_model="sofa", color="#7a2633").json()["color"] == "#7a2633"
    # An older app that turns the model doesn't know about the colour.
    assert put(base_model="sofa", turn=90).json()["color"] == "#7a2633"
    assert put(base_model="sofa", color=None).json()["color"] is None
    put(base_model="sofa", color="#7a2633")
    assert put(base_model="chair").json()["color"] is None
    put(base_model="sofa", color="#7a2633")
    assert upload(client, "product", product.id).json()["color"] is None
    for wrong in ("red", "#7A2633", "#fff"):
        assert put(base_model="sofa", color=wrong).status_code == 422


def test_uploading_replacing_and_removing_a_file(client, product, db_session, local_storage, realtime_events):
    first = upload(client, "product", product.id)
    assert first.status_code == 200, first.text
    body = first.json()
    assert (body["source"], body["file_name"], body["triangles"], body["base_model"]) == ("file", "speaker.glb", 1, None)
    assert realtime_events[-1][1]["action"] == "set"
    download = client.get(f"/api/v1/storage/files/{body['file_id']}/download")
    assert download.content == glb()

    # How it is drawn can change without uploading again.
    turned = client.put(f"{URL}/product/{product.id}", json={"fit": "stretch", "turn": 270}).json()
    assert (turned["file_id"], turned["fit"], turned["turn"]) == (body["file_id"], "stretch", 270)

    # A new file keeps those settings and retires the old one.
    second = upload(client, "product", product.id).json()
    assert second["file_id"] != body["file_id"]
    assert (second["fit"], second["turn"]) == ("stretch", 270)
    assert db_session.get(AssetFile, body["file_id"]).is_deleted is True
    assert len(stored(local_storage)) == 1

    # So does choosing a base model.
    based = client.put(f"{URL}/product/{product.id}", json={"base_model": "box"}).json()
    assert (based["source"], based["file_id"], based["triangles"]) == ("base", None, None)
    assert stored(local_storage) == []
    refused = client.put(f"{URL}/product/{product.id}", json={"turn": 90})
    assert refused.status_code == 400


def test_a_refused_file_changes_nothing(client, product, local_storage):
    client.put(f"{URL}/product/{product.id}", json={"base_model": "speaker"})
    response = upload(client, "product", product.id, b"glTF but not really, padded out")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid"
    assert client.get(URL).json()[0]["base_model"] == "speaker"
    assert stored(local_storage) == []


def test_two_first_choices_at_once_give_a_conflict(client, product, monkeypatch, local_storage):
    first = client.put(f"{URL}/product/{product.id}", json={"base_model": "speaker"})
    assert first.status_code == 200
    monkeypatch.setattr(models3d, "_find", lambda *_: None)  # as seen by a request that looked just before
    uploaded = upload(client, "product", product.id)
    assert uploaded.status_code == 409
    assert stored(local_storage) == []
    chosen = client.put(f"{URL}/product/{product.id}", json={"base_model": "truss"})
    assert chosen.status_code == 409


def test_what_it_is_for_has_to_exist(client, product):
    for scope, ref in (("product", 999999), ("category", 999999), ("product", "abc"), ("product_type", "spaceship")):
        response = client.put(f"{URL}/{scope}/{ref}", json={"base_model": "speaker"})
        assert response.status_code == 404
        response = upload(client, scope, ref)
        assert response.status_code == 404
    for path, bad in (("brand/1", {"base_model": "speaker"}), (f"product/{product.id}", {"base_model": "../x"}), (f"product/{product.id}", {"base_model": "box", "turn": 45})):
        response = client.put(f"{URL}/{path}", json=bad)
        assert response.status_code == 422


def test_deleting_a_product_or_category_takes_its_model_along(client, product, db_session, local_storage):
    category_id = product.category_id
    other = Product(sku=f"SP-{uuid.uuid4().hex[:8]}", name="Other")
    db_session.add(other)
    db_session.commit()
    for scope, ref in (("product", product.id), ("product", other.id), ("category", category_id)):
        response = upload(client, scope, ref)
        assert response.status_code == 200
    assert len(stored(local_storage)) == 3
    response = client.delete(f"/api/v1/inventory/products/{product.id}")
    assert response.status_code == 204
    response = client.post("/api/v1/inventory/products/bulk-delete", json={"ids": [other.id]})
    assert response.json()["deleted"] == 1
    response = client.delete(f"/api/v1/inventory/categories/{category_id}")
    assert response.status_code == 204
    db_session.expire_all()
    assert db_session.query(ProductModel).count() == 0
    assert stored(local_storage) == []


def test_managers_choose_for_products_and_only_admins_for_the_rest(client, product, db_session):
    colleague = User(email="x@example.com", password_hash="x")
    db_session.add(colleague)
    db_session.commit()
    colleague_id = colleague.id

    def acting_as(role):
        user = User(id=colleague_id, email="x@example.com", password_hash="x", full_name=role, role=role, is_active=True, is_admin=role == "admin", auth_source="local")
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides.pop(require_admin, None)

    def statuses(scope, ref):
        return [
            client.put(f"{URL}/{scope}/{ref}", json={"base_model": "speaker"}).status_code,
            upload(client, scope, ref).status_code,
            client.delete(f"{URL}/{scope}/{ref}").status_code,
        ]

    acting_as("manager")
    assert statuses("product", product.id) == [200, 200, 204]
    assert statuses("category", product.category_id) == [403, 403, 403]
    assert statuses("product_type", "case") == [403, 403, 403]
    acting_as("viewer")
    assert statuses("product", product.id) == [403, 403, 403]
    assert client.get(URL).status_code == 200


BULK = "/api/v1/inventory/products/bulk-update"


def test_bulk_editing_chooses_a_model_for_many_products(client, product, db_session, local_storage, realtime_events):
    others = [Product(sku=f"SP-{uuid.uuid4().hex[:8]}", name=f"Other {n}") for n in range(2)]
    db_session.add_all(others)
    db_session.commit()
    ids = [product.id, *(other.id for other in others)]
    client.put(f"{URL}/product/{ids[0]}", json={"base_model": "speaker", "turn": 90})
    assert upload(client, "product", ids[1]).status_code == 200
    realtime_events.clear()

    response = client.post(BULK, json={"ids": [*ids, 999999], "product_model": {"base_model": "speaker"}})
    assert response.status_code == 200, response.text
    assert response.json() == {"updated": 3, "deleted": 0, "skipped": 1}
    models = {row["ref"]: row for row in client.get(URL).json()}
    assert {row["base_model"] for row in models.values()} == {"speaker"}
    # The one that had it keeps its turn, and the replaced file is gone.
    assert [models[str(ref)]["turn"] for ref in ids] == [90, 0, 0]
    assert models[str(ids[1])]["file_id"] is None
    assert stored(local_storage) == []
    assert [event[1]["entity"] for event in realtime_events] == ["product_model"]

    # Back to the category's, together with another field.
    response = client.post(BULK, json={"ids": ids, "patch": {"weight_kg": 12.5}, "product_model": {"base_model": None}})
    assert response.status_code == 200, response.text
    assert client.get(URL).json() == []
    db_session.expire_all()
    assert {float(db_session.get(Product, ref).weight_kg) for ref in ids} == {12.5}


def test_bulk_editing_needs_something_to_change(client, product):
    assert client.post(BULK, json={"ids": [product.id], "patch": {}}).status_code == 400
    for bad in ({}, {"base_model": "../x"}):
        assert client.post(BULK, json={"ids": [product.id], "product_model": bad}).status_code == 422


def test_bulk_editing_says_which_product_stops_it(client, product, db_session):
    case = Product(sku=f"FC-{uuid.uuid4().hex[:8]}", name="Big case", product_type="case")
    db_session.add(case)
    db_session.commit()
    response = client.post(
        BULK,
        json={"ids": [product.id, case.id], "patch": {"tracking_mode": "bulk"}, "product_model": {"base_model": "truss"}},
    )
    assert response.status_code >= 400
    assert response.json()["detail"].startswith("Big case: ")
    assert client.get(URL).json() == []
