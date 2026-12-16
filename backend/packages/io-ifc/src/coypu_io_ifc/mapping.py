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
)
"""The first cut of ADR 0024 §3.

Two rows differ from the ADR text, as the schema requires. A tunnel's lining has no PredefinedType in IFC 4.3,
so its row names none and its object type carries the text. A contact wire is `CONTACTWIRESEGMENT`, the 4.3
name, where ADR 0024 §3 wrote CONTACTWIRE."""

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
