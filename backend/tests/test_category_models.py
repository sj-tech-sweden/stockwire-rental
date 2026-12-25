"""The 3D models the suggested categories start with, for new installations and for existing ones."""

import importlib.util
import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.domain.inventory.category_models import MODEL_BY_CATEGORY_PATH
from app.domain.settings.schemas import DEFAULT_CATEGORY_PREFILL_PATHS

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "backend" / "alembic" / "versions" / "20270204_0153_category_default_models.py"
BASE_MODELS = ROOT / "frontend" / "src" / "utils" / "base-models.js"
PREFILL = "/api/v1/inventory/categories/prefill"
MODELS = "/api/v1/inventory/models"


def _models(client):
    names = {str(row["id"]): row["name"] for row in client.get("/api/v1/inventory/categories").json()}
    return {names[row["ref"]]: row["base_model"] for row in client.get(MODELS).json() if row["scope"] == "category"}


def test_every_path_is_a_suggested_category():
    suggested = {" > ".join(path[:depth]).lower() for path in DEFAULT_CATEGORY_PREFILL_PATHS for depth in range(1, len(path) + 1)}
    assert set(MODEL_BY_CATEGORY_PATH) <= suggested


@pytest.mark.skipif(not BASE_MODELS.exists(), reason="the frontend is not here")
def test_every_model_comes_with_the_app():
    groups = re.search(r"const GROUPS = \{(.*?)\n\}\n", BASE_MODELS.read_text(), re.S).group(1)
    assert set(MODEL_BY_CATEGORY_PATH.values()) <= set(re.findall(r"\w+", groups))


def test_new_suggested_categories_get_a_model(client):
    paths = [["Audio", "Microphones"], ["audio", "Cables", "XLR"], ["Tools", "Pliers"], ["Tält"], ["Tält", "Speakers"]]
    assert client.post(PREFILL, json={"paths": paths}).status_code == 200
    # XLR and Pliers follow the category above them.
    assert _models(client) == {"Microphones": "microphone", "Cables": "cable_coil", "Tools": "toolbox"}


def test_a_choice_is_not_changed(client):
    client.post(PREFILL, json={"paths": [["Audio", "Microphones"], ["Video"]]})
    ids = {row["name"]: row["id"] for row in client.get("/api/v1/inventory/categories").json()}
    client.delete(f"{MODELS}/category/{ids['Microphones']}")
    client.put(f"{MODELS}/category/{ids['Video']}", json={"base_model": "screen"})
    client.post(PREFILL, json={"paths": [["Audio", "Microphones"], ["Video", "Cameras"]]})
    assert _models(client) == {"Video": "screen"}


def _migrate(categories, models=()):
    spec = importlib.util.spec_from_file_location("migration_0153", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE inventory_categories (id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER)"))
        conn.execute(sa.text("CREATE TABLE product_models (scope TEXT, ref TEXT, base_model TEXT, fit TEXT, turn INTEGER)"))
        for row in categories:
            values = dict(zip(("id", "name", "parent"), row, strict=True))
            conn.execute(sa.text("INSERT INTO inventory_categories VALUES (:id, :name, :parent)"), values)
        for scope, ref, model in models:
            conn.execute(sa.text("INSERT INTO product_models VALUES (:s, :r, :m, 'contain', 0)"), {"s": scope, "r": ref, "m": model})
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        rows = conn.execute(sa.text("SELECT scope, ref, base_model FROM product_models ORDER BY scope, ref"))
        return {(row.scope, row.ref): row.base_model for row in rows}


CATEGORIES = [(1, "Audio", None), (2, " speakers", 1), (3, "Cables", 1), (4, "XLR", 3), (5, "Speakers", None), (6, "A", 7), (7, "B", 6)]


def test_the_migration_fills_in_what_has_no_model():
    assert _migrate(CATEGORIES) == {("category", "2"): "speaker", ("category", "3"): "cable_coil"}


def test_the_migration_keeps_what_was_chosen():
    own = [("category", "2", "box"), ("product_type", "case", "rack_case")]
    assert _migrate(CATEGORIES, own) == {(s, r): m for s, r, m in own} | {("category", "3"): "cable_coil"}
    above = [("category", "1", "mixer")]
    assert _migrate(CATEGORIES, above) == {("category", "1"): "mixer"}
    by_type = [("product_type", "equipment", "truss")]
    assert _migrate(CATEGORIES, by_type) == {("product_type", "equipment"): "truss"}


def test_the_migration_has_the_same_models_as_the_app():
    source = MIGRATION.read_text()
    assert all(f'"{path}": "{model}",' in source for path, model in MODEL_BY_CATEGORY_PATH.items())
