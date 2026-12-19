"""Context products: the 3D products of another party's IFC model, as context (T-226, ADR 0024 §11).

`ContextFeature` is 2D, so a product carries a payload of its own: its GlobalId as its key, its IFC class, its
name, the names of its spatial containers (outermost first), and its triangles in the project CRS (E, N, H),
float64. Its anchor is the centre of its bounding box in plan, and places it in one tile as a feature's does.

`product_hash` is the content hash a re-import compares (ADR 0009): the class, the name and the vertices
rounded to 1 mm. `CONTEXT_OBJECT_KINDS` are the kinds whose objects the context view shows, picks and hides:
the feature kinds of `coypu_model/context.py` and the models. Pure: numpy only.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_kernel.messages import keyed
from coypu_model.context import CONTEXT_KINDS, HASH_MM
from coypu_model.message_keys import MESSAGES
from coypu_model.sources import SourceKind

CONTEXT_OBJECT_KINDS: Final = CONTEXT_KINDS | {SourceKind.MODELS}
MAX_KEY_CHARS: Final = 64  # a GlobalId has 22; a key of another form is kept up to this
MAX_TEXT_CHARS: Final = 256  # a class, a name or a container name
MAX_CONTAINERS: Final = 16
MAX_PRODUCT_TRIANGLES: Final = 2_000_000  # a product over this is skipped and counted (contract 3)
MAX_SOURCE_TRIANGLES: Final = 20_000_000  # a source over this is refused (contract 3)
# A product over this is imported but not drawn (T-246, contract 3): its flat-shaded mesh, 84 bytes a
# triangle, would not fit one frame of `context.mesh` (15 MiB). `coypu_server/context.py` splits a dense tile
# into parts of whole products, and a test checks that a product of this many triangles fits a part alone.
MAX_DRAWN_TRIANGLES: Final = 180_000


def _text(value: object, field: str) -> None:
    if not isinstance(value, str) or len(value) > MAX_TEXT_CHARS:
        raise keyed(MESSAGES, "context.product_text", field=field, limit=MAX_TEXT_CHARS)


@dataclass(frozen=True, eq=False)
class ContextProduct:
    key: str  # the GlobalId
    ifc_class: str
    name: str
    container: tuple[str, ...]  # the names of its spatial containers, outermost first
    vertices: np.ndarray  # float64 (n, 3): E, N, H in the project CRS
    triangles: np.ndarray  # int32 (m, 3)
    anchor: tuple[float, float]  # E, N of its bounding box's centre

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not 0 < len(self.key) <= MAX_KEY_CHARS:
            raise keyed(MESSAGES, "context.product_key", limit=MAX_KEY_CHARS)
        _text(self.ifc_class, "class")
        _text(self.name, "name")
        container = tuple(self.container)
        if len(container) > MAX_CONTAINERS:
            raise keyed(MESSAGES, "context.product_containers", limit=MAX_CONTAINERS)
        for name in container:
            _text(name, "container")
        object.__setattr__(self, "container", container)
        vertices = np.ascontiguousarray(self.vertices, dtype=np.float64)
        if (
            vertices.ndim != 2
            or vertices.shape[1] != 3
            or len(vertices) == 0
            or not np.isfinite(vertices).all()
        ):
            raise keyed(MESSAGES, "context.product_vertices")
        triangles = np.ascontiguousarray(self.triangles, dtype=np.int32)
        if (
            triangles.ndim != 2
            or triangles.shape[1] != 3
            or (len(triangles) and (int(triangles.min()) < 0 or int(triangles.max()) >= len(vertices)))
        ):
            raise keyed(MESSAGES, "context.product_triangles", count=len(vertices))
        object.__setattr__(self, "vertices", vertices)
        object.__setattr__(self, "triangles", triangles)
        anchor = tuple(self.anchor)
        if len(anchor) != 2 or not all(isinstance(v, float | int) and math.isfinite(v) for v in anchor):
            raise keyed(MESSAGES, "context.product_anchor")
        object.__setattr__(self, "anchor", (float(anchor[0]), float(anchor[1])))

    @property
    def vertex_count(self) -> int:
        return len(self.vertices)

    @property
    def triangle_count(self) -> int:
        return len(self.triangles)


def anchor_of(vertices: np.ndarray) -> tuple[float, float]:
    """The centre of the bounding box of `vertices` in plan: (E, N)."""
    low = vertices[:, :2].min(axis=0)
    high = vertices[:, :2].max(axis=0)
    centre = (low + high) / 2.0
    return float(centre[0]), float(centre[1])


def product_hash(product: ContextProduct) -> str:
    """SHA-256 of the class, the name and the vertices rounded to 1 mm: the `content_hash` a re-import
    compares (contract 1)."""
    digest = hashlib.sha256()

    def field(data: bytes) -> None:
        digest.update(len(data).to_bytes(8, "little"))
        digest.update(data)

    field(product.ifc_class.encode("utf-8"))
    field(product.name.encode("utf-8"))
    field(np.rint(product.vertices * HASH_MM).astype("<i8").tobytes())
    return digest.hexdigest()
