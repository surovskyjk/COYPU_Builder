"""IFC elements through the optional ifcopenshell, imported lazily (T-192, ADR 0022 consequences).

`read_ifc_elements` reads one element by its GUID, or every element of the chosen IFC classes (each class with
its subclasses), as world triangles per element with the element's GUID, class and name. ifcopenshell's
geometry is in metres and z up. Openings and other subtracting features, and elements with no body, are left
out. `join_elements` makes one model of them, one material per element named `<class>:<GUID>`, so the import
can name each element. Without ifcopenshell the reader refuses with `model.ifc_unavailable`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from coypu_io_model import errors
from coypu_io_model.errors import ModelError
from coypu_io_model.gltf import MAX_BUFFER_BYTES
from coypu_io_model.mesh import (
    DEFAULT_RGBA,
    MAX_MATERIALS,
    MAX_TRIANGLES,
    Material,
    ModelMesh,
    Piece,
    assemble,
)
from coypu_kernel.cancel import CancelToken

DEFAULT_CLASSES: Final = ("IfcElement",)
LEFT_OUT: Final = ("IfcFeatureElement",)  # openings and other features that cut or add to an element
SEPARATOR: Final = ":"
GEOMETRY_THREADS: Final = 8  # the most threads ifcopenshell's geometry iterator takes for one read (T-226)


@dataclass(frozen=True, eq=False)
class ElementMesh:
    guid: str
    ifc_class: str
    name: str
    mesh: ModelMesh


def _ifcopenshell() -> tuple[Any, Any]:
    try:
        import ifcopenshell
        import ifcopenshell.geom
    except ImportError:
        raise ModelError(
            errors.IFC_UNAVAILABLE,
            "IFC elements need the optional ifcopenshell, which is not installed",
        ) from None
    return ifcopenshell, ifcopenshell.geom


def _open(path: Path) -> Any:
    ifcopenshell, _geom = _ifcopenshell()
    try:
        size = path.stat().st_size
    except OSError:
        raise ModelError(errors.NOT_FOUND, f"the file '{path.name}' cannot be read", name=path.name) from None
    if size > MAX_BUFFER_BYTES:
        raise ModelError(
            errors.BUFFERS_TOO_LARGE,
            f"'{path.name}' is {size} bytes, more than the cap of {MAX_BUFFER_BYTES}",
            size=size,
            limit=MAX_BUFFER_BYTES,
        )
    try:
        return ifcopenshell.open(str(path))
    except Exception:  # ifcopenshell raises its own and runtime errors for a file it cannot parse
        raise ModelError(
            errors.MALFORMED, f"'{path.name}' is not an IFC file ifcopenshell can read"
        ) from None


def _chosen(model: Any, guid: str | None, classes: Sequence[str]) -> list[Any]:
    if guid is not None:
        try:
            element = model.by_guid(guid)
        except Exception:  # ifcopenshell raises RuntimeError for a GUID the file does not hold
            element = None
        if element is None or not element.is_a("IfcProduct"):
            raise ModelError(errors.IFC_ELEMENT, f"the file has no element '{guid}'", guid=guid[:64])
        return [element]
    found: dict[int, Any] = {}
    for name in classes or DEFAULT_CLASSES:
        try:
            elements = model.by_type(name)
        except Exception:  # an unknown class name for the file's schema
            raise ModelError(
                errors.IFC_ELEMENT, f"'{name}' is not an IFC class of this file's schema", ifc_class=name[:64]
            ) from None
        for element in elements:
            if not any(element.is_a(left) for left in LEFT_OUT):
                found[element.id()] = element
    return [found[key] for key in sorted(found)]


def _shapes(
    geom: Any, settings: Any, model: Any, elements: Sequence[Any], token: CancelToken | None
) -> Iterator[tuple[Any, np.ndarray, np.ndarray]]:
    """Each element with its world vertices and triangles, in the order of `elements`. One element is
    tessellated alone; several go through ifcopenshell's geometry iterator on up to GEOMETRY_THREADS threads,
    which is about four times faster for thousands of elements (T-226). An element with no body, or one
    ifcopenshell cannot tessellate, is left out."""
    bodied = [element for element in elements if getattr(element, "Representation", None) is not None]
    if len(bodied) <= 1:
        for element in bodied:
            if token is not None:
                token.check()
            try:
                shape = geom.create_shape(settings, element)
            except Exception:  # an element ifcopenshell cannot tessellate is left out
                continue
            yield element, _verts(shape), _faces(shape)
        return
    threads = max(1, min(GEOMETRY_THREADS, os.cpu_count() or 1))
    found: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    iterator = geom.iterator(settings, model, threads, include=bodied)
    if iterator.initialize():
        while True:
            if token is not None:
                token.check()
            shape = iterator.get()
            found[int(shape.id)] = (_verts(shape), _faces(shape))
            if not iterator.next():
                break
    for element in bodied:
        meshed = found.pop(element.id(), None)
        if meshed is not None:
            yield element, meshed[0], meshed[1]


def _verts(shape: Any) -> np.ndarray:
    return np.asarray(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)


def _faces(shape: Any) -> np.ndarray:
    return np.asarray(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)


def read_ifc_elements(
    path: Path,
    guid: str | None = None,
    classes: Sequence[str] = DEFAULT_CLASSES,
    token: CancelToken | None = None,
    *,
    max_triangles: int = MAX_TRIANGLES,
    max_element_triangles: int | None = None,
    skipped: list[str] | None = None,
) -> tuple[ElementMesh, ...]:
    """The world triangles of each chosen element, by the file's order. An element with no body geometry is
    left out; none at all is `model.empty`. The elements together hold at most `max_triangles`, else
    `model.too_many_triangles`. An element over `max_element_triangles` is left out, and its GUID appended to
    `skipped` when it is given (T-226)."""
    _ifcopenshell_module, geom = _ifcopenshell()
    model = _open(Path(path))
    settings = geom.settings()
    settings.set("use-world-coords", True)
    meshes: list[ElementMesh] = []
    total = 0
    for element, verts, faces in _shapes(geom, settings, model, _chosen(model, guid, classes), token):
        if len(faces) == 0:
            continue
        if max_element_triangles is not None and len(faces) > max_element_triangles:
            if skipped is not None:
                skipped.append(str(element.GlobalId))
            continue
        total += len(faces)
        if total > max_triangles:
            raise ModelError(
                errors.TOO_MANY_TRIANGLES,
                f"the elements have more than {max_triangles} triangles",
                limit=max_triangles,
            )
        ifc_class = element.is_a()
        material = Material(f"{ifc_class}{SEPARATOR}{element.GlobalId}", DEFAULT_RGBA)
        mesh = assemble([Piece(verts, None, faces, 0)], (material,), 1.0)
        meshes.append(ElementMesh(str(element.GlobalId), ifc_class, str(element.Name or ""), mesh))
    if not meshes:
        raise ModelError(errors.EMPTY, "no chosen element has body geometry")
    return tuple(meshes)


def join_elements(elements: Sequence[ElementMesh]) -> ModelMesh:
    """One model of the elements, one material per element."""
    if len(elements) > MAX_MATERIALS:
        raise ModelError(
            errors.TOO_MANY_MATERIALS,
            f"{len(elements)} elements are more than the cap of {MAX_MATERIALS}",
            count=len(elements),
            limit=MAX_MATERIALS,
        )
    pieces = [
        Piece(element.mesh.positions, element.mesh.normals, element.mesh.indices, slot)
        for slot, element in enumerate(elements)
    ]
    return assemble(pieces, tuple(element.mesh.materials[0] for element in elements), 1.0)


def element_names(materials: Sequence[Material]) -> tuple[tuple[str, str], ...]:
    """The (GUID, class) of each material `join_elements` named."""
    found = []
    for material in materials:
        ifc_class, separator, guid = material.name.partition(SEPARATOR)
        if separator and ifc_class.startswith("Ifc"):
            found.append((guid, ifc_class))
    return tuple(found)
