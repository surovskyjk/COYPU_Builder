"""The placed objects of an IFC export (ADR 0024 §3, §5, §6; T-224 B contract 5).

An object takes the GlobalId of its `guid` (ADR 0024 §4), so an array slot that keeps its GUID keeps its
GlobalId, and its effective class: the override, then its item's declared class. An object that places an
assembly is an `IfcElementAssembly` that aggregates its flattened parts, each a product of its own item's
class with the path `part/<object id>/<part key>`.

**Containers.** An object a platform rule generated goes in its platform's part (`part/platform/<generator
id>`, an `IfcRailwayPart`, `USERDEFINED`, `PLATFORM`). Any other track-anchored object goes in its track's
`TRACK` part when its class is a track element's (`mapping.TRACK_ELEMENT_CLASSES`), else in the track's
lineside part (`part/lineside/<design id>`, `LINESIDE`; `ROADSIDE` for a road design). A world-anchored
object, or one whose track is not in the file, goes in the site.

**Placement.** A track-anchored object has an `IfcLinearPlacement` on its track's 3D alignment curve: an
`IfcAxis2PlacementLinear` whose location is an `IfcPointByDistanceExpression` (the distance along the
alignment from its start, and the lateral, vertical and longitudinal offsets in the track frame there) and
whose Axis and RefDirection are the object's z and x axes in the world frame (the placement has no
`PlacementRelTo`), as ifcopenshell 0.8 evaluates them (T-251, docs/data-contracts/ifc-mapping.md), with its
world pose as the `CartesianPosition`. A world-anchored object has an `IfcLocalPlacement` relative to the
site. An assembly's part is placed relative to its assembly by its transform in the assembly's frame.

**Geometry.** The parts that place the same item with the same parameters share one `IfcRepresentationMap`
(keyed by the placement cache's mesh key), placed by one `IfcMappedItem` each. A platform section the app
draws swept along its track has a body of its own instead, in its object's frame.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_io_ifc import mapping, spatial
from coypu_io_ifc.elements_track import (
    body_context,
    direction,
    face_set,
    identify,
    point,
    product_shape,
    shape,
)
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.psets import PropertyWriter
from coypu_io_ifc.view import EntityInfo, ItemMesh, ObjectPart

ASSEMBLY_ROLE: Final = "assembly"
PROXY: Final = "IfcBuildingElementProxy"
"""The class of an assembly's part whose item names none."""
OBJECT_KIND: Final = "object"


def lineside_path(design_id: str) -> str:
    """The path of a track's lineside part."""
    return f"part/lineside/{uuid.UUID(design_id)}"


def platform_path(generator_id: str) -> str:
    """The path of a platform's part: the platform rule generator's id."""
    return f"part/platform/{uuid.UUID(generator_id)}"


def assembly_part_path(object_id: str, part_key: str) -> str:
    """The path of one flattened part of an assembly instance."""
    return f"part/{uuid.UUID(object_id)}/{part_key}"


def object_global_id(entity: EntityInfo) -> str:
    """An object's GlobalId: its `guid`'s (ADR 0024 §4), or its id's when the view gives no guid."""
    return entity.global_id if entity.global_id is not None else global_id(entity.id)


@dataclass
class ObjectWriter:
    """Writes the objects of one export into its file. `curves` maps a design id (canonical text) to its
    alignment's 3D curve, and `base` is the project base point (E0, N0, H0)."""

    skeleton: spatial.Skeleton
    writer: PropertyWriter
    base: np.ndarray
    meshes: Mapping[str, ItemMesh]
    curves: Mapping[str, Any]
    variant_name: str
    revision: int
    maps: dict[str, Any] = field(default_factory=dict)
    _context: Any = None
    _identity: Any = None
    _site_placement: Any = None

    @property
    def file(self) -> Any:
        return self.skeleton.file

    def context(self) -> Any:
        if self._context is None:
            self._context = body_context(self.file)
        return self._context

    # --- the containers -----------------------------------------------------------------------------------

    def _track_part(self, design_id: str) -> Any | None:
        return self.skeleton.parts.get(f"part/track/{uuid.UUID(design_id)}")

    def _facility_part(self, path: str, row: tuple[str, str], name: str, facility: Any) -> Any:
        found = self.skeleton.parts.get(path)
        if found is not None:
            return found
        table = mapping.row_of(*row)
        assert table is not None
        part = self.file.create_entity(
            table.ifc_class,
            GlobalId=self.skeleton.gid(path),
            Name=name,
            ObjectType=mapping.PART_OBJECT_TYPES.get(row),
            CompositionType="ELEMENT",
            UsageType=spatial.USAGE_OF_PART,
            PredefinedType=table.predefined_type,
        )
        spatial.aggregate(self.skeleton, facility, part)
        self.skeleton.parts[path] = part
        return part

    def lineside(self, design_id: str) -> Any | None:
        """The lineside part of a track, made when the first object needs it; None when the track's part is
        not in the file."""
        track = self._track_part(design_id)
        if track is None:
            return None
        road = track.is_a("IfcRoadPart")
        facility = self.skeleton.road if road else self.skeleton.railway
        row = ("lineside", "roadside" if road else "lineside")
        return self._facility_part(lineside_path(design_id), row, f"{track.Name} lineside", facility)

    def platform(self, generator_id: str) -> Any | None:
        if self.skeleton.railway is None:
            return None
        path = platform_path(generator_id)
        return self._facility_part(path, ("platform", "platform"), "Platform", self.skeleton.railway)

    def container(self, entity: EntityInfo, ifc_class: str) -> Any:
        pose = entity.pose
        if entity.platform is not None:
            found = self.platform(entity.platform)
            if found is not None:
                return found
        if pose is not None and pose.track is not None:
            if ifc_class in mapping.TRACK_ELEMENT_CLASSES:
                track = self._track_part(pose.track)
                if track is not None:
                    return track
            else:
                lineside = self.lineside(pose.track)
                if lineside is not None:
                    return lineside
        return self.skeleton.site

    # --- placement ---------------------------------------------------------------------------------------

    def _axes(self, matrix: np.ndarray, location: np.ndarray) -> Any:
        file = self.file
        return file.create_entity(
            "IfcAxis2Placement3D",
            Location=point(file, location),
            Axis=direction(file, matrix[:3, 2]),
            RefDirection=direction(file, matrix[:3, 0]),
        )

    def site_placement(self) -> Any:
        """The site's placement at the model's origin, set on the site when the first object needs it."""
        if self._site_placement is None:
            site = self.skeleton.site
            if site.ObjectPlacement is None:
                origin = self.file.create_entity("IfcAxis2Placement3D", Location=point(self.file, (0, 0, 0)))
                site.ObjectPlacement = self.file.create_entity("IfcLocalPlacement", RelativePlacement=origin)
            self._site_placement = site.ObjectPlacement
        return self._site_placement

    def placement(self, entity: EntityInfo) -> Any:
        """The object's placement: linear on its track's curve, or local to the site (see the module).

        A linear placement's Axis and RefDirection are the object's z and x axes in the frame of the
        placement's PlacementRelTo, the world here: it has no PlacementRelTo."""
        pose = entity.pose
        assert pose is not None
        file = self.file
        world = np.asarray(pose.world, dtype=np.float64)
        cartesian = self._axes(world, world[:3, 3] - self.base)
        curve = None if pose.track is None else self.curves.get(str(uuid.UUID(pose.track)))
        if curve is None or pose.relative is None:
            return file.create_entity(
                "IfcLocalPlacement", PlacementRelTo=self.site_placement(), RelativePlacement=cartesian
            )
        expression = file.create_entity(
            "IfcPointByDistanceExpression",
            DistanceAlong=file.createIfcLengthMeasure(float(pose.distance)),
            OffsetLateral=float(pose.lateral),
            OffsetVertical=float(pose.vertical),
            OffsetLongitudinal=float(pose.longitudinal),
            BasisCurve=curve,
        )
        linear = file.create_entity(
            "IfcAxis2PlacementLinear",
            Location=expression,
            Axis=direction(file, world[:3, 2]),
            RefDirection=direction(file, world[:3, 0]),
        )
        return file.create_entity("IfcLinearPlacement", RelativePlacement=linear, CartesianPosition=cartesian)

    # --- geometry ----------------------------------------------------------------------------------------

    def representation_map(self, key: str) -> Any | None:
        """The shared map of an item's mesh, made once per key; None for a key with no mesh."""
        if key in self.maps:
            return self.maps[key]
        mesh = self.meshes.get(key)
        if mesh is None or len(mesh.triangles) == 0:
            self.maps[key] = None
            return None
        file = self.file
        faces = face_set(file, mesh.vertices, mesh.triangles, None)
        rep = shape(file, self.context(), [faces], "Tessellation")
        origin = file.create_entity("IfcAxis2Placement3D", Location=point(file, (0.0, 0.0, 0.0)))
        mapped = file.create_entity("IfcRepresentationMap", MappingOrigin=origin, MappedRepresentation=rep)
        self.maps[key] = mapped
        return mapped

    def _operator(self, local: np.ndarray | None) -> Any:
        file = self.file
        if local is None:
            if self._identity is None:
                self._identity = file.create_entity(
                    "IfcCartesianTransformationOperator3D",
                    LocalOrigin=point(file, (0.0, 0.0, 0.0)),
                    Scale=1.0,
                )
            return self._identity
        return file.create_entity(
            "IfcCartesianTransformationOperator3D",
            Axis1=direction(file, local[:3, 0]),
            Axis2=direction(file, local[:3, 1]),
            LocalOrigin=point(file, local[:3, 3]),
            Scale=1.0,
            Axis3=direction(file, local[:3, 2]),
        )

    def body(self, part: ObjectPart, frame: np.ndarray, local: np.ndarray | None) -> Any | None:
        """The body of one part: its own mesh (absolute coordinates) in the frame `frame` (4, 4, the
        product's placement in project coordinates), or its item's shared map, placed by `local` (its
        transform in the product's frame; None for the identity)."""
        file = self.file
        if part.world_mesh is not None:
            inverse = np.linalg.inv(np.asarray(frame, dtype=np.float64))
            vertices = np.asarray(part.world_mesh.vertices, dtype=np.float64)
            inside = vertices @ inverse[:3, :3].T + inverse[:3, 3]
            faces = face_set(file, inside, part.world_mesh.triangles, None)
            return product_shape(file, shape(file, self.context(), [faces], "Tessellation"))
        if part.mesh_key is None:
            return None
        rep_map = self.representation_map(part.mesh_key)
        if rep_map is None:
            return None
        item = file.create_entity("IfcMappedItem", MappingSource=rep_map, MappingTarget=self._operator(local))
        return product_shape(file, shape(file, self.context(), [item], "MappedRepresentation"))

    # --- the objects -------------------------------------------------------------------------------------

    def write(self, entity: EntityInfo, ifc_class: str, predefined: str | None) -> Any | None:
        """The products of one object, contained in its container. Returns its product, or None when it has
        no pose or no part to write."""
        if entity.pose is None or not entity.parts:
            return None
        written, object_type = mapping.written_type(ifc_class, predefined)
        file = self.file
        world = np.asarray(entity.pose.world, dtype=np.float64)
        placement = self.placement(entity)
        product = file.create_entity(
            ifc_class,
            GlobalId=object_global_id(entity),
            Name=entity.name,
            ObjectType=object_type,
            ObjectPlacement=placement,
        )
        if written is not None and hasattr(product, "PredefinedType"):
            product.PredefinedType = written
        if entity.role == ASSEMBLY_ROLE:
            self._assembly_parts(entity, product, placement, world)
        else:
            part = entity.parts[0]
            local = np.asarray(part.local, dtype=np.float64)
            identity = np.allclose(local, np.eye(4), rtol=0.0, atol=1e-15)
            product.Representation = self.body(part, world, None if identity else local)
        self.writer.attach(product, entity, ifc_class, written, self.variant_name, self.revision)
        container = self.container(entity, ifc_class)
        self.file.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=self.skeleton.gid(f"rel/contains/{product.GlobalId}"),
            RelatingStructure=container,
            RelatedElements=[product],
        )
        return product

    def _assembly_parts(self, entity: EntityInfo, assembly: Any, placement: Any, world: np.ndarray) -> None:
        file = self.file
        made = []
        for part in entity.parts:
            resolved = mapping.object_class("item", part.item_ifc, None)
            ifc_class, predefined = (PROXY, None) if resolved is None else resolved[:2]
            written, object_type = mapping.written_type(ifc_class, predefined)
            local = np.asarray(part.local, dtype=np.float64)
            relative = file.create_entity(
                "IfcLocalPlacement",
                PlacementRelTo=placement,
                RelativePlacement=self._axes(local, local[:3, 3]),
            )
            element = file.create_entity(
                ifc_class,
                GlobalId=self.skeleton.gid(assembly_part_path(entity.id, part.key)),
                Name=part.name,
                ObjectType=object_type,
                ObjectPlacement=relative,
                Representation=self.body(part, world @ local, None),
            )
            if written is not None and hasattr(element, "PredefinedType"):
                element.PredefinedType = written
            identify(self.writer, element, entity.id)
            made.append(element)
        if made:
            file.create_entity(
                "IfcRelAggregates",
                GlobalId=self.skeleton.gid(f"rel/aggregates/{assembly.GlobalId}/parts"),
                RelatingObject=assembly,
                RelatedObjects=made,
            )
