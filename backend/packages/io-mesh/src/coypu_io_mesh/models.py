"""The context mesh of IFC model products (T-226, ADR 0024 §11): each product's triangles, flat shaded.

A product is placed by its import and keeps its own heights: it is not draped. Each triangle gets its own
three vertices and the triangle's normal, so the edges of a box stay sharp. The surfaces are one per class
family (`FAMILIES`), each drawn with one material key (`ifc_wall`, `ifc_slab`, ...), and every product begins
an object on each of them, so the ranges of every surface name the products in the same order; a product's
range is empty on the surfaces of the other families. A product is counted as skipped when it has no triangle
left or a vertex that is not finite.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

import numpy as np

from coypu_io_mesh.context_mesh import (
    ContextMesh,
    DrapedFeature,
    MeshContext,
    SurfaceAccumulator,
    check_deadline,
    register_builder,
)
from coypu_model.context_models import ContextProduct
from coypu_model.sources import SourceKind

# Each family's surface name and material key, in the order the surfaces are served. The last is the rest.
FAMILIES: Final = (
    ("walls", "ifc_wall"),
    ("slabs", "ifc_slab"),
    ("columns", "ifc_column"),
    ("railings", "ifc_railing"),
    ("geographic", "ifc_geographic"),
    ("others", "ifc_other"),
)
OTHERS: Final = len(FAMILIES) - 1
# The IFC classes of each family but the last, the standard-case subclasses of IFC 2X3 and 4 included.
FAMILY_CLASSES: Final = (
    frozenset({"IfcWall", "IfcWallStandardCase", "IfcWallElementedCase", "IfcCurtainWall"}),
    frozenset({"IfcSlab", "IfcSlabStandardCase", "IfcSlabElementedCase", "IfcRoof"}),
    frozenset({"IfcColumn", "IfcColumnStandardCase", "IfcBeam", "IfcBeamStandardCase"}),
    frozenset({"IfcRailing", "IfcMember", "IfcMemberStandardCase"}),
    frozenset({"IfcGeographicElement"}),
)
_FAMILY_OF: Final = {name: index for index, names in enumerate(FAMILY_CLASSES) for name in names}


def family_of(ifc_class: str) -> int:
    """The index into FAMILIES of an IFC class; OTHERS for a class of no family."""
    return _FAMILY_OF.get(ifc_class, OTHERS)


def flat_triangles(product: ContextProduct) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """The product's triangles with their own vertices, in project coordinates: (3m, 3) positions, (3m, 3)
    unit normals and (m, 3) local indices, each triangle clockwise seen from outside (Godot's front face).
    The product's triangles are counter-clockwise from outside; a triangle of no area is dropped. None when
    nothing is left."""
    corners = product.vertices[product.triangles]  # (m, 3, 3)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normals, axis=1)
    kept = length > 1e-12
    if not kept.any():
        return None
    corners = corners[kept][:, [0, 2, 1]]
    unit = normals[kept] / length[kept, None]
    count = len(corners)
    xyz = corners.reshape(-1, 3)
    vertex_normals = np.repeat(unit, 3, axis=0)
    local = np.arange(3 * count, dtype=np.int64).reshape(-1, 3)
    return xyz, vertex_normals, local


def summary_of(item: DrapedFeature, product: ContextProduct) -> dict[str, Any]:
    return {
        "id": item.id,
        "source_id": item.source_id,
        "global_id": product.key,
        "ifc_class": product.ifc_class,
        "name": product.name,
        "container": list(product.container),
    }


def build_models(draped: Sequence[DrapedFeature], context: MeshContext) -> ContextMesh:
    """The products among `draped`, one object each, in the order given, on one surface per class family.
    Past the context's deadline the bake stops with MeshBakeTimeout."""
    surfaces = [SurfaceAccumulator() for _family in FAMILIES]
    objects: list[dict[str, Any]] = []
    skipped = 0
    for item in draped:
        check_deadline(context)
        product = item.feature
        if not isinstance(product, ContextProduct) or not np.isfinite(product.vertices).all():
            skipped += 1
            continue
        flat = flat_triangles(product)
        if flat is None:
            skipped += 1
            continue
        for surface in surfaces:
            surface.begin_object()
        surfaces[family_of(product.ifc_class)].add(*flat)
        objects.append(summary_of(item, product))
    check_deadline(context)
    origin = np.asarray(context.origin, dtype=np.float64)
    built = tuple(
        surface.build(name, material, context.base, origin)
        for surface, (name, material) in zip(surfaces, FAMILIES, strict=True)
    )
    return ContextMesh(surfaces=built, instances=(), objects=tuple(objects), skipped=skipped)


register_builder(SourceKind.MODELS, build_models)
