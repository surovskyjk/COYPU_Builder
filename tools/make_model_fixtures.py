"""Write the synthetic model fixtures of T-192 under backend/tests/fixtures/models/.

Every fixture is generated here from a known construction, none is downloaded, and the tests rebuild their
reference triangles from the same construction with their own arithmetic:

- `box.gltf` and `box.glb`: a 1 m cube centred on the origin, 8 vertices, 12 triangles, u16 indices and one
  material, its buffer a data URI in the glTF and the binary chunk in the GLB;
- `hierarchy.gltf`: the cube on a root node moved 10 m along x, on a child moved 2 m along y, turned 90° about
  z and scaled 2 along x (translation, rotation and scale), and on a grandchild moved 1 m along x by a matrix;
- `sparse.gltf`: a flat 1 m square whose positions accessor lifts vertex 2 to z = 1 through a sparse accessor;
- `strip.gltf`: five vertices drawn as a triangle strip of three triangles, all facing +z;
- `fan.gltf`: a centre and five rim vertices drawn as a triangle fan of four triangles, all facing +z;
- `quad.obj` and `quad.mtl`: a 1 m cube of six quads written with negative indices, a pentagon, and two
  materials with their `Kd` colours;
- `y_up.obj`: a box 1 m wide, 4 m tall along y and 1 m deep, the y-up model.

Standard library only. Output is LF and byte-stable, so a second run changes nothing.
Usage: python tools/make_model_fixtures.py [--out DIR]
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import struct
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend" / "tests" / "fixtures" / "models"

CUBE = [(x, y, z) for z in (-0.5, 0.5) for y in (-0.5, 0.5) for x in (-0.5, 0.5)]
"""Vertex i has x from bit 0, y from bit 1 and z from bit 2 of i (0: −0.5, 1: +0.5)."""
CUBE_FACES = [
    (0, 2, 3, 1),  # z = −0.5, seen from below
    (4, 5, 7, 6),  # z = +0.5
    (0, 1, 5, 4),  # y = −0.5
    (2, 6, 7, 3),  # y = +0.5
    (0, 4, 6, 2),  # x = −0.5
    (1, 3, 7, 5),  # x = +0.5
]
"""Each face counter-clockwise seen from outside."""
CUBE_TRIANGLES = [tri for a, b, c, d in CUBE_FACES for tri in ((a, b, c), (a, c, d))]
BOX_RGBA = [0.8, 0.2, 0.1, 1.0]


def _floats(values) -> bytes:
    return struct.pack(f"<{len(values)}f", *values)


def _pad4(data: bytes, fill: bytes = b"\0") -> bytes:
    return data + fill * ((-len(data)) % 4)


def _data_uri(data: bytes) -> str:
    return "data:application/octet-stream;base64," + base64.b64encode(data).decode("ascii")


def _json_bytes(document: dict) -> bytes:
    return (json.dumps(document, indent=2) + "\n").encode("utf-8")


def _box_parts() -> tuple[bytes, list, list]:
    positions = _floats([c for vertex in CUBE for c in vertex])
    indices = struct.pack(f"<{3 * len(CUBE_TRIANGLES)}H", *[i for tri in CUBE_TRIANGLES for i in tri])
    buffer = positions + indices
    views = [
        {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
        {"buffer": 0, "byteOffset": len(positions), "byteLength": len(indices), "target": 34963},
    ]
    accessors = [
        {
            "bufferView": 0,
            "componentType": 5126,
            "count": len(CUBE),
            "type": "VEC3",
            "min": [-0.5, -0.5, -0.5],
            "max": [0.5, 0.5, 0.5],
        },
        {"bufferView": 1, "componentType": 5123, "count": 3 * len(CUBE_TRIANGLES), "type": "SCALAR"},
    ]
    return buffer, views, accessors


def _document(buffer: bytes, views: list, accessors: list, nodes: list, mesh: dict, uri: str | None) -> dict:
    entry: dict = {"byteLength": len(buffer)}
    if uri is not None:
        entry["uri"] = uri
    return {
        "asset": {"version": "2.0", "generator": "COYPU Builder make_model_fixtures"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": [mesh],
        "materials": [{"name": "paint", "pbrMetallicRoughness": {"baseColorFactor": BOX_RGBA}}],
        "buffers": [entry],
        "bufferViews": views,
        "accessors": accessors,
    }


BOX_MESH = {"name": "box", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}


def glb(document: dict, binary: bytes) -> bytes:
    text = _pad4(json.dumps(document, separators=(",", ":")).encode("utf-8"), b" ")
    body = _pad4(binary)
    chunks = (
        struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(body), 0x004E4942) + body
    )
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks


def box_files() -> dict[str, bytes]:
    buffer, views, accessors = _box_parts()
    nodes = [{"name": "box", "mesh": 0}]
    embedded = _document(buffer, views, accessors, nodes, BOX_MESH, _data_uri(buffer))
    binary = _document(buffer, views, accessors, nodes, BOX_MESH, None)
    return {"box.gltf": _json_bytes(embedded), "box.glb": glb(binary, buffer)}


def hierarchy_file() -> bytes:
    buffer, views, accessors = _box_parts()
    half = math.sqrt(0.5)
    nodes = [
        {"name": "base", "mesh": 0, "translation": [10.0, 0.0, 0.0], "children": [1]},
        {
            "name": "arm",
            "mesh": 0,
            "translation": [0.0, 2.0, 0.0],
            "rotation": [0.0, 0.0, half, half],
            "scale": [2.0, 1.0, 1.0],
            "children": [2],
        },
        {
            "name": "tip",
            "mesh": 0,
            "matrix": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, 0.0, 1.0],
        },
    ]
    return _json_bytes(_document(buffer, views, accessors, nodes, BOX_MESH, _data_uri(buffer)))


def sparse_file() -> bytes:
    square = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)]
    positions = _floats([c for vertex in square for c in vertex])
    indices = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
    sparse_index = _pad4(struct.pack("<B", 2))
    sparse_value = _floats([1.0, 1.0, 1.0])
    buffer = positions + indices + sparse_index + sparse_value
    offsets = [0, len(positions), len(positions) + len(indices), len(positions) + len(indices) + 4]
    views = [
        {"buffer": 0, "byteOffset": offsets[0], "byteLength": len(positions)},
        {"buffer": 0, "byteOffset": offsets[1], "byteLength": len(indices)},
        {"buffer": 0, "byteOffset": offsets[2], "byteLength": 1},
        {"buffer": 0, "byteOffset": offsets[3], "byteLength": len(sparse_value)},
    ]
    accessors = [
        {
            "bufferView": 0,
            "componentType": 5126,
            "count": 4,
            "type": "VEC3",
            "sparse": {
                "count": 1,
                "indices": {"bufferView": 2, "componentType": 5121},
                "values": {"bufferView": 3},
            },
        },
        {"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"},
    ]
    mesh = {"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}
    nodes = [{"name": "square", "mesh": 0}]
    return _json_bytes(_document(buffer, views, accessors, nodes, mesh, _data_uri(buffer)))


STRIP = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 1.0, 0.0), (0.0, 2.0, 0.0)]
FAN = [(0.0, 0.0, 0.0)] + [
    (math.cos(math.radians(a)), math.sin(math.radians(a)), 0.0) for a in (0.0, 60.0, 120.0, 180.0, 240.0)
]


def _unindexed(vertices: list, mode: int) -> bytes:
    positions = _floats([c for vertex in vertices for c in vertex])
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions)}]
    accessors = [{"bufferView": 0, "componentType": 5126, "count": len(vertices), "type": "VEC3"}]
    mesh = {"primitives": [{"attributes": {"POSITION": 0}, "mode": mode}]}
    nodes = [{"name": "drawn", "mesh": 0}]
    return _json_bytes(_document(positions, views, accessors, nodes, mesh, _data_uri(positions)))


def _vertex(x: float, y: float, z: float) -> str:
    return f"v {x:g} {y:g} {z:g}"


def quad_files() -> dict[str, bytes]:
    lines = ["# A 1 m cube of six quads written with negative indices, and a pentagon", "mtllib quad.mtl"]
    lines.append("usemtl red")
    for face in CUBE_FACES:
        lines.extend(_vertex(*CUBE[i]) for i in face)
        lines.append("f -4 -3 -2 -1")
    lines.append("usemtl blue")
    pentagon = [(3.0 + math.cos(math.radians(72 * k)), math.sin(math.radians(72 * k)), 0.0) for k in range(5)]
    lines.extend(f"v {x:.9f} {y:.9f} {z:.9f}" for x, y, z in pentagon)
    lines.append("f -5 -4 -3 -2 -1")
    mtl = ["newmtl red", "Kd 1 0 0", "", "newmtl blue", "Kd 0 0 1", "d 0.5"]
    return {
        "quad.obj": ("\n".join(lines) + "\n").encode("utf-8"),
        "quad.mtl": ("\n".join(mtl) + "\n").encode("utf-8"),
    }


def y_up_file() -> bytes:
    lines = ["# A box 1 m wide, 4 m tall along y and 1 m deep: a y-up model"]
    corners = [(x, y, z) for z in (-0.5, 0.5) for y in (0.0, 4.0) for x in (-0.5, 0.5)]
    lines.extend(_vertex(*corner) for corner in corners)
    lines.extend("f " + " ".join(str(i + 1) for i in face) for face in CUBE_FACES)
    return ("\n".join(lines) + "\n").encode("utf-8")


def build() -> dict[str, bytes]:
    files = {**box_files(), **quad_files()}
    files["hierarchy.gltf"] = hierarchy_file()
    files["sparse.gltf"] = sparse_file()
    files["strip.gltf"] = _unindexed(STRIP, 5)
    files["fan.gltf"] = _unindexed(FAN, 6)
    files["y_up.obj"] = y_up_file()
    return dict(sorted(files.items()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic model fixtures of T-192.")
    parser.add_argument("--out", type=Path, default=OUT, help="the folder to write (default: the fixtures)")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in build().items():
        (args.out / name).write_bytes(data)
        print(f"wrote {name} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
