"""Changes that would break other systems that use the API.

docs/API_REFERENCE.md promises that a part of the API stays the same for all versions with the same
first number. ``stable_api.json`` holds what that part looks like. After a change that adds
something, record it with:

    UPDATE_STABLE_API=1 pytest tests/test_stable_api.py

A change that breaks something needs a yes from a maintainer first. See "Changing the API" in
AGENTS.md.
"""

import json
import os
import re
from pathlib import Path

import pytest

from app.main import app

SNAPSHOT = Path(__file__).with_name("stable_api.json")
API_REFERENCE = Path(__file__).parents[2] / "docs" / "API_REFERENCE.md"
API = "/api/v1"
METHODS = ("get", "post", "put", "patch", "delete")


def _types(schema: dict, spec: dict, inside: tuple = ()) -> dict:
    """The fields in a schema as ``{"a.b[]": {"types": [...], "required": bool}}``."""
    fields: dict = {}

    def visit(node: dict, path: str, required: bool, inside: tuple) -> None:
        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[-1]
            if name in inside:
                return
            visit(spec["components"]["schemas"][name], path, required, (*inside, name))
            return
        for part in ("anyOf", "oneOf", "allOf"):
            for option in node.get(part, []):
                visit(option, path, required, inside)
        if path and not any(part in node for part in ("anyOf", "oneOf", "allOf")):
            entry = fields.setdefault(path, {"types": [], "required": required})
            kind = node.get("format") or node.get("type") or "any"
            if kind not in entry["types"]:
                entry["types"] = sorted([*entry["types"], kind])
        for name, child in node.get("properties", {}).items():
            visit(child, f"{path}.{name}" if path else name, name in node.get("required", []), inside)
        if isinstance(node.get("items"), dict):
            visit(node["items"], f"{path}[]", True, inside)

    visit(schema, "", True, inside)
    return fields


def _content(part: dict, spec: dict) -> dict:
    fields: dict = {}
    for content in part.get("content", {}).values():
        fields.update(_types(content.get("schema", {}), spec))
    return fields


def _describe(operation: dict, spec: dict) -> dict:
    answers = {code: body for code, body in operation["responses"].items() if code.startswith("2")}
    return {
        "parameters": {
            f"{parameter['in']}:{parameter['name']}": {
                "types": _types({"properties": {"x": parameter["schema"]}}, spec)["x"]["types"],
                "required": parameter.get("required", False),
            }
            for parameter in operation.get("parameters", [])
        },
        "request": _content(operation.get("requestBody", {}), spec),
        "answer": {code: _content(body, spec) for code, body in answers.items()},
    }


def _current(paths: list[str]) -> dict:
    spec = app.openapi()
    return {
        f"{method.upper()} {path}": _describe(spec["paths"][path][method], spec)
        for path in sorted(paths)
        for method in METHODS
        if method in spec["paths"].get(path, {})
    }


def breaking_changes(before: dict, after: dict) -> list[str]:
    problems = []
    for name, old in before.items():
        new = after.get(name)
        if new is None:
            problems.append(f"{name}: removed")
            continue
        for part, label in (("parameters", "parameter"), ("request", "field in the request")):
            for key, value in old[part].items():
                if key not in new[part]:
                    problems.append(f"{name}: {label} {key} is gone")
                elif not set(value["types"]) <= set(new[part][key]["types"]):
                    problems.append(f"{name}: {label} {key} no longer accepts the same types")
            for key, value in new[part].items():
                # A required field inside something new and optional is fine.
                parent = key[:-2] if key.endswith("[]") else key.rpartition(".")[0]
                known = not parent or parent in old[part]
                if value["required"] and known and not old[part].get(key, {}).get("required"):
                    problems.append(f"{name}: {label} {key} is now required")
        for code, fields in old["answer"].items():
            if code not in new["answer"]:
                problems.append(f"{name}: no longer answers {code}")
                continue
            for key, value in fields.items():
                found = new["answer"][code].get(key)
                if found is None:
                    problems.append(f"{name}: field {key} is gone from the answer")
                elif not set(found["types"]) <= set(value["types"]):
                    problems.append(f"{name}: field {key} in the answer can have another type")
                elif value["required"] and not found["required"]:
                    problems.append(f"{name}: field {key} can be missing from the answer")
    return problems


def _promised_paths() -> list[str]:
    """The paths in the table under "What is stable"."""
    text = API_REFERENCE.read_text(encoding="utf-8")
    table = text.split("## What is stable", 1)[1].split("Stable means", 1)[0]
    existing = [path for path in app.openapi()["paths"] if path.startswith(API)]
    paths = set()
    for promised in re.findall(r"`(/[^`]+)`", "\n".join(re.findall(r"^\| .*", table, re.M)[1:])):
        full = API + promised
        found = [p for p in existing if (p.startswith(full[:-1]) if full.endswith("*") else p == full)]
        assert found, f"docs/API_REFERENCE.md promises {promised}, but it doesn't exist"
        paths.update(found)
    return sorted(paths)


def _is_field(value) -> bool:
    return isinstance(value, dict) and set(value) == {"types", "required"} and isinstance(value["types"], list)


def _pack(value):
    """One line per field in the file, such as ``"required integer|null"``."""
    if _is_field(value):
        return ("required " if value["required"] else "") + "|".join(value["types"])
    return {key: _pack(child) for key, child in value.items()}


def _unpack(value):
    if isinstance(value, str):
        types = value.removeprefix("required ")
        return {"types": types.split("|"), "required": types != value}
    return {key: _unpack(child) for key, child in value.items()}


def _snapshot() -> dict:
    return _unpack(json.loads(SNAPSHOT.read_text(encoding="utf-8")))


def test_the_stable_api_is_not_broken():
    before = _snapshot()
    after = _current([name.split(" ", 1)[1] for name in before])
    problems = breaking_changes(before, after)
    if os.environ.get("UPDATE_STABLE_API") == "breaking":
        return
    assert not problems, (
        "This breaks systems that use the stable API. Keep the old way working, or ask a maintainer "
        "and follow 'Changing the API' in AGENTS.md:\n" + "\n".join(problems)
    )


@pytest.mark.skipif(not API_REFERENCE.exists(), reason="the docs are not in the Docker image")
def test_the_stable_api_is_recorded():
    current = _current(_promised_paths())
    if os.environ.get("UPDATE_STABLE_API"):
        if os.environ["UPDATE_STABLE_API"] != "breaking":
            assert not breaking_changes(_snapshot() if SNAPSHOT.exists() else {}, current)
        SNAPSHOT.write_text(json.dumps(_pack(current), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    assert current == _snapshot(), (
        "The stable API or the table in docs/API_REFERENCE.md has changed. If nothing breaks, record "
        "it with: UPDATE_STABLE_API=1 pytest tests/test_stable_api.py"
    )


FIELD = {"types": ["string"], "required": True}
OPTIONAL = {"types": ["string"], "required": False}


@pytest.mark.parametrize(
    ("change", "breaks"),
    [
        (lambda api: api.clear(), True),
        (lambda api: api["GET /x"]["answer"]["200"].pop("name"), True),
        (lambda api: api["GET /x"]["answer"]["200"].update(name={"types": ["null", "string"], "required": True}), True),
        (lambda api: api["GET /x"]["answer"]["200"].update(extra=FIELD), False),
        (lambda api: api["GET /x"]["request"].update(note=FIELD), True),
        (lambda api: api["GET /x"]["request"].update(extra=FIELD), True),
        (lambda api: api["GET /x"]["request"].update(extra=OPTIONAL), False),
        (lambda api: api["GET /x"]["request"].update({"extra": OPTIONAL, "extra.part": FIELD}), False),
        (lambda api: api["GET /x"]["request"].update({"tags": OPTIONAL, "tags[]": FIELD}), False),
        (lambda api: api["GET /x"]["request"].update({"tags": OPTIONAL, "tags[]": FIELD, "tags[].id": FIELD}), False),
        (lambda api: api["GET /x"]["request"].pop("note"), True),
        (lambda api: api["GET /x"]["parameters"].pop("query:limit"), True),
        (lambda api: api["GET /x"]["parameters"].update({"query:site": OPTIONAL}), False),
        (lambda api: api.update({"POST /x": {}}), False),
    ],
)
def test_what_counts_as_breaking(change, breaks):
    before = {
        "GET /x": {
            "parameters": {"query:limit": {"types": ["integer"], "required": False}},
            "request": {"note": OPTIONAL},
            "answer": {"200": {"name": FIELD}},
        }
    }
    after = json.loads(json.dumps(before))
    change(after)
    assert bool(breaking_changes(before, after)) is breaks
