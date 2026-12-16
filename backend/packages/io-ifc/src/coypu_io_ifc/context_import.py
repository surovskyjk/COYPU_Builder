"""Another party's IFC model read as context (T-226, ADR 0024 §11): its georeference and its products.

`read_georeference` reads the model context's `IfcMapConversion` and the name of its `IfcProjectedCRS`.
`list_products` gives each element product's GlobalId, class, name, spatial containers (outermost first) and
the origin of its placement in model metres. Its classes are T-192's `DEFAULT_CLASSES` (`IfcElement`) minus
the feature elements (openings and other features that cut or add to an element). Both need the optional
ifcopenshell, imported here when first used, and without it refuse with `ifc.unavailable`.

The georeference is kept in metres: the map conversion's offsets are multiplied by the map unit (its
`MapUnit`, else the project's length unit), and its scales by the map unit over the project's length unit,
since ifcopenshell gives geometry in metres. `place_by_georeference` then maps model metres to map metres:

    E = eastings + scale * (a * x) - scale_y * (b * y)
    N = northings + scale * (b * x) + scale_y * (a * y)
    H = orthogonal_height + scale_z * z

with (a, b) the unit x axis of the map conversion. `scale_y` and `scale_z` are IFC 4.3's, and equal `scale`
when the file gives none. `place_by_insertion` turns model metres counter-clockwise, seen from above, about
the vertical axis through the model origin, then moves them to the insertion point.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from coypu_io_ifc.errors import refuse

MAX_CONTEXT_BYTES: Final = 512 * 1024 * 1024  # an IFC file read as context, at most
MAX_TEXT_CHARS: Final = 256  # a class, name or container name is cut to this
MAX_CONTAINERS: Final = 16  # the spatial containers named per product, innermost kept
MAX_PLACEMENT_DEPTH: Final = 256  # a placement chain deeper than this gives no location
LEFT_OUT: Final = ("IfcFeatureElement",)
PRODUCT_CLASS: Final = "IfcElement"
_EPSG = re.compile(r"^\s*(?:EPSG\s*:\s*|urn:ogc:def:crs:EPSG:[^:]*:)(\d{3,6})\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Georeference:
    """A model's map conversion, in metres (see the module's formula), and the name of its target CRS."""

    eastings: float
    northings: float
    orthogonal_height: float
    x_axis_abscissa: float
    x_axis_ordinate: float
    scale: float
    crs_name: str | None
    scale_y: float | None = None  # IFC 4.3; None = scale
    scale_z: float | None = None  # IFC 4.3; None = scale

    @property
    def declared_crs(self) -> str | None:
        """`EPSG:<code>` when the CRS name is an EPSG code, else None."""
        return epsg_of(self.crs_name)


@dataclass(frozen=True)
class ProductInfo:
    global_id: str
    ifc_class: str
    name: str
    container: tuple[str, ...]  # the names of its spatial containers, outermost first
    location: tuple[float, float, float] | None = None  # its placement's origin, model metres


def epsg_of(name: str | None) -> str | None:
    """`EPSG:<code>` for a CRS name that is an EPSG code (`EPSG:5514`, `urn:ogc:def:crs:EPSG::5514`)."""
    if name is None:
        return None
    found = _EPSG.match(name)
    return None if found is None else f"EPSG:{int(found.group(1))}"


def _ifcopenshell() -> Any:
    try:
        import ifcopenshell
        import ifcopenshell.util.unit
    except ImportError:
        raise refuse("ifc.unavailable") from None
    return ifcopenshell


def available() -> bool:
    """Whether ifcopenshell can be imported."""
    try:
        _ifcopenshell()
    except ValueError:
        return False
    return True


def open_model(path: Path) -> Any:
    """The file opened by ifcopenshell. Refuses a file over MAX_CONTEXT_BYTES and one it cannot read."""
    ifcopenshell = _ifcopenshell()
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        raise refuse("ifc.unreadable", name=path.name) from None
    if size > MAX_CONTEXT_BYTES:
        raise refuse("ifc.file_too_large", name=path.name, size=size, limit=MAX_CONTEXT_BYTES)
    try:
        return ifcopenshell.open(str(path))
    except Exception:  # ifcopenshell raises its own and runtime errors for a file it cannot parse
        raise refuse("ifc.unreadable", name=path.name) from None


def schema_of(model: Any) -> str:
    """The file's schema as it names it, e.g. `IFC4`, `IFC2X3` or `IFC4X3_ADD2`."""
    return str(getattr(model, "schema_identifier", None) or model.schema)


def _text(value: object) -> str:
    return "" if value is None else str(value)[:MAX_TEXT_CHARS]


def _unit_metres(unit: Any) -> float | None:
    """The metres one `unit` is: an SI metre with its prefix, or a conversion-based unit of one."""
    import ifcopenshell.util.unit

    if unit is None:
        return None
    if unit.is_a("IfcSIUnit"):
        if unit.Name != "METRE":
            return None
        return float(ifcopenshell.util.unit.get_prefix_multiplier(unit.Prefix))
    if unit.is_a("IfcConversionBasedUnit"):
        factor = unit.ConversionFactor
        base = _unit_metres(getattr(factor, "UnitComponent", None))
        value = getattr(getattr(factor, "ValueComponent", None), "wrappedValue", None)
        if base is None or not isinstance(value, int | float):
            return None
        return float(value) * base
    return None


def georeference_of(model: Any) -> Georeference | None:
    """The first map conversion of a model context of the file, or None (an IFC 2X3 file has none)."""
    _ifcopenshell()
    import ifcopenshell.util.unit

    for context in model.by_type("IfcGeometricRepresentationContext"):
        if context.is_a("IfcGeometricRepresentationSubContext"):
            continue
        for operation in getattr(context, "HasCoordinateOperation", None) or ():
            if not operation.is_a("IfcMapConversion"):
                continue
            project_unit = float(ifcopenshell.util.unit.calculate_unit_scale(model))
            target = operation.TargetCRS
            map_unit = _unit_metres(getattr(target, "MapUnit", None)) or project_unit
            ratio = map_unit / project_unit
            scale = 1.0 if operation.Scale is None else float(operation.Scale)
            scale_y = getattr(operation, "ScaleY", None)
            scale_z = getattr(operation, "ScaleZ", None)
            return Georeference(
                eastings=map_unit * float(operation.Eastings),
                northings=map_unit * float(operation.Northings),
                orthogonal_height=map_unit * float(operation.OrthogonalHeight),
                x_axis_abscissa=1.0 if operation.XAxisAbscissa is None else float(operation.XAxisAbscissa),
                x_axis_ordinate=0.0 if operation.XAxisOrdinate is None else float(operation.XAxisOrdinate),
                scale=scale * ratio,
                crs_name=None if target is None or target.Name is None else _text(target.Name),
                scale_y=None if scale_y is None else float(scale_y) * ratio,
                scale_z=None if scale_z is None else float(scale_z) * ratio,
            )
    return None


def read_georeference(path: Path) -> Georeference | None:
    """The model context's map conversion of the IFC file at `path` (contract 2), or None."""
    return georeference_of(open_model(path))


Frame = tuple[tuple[float, ...] | None, tuple[float, float, float]]
"""A placement's rotation (nine numbers, row by row; None for none) and its origin, in model units."""


def _unit(vector: Sequence[float]) -> tuple[float, float, float] | None:
    x, y, z = (float(value) for value in (*vector, 0.0, 0.0)[:3])
    length = math.sqrt(x * x + y * y + z * z)
    if not (math.isfinite(length) and length > 0.0):
        return None
    return x / length, y / length, z / length


def _cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _axis_frame(axis: Any) -> Frame | None:
    """The frame of an `IfcAxis2Placement3D` or `IfcAxis2Placement2D` (ifcopenshell's raw instance, read by
    position): its location, then (3D) its axis and its reference direction, or (2D) its reference direction.
    None when it has another form (a location that is not a Cartesian point, an axis of no length)."""
    if axis is None:
        return None
    three = axis.is_a("IfcAxis2Placement3D")
    if not three and not axis.is_a("IfcAxis2Placement2D"):
        return None
    location = axis.get_argument(0)
    if location is None or not location.is_a("IfcCartesianPoint"):
        return None
    origin = tuple(float(value) for value in (*location.get_argument(0), 0.0, 0.0)[:3])
    z_dir = axis.get_argument(1) if three else None
    x_dir = axis.get_argument(2) if three else axis.get_argument(1)
    if z_dir is None and x_dir is None:
        return None, origin  # type: ignore[return-value]
    z = (0.0, 0.0, 1.0) if z_dir is None else _unit(z_dir.get_argument(0))
    x = (1.0, 0.0, 0.0) if x_dir is None else _unit(x_dir.get_argument(0))
    if z is None or x is None:
        return None
    y = _unit(_cross(z, x))
    if y is None:
        return None
    x = _cross(y, z)
    rotation = (x[0], y[0], z[0], x[1], y[1], z[1], x[2], y[2], z[2])
    return rotation, origin  # type: ignore[return-value]


def _compose(parent: Frame, local: Frame) -> Frame:
    rotation, origin = parent
    child_rotation, child_origin = local
    if rotation is None:
        moved = tuple(origin[i] + child_origin[i] for i in range(3))
        return child_rotation, moved  # type: ignore[return-value]
    r = rotation
    moved = tuple(
        origin[i]
        + r[3 * i] * child_origin[0]
        + r[3 * i + 1] * child_origin[1]
        + r[3 * i + 2] * child_origin[2]
        for i in range(3)
    )
    if child_rotation is None:
        return rotation, moved  # type: ignore[return-value]
    c = child_rotation
    combined = tuple(sum(r[3 * i + k] * c[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))
    return combined, moved  # type: ignore[return-value]


def _placement_origin(placement: Any, memo: dict[int, Frame | None]) -> Frame | None:
    """The frame of an `IfcLocalPlacement` chain, in model units, memoised by placement id. A chain of another
    placement kind, one deeper than MAX_PLACEMENT_DEPTH, or one with a part of another form gives None. It
    reads ifcopenshell's raw instances (`wrapped_data`) by position, which is about ten times faster than its
    Python wrappers by name: 20 000 placements take 0.2 s, not 2 s (T-226's inspection budget)."""
    chain: list[Any] = []
    current = placement
    while current is not None and current.id() not in memo:
        if len(chain) >= MAX_PLACEMENT_DEPTH or not current.is_a("IfcLocalPlacement"):
            for item in (*chain, current):
                memo[item.id()] = None
            return None
        chain.append(current)
        current = current.get_argument(0)  # PlacementRelTo
    parent = None if current is None else memo[current.id()]
    broken = current is not None and parent is None
    for item in reversed(chain):
        local = None if broken else _axis_frame(item.get_argument(1))  # RelativePlacement
        if local is None:
            broken = True
            memo[item.id()] = None
            continue
        parent = local if parent is None else _compose(parent, local)
        memo[item.id()] = parent
    return memo[placement.id()]


def _spatial_chain(structure: Any, memo: dict[int, tuple[str, ...]]) -> tuple[str, ...]:
    """The names of `structure` and its spatial parents, outermost first, memoised by structure id."""
    names: list[str] = []
    seen: list[Any] = []
    current = structure
    while current is not None and current.id() not in memo and len(seen) < MAX_CONTAINERS:
        if not current.is_a("IfcSpatialStructureElement"):
            break
        seen.append(current)
        names.append(_text(current.Name))
        parent = None
        for relation in getattr(current, "Decomposes", None) or ():
            parent = relation.RelatingObject
            break
        current = parent
    outer = memo.get(current.id(), ()) if current is not None else ()
    result = (*outer, *reversed(names))[-MAX_CONTAINERS:]
    for index, item in enumerate(seen):
        memo[item.id()] = result[: len(result) - index] if index else result
    return result


def _container_of(element: Any) -> Any | None:
    """The spatial structure that contains `element`, or that contains the element it is a part of."""
    current = element
    for _ in range(MAX_CONTAINERS):
        for relation in getattr(current, "ContainedInStructure", None) or ():
            return relation.RelatingStructure
        parent = None
        for relation in getattr(current, "Decomposes", None) or ():
            parent = relation.RelatingObject
            break
        if parent is None or not parent.is_a("IfcElement"):
            return None
        current = parent
    return None


def products_of(model: Any, *, details: bool = True) -> tuple[ProductInfo, ...]:
    """Each element product of an opened file, in the file's order (contract 2). Without `details` the names
    and containers are left empty, which an inspection that only counts and places the products skips."""
    _ifcopenshell()
    import ifcopenshell.util.unit

    unit = float(ifcopenshell.util.unit.calculate_unit_scale(model))
    placements: dict[int, Frame | None] = {}
    chains: dict[int, tuple[str, ...]] = {}
    left_out = {element.id() for name in LEFT_OUT for element in model.by_type(name)}
    found = {
        element.id(): element for element in model.by_type(PRODUCT_CLASS) if element.id() not in left_out
    }
    infos: list[ProductInfo] = []
    for key in sorted(found):
        element = found[key]
        raw = element.wrapped_data
        container: tuple[str, ...] = ()
        if details:
            structure = _container_of(element)
            container = () if structure is None else _spatial_chain(structure, chains)
        location = None
        placement = raw.get_argument(5)  # ObjectPlacement, by position in every schema's IfcProduct
        if placement is not None:
            frame = _placement_origin(placement, placements)
            if frame is not None and all(math.isfinite(value) for value in frame[1]):
                x, y, z = (value * unit for value in frame[1])
                location = (x, y, z)
        infos.append(
            ProductInfo(
                global_id=_text(raw.get_argument(0)),  # GlobalId
                ifc_class=_text(raw.is_a()),
                name=_text(raw.get_argument(2)) if details else "",  # Name
                container=container,
                location=location,
            )
        )
    return tuple(infos)


def list_products(path: Path) -> tuple[ProductInfo, ...]:
    """Each element product's GlobalId, class, name and containers in the IFC file at `path` (contract 2)."""
    return products_of(open_model(path))


def _axis(georeference: Georeference) -> tuple[float, float]:
    a, b = georeference.x_axis_abscissa, georeference.x_axis_ordinate
    length = math.hypot(a, b)
    if not (math.isfinite(length) and length > 0.0):
        return 1.0, 0.0
    return a / length, b / length


def place_by_georeference(points: np.ndarray, georeference: Georeference) -> np.ndarray:
    """Model metres (n, 3) to map metres (E, N, H) by the map conversion (the module's formula)."""
    xyz = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    a, b = _axis(georeference)
    sx = georeference.scale
    sy = sx if georeference.scale_y is None else georeference.scale_y
    sz = sx if georeference.scale_z is None else georeference.scale_z
    x, y, z = xyz[:, 0] * sx, xyz[:, 1] * sy, xyz[:, 2] * sz
    return np.column_stack(
        [
            georeference.eastings + a * x - b * y,
            georeference.northings + b * x + a * y,
            georeference.orthogonal_height + z,
        ]
    )


def place_by_insertion(points: np.ndarray, insertion: Sequence[float], rotation_deg: float) -> np.ndarray:
    """Model metres (n, 3) turned by `rotation_deg` counter-clockwise, seen from above, about the vertical
    axis through the model origin, then moved to `insertion` (E, N, H)."""
    xyz = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    angle = math.radians(float(rotation_deg))
    cos, sin = math.cos(angle), math.sin(angle)
    return np.column_stack(
        [
            float(insertion[0]) + cos * xyz[:, 0] - sin * xyz[:, 1],
            float(insertion[1]) + sin * xyz[:, 0] + cos * xyz[:, 1],
            float(insertion[2]) + xyz[:, 2],
        ]
    )
