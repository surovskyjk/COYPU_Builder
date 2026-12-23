"""The mapping table: the IFC class and predefined type of each entity kind and role.

ADR 0024 §3 and T-222 contract 4 define it.

A row is `MapRow(kind, role, ifc_class, predefined_type, container)`. `container` names where the product
sits: `site`, `railway`, `road`, `track` (a track part), `junction` (a junction part), `bridge`, `facility` (a
tunnel's part of a railway or road), `lineside`, or empty when the product is not contained. The rows are
data: a class or type the schema refuses is a defect of the table, which the tests find (`test_ifc_mapping`).

`effective_class` gives the class of one entity, in the order of precedence: the override, then the item's
declared class, then the table row. A kind or role with no row and no declaration is unmapped: it returns
None, and the export reports it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from coypu_io_ifc import schema_table

Source = Literal["override", "item", "table"]
Pair = tuple[str, str | None]
"""A class and its predefined type; the type is None when the class names none."""

USERDEFINED: Final = "USERDEFINED"


@dataclass(frozen=True)
class MapRow:
    kind: str
    role: str
    ifc_class: str
    predefined_type: str | None
    container: str


MAPPING: Final[tuple[MapRow, ...]] = (
    MapRow("alignment_design", "track", "IfcRailwayPart", "TRACK", "railway"),
    MapRow("alignment_design", "carriageway", "IfcRoadPart", "CARRIAGEWAY", "road"),
    MapRow("rail", "rail", "IfcRail", "RAIL", "track"),
    MapRow("rail", "stockrail", "IfcRail", "STOCKRAIL", "junction"),
    MapRow("rail", "blade", "IfcRail", "BLADE", "junction"),
    MapRow("rail", "checkrail", "IfcRail", "CHECKRAIL", "junction"),
    MapRow("sleeper", "sleeper", "IfcTrackElement", "SLEEPER", "track"),
    MapRow("bearer", "bearer", "IfcTrackElement", "SLEEPER", "junction"),
    MapRow("section_area", "ballast", "IfcCourse", "BALLASTBED", "track"),
    MapRow("section_area", "pavement", "IfcCourse", "PAVEMENT", "track"),
    MapRow("section_area", "protection", "IfcCourse", "PROTECTION", "track"),
    MapRow("earthworks", "fill", "IfcEarthworksFill", "EMBANKMENT", "track"),
    MapRow("earthworks", "cut", "IfcEarthworksCut", "CUT", "track"),
    MapRow("earthworks", "topsoil", "IfcEarthworksCut", "TOPSOILREMOVAL", "track"),
    MapRow("junction", "junction", "IfcElementAssembly", "TURNOUTPANEL", "junction"),
    MapRow("assembly", "instance", "IfcElementAssembly", None, "track"),
    MapRow("structure", "bridge", "IfcBridge", None, "site"),
    MapRow("bridge", "deck", "IfcBridgePart", "DECK", "bridge"),
    MapRow("bridge", "pier", "IfcBridgePart", "PIER", "bridge"),
    MapRow("bridge", "abutment", "IfcBridgePart", "ABUTMENT", "bridge"),
    MapRow("bridge", "foundation", "IfcBridgePart", "FOUNDATION", "bridge"),
    MapRow("tunnel", "lining", "IfcBuiltElement", None, "facility"),
    MapRow("culvert", "culvert", "IfcPipeSegment", "CULVERT", "track"),
    MapRow("retaining_wall", "wall", "IfcWall", "RETAININGWALL", "track"),
    MapRow("contact_wire", "wire", "IfcCableSegment", "CONTACTWIRESEGMENT", "lineside"),
    MapRow("terrain", "terrain", "IfcGeographicElement", "TERRAIN", "site"),
    # T-224 B: an object that places an assembly (an item's object takes its item's declared class), a
    # structure by its family's kind, a bridge's elements by their part, and the parts that hold the objects
    MapRow("object", "assembly", "IfcElementAssembly", None, "lineside"),
    MapRow("structure", "tunnel", "IfcRailwayPart", USERDEFINED, "railway"),
    MapRow("structure", "culvert", "IfcPipeSegment", "CULVERT", "track"),
    MapRow("structure", "wall", "IfcWall", "RETAININGWALL", "track"),
    MapRow("bridge_element", "deck", "IfcSlab", None, "bridge"),
    MapRow("bridge_element", "pier", "IfcColumn", "PIERSTEM", "bridge"),
    MapRow("bridge_element", "abutment", "IfcWall", None, "bridge"),
    MapRow("bridge_element", "foundation", "IfcFooting", None, "bridge"),
    MapRow("lineside", "lineside", "IfcRailwayPart", "LINESIDE", "railway"),
    MapRow("lineside", "roadside", "IfcRoadPart", "ROADSIDE", "road"),
    MapRow("platform", "platform", "IfcRailwayPart", USERDEFINED, "railway"),
    # T-257: a noise wall and an underpass by their family's form, a tunnel's portal walls and a cut-and-cover
    # box's slabs and walls in the tunnel's part, and an underpass box's elements in its bridge's parts
    MapRow("structure", "noise_wall", "IfcWall", USERDEFINED, "track"),
    MapRow("structure", "underpass", "IfcBridge", None, "site"),
    MapRow("tunnel_element", "headwall", "IfcWall", USERDEFINED, "facility"),
    MapRow("tunnel_element", "wing", "IfcWall", USERDEFINED, "facility"),
    MapRow("tunnel_element", "roof", "IfcSlab", "ROOF", "facility"),
    MapRow("tunnel_element", "floor", "IfcSlab", "BASESLAB", "facility"),
    MapRow("tunnel_element", "wall", "IfcWall", "SOLIDWALL", "facility"),
    MapRow("underpass_element", "deck", "IfcSlab", None, "bridge"),
    MapRow("underpass_element", "wall", "IfcWall", "SOLIDWALL", "bridge"),
    MapRow("underpass_element", "wing", "IfcWall", USERDEFINED, "bridge"),
    MapRow("underpass_element", "floor", "IfcSlab", "BASESLAB", "bridge"),
    # T-282: a cable, and its route's trough, pipes and poles as one carrier
    MapRow("cable", "cable", "IfcCableSegment", "CABLESEGMENT", "site"),
    MapRow("cable_route", "trough", "IfcCableCarrierSegment", "CABLETRUNKINGSEGMENT", "site"),
    MapRow("cable_route", "pipe", "IfcCableCarrierSegment", "CONDUITSEGMENT", "site"),
    MapRow("cable_route", "route", "IfcCableCarrierSegment", USERDEFINED, "site"),
    MapRow("cable_route", "trench", "IfcEarthworksCut", "TRENCH", "site"),  # T-291
)
"""The first cut of ADR 0024 §3.

Two rows differ from the ADR text, as the schema requires. A tunnel's lining has no PredefinedType in IFC 4.3,
so its row names none and its object type carries the text. A contact wire is `CONTACTWIRESEGMENT`, the 4.3
name, where ADR 0024 §3 wrote CONTACTWIRE.

T-224 B's rows: a tunnel's part and a platform's part are `USERDEFINED`, with `TUNNEL` and `PLATFORM` as their
object types (`PART_OBJECT_TYPES`), which their class's enumeration lacks. A track's lineside part is its
roadside part for a road design.

T-257's rows: IFC 4.3's `IfcWallTypeEnum` has no noise barrier, headwall or wing wall, so those rows are
`USERDEFINED` with the object types of `ELEMENT_OBJECT_TYPES`. A cut-and-cover box's roof and floor are the
`ROOF` and `BASESLAB` slabs and its walls `SOLIDWALL`; IFC 4.3 has no tunnel class, so its elements go in the
tunnel's facility part as a bored tunnel's lining does. An underpass is a bridge.

T-282's rows: a cable route is one carrier of the type its pieces share, `CABLEROUTE` when they differ.
T-291's row: a route in open trenches only is the cut of its trench."""

_BY_KEY: Final[Mapping[tuple[str, str], MapRow]] = {(row.kind, row.role): row for row in MAPPING}


def row_of(kind: str, role: str) -> MapRow | None:
    """The table row of a kind and a role, or None when the table has none."""
    return _BY_KEY.get((kind, role))


def effective_class(
    kind: str, role: str, item_ifc: Pair | None, override: Pair | None
) -> tuple[str, str | None, Source] | None:
    """The class, predefined type and source of one entity.

    The override comes first, then the item's declared class, then the table row. None when none of the three
    names a class, so the entity is unmapped.
    """
    if override is not None:
        return override[0], override[1], "override"
    if item_ifc is not None:
        return item_ifc[0], item_ifc[1], "item"
    row = row_of(kind, role)
    if row is None:
        return None
    return row.ifc_class, row.predefined_type, "table"


def written_type(ifc_class: str, predefined_type: str | None) -> tuple[str | None, str | None]:
    """What an entity writes for its predefined type, as `(PredefinedType, ObjectType text)`.

    A type the class's enumeration holds is written as it is. Any other text is written as USERDEFINED, with
    the text as the object type. A class with no enumeration takes the text as its object type only (ADR 0024
    §3)."""
    if predefined_type is None:
        return None, None
    enumeration = schema_table.predefined_types(ifc_class)
    if enumeration is None:
        return None, predefined_type
    if predefined_type in enumeration:
        return predefined_type, None
    return USERDEFINED, predefined_type


# --- track elements (T-224 A, contracts 3 and 4)
# --------------------------------------------------------------

COURSE_PREFIXES: Final[tuple[tuple[str, str], ...]] = (
    ("ballast", "BALLASTBED"),
    ("pavement", "PAVEMENT"),
    ("protection", "PROTECTION"),
)
"""The predefined type of a course by the prefix of its section area's code (T-224 A contract 3). A code with
no prefix here is `USERDEFINED`, with the code as its object type."""

JUNCTION_RAIL_TYPES: Final[Mapping[str, Pair]] = {
    "stock": ("STOCKRAIL", None),
    "switch_blade": ("BLADE", None),
    "check": ("CHECKRAIL", None),
    "closure": ("RAIL", None),
    "through": ("RAIL", None),
    "crossing_nose": (USERDEFINED, "crossing_nose"),
    "wing": (USERDEFINED, "wing"),
}
"""The class and type of a junction's rail line by its role (T-224 A contract 4): `IfcRail` with the type the
role names, and `USERDEFINED` with the role as its object type where the schema names none."""


def course_type(code: str) -> Pair:
    """The predefined type and object type of a course of the area `code` (T-224 A contract 3)."""
    for prefix, predefined in COURSE_PREFIXES:
        if code.startswith(prefix):
            return predefined, None
    return USERDEFINED, code


# --- objects, assemblies and structures (T-224 B, contracts 5 and 6)
# --------------------------------------------------------------

TRACK_ELEMENT_CLASSES: Final = frozenset({"IfcRail", "IfcTrackElement", "IfcCourse"})
"""The classes of an item that goes in its track's `TRACK` part; any other track-anchored object goes in the
track's lineside part (T-224 B contract 5)."""
WIRE_CLASS: Final = "IfcCableSegment"
WIRE_TYPE: Final = "CONTACTWIRESEGMENT"
"""A wire span's type when its item names the class and no type: a contact wire (the 4.3 name of ADR 0024's
CONTACTWIRE)."""
PART_OBJECT_TYPES: Final[Mapping[tuple[str, str], str]] = {
    ("structure", "tunnel"): "TUNNEL",
    ("platform", "platform"): "PLATFORM",
}
"""The object type of a part whose row is `USERDEFINED` (T-224 B contracts 5 and 6)."""
ELEMENT_OBJECT_TYPES: Final[Mapping[tuple[str, str], str]] = {
    ("structure", "noise_wall"): "NOISEBARRIER",
    ("tunnel_element", "headwall"): "HEADWALL",
    ("tunnel_element", "wing"): "WINGWALL",
    ("underpass_element", "wing"): "WINGWALL",
    ("cable_route", "route"): "CABLEROUTE",
}
"""The object type of an element whose row is `USERDEFINED` (T-257)."""


def element_type(
    kind: str, role: str, ifc_class: str, predefined_type: str | None
) -> tuple[str | None, str | None]:
    """What an element of the row `(kind, role)` writes as `(PredefinedType, ObjectType text)`: as
    `written_type` gives it, with the object type of `ELEMENT_OBJECT_TYPES` where it is `USERDEFINED`."""
    written = written_type(ifc_class, predefined_type)
    if written == (USERDEFINED, None):
        return USERDEFINED, ELEMENT_OBJECT_TYPES.get((kind, role))
    return written


TUNNEL_LINING: Final = "TUNNEL_LINING"
"""The object type of a tunnel's lining, an `IfcBuiltElement`, which has no predefined type in 4.3."""
ASSEMBLY_CLASS: Final = "IfcElementAssembly"
ASSEMBLY_TYPES: Final[Mapping[str, str]] = {"catenary_mast_assembly": "MAST"}
"""The predefined type of an assembly instance by the assembly's name. The assembly language has no `ifc`
member, so the starter assemblies' types are kept here; any other assembly is `USERDEFINED` with its name as
the object type."""


def assembly_ifc(name: str) -> Pair:
    """The class and type an instance of the assembly `name` declares, as an item's `ifc` member would."""
    return ASSEMBLY_CLASS, ASSEMBLY_TYPES.get(name, name)


def object_class(
    role: str, item_ifc: Pair | None, override: Pair | None
) -> tuple[str, str | None, str] | None:
    """The class and type of a placed object or part, by its `role` (`item` or `assembly`): the override,
    then what its item declares (for an assembly, what `assembly_ifc` gives), then the table. A wire span
    that names no type is a contact wire. Returns the class, the type and where they came from, as
    `effective_class` does; None when nothing names a class, so the object is unmapped."""
    resolved = effective_class("object", role, item_ifc, override)
    if resolved is None:
        return None
    ifc_class, predefined, source = resolved
    if source == "item" and ifc_class == WIRE_CLASS and predefined is None:
        predefined = WIRE_TYPE
    return ifc_class, predefined, source
