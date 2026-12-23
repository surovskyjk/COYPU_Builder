"""The track elements of an IFC export (ADR 0024 §3, §5, §6; T-224 A contracts 1 to 3).

Each piece of a track (`TrackPiece`) is one local placement at its start point on the alignment, in model
metres. Its rails, courses and earthworks are one product each, with a tessellated body
(`IfcTriangulatedFaceSet`) whose vertices are float64 relative to the start point. Its sleepers are one
`IfcTrackElement` (`SLEEPER`): one representation map of a box, placed once per sleeper by an `IfcMappedItem`.

Every product is contained in its track's part (`IfcRelContainedInSpatialStructure`), exactly once. The
GlobalIds are paths of the design and the piece (`rail/<design>/<piece>/<side>`, and so on), so they are
stable across exports.

This module also holds the geometry helpers the junction writer uses: the placements, the face sets, the boxes
and their maps.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_io_ifc import spatial
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.mapping import course_type
from coypu_io_ifc.psets import COYPU_IDENTITY, PropertyWriter
from coypu_io_ifc.view import BoxPose, EntityInfo, TrackPiece, WorldMesh

RAIL_SIDES: Final = (("rail_left", "left"), ("rail_right", "right"))
"""The rail surfaces of a piece, by their IFC path word: `left` and `right`."""
EARTHWORK_KINDS: Final = (
    ("cut", "IfcEarthworksCut", "CUT"),
    ("fill", "IfcEarthworksFill", "EMBANKMENT"),
    ("topsoil", "IfcEarthworksCut", "TOPSOILREMOVAL"),
)
"""The earthwork bodies of a piece: the kind's path word, its class and its predefined type (ADR 0024 §3)."""
VOIDING_KINDS: Final = ("cut", "topsoil")
"""The earthwork kinds that remove material from the ground: each voids the existing ground (its host)."""
GROUND_PATH: Final = "ground/existing"
"""The path of the existing ground, the host of the cuts (one element per export)."""
_BOX_CORNERS: Final = np.array(
    [[-1, -1, -1], [1, -1, -1], [-1, 1, -1], [1, 1, -1], [-1, -1, 1], [1, -1, 1], [-1, 1, 1], [1, 1, 1]],
    dtype=np.float64,
)
"""The eight corners of a unit box, by index: bit 0 is +x (the width), bit 1 +y (the length), bit 2 +z (the
height)."""
_BOX_QUADS: Final = ((0, 4, 6, 2), (1, 3, 7, 5), (0, 1, 5, 4), (2, 6, 7, 3), (0, 2, 3, 1), (4, 5, 7, 6))
"""The six faces of the box, each a quad whose corners run counter-clockwise seen from outside."""
MM: Final = 0.001
"""One millimetre (m): the size a box map is keyed by, to 1 mm (T-224 A contract 4)."""


@dataclass
class Maps:
    """The representation maps of one export, by key: one per distinct box size."""

    by_size: dict[tuple[int, int, int], Any] = field(default_factory=dict)


def body_context(file: Any) -> Any:
    """The `Body` subcontext of the model (ADR 0024 §2)."""
    for context in file.by_type("IfcGeometricRepresentationSubContext"):
        if context.ContextIdentifier == "Body":
            return context
    raise refuse("ifc.no_body_context")


def point(file: Any, xyz: Sequence[float]) -> Any:
    return file.create_entity("IfcCartesianPoint", Coordinates=tuple(map(float, xyz)))


def direction(file: Any, xyz: Sequence[float]) -> Any:
    return file.create_entity("IfcDirection", DirectionRatios=tuple(map(float, xyz)))


def placement(file: Any, location: Sequence[float]) -> Any:
    """A local placement at `location` (model metres), with no placement it is relative to: the model's
    origin."""
    axis = file.create_entity("IfcAxis2Placement3D", Location=point(file, location))
    return file.create_entity("IfcLocalPlacement", RelativePlacement=axis)


def face_set(file: Any, vertices: np.ndarray, triangles: np.ndarray, closed: bool | None) -> Any:
    """A tessellated body: `vertices` (n, 3) float64 in the element's frame, `triangles` (m, 3) 0-based. IFC
    indices are 1-based.

    The points are one `IfcCartesianPointList3D` and the indices one list, each set from its array in one call
    to the entity's own setter (T-247 contract 2). `create_entity` would walk the nested lists value by value
    in Python to look for entities in them; the file it writes is the same.
    """
    coords = file.create_entity("IfcCartesianPointList3D")
    data = coords.wrapped_data
    data.setArgumentAsAggregateOfAggregateOfDouble(
        data.get_argument_index("CoordList"), np.asarray(vertices, dtype=np.float64).tolist()
    )
    faces = file.create_entity("IfcTriangulatedFaceSet", Coordinates=coords, Closed=closed)
    data = faces.wrapped_data
    data.setArgumentAsAggregateOfAggregateOfInt(
        data.get_argument_index("CoordIndex"), (np.asarray(triangles, dtype=np.int64) + 1).tolist()
    )
    return faces


def shape(file: Any, context: Any, items: Sequence[Any], kind: str) -> Any:
    return file.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType=kind,
        Items=list(items),
    )


def product_shape(file: Any, representation: Any) -> Any:
    return file.create_entity("IfcProductDefinitionShape", Representations=[representation])


def box_mesh(half: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    """A box centred at the origin with half sizes `half` (m): its vertices (8, 3) and its 12 triangles
    (counter- clockwise from outside).
    """
    vertices = _BOX_CORNERS * np.asarray(half, dtype=np.float64)[None, :]
    triangles = []
    for a, b, c, d in _BOX_QUADS:
        triangles.append((a, b, c))
        triangles.append((a, c, d))
    return vertices, np.array(triangles, dtype=np.int64)


def box_map(file: Any, context: Any, size: tuple[int, int, int], maps: Maps) -> Any:
    """The representation map of a box of `size` (the three sides in micrometres of a millimetre, rounded to 1
    mm). One per distinct size, shared by every mapped item of that size.
    """
    if size in maps.by_size:
        return maps.by_size[size]
    half = [v * MM / 2.0 for v in size]
    vertices, triangles = box_mesh(half)
    faces = face_set(file, vertices, triangles, True)
    rep = shape(file, context, [faces], "Tessellation")
    origin = file.create_entity("IfcAxis2Placement3D", Location=point(file, (0.0, 0.0, 0.0)))
    mapped = file.create_entity("IfcRepresentationMap", MappingOrigin=origin, MappedRepresentation=rep)
    maps.by_size[size] = mapped
    return mapped


def box_size(pose: BoxPose) -> tuple[int, int, int]:
    """The width, length and height of a box, in whole millimetres (T-224 A contract 4: maps to 1 mm)."""
    return (
        int(round(pose.width_m / MM)),
        int(round(pose.length_m / MM)),
        int(round(pose.height_m / MM)),
    )


def mapped_boxes(
    file: Any, context: Any, poses: Sequence[BoxPose], frame: np.ndarray, maps: Maps
) -> tuple[Any, ...]:
    """One `IfcMappedItem` per box pose, each on the representation map of its size. `frame` is the origin of
    the element's placement in model metres; a pose's origin (model metres) is taken relative to it.
    """
    items = []
    for pose in poses:
        rep_map = box_map(file, context, box_size(pose), maps)
        target = file.create_entity(
            "IfcCartesianTransformationOperator3D",
            Axis1=direction(file, pose.along),
            Axis2=direction(file, pose.across),
            LocalOrigin=point(file, np.asarray(pose.origin, dtype=np.float64) - frame),
            Scale=1.0,
            Axis3=direction(file, pose.up),
        )
        items.append(file.create_entity("IfcMappedItem", MappingSource=rep_map, MappingTarget=target))
    return tuple(items)


def contain(skeleton: spatial.Skeleton, part: Any, products: Sequence[Any]) -> None:
    """One `IfcRelContainedInSpatialStructure` of `products` in `part`, with the path
    `rel/contains/<product>`. A product is contained once, in one container.
    """
    for product in products:
        skeleton.file.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=skeleton.gid(f"rel/contains/{product.GlobalId}"),
            RelatingStructure=part,
            RelatedElements=[product],
        )


def identify(writer: PropertyWriter, product: Any, entity_id: str) -> None:
    """The `COYPU_Identity` set of an element product: the id of the entity it was made from (ADR 0024 §8).

    T-225 reads it to assign each element to its stage task.
    """
    writer.add_set(product, product.GlobalId, COYPU_IDENTITY, {"EntityId": entity_id})


def _model(world: np.ndarray, base: np.ndarray) -> np.ndarray:
    return np.asarray(world, dtype=np.float64) - base


def _body(
    file: Any, context: Any, mesh: WorldMesh, start: np.ndarray, base: np.ndarray, closed: bool | None
) -> Any:
    local = _model(mesh.vertices, base) - start
    faces = face_set(file, local, mesh.triangles, closed)
    return product_shape(file, shape(file, context, [faces], "Tessellation"))


def _piece_products(
    skeleton: spatial.Skeleton,
    part: Any,
    entity: EntityInfo,
    piece: TrackPiece,
    base: np.ndarray,
    context: Any,
    maps: Maps,
    sleepers: bool,
    writer: PropertyWriter,
    ground: Ground | None,
) -> None:
    file = skeleton.file
    design = uuid.UUID(entity.id)
    start_model = _model(piece.start, base)
    place = placement(file, start_model)
    made: list[Any] = []
    rails = dict(piece.rails)
    for surface, side in RAIL_SIDES:
        mesh = rails.get(surface)
        if mesh is None:
            continue
        rail = file.create_entity(
            "IfcRail",
            GlobalId=skeleton.gid(f"rail/{design}/{piece.key}/{side}"),
            Name=f"Rail {side}",
            ObjectType=piece.rail_type,
            ObjectPlacement=place,
            Representation=_body(file, context, mesh, start_model, base, None),
            PredefinedType="RAIL",
        )
        made.append(rail)
    for code, mesh in piece.courses:
        if mesh.triangles.size == 0:
            continue
        predefined, object_type = course_type(code)
        course = file.create_entity(
            "IfcCourse",
            GlobalId=skeleton.gid(f"course/{design}/{code}/{piece.key}"),
            Name=f"Course {code}",
            ObjectType=object_type,
            ObjectPlacement=place,
            Representation=_body(file, context, mesh, start_model, base, True),
            PredefinedType=predefined,
        )
        made.append(course)
    earth = dict(piece.earthworks)
    for kind, ifc_class, predefined in EARTHWORK_KINDS:
        mesh = earth.get(kind)
        if mesh is None or mesh.triangles.size == 0:
            continue
        body = file.create_entity(
            ifc_class,
            GlobalId=skeleton.gid(f"earthworks/{design}/{kind}/{piece.key}"),
            Name=f"Earthworks {kind}",
            ObjectPlacement=place,
            Representation=_body(file, context, mesh, start_model, base, True),
            PredefinedType=predefined,
        )
        if kind in VOIDING_KINDS:
            _void(skeleton, ground, body)
        made.append(body)
    if sleepers and piece.sleepers:
        items = mapped_boxes(file, context, piece.sleepers, start_model + base, maps)
        rep = shape(file, context, items, "MappedRepresentation")
        track_element = file.create_entity(
            "IfcTrackElement",
            GlobalId=skeleton.gid(f"sleepers/{design}/{piece.key}"),
            Name="Sleepers",
            ObjectType=piece.sleeper_type,
            ObjectPlacement=place,
            Representation=product_shape(file, rep),
            PredefinedType="SLEEPER",
        )
        made.append(track_element)
    for product in made:
        identify(writer, product, entity.id)
    contain(skeleton, part, made)


class Ground:
    """The existing ground: one bodiless `IfcGeographicElement` (TERRAIN), contained in the site, which every
    cut and topsoil body voids. It is written when the first such body needs it, so an export with no cut has
    none. Its GlobalId is its path's; it is not an entity of the view.
    """

    def __init__(self, skeleton: spatial.Skeleton) -> None:
        self._skeleton = skeleton
        self._host: Any | None = None

    def host(self) -> Any:
        if self._host is None:
            file = self._skeleton.file
            self._host = file.create_entity(
                "IfcGeographicElement",
                GlobalId=self._skeleton.gid(GROUND_PATH),
                Name="Existing ground",
                PredefinedType="TERRAIN",
            )
            file.create_entity(
                "IfcRelContainedInSpatialStructure",
                GlobalId=self._skeleton.gid(f"rel/contains/{GROUND_PATH}"),
                RelatingStructure=self._skeleton.site,
                RelatedElements=[self._host],
            )
        return self._host


def _void(skeleton: spatial.Skeleton, ground: Ground | None, body: Any) -> None:
    """The relation by which `body` removes material from the existing ground."""
    if ground is None:
        raise refuse("ifc.no_ground_host", product=body.GlobalId)
    skeleton.file.create_entity(
        "IfcRelVoidsElement",
        GlobalId=skeleton.gid(f"rel/voids/{body.GlobalId}"),
        RelatingBuildingElement=ground.host(),
        RelatedOpeningElement=body,
    )


def write_track(
    skeleton: spatial.Skeleton,
    entity: EntityInfo,
    part: Any,
    pieces: Iterable[TrackPiece],
    base: np.ndarray,
    sleepers: bool,
    writer: PropertyWriter,
    ground: Ground | None = None,
) -> int:
    """The elements of one track design: its pieces' rails, courses, earthworks and sleepers, contained in
    `part`; each cut and topsoil body voids `ground`. Returns how many products it wrote.
    """
    context = body_context(skeleton.file)
    maps = Maps()
    before = len(skeleton.file.by_type("IfcProduct"))
    for piece in pieces:
        _piece_products(skeleton, part, entity, piece, base, context, maps, sleepers, writer, ground)
    return len(skeleton.file.by_type("IfcProduct")) - before
