"""Checks an uploaded 3D model (a .glb file) before it is stored.

Phones draw many of these at once, so there are limits on size, triangles and picture size, and the
file has to be self-contained: anything it would fetch from elsewhere is refused.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass

MAX_BYTES = 5 * 1024 * 1024
MAX_TRIANGLES = 50_000
MAX_PICTURE_SIDE = 2048
_MAX_VALUES = 4 * MAX_TRIANGLES  # entries in one accessor: more than this many triangles could use

_MAGIC = b"glTF"
_CHUNK_JSON = 0x4E4F534A
_CHUNK_BIN = 0x004E4942
# Extensions the 3D view can read without extra decoders. Others are fine when a file only *uses*
# them, not when it *requires* them; Draco fails in the browser either way.
_READABLE_REQUIRED = {"KHR_mesh_quantization", "KHR_texture_transform", "KHR_lights_punctual"}
_READABLE_PREFIX = "KHR_materials_"
_TRIANGLES, _STRIP, _FAN = 4, 5, 6


class ModelProblem(ValueError):
    """Why a file cannot be used. ``code`` is what the app translates."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ModelInfo:
    triangles: int


def _invalid(message: str = "The file is not a valid GLB (glTF 2.0) model") -> ModelProblem:
    return ModelProblem("invalid", message)


def _chunks(payload: bytes) -> tuple[dict, bytes]:
    if len(payload) < 20 or payload[:4] != _MAGIC:
        raise _invalid()
    version, length = struct.unpack_from("<II", payload, 4)
    if version != 2 or length > len(payload):
        raise _invalid()
    document: dict | None = None
    binary = b""
    offset = 12
    while offset + 8 <= length:
        size, kind = struct.unpack_from("<II", payload, offset)
        body = payload[offset + 8 : offset + 8 + size]
        if len(body) != size:
            raise _invalid()
        if kind == _CHUNK_JSON and document is None:
            document = json.loads(body.decode("utf-8"))
        elif kind == _CHUNK_BIN and not binary:
            binary = body
        offset += 8 + size
    if not isinstance(document, dict):
        raise _invalid()
    return document, binary


def _check_self_contained(document: dict) -> None:
    for entry in [*document.get("buffers", []), *document.get("images", [])]:
        uri = entry.get("uri")
        if uri is not None and not str(uri).startswith("data:"):
            raise ModelProblem("external", "The model refers to other files. Export it as one .glb with everything embedded")


def _check_extensions(document: dict) -> None:
    for name in document.get("extensionsRequired", []):
        if name not in _READABLE_REQUIRED and not str(name).startswith(_READABLE_PREFIX):
            raise ModelProblem("extension", f"The model needs {name}, which is not supported. Export it without compression")
    if "KHR_draco_mesh_compression" in document.get("extensionsUsed", []):
        raise ModelProblem("extension", "The model uses Draco compression, which is not supported. Export it without compression")


def _check_accessors(document: dict) -> None:
    # The browser reserves memory for what an accessor claims to hold, whatever the file really has.
    for accessor in document.get("accessors", []):
        if not 0 <= int(accessor["count"]) <= _MAX_VALUES:
            raise ModelProblem("triangles", f"The model is too detailed; the limit is {MAX_TRIANGLES} triangles")


def _primitive_triangles(document: dict, primitive: dict) -> int:
    accessors = document.get("accessors", [])
    index = primitive.get("indices", primitive["attributes"]["POSITION"])
    count = int(accessors[index]["count"])
    mode = primitive.get("mode", _TRIANGLES)
    if mode == _TRIANGLES:
        return count // 3
    return max(count - 2, 0) if mode in (_STRIP, _FAN) else 0


def _count_triangles(document: dict) -> int:
    """Triangles as drawn: a mesh used by several nodes counts for each of them."""
    nodes = document.get("nodes", [])
    scenes = document.get("scenes", [])
    if not scenes:
        raise ModelProblem("empty", "The model has nothing to draw")
    per_mesh = [
        sum(_primitive_triangles(document, primitive) for primitive in mesh.get("primitives", []))
        for mesh in document.get("meshes", [])
    ]
    queue = list(scenes[document.get("scene", 0)].get("nodes", []))
    seen: set[int] = set()
    total = 0
    while queue:
        index = queue.pop()
        if index in seen:  # nodes form a tree; a loop would never end in the browser
            raise _invalid()
        seen.add(index)
        node = nodes[index]
        if "skin" in node:  # its shape depends on a skeleton, which instances in the 3D view do not have
            raise ModelProblem("skeleton", "The model has a skeleton. Apply its pose and export it without the armature")
        if "mesh" in node:
            total += per_mesh[node["mesh"]]
        queue.extend(node.get("children", []))
    return total


def _picture_size(data: bytes) -> tuple[int, int] | None:
    """Width and height of a PNG or JPEG, read from its header."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack_from(">II", data, 16)
    if data[:2] != b"\xff\xd8":
        return None
    offset = 2
    while offset + 9 <= len(data):
        if data[offset] != 0xFF:
            return None
        marker = data[offset + 1]
        if marker == 0xFF:  # padding
            offset += 1
            continue
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack_from(">HH", data, offset + 5)
            return width, height
        offset += 2 + struct.unpack_from(">H", data, offset + 2)[0]
    return None


def _check_pictures(document: dict, binary: bytes) -> None:
    views = document.get("bufferViews", [])
    for image in document.get("images", []):
        if "bufferView" not in image:
            raise ModelProblem("external", "The model's pictures have to be embedded in the .glb file")
        view = views[image["bufferView"]]
        start = int(view.get("byteOffset", 0))
        size = _picture_size(binary[start : start + int(view["byteLength"])])
        if size is None:
            raise ModelProblem("picture", "The model's pictures have to be PNG or JPEG")
        if max(size) > MAX_PICTURE_SIDE:
            raise ModelProblem("picture_large", f"The model has a picture larger than {MAX_PICTURE_SIDE} pixels")


def inspect_model(payload: bytes) -> ModelInfo:
    """Raises ModelProblem when the file cannot be used, otherwise says what is in it."""
    if len(payload) > MAX_BYTES:
        raise ModelProblem("large", f"The model is larger than {MAX_BYTES // (1024 * 1024)} MB")
    try:
        document, binary = _chunks(payload)
        if not str(document["asset"]["version"]).startswith("2"):
            raise _invalid()
        _check_self_contained(document)
        _check_extensions(document)
        _check_pictures(document, binary)
        _check_accessors(document)
        triangles = _count_triangles(document)
    except ModelProblem:
        raise
    except (LookupError, TypeError, ValueError, OverflowError, AttributeError, RecursionError, struct.error) as exc:
        raise _invalid() from exc
    if triangles <= 0:
        raise ModelProblem("empty", "The model has nothing to draw")
    if triangles > MAX_TRIANGLES:
        raise ModelProblem("triangles", f"The model has {triangles} triangles; the limit is {MAX_TRIANGLES}")
    return ModelInfo(triangles=triangles)
