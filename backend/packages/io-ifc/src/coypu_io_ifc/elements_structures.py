"""The structures of an IFC export (ADR 0024 §3, T-224 B contract 6).

- **Bridge.** An `IfcBridge` with the structure's GlobalId, aggregated by the site. It aggregates one
  `IfcBridgePart` per part that holds an element, `DECK`, `PIER`, `ABUTMENT` and `FOUNDATION` (path
  `part/bridge/<id>/<part>`), which contain, in order, an `IfcSlab`, an `IfcColumn` (`PIERSTEM`) per pier, an
  `IfcWall` per abutment and an `IfcFooting` per foundation (paths `bridge/<id>/<part>/<index>`).
  `COYPU_Design.ReferenceTrack` names its track's alignment, by the alignment's GlobalId.
- **Tunnel.** A part of its track's facility, an `IfcRailwayPart` (an `IfcRoadPart` on a road design),
  `USERDEFINED` with the object type `TUNNEL` and the structure's GlobalId. Its lining is one
  `IfcBuiltElement` per 250 m piece of its range, with the object type `TUNNEL_LINING` (path
  `tunnel/<id>/lining/<piece>`).
- **Culvert** (`IfcPipeSegment`, `CULVERT`) and **retaining wall** (`IfcWall`, `RETAININGWALL`), with the
  structure's GlobalId, in their track's part.

T-257 adds:

- **Portals and cut-and-cover boxes.** A tunnel's portal walls (`IfcWall`, `USERDEFINED`, `HEADWALL` and
  `WINGWALL`) and a cut-and-cover box's roof and floor (`IfcSlab`, `ROOF` and `BASESLAB`) and walls
  (`IfcWall`, `SOLIDWALL`) are contained in the tunnel's part beside its lining (path `tunnel/<id>/<key>`).
- **Underpass.** An `IfcBridge` as a bridge is, its `DECK` part holding its deck slab (`IfcSlab`), its
  `ABUTMENT` part its walls (`IfcWall`, `SOLIDWALL`) and wing walls (`WINGWALL`), its `FOUNDATION` part its
  floor (`IfcSlab`, `BASESLAB`).
- **Noise wall.** An `IfcWall`, `USERDEFINED` with the object type `NOISEBARRIER`, in its track's part.

T-282 adds a cable (`IfcCableSegment`) and a cable route's trough, pipes and poles (`IfcCableCarrierSegment`),
each one element of the site with its row's GlobalId. T-291 adds the open trench of a route's trenches and
ducts, an `IfcEarthworksCut` (`TRENCH`) that voids the existing ground: beside the carrier with the path
`trench/<id>`, or with the row's GlobalId where the route has no carrier.

Each element's local placement is at the mean of its body's vertices, and its body is tessellated relative to
it, in float64 (ADR 0024 §6). A structure that was not laid out writes nothing, and the export counts it as
deferred.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, Final

import numpy as np

from coypu_io_ifc import mapping, spatial
from coypu_io_ifc.elements_track import (
    Ground,
    body_context,
    contain,
    face_set,
    identify,
    placement,
    product_shape,
    shape,
    void,
)
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.psets import PropertyWriter
from coypu_io_ifc.view import EntityInfo, StructureBodies, WorldMesh

BRIDGE: Final = "bridge"
TUNNEL: Final = "tunnel"
CULVERT: Final = "culvert"
WALL: Final = "wall"
NOISE_WALL: Final = "noise_wall"
UNDERPASS: Final = "underpass"
CABLE_KINDS: Final = ("cable", "cable_route")
"""The entities written as one element of the site, as a wall is of its track (T-282)."""
TRENCH: Final = "trench"
"""The key of a cable route's open trench among its bodies' elements (T-291)."""
BRIDGE_PARTS: Final = ("deck", "pier", "abutment", "foundation")
"""A bridge's parts, in the order they are written."""
PART_USAGE: Final = {
    "deck": "LONGITUDINAL",
    "pier": "NOTDEFINED",
    "abutment": "NOTDEFINED",
    "foundation": "NOTDEFINED",
}
"""How each bridge part runs (`IfcFacilityUsageEnum`): the deck along the track, the others not said."""


def bridge_part_path(structure_id: str, part: str) -> str:
    return f"part/bridge/{uuid.UUID(structure_id)}/{part}"


def bridge_element_path(structure_id: str, part: str, index: int) -> str:
    return f"bridge/{uuid.UUID(structure_id)}/{part}/{index}"


def trench_path(route_id: str) -> str:
    return f"trench/{uuid.UUID(route_id)}"


def lining_path(structure_id: str, piece: str) -> str:
    return f"tunnel/{uuid.UUID(structure_id)}/lining/{piece}"


TUNNEL_ELEMENT_KEYS: Final = (
    "headwall.0",
    "headwall.1",
    "wing.0.L",
    "wing.0.R",
    "wing.1.L",
    "wing.1.R",
    "roof",
    "floor",
    "wall.L",
    "wall.R",
)
"""Every key a tunnel's elements can have (T-257)."""
UNDERPASS_PARTS: Final = {"deck": "deck", "wall": "abutment", "wing": "abutment", "floor": "foundation"}
"""The bridge part that holds each element of an underpass, by the element's role (T-257)."""


def tunnel_element_path(structure_id: str, key: str) -> str:
    return f"tunnel/{uuid.UUID(structure_id)}/{key}"


def role_of(key: str) -> str:
    """An element's role: its key's first word (`wing.0.L` is a `wing`)."""
    return key.split(".", 1)[0]


def _element(
    skeleton: spatial.Skeleton,
    ifc_class: str,
    gid: str,
    name: str,
    mesh: WorldMesh,
    base: np.ndarray,
    predefined: tuple[str | None, str | None] = (None, None),
) -> Any:
    file = skeleton.file
    model = np.asarray(mesh.vertices, dtype=np.float64) - base
    origin = model.mean(axis=0)
    faces = face_set(file, model - origin, mesh.triangles, None)
    body = product_shape(file, shape(file, body_context(file), [faces], "Tessellation"))
    element = file.create_entity(
        ifc_class,
        GlobalId=gid,
        Name=name,
        ObjectType=predefined[1],
        ObjectPlacement=placement(file, origin),
        Representation=body,
    )
    if predefined[0] is not None:
        element.PredefinedType = predefined[0]
    return element


def _bridge_elements(bodies: StructureBodies) -> dict[str, Sequence[WorldMesh]]:
    return {
        "deck": () if bodies.deck is None else (bodies.deck,),
        "pier": bodies.piers,
        "abutment": bodies.abutments,
        "foundation": bodies.foundations,
    }


def _present(meshes: Sequence[WorldMesh]) -> list[tuple[int, WorldMesh]]:
    return [(index, mesh) for index, mesh in enumerate(meshes) if len(mesh.triangles)]


class StructureWriter:
    """Writes the structures of one export into its file."""

    def __init__(
        self,
        skeleton: spatial.Skeleton,
        writer: PropertyWriter,
        base: np.ndarray,
        variant_name: str,
        revision: int,
        ground: Ground | None = None,
    ) -> None:
        self.skeleton = skeleton
        self.ground = ground
        self.writer = writer
        self.base = base
        self.variant_name = variant_name
        self.revision = revision

    def _track_part(self, entity: EntityInfo) -> Any | None:
        if entity.track is None:
            return None
        return self.skeleton.parts.get(f"part/track/{uuid.UUID(entity.track)}")

    def _attach(self, product: Any, entity: EntityInfo, ifc_class: str, predefined: str | None) -> None:
        reference = None if entity.track is None else global_id(entity.track)
        design = replace(entity, reference_track=reference)
        self.writer.attach(product, design, ifc_class, predefined, self.variant_name, self.revision)

    def write(
        self, entity: EntityInfo, bodies: StructureBodies, resolved: tuple[str, str | None]
    ) -> Any | None:
        """The products of one structure; returns the one its quantities go on, or None when it has nothing
        to write. `resolved` is its class and type (the table's, or the user's override for a culvert or a
        wall)."""
        if entity.role == BRIDGE:
            return self._bridge(entity, bodies)
        if entity.role == UNDERPASS:
            return self._underpass(entity, bodies)
        if entity.role == TUNNEL:
            return self._tunnel(entity, bodies)
        if entity.kind in CABLE_KINDS:
            return self._cable(entity, bodies, resolved)
        if entity.role in (CULVERT, WALL, NOISE_WALL):
            return self._element_on_track(entity, bodies, resolved)
        return None

    def _bridge(self, entity: EntityInfo, bodies: StructureBodies) -> Any | None:
        groups = {
            part: [(index, "bridge_element", part, mesh) for index, mesh in _present(meshes)]
            for part, meshes in _bridge_elements(bodies).items()
        }
        return self._bridge_of(entity, groups)

    def _underpass(self, entity: EntityInfo, bodies: StructureBodies) -> Any | None:
        groups: dict[str, list[tuple[int, str, str, WorldMesh]]] = {part: [] for part in BRIDGE_PARTS}
        for key, mesh in bodies.elements:
            role = role_of(key)
            part = UNDERPASS_PARTS.get(role)
            if part is not None and len(mesh.triangles):
                groups[part].append((len(groups[part]), "underpass_element", role, mesh))
        return self._bridge_of(entity, groups)

    def _bridge_of(
        self, entity: EntityInfo, groups: dict[str, list[tuple[int, str, str, WorldMesh]]]
    ) -> Any | None:
        """An `IfcBridge` holding, in each part of `groups`, its `(index, row kind, row role, mesh)`."""
        if not any(groups.values()):
            return None
        file = self.skeleton.file
        bridge = file.create_entity(
            "IfcBridge", GlobalId=global_id(entity.id), Name=entity.name, CompositionType="ELEMENT"
        )
        spatial.aggregate(self.skeleton, self.skeleton.site, bridge)
        self._attach(bridge, entity, "IfcBridge", None)
        for part_name in BRIDGE_PARTS:
            elements = groups[part_name]
            if not elements:
                continue
            row = mapping.row_of(BRIDGE, part_name)
            assert row is not None
            part = file.create_entity(
                row.ifc_class,
                GlobalId=self.skeleton.gid(bridge_part_path(entity.id, part_name)),
                Name=f"{entity.name} {part_name}",
                CompositionType="ELEMENT",
                UsageType=PART_USAGE[part_name],
                PredefinedType=row.predefined_type,
            )
            spatial.aggregate(self.skeleton, bridge, part)
            identify(self.writer, part, entity.id)
            made = []
            for index, row_kind, role, mesh in elements:
                element_row = mapping.row_of(row_kind, role)
                assert element_row is not None
                written = (element_row.predefined_type, None)
                if row_kind != "bridge_element":
                    written = mapping.element_type(
                        row_kind, role, element_row.ifc_class, element_row.predefined_type
                    )
                element = _element(
                    self.skeleton,
                    element_row.ifc_class,
                    self.skeleton.gid(bridge_element_path(entity.id, part_name, index)),
                    f"{entity.name} {part_name} {index}",
                    mesh,
                    self.base,
                    written,
                )
                identify(self.writer, element, entity.id)
                made.append(element)
            contain(self.skeleton, part, made)
        return bridge

    def _tunnel(self, entity: EntityInfo, bodies: StructureBodies) -> Any | None:
        track = self._track_part(entity)
        if track is None:
            return None
        road = track.is_a("IfcRoadPart")
        facility = self.skeleton.road if road else self.skeleton.railway
        row = mapping.row_of("structure", TUNNEL)
        assert row is not None and facility is not None
        file = self.skeleton.file
        ifc_class = "IfcRoadPart" if road else row.ifc_class
        part = file.create_entity(
            ifc_class,
            GlobalId=global_id(entity.id),
            Name=entity.name,
            ObjectType=mapping.PART_OBJECT_TYPES[("structure", TUNNEL)],
            CompositionType="ELEMENT",
            UsageType=spatial.USAGE_OF_PART,
            PredefinedType=row.predefined_type,
        )
        spatial.aggregate(self.skeleton, facility, part)
        self._attach(part, entity, ifc_class, row.predefined_type)
        lining = mapping.row_of("tunnel", "lining")
        assert lining is not None
        made = []
        for key, mesh in bodies.lining:
            if not len(mesh.triangles):
                continue
            element = _element(
                self.skeleton,
                lining.ifc_class,
                self.skeleton.gid(lining_path(entity.id, key)),
                f"{entity.name} lining {key}",
                mesh,
                self.base,
                (None, mapping.TUNNEL_LINING),
            )
            identify(self.writer, element, entity.id)
            made.append(element)
        for key, mesh in bodies.elements:
            role = role_of(key)
            row = mapping.row_of("tunnel_element", role)
            if row is None or not len(mesh.triangles):
                continue
            element = _element(
                self.skeleton,
                row.ifc_class,
                self.skeleton.gid(tunnel_element_path(entity.id, key)),
                f"{entity.name} {key}",
                mesh,
                self.base,
                mapping.element_type("tunnel_element", role, row.ifc_class, row.predefined_type),
            )
            identify(self.writer, element, entity.id)
            made.append(element)
        contain(self.skeleton, part, made)
        return part

    def _cable(
        self, entity: EntityInfo, bodies: StructureBodies, resolved: tuple[str, str | None]
    ) -> Any | None:
        """A cable, or a route's carrier, and the cut of the route's open trench."""
        carrier = self._element_on_track(entity, bodies, resolved)
        trench = dict(bodies.elements).get(TRENCH)
        if trench is None or not len(trench.triangles):
            return carrier
        if carrier is None:  # the trench is all there is of the route, so it is the route's element
            whole = self._element_on_track(entity, StructureBodies(body=trench), resolved)
            if whole is not None and whole.is_a("IfcEarthworksCut"):
                void(self.skeleton, self.ground, whole)
            return whole
        row = mapping.row_of("cable_route", TRENCH)
        assert row is not None
        cut = _element(
            self.skeleton,
            row.ifc_class,
            self.skeleton.gid(trench_path(entity.id)),
            f"{entity.name} trench",
            trench,
            self.base,
            (row.predefined_type, None),
        )
        identify(self.writer, cut, entity.id)
        contain(self.skeleton, self.skeleton.site, [cut])
        void(self.skeleton, self.ground, cut)
        return carrier

    def _element_on_track(
        self, entity: EntityInfo, bodies: StructureBodies, resolved: tuple[str, str | None]
    ) -> Any | None:
        if bodies.body is None or not len(bodies.body.triangles):
            return None
        ifc_class, predefined = resolved
        written = mapping.element_type(entity.kind, entity.role or "", ifc_class, predefined)
        element = _element(
            self.skeleton, ifc_class, global_id(entity.id), entity.name, bodies.body, self.base, written
        )
        self._attach(element, entity, ifc_class, written[0])
        container = self._track_part(entity) or self.skeleton.site
        contain(self.skeleton, container, [element])
        return element
