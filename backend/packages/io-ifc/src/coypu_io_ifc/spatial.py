"""The spatial skeleton of an IFC export (ADR 0024 §2 and §3, T-222 contract 3).

The skeleton is the project and its units, one 3D model context with its body and axis subcontexts, the
georeferencing (an `IfcProjectedCRS` and an `IfcMapConversion` whose origin is the base point), one site, one
facility per mode family the variant uses, and one track or carriageway part per design. Every object's
GlobalId is a path (`guid.global_id_for_path`), so it is stable across exports. The caller passes ifcopenshell
in, after importing it."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import global_id_for_path
from coypu_io_ifc.view import ProjectInfo

SCHEMA: Final = "IFC4X3_ADD2"
RAILWAY_MODES: Final = frozenset({"heavy_rail", "light_rail_tram"})
"""The modes an `IfcRailway` facility holds (ADR 0024 §3)."""
ROAD_MODES: Final = frozenset({"road_service", "trolleybus"})
"""The modes an `IfcRoad` facility holds (ADR 0024 §3)."""
USAGE_OF_PART: Final = "LONGITUDINAL"
"""The usage of a track or carriageway part: it runs along its alignment (`IfcFacilityUsageEnum`)."""
SI_UNITS: Final = (
    ("LENGTHUNIT", None, "METRE"),
    ("AREAUNIT", None, "SQUARE_METRE"),
    ("VOLUMEUNIT", None, "CUBIC_METRE"),
    ("MASSUNIT", "KILO", "GRAM"),
    ("PLANEANGLEUNIT", None, "RADIAN"),
    ("TIMEUNIT", None, "SECOND"),
)
"""The SI units of the project: metre, square metre, cubic metre, kilogram, radian and second."""


@dataclass
class Skeleton:
    """The objects of the spatial structure, and the designs' parts by their path."""

    file: Any
    project_id: str
    project: Any
    site: Any
    model: Any
    units: Any
    railway: Any | None = None
    road: Any | None = None
    parts: dict[str, Any] = field(default_factory=dict)

    def gid(self, path: str) -> str:
        return global_id_for_path(self.project_id, path)


def new_file(ifcopenshell: Any, application: str, time_text: str, file_name: str) -> Any:
    """An empty IFC 4.3 file whose header names the application and the time it was written."""
    file = ifcopenshell.file(schema=SCHEMA)
    name = file.header.file_name
    name.name = file_name
    name.time_stamp = time_text
    name.originating_system = application
    name.preprocessor_version = application
    return file


def unit_assignment(file: Any) -> tuple[Any, Any]:
    """The unit assignment of the project, and its metre (the length unit the CRS uses)."""
    units = [
        file.create_entity("IfcSIUnit", UnitType=kind, Prefix=prefix, Name=name)
        for kind, prefix, name in SI_UNITS
    ]
    return file.create_entity("IfcUnitAssignment", Units=units), units[0]


def _point(file: Any, x: float, y: float, z: float) -> Any:
    return file.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y), float(z)))


def model_contexts(file: Any) -> tuple[Any, ...]:
    """The 3D model context, then its body and axis subcontexts (ADR 0024 §2)."""
    origin = file.create_entity("IfcAxis2Placement3D", Location=_point(file, 0.0, 0.0, 0.0))
    model = file.create_entity(
        "IfcGeometricRepresentationContext",
        ContextType="Model",
        CoordinateSpaceDimension=3,
        Precision=1e-5,
        WorldCoordinateSystem=origin,
    )
    subs = tuple(
        file.create_entity(
            "IfcGeometricRepresentationSubContext",
            ContextIdentifier=identifier,
            ContextType="Model",
            ParentContext=model,
            TargetView="MODEL_VIEW",
        )
        for identifier in ("Body", "Axis")
    )
    return (model, *subs)


def georeference(file: Any, project: ProjectInfo, model: Any, metre: Any) -> None:
    """The projected CRS and the map conversion from the model context to it (ADR 0024 §2).

    The origin is the base point, with no rotation and a scale of 1. A project with no base point takes the
    origin 0, 0, 0."""
    base = project.base_point or (0.0, 0.0, 0.0)
    crs = file.create_entity(
        "IfcProjectedCRS",
        Name=project.crs_code,
        VerticalDatum=project.height_system,
        MapUnit=metre,
    )
    file.create_entity(
        "IfcMapConversion",
        SourceCRS=model,
        TargetCRS=crs,
        Eastings=float(base[0]),
        Northings=float(base[1]),
        OrthogonalHeight=float(base[2]),
        XAxisAbscissa=1.0,
        XAxisOrdinate=0.0,
        Scale=1.0,
    )


def aggregate(skeleton: Skeleton, relating: Any, related: Any) -> None:
    """One `IfcRelAggregates` of `related` under `relating`, with the path `rel/aggregates/<related>`.

    An object is aggregated once, so the relation's GlobalId is unique.
    """
    skeleton.file.create_entity(
        "IfcRelAggregates",
        GlobalId=skeleton.gid(f"rel/aggregates/{related.GlobalId}"),
        RelatingObject=relating,
        RelatedObjects=[related],
    )


def build(file: Any, project: ProjectInfo, modes: Iterable[str]) -> Skeleton:
    """The skeleton of `project` for a variant whose designs use `modes`.

    It holds the project, the site and one facility per mode family the variant uses. A facility that no
    design uses is not written."""
    units_entity, metre = unit_assignment(file)
    contexts = model_contexts(file)
    project_id = str(uuid.UUID(project.id))
    ifc_project = file.create_entity(
        "IfcProject",
        GlobalId=global_id_for_path(project_id, "project"),
        Name=project.name,
        UnitsInContext=units_entity,
        RepresentationContexts=list(contexts),
    )
    georeference(file, project, contexts[0], metre)
    site = file.create_entity(
        "IfcSite",
        GlobalId=global_id_for_path(project_id, "site"),
        Name=project.name,
        CompositionType="ELEMENT",
    )
    skeleton = Skeleton(file, project_id, ifc_project, site, contexts[0], units_entity)
    aggregate(skeleton, ifc_project, site)
    used = set(modes)
    if used & RAILWAY_MODES:
        skeleton.railway = _facility(skeleton, "IfcRailway", "facility/railway", "Railway")
    if used & ROAD_MODES:
        skeleton.road = _facility(skeleton, "IfcRoad", "facility/road", "Road")
    return skeleton


def _facility(skeleton: Skeleton, ifc_class: str, path: str, name: str) -> Any:
    facility = skeleton.file.create_entity(
        ifc_class, GlobalId=skeleton.gid(path), Name=name, CompositionType="ELEMENT"
    )
    aggregate(skeleton, skeleton.site, facility)
    return facility


def add_part(
    skeleton: Skeleton, design_id: str, ifc_class: str, predefined_type: str | None, name: str
) -> Any:
    """The part of one design, aggregated under its facility, with the path `part/track/<design id>`.

    The id is parsed, so the dashed and the hex text of one id give one path.
    """
    facility = skeleton.road if ifc_class == "IfcRoadPart" else skeleton.railway
    if facility is None:
        raise refuse("ifc.no_facility", ifc_class=ifc_class, design_id=design_id)
    path = f"part/track/{uuid.UUID(design_id)}"
    part = skeleton.file.create_entity(
        ifc_class,
        GlobalId=skeleton.gid(path),
        Name=name,
        CompositionType="ELEMENT",
        UsageType=USAGE_OF_PART,
        PredefinedType=predefined_type,
    )
    aggregate(skeleton, facility, part)
    skeleton.parts[path] = part
    return part
