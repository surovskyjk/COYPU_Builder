"""The junction elements of an IFC export (ADR 0024 §3, T-224 A contract 4).

A junction is one `IfcRailwayPart` of type `TURNOUTTRACK` (`part/junction/<id>`) under the railway, holding
one `IfcElementAssembly` (`TURNOUTPANEL`) with the junction's GlobalId. The assembly aggregates one `IfcRail`
per rail line, typed by its role, and one `IfcTrackElement` (`SLEEPER`) of its bearers, whose boxes are mapped
items of one representation map per distinct size (to 1 mm). Paths: `junction/<id>/rail/<index>` and
`junction/<id>/bearers`.

The bodies are in model metres, with no placement: the rail lines and bearers are in the project's frame.
"""

from __future__ import annotations

import uuid
from typing import Any

from coypu_io_ifc import spatial
from coypu_io_ifc.elements_track import (
    Maps,
    body_context,
    face_set,
    identify,
    mapped_boxes,
    product_shape,
    shape,
)
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.mapping import JUNCTION_RAIL_TYPES, USERDEFINED
from coypu_io_ifc.psets import PropertyWriter
from coypu_io_ifc.view import EntityInfo, JunctionPart

JUNCTION_PART_TYPE = "TURNOUTTRACK"
"""The predefined type of a junction's part (ADR 0024 §3)."""


def write_junction(
    skeleton: spatial.Skeleton,
    entity: EntityInfo,
    part: JunctionPart,
    ifc_class: str,
    predefined: str | None,
    base: Any,
    writer: PropertyWriter,
) -> int:
    """The junction's part, assembly, rails and bearers. `base` is the project base point (E0, N0, H0).
    Returns the number of products written.
    """
    if skeleton.railway is None:
        raise refuse("ifc.no_facility", ifc_class="IfcRailwayPart", design_id=entity.id)
    file = skeleton.file
    junction = str(uuid.UUID(entity.id))
    before = len(file.by_type("IfcProduct"))
    junction_part = file.create_entity(
        "IfcRailwayPart",
        GlobalId=skeleton.gid(f"part/junction/{junction}"),
        Name=entity.name,
        CompositionType="ELEMENT",
        UsageType=spatial.USAGE_OF_PART,
        PredefinedType=JUNCTION_PART_TYPE,
    )
    identify(writer, junction_part, entity.id)
    spatial.aggregate(skeleton, skeleton.railway, junction_part)
    assembly = file.create_entity(
        ifc_class,
        GlobalId=global_id(entity.id),
        Name=entity.name,
        PredefinedType=predefined,
    )
    identify(writer, assembly, entity.id)
    spatial.aggregate(skeleton, junction_part, assembly)
    context = body_context(file)
    for index, rail in enumerate(part.rails):
        predefined_rail, object_type = JUNCTION_RAIL_TYPES.get(rail.role, (USERDEFINED, rail.role))
        vertices = rail.mesh.vertices - base
        faces = face_set(file, vertices, rail.mesh.triangles, None)
        element = file.create_entity(
            "IfcRail",
            GlobalId=skeleton.gid(f"junction/{junction}/rail/{index}"),
            Name=f"Rail {rail.role}",
            ObjectType=object_type,
            Representation=product_shape(file, shape(file, context, [faces], "Tessellation")),
            PredefinedType=predefined_rail,
        )
        identify(writer, element, entity.id)
        spatial.aggregate(skeleton, assembly, element)
    if part.bearers:
        maps = Maps()
        items = mapped_boxes(file, context, part.bearers, base, maps)
        bearers = file.create_entity(
            "IfcTrackElement",
            GlobalId=skeleton.gid(f"junction/{junction}/bearers"),
            Name="Bearers",
            Representation=product_shape(file, shape(file, context, items, "MappedRepresentation")),
            PredefinedType="SLEEPER",
        )
        identify(writer, bearers, entity.id)
        spatial.aggregate(skeleton, assembly, bearers)
    return len(file.by_type("IfcProduct")) - before
