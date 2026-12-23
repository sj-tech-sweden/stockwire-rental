"""Viewer (read-only) role cannot write purchasing, vendor catalog, locations, LED config or quotes (#953)."""
import pytest

from app.domain.auth.deps import get_current_user, require_admin
from app.domain.auth.models import User
from app.main import app

EDITOR_ONLY = [
    # Purchasing (receiving goods is editor-only by decision on #953)
    ("post", "/api/v1/purchasing/jobs/1/best-purchase"),
    ("delete", "/api/v1/purchasing/drafts/1"),
    ("post", "/api/v1/purchasing/purchase-orders/from-draft/1"),
    ("post", "/api/v1/purchasing/purchase-orders/combined"),
    ("post", "/api/v1/purchasing/purchase-orders/build"),
    ("post", "/api/v1/purchasing/purchase-orders/from-job/1"),
    ("post", "/api/v1/purchasing/purchase-orders/1/add-lines"),
    ("patch", "/api/v1/purchasing/purchase-orders/1"),
    ("post", "/api/v1/purchasing/purchase-orders/1/receive"),
    ("delete", "/api/v1/purchasing/purchase-orders/1"),
    ("put", "/api/v1/purchasing/purchase-orders/1/lines/1"),
    ("delete", "/api/v1/purchasing/purchase-orders/1/lines/1"),
    # Vendor catalog
    ("post", "/api/v1/vendor-products"),
    ("put", "/api/v1/vendor-products/1"),
    ("delete", "/api/v1/vendor-products/1"),
    ("post", "/api/v1/vendor-products/bulk-delete"),
    ("post", "/api/v1/vendor-catalog/preview"),
    ("post", "/api/v1/vendor-catalog/discover"),
    ("post", "/api/v1/vendor-catalog/apply"),
    ("post", "/api/v1/vendor-catalog/sources"),
    ("put", "/api/v1/vendor-catalog/sources/1"),
    ("delete", "/api/v1/vendor-catalog/sources/1"),
    ("post", "/api/v1/vendor-catalog/sources/1/preview"),
    ("post", "/api/v1/vendor-catalog/sources/1/run"),
    # Inventory locations
    ("post", "/api/v1/inventory/zones"),
    ("put", "/api/v1/inventory/zones/1"),
    ("post", "/api/v1/inventory/zones/1/move"),
    ("post", "/api/v1/inventory/locations"),
    ("put", "/api/v1/inventory/locations/1"),
    ("post", "/api/v1/inventory/locations/1/move"),
    # Quotes
    ("post", "/api/v1/quotes/jobs/1/generate"),
    ("post", "/api/v1/quotes/jobs/1/sync-twenty"),
    # The shared lists of skills and certifications
    ("post", "/api/v1/crew/skills"),
    ("post", "/api/v1/crew/certifications"),
]
ADMIN_ONLY = [
    ("put", "/api/v1/quotes/settings"),
    ("post", "/api/v1/warehouse-leds/controllers"),
    ("patch", "/api/v1/warehouse-leds/controllers/1"),
    ("delete", "/api/v1/warehouse-leds/controllers/1"),
    ("put", "/api/v1/warehouse-leds/controllers/1/zones"),
    ("post", "/api/v1/warehouse-leds/mappings"),
    ("put", "/api/v1/warehouse-leds/mappings/1"),
    ("delete", "/api/v1/warehouse-leds/mappings/1"),
    ("post", "/api/v1/warehouse-leds/mappings/bulk"),
]
LED_ACTIONS = [
    ("post", "/api/v1/warehouse-leds/highlight"),
    ("post", "/api/v1/warehouse-leds/locate/1"),
    ("post", "/api/v1/warehouse-leds/return/1"),
    ("post", "/api/v1/warehouse-leds/highlight-job/1"),
    ("post", "/api/v1/warehouse-leds/clear"),
    ("post", "/api/v1/warehouse-leds/identify"),
]


def _as(client, role):
    user = User(id=990, email=f"{role}@example.com", password_hash="x", full_name=role, role=role,
                is_active=True, is_admin=role == "admin", auth_source="local")
    app.dependency_overrides[get_current_user] = lambda: user
    # conftest stubs require_admin to always pass; drop it so the real role check runs.
    app.dependency_overrides.pop(require_admin, None)
    return client


def _call(client, method, path):
    kwargs = {} if method == "delete" else {"json": {}}
    return getattr(client, method)(path, **kwargs)


@pytest.mark.parametrize(("method", "path"), EDITOR_ONLY + ADMIN_ONLY)
def test_viewer_is_refused(client, method, path):
    assert _call(_as(client, "viewer"), method, path).status_code == 403


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY)
def test_manager_is_refused_admin_only(client, method, path):
    assert _call(_as(client, "manager"), method, path).status_code == 403


@pytest.mark.parametrize(("method", "path"), EDITOR_ONLY)
def test_manager_passes_the_role_check(client, method, path):
    # Not 403: the request reaches the handler (it may still 404/422 on the dummy ids/bodies).
    assert _call(_as(client, "manager"), method, path).status_code != 403


@pytest.mark.parametrize(("method", "path"), LED_ACTIONS)
def test_led_actions_are_for_those_who_work_in_the_warehouse(client, method, path):
    assert _call(_as(client, "viewer"), method, path).status_code == 403
    assert _call(_as(client, "warehouse"), method, path).status_code != 403
