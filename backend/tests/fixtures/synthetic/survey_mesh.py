"""A made-up photogrammetric mesh for the tests and the demonstration project (T-319): a strip of ground with
a house on it, two pictures, and writers of `.obj` and `.glb`. Coordinates are local: x east, y north, z up,
from the mesh's own corner. Nothing here is taken from a real survey."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Survey:
    """`parts` are (triangles, picture) over the same vertices; `uvs` count from the picture's top left."""

    vertices: np.ndarray  # f8 (n, 3)
    uvs: np.ndarray  # f8 (n, 2)
    parts: tuple[tuple[np.ndarray, str], ...]
    pictures: dict[str, bytes]

    @property
    def triangles(self) -> int:
        return sum(len(part) for part, _picture in self.parts)


def heights(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Rolling ground with a house of 12 by 8 m, 7 m high, every 40 m."""
    ground = 1.5 * np.sin(x / 9.0) * np.cos(y / 13.0) + 0.4 * np.sin(x * 1.7) * np.sin(y * 1.3) * 0.2
    house = (np.abs(x % 40.0 - 20.0) < 6.0) & (np.abs(y % 40.0 - 20.0) < 4.0)
    return ground + 7.0 * house


def colour_at(u: np.ndarray, v: np.ndarray, picture: int) -> np.ndarray:
    """What the picture shows at (u, v): red grows to the right and green downward, blue names the picture."""
    blue = np.full(np.broadcast(u, v).shape, 40.0 + 170.0 * picture)
    return np.stack(
        [20 + 215 * np.broadcast_to(u, blue.shape), 20 + 215 * np.broadcast_to(v, blue.shape), blue], -1
    )


def picture(number: int, side: int = 512, form: str = "JPEG") -> bytes:
    import io

    from PIL import Image

    at = (np.arange(side) + 0.5) / side
    pixels = np.rint(colour_at(at[None, :], at[:, None], number)).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, form, **({"quality": 95} if form == "JPEG" else {}))
    return out.getvalue()


def survey(cells: int = 317, length: float = 100.0, side: int = 512) -> Survey:
    """A square of `cells` by `cells`, two triangles each: 317 gives 200 978. The west half shows the first
    picture, the east half the second."""
    at = np.linspace(0.0, length, cells + 1)
    x, y = np.meshgrid(at, at)
    vertices = np.column_stack([x.ravel(), y.ravel(), heights(x, y).ravel()])
    half = (cells // 2) * length / cells
    u = np.where(x <= half, x / half, (x - half) / (length - half))
    # the line both halves share belongs to the first picture's right edge; the second needs its own vertices
    seam = np.flatnonzero(np.isclose(x.ravel(), half))
    uvs = np.column_stack([0.02 + 0.96 * u.ravel(), 0.02 + 0.96 * (1.0 - y.ravel() / length)])
    own = np.arange(len(vertices))
    twin = own.copy()
    twin[seam] = len(vertices) + np.arange(len(seam))
    vertices = np.concatenate([vertices, vertices[seam]])
    uvs = np.concatenate([uvs, np.column_stack([np.full(len(seam), 0.02), uvs[seam, 1]])])
    row, column = np.meshgrid(np.arange(cells), np.arange(cells), indexing="ij")
    a = (row * (cells + 1) + column).ravel()
    quads = np.column_stack([a, a + 1, a + cells + 2, a + cells + 1])
    triangles = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    west = column.ravel() < cells // 2
    west = np.concatenate([west, west])
    return Survey(
        vertices,
        uvs,
        ((triangles[west], "west.jpg"), (twin[triangles[~west]], "east.jpg")),
        {"west.jpg": picture(0, side), "east.jpg": picture(1, side)},
    )


def _rows(form: str, rows: np.ndarray) -> str:
    return "".join([form] * len(rows)) % tuple(rows.reshape(-1).tolist())


def write_obj(path: Path, mesh: Survey, offset=(0.0, 0.0, 0.0)) -> Path:
    """The mesh as `path` with its library and its pictures beside it, its vertices moved by `offset`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    library = path.with_suffix(".mtl")
    text = [f"mtllib {library.name}\n"]
    text.append(_rows("v %.4f %.4f %.4f\n", mesh.vertices + np.asarray(offset)))
    text.append(_rows("vt %.6f %.6f\n", np.column_stack([mesh.uvs[:, 0], 1.0 - mesh.uvs[:, 1]])))
    materials = []
    for number, (triangles, name) in enumerate(mesh.parts):
        materials.append(f"newmtl m{number}\nKd 1.0 1.0 1.0\nmap_Kd {name}\n")
        text.append(f"usemtl m{number}\n")
        text.append(_rows("f %d/%d %d/%d %d/%d\n", np.repeat(triangles + 1, 2, axis=1)))
    path.write_bytes("".join(text).encode("ascii"))
    library.write_bytes("".join(materials).encode("ascii"))
    for name, data in mesh.pictures.items():
        path.with_name(name).write_bytes(data)
    return path


def glb_bytes(document: dict, binary: bytes) -> bytes:
    text = json.dumps(document).encode("utf-8")
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    body = (
        struct.pack("<II", len(text), 0x4E4F534A)
        + text
        + struct.pack("<II", len(binary), 0x004E4942)
        + binary
    )
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def glb_parts(mesh: Survey, offset=(0.0, 0.0, 0.0)) -> tuple[dict, bytes]:
    """The document and the binary part of the mesh, Y up as glTF has it. `offset` is the node's translation,
    which is float64 text, so a map's coordinates keep their millimetres."""
    x, y, z = mesh.vertices.T
    positions = np.column_stack([x, z, -y]).astype("<f4")
    blocks = [positions.tobytes(), mesh.uvs.astype("<f4").tobytes()]
    accessors = [
        {"bufferView": 0, "componentType": 5126, "count": len(positions), "type": "VEC3",
         "min": positions.min(axis=0).tolist(), "max": positions.max(axis=0).tolist()},
        {"bufferView": 1, "componentType": 5126, "count": len(positions), "type": "VEC2"},
    ]  # fmt: skip
    primitives, images = [], []
    for number, (triangles, name) in enumerate(mesh.parts):
        blocks.append(triangles.astype("<u4").tobytes())
        accessors.append(
            {"bufferView": len(blocks) - 1, "componentType": 5125, "count": triangles.size, "type": "SCALAR"}
        )
        primitives.append(
            {
                "attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                "indices": len(accessors) - 1,
                "material": number,
            }
        )
        data = mesh.pictures[name]
        images.append({"mimeType": "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png", "data": data})
    for image in images:
        blocks.append(image.pop("data"))
        image["bufferView"] = len(blocks) - 1
    views, binary = [], b""
    for block in blocks:
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(block)})
        binary += block + b"\0" * (-len(block) % 4)
    east, north, up = (float(value) for value in offset)
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "translation": [east, up, -north]}],
        "meshes": [{"primitives": primitives}],
        "materials": [
            {"pbrMetallicRoughness": {"baseColorTexture": {"index": n}}} for n in range(len(images))
        ],
        "textures": [{"source": n} for n in range(len(images))],
        "images": images,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    return document, binary


def write_glb(path: Path, mesh: Survey, offset=(0.0, 0.0, 0.0)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(glb_bytes(*glb_parts(mesh, offset)))
    return path


WRITERS = {"obj": write_obj, "glb": write_glb}
