"""Every server-side write must emit a realtime event so other open clients
refresh without polling (AGENTS.md, #956).

The guard walks the live FastAPI routes and follows calls through helper
functions; endpoints that change no shared state are listed in SKIP with the
reason. Add new write endpoints with an emit, not to SKIP, unless they really
change nothing other clients display.
"""
import ast
import pathlib

import pytest

APP_DIR = pathlib.Path(__file__).resolve().parents[1] / "app"

AUTH = "authentication / session, no shared data"
TEST = "connection test or preview, writes nothing"
BACKGROUND = "starts a background job that emits when it finishes"
TRANSIENT = "transient signal (metrics, presence, LEDs, pairing), not stored data"
EXTERNAL = "pushes to an external system only"

SKIP = {
    ("POST", "/metrics/frontend/page-view"): TRANSIENT,
    ("POST", "/metrics/frontend/api-timing"): TRANSIENT,
    ("POST", "/metrics/frontend/error"): TRANSIENT,
    ("POST", "/oauth/register"): AUTH,
    ("POST", "/oauth/token"): AUTH,
    ("POST", "/oauth/revoke"): AUTH,
    ("POST", "/oauth/sso/saml/callback"): AUTH,
    ("POST", "/assistant/chat"): "chat request; any writes go through the regular endpoints' helpers",
    ("POST", "/assistant/models"): TEST,
    ("POST", "/assistant/test-model"): TEST,
    ("POST", "/auth/sso/oidc/exchange"): AUTH,
    ("POST", "/auth/sso/saml/login"): AUTH,
    ("POST", "/auth/sso/saml/acs"): AUTH,
    ("POST", "/auth/setup"): AUTH,
    ("POST", "/auth/login"): AUTH,
    ("POST", "/auth/forgot-password"): AUTH,
    ("POST", "/auth/reset-password"): AUTH,
    ("POST", "/auth/refresh"): AUTH,
    ("POST", "/auth/invitations/lookup"): AUTH,
    ("POST", "/auth/logout"): AUTH,
    ("POST", "/backups/files/{name}/download-link"): AUTH,
    ("POST", "/backups/files/{name}/inspect"): TEST,
    ("POST", "/backups/settings/new-key"): TEST,
    ("POST", "/backups/settings/keys"): AUTH,
    ("POST", "/backups/settings/test-s3"): TEST,
    ("POST", "/backups/uploads"): "an unfinished upload; finishing it emits",
    ("PUT", "/backups/uploads/{upload_id}"): "an unfinished upload; finishing it emits",
    ("DELETE", "/backups/uploads/{upload_id}"): "an unfinished upload; finishing it emits",
    ("POST", "/integrations/twenty/test"): TEST,
    ("POST", "/integrations/twenty/sync"): BACKGROUND,
    ("POST", "/vendor-catalog/preview"): TEST,
    ("POST", "/vendor-catalog/discover"): TEST,
    ("POST", "/vendor-catalog/sources/{source_id}/preview"): TEST,
    ("POST", "/vendor-catalog/sources/{source_id}/run"): BACKGROUND,
    ("POST", "/jobs/verify-eventory-job"): TEST,
    ("POST", "/notifications/test"): TEST,
    ("POST", "/notifications/dispatch"): "sends notifications; stores nothing other clients list",
    ("POST", "/partner/availability"): TEST,
    ("POST", "/purchasing/purchase-orders/preview"): TEST,
    ("POST", "/quotes/jobs/{job_id}/sync-twenty"): EXTERNAL,
    ("POST", "/reports/preview"): TEST,
    ("POST", "/route-planner/suggest-vehicles"): TEST,
    ("POST", "/route-planner/export-google-maps"): TEST,
    ("POST", "/settings/email-smtp/test"): TEST,
    ("POST", "/settings/integrations/{plugin}/test"): TEST,
    ("POST", "/settings/integrations/eventory/{instance_id}/sync"): BACKGROUND,
    ("POST", "/settings/integrations/stagewire-instances/{instance_id}/test"): TEST,
    ("PUT", "/sites/me/default"): "a user's own default site, shown only to that user",
    ("POST", "/displays/pairings"): TRANSIENT,
    ("POST", "/displays/me/heartbeat"): TRANSIENT,
    ("POST", "/warehouse/packing/sessions/{session_id}/presence"): TRANSIENT,
    ("POST", "/warehouse/packing/jobs/{job_id}/pick-list/light"): TRANSIENT,
    ("POST", "/warehouse-leds/highlight"): TRANSIENT,
    ("POST", "/warehouse-leds/locate/{device_id}"): TRANSIENT,
    ("POST", "/warehouse-leds/return/{zone_id}"): TRANSIENT,
    ("POST", "/warehouse-leds/highlight-job/{job_id}"): TRANSIENT,
    ("POST", "/warehouse-leds/clear"): TRANSIENT,
    ("POST", "/warehouse-leds/identify"): TRANSIENT,
}


def _emitting_function_names() -> set[str]:
    """Names of functions that call emit_realtime_event, directly or via other functions."""
    calls: dict[str, set[str]] = {}
    emitting: set[str] = set()
    for path in APP_DIR.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = calls.setdefault(node.name, set())
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = sub.func
                    name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", None)
                    if name == "emit_realtime_event":
                        emitting.add(node.name)
                    elif name:
                        names.add(name)
    changed = True
    while changed:
        changed = False
        for name, called in calls.items():
            if name not in emitting and called & emitting:
                emitting.add(name)
                changed = True
    return emitting


def _write_routes():
    """(method, router-prefix + path, function name) for every non-GET route.

    Read from the route decorators in the source rather than FastAPI's private
    included-router internals.
    """
    for path in sorted(APP_DIR.rglob("*.py")):
        source = path.read_text()
        if "APIRouter(" not in source:
            continue
        tree = ast.parse(source)
        prefixes = {}
        for node in tree.body:
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and getattr(node.value.func, "id", "") == "APIRouter"
            ):
                prefix = next((ast.literal_eval(kw.value) for kw in node.value.keywords if kw.arg == "prefix"), "")
                prefixes[node.targets[0].id] = prefix
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)):
                    continue
                method = dec.func.attr.upper()
                router_name = getattr(dec.func.value, "id", None)
                if method not in {"POST", "PUT", "PATCH", "DELETE"} or router_name not in prefixes:
                    continue
                route_path = ast.literal_eval(dec.args[0]) if dec.args else ""
                yield method, prefixes[router_name] + route_path, node.name


def test_every_write_endpoint_emits_a_realtime_event():
    emitting = _emitting_function_names()
    missing = [
        f"{method} {path} ({func})"
        for method, path, func in _write_routes()
        if func not in emitting and (method, path) not in SKIP
    ]
    assert missing == [], "write endpoints without emit_realtime_event:\n" + "\n".join(missing)


def test_skip_list_has_no_stale_entries():
    routes = {(method, path) for method, path, _ in _write_routes()}
    # Guard against the scan silently finding nothing.
    assert len(routes) > 200
    assert sorted(set(SKIP) - routes) == []


@pytest.fixture()
def captured(realtime_events):
    return realtime_events


@pytest.mark.parametrize(
    ("method", "url", "body", "topic", "entity", "action"),
    [
        ("post", "/api/v1/inventory/categories", {"name": "Realtime cat"}, "inventory.updated", "category", "create"),
        ("post", "/api/v1/vendor-products", {"name": "Realtime vendor item"}, "inventory.updated", "vendor_product", "create"),
        ("post", "/api/v1/custom-fields/definitions", {"entity_type": "product", "key": "rt_key", "label": "RT"}, "custom_fields.updated", "definition", "create"),
        ("put", "/api/v1/settings/location-types", {"options": ["rack", "shelf"]}, "settings.updated", "location_types", "update"),
        ("put", "/api/v1/settings/product-defaults", {}, "settings.updated", "product_defaults", "update"),
    ],
)
def test_writes_emit_the_expected_event(client, captured, method, url, body, topic, entity, action):
    response = getattr(client, method)(url, json=body)
    assert response.status_code < 300, response.text
    assert any(t == topic and p.get("entity") == entity and p.get("action") == action for t, p in captured), captured


def test_failed_write_emits_nothing(client, captured):
    response = client.put("/api/v1/inventory/categories/999999", json={"name": "nope"})
    assert response.status_code == 404
    assert captured == []
