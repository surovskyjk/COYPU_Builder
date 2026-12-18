"""Write the synthetic IFC fixtures under backend/tests/fixtures/ifc/ (T-226; T-223 B adds its own).

Every fixture is built here from a known construction with ifcopenshell's entity API, none is downloaded, and
every name in it is invented. Each fixture is its own function, so a later task adds its own without touching
these. The GlobalIds are UUID version 5 of a fixed namespace and a label, and the header's time stamp and
systems are fixed, so a second run writes the same bytes.

T-226's context models:

- `context_ifc4_georef.ifc`: an IFC4 model with three walls, a slab, a column and an opening in the first
  wall, contained in a site, a building and a storey, and an `IfcMapConversion` to EPSG:5514 at
  (`GEOREF_E`, `GEOREF_N`, `GEOREF_H`), turned by `GEOREF_ANGLE_DEG` (10°) with the scale `GEOREF_SCALE`;
- `context_ifc4_local.ifc`: the same model, with the same GlobalIds, and no georeferencing;
- `context_ifc43_bridge.ifc`: an IFC4X3_ADD2 bridge of two footings, two piers, two girders, a deck, two
  railings and an embankment, georeferenced beside the public Kralupy alignment for the capture;
- `context_ifc2x3.ifc`: the IFC4 model's walls (as `IfcWallStandardCase`), slab, column and opening in IFC2X3,
  with no georeferencing.

`write_context_ifc4_variant` writes, for the re-import test, the IFC4 model with wall C moved 0.5 m along x,
wall B removed and a wall D added. `write_boxes` writes the budget model of criterion 8: `count` 1 m boxes on
a 2 m grid, of five classes in turn. Neither is committed; the tests write them into their own folders.

`georef_world_point` and `inserted_point` compute where a model point lands, independently of the reader:
from the constants above, by the map conversion's formula, and by the rotation about the vertical axis through
the model origin followed by the insertion point.

Run through the backend's environment (ifcopenshell comes with the `ifc` extra):

    uv run --directory backend python ../tools/make_ifc_fixtures.py [--out DIR]
"""

from __future__ import annotations

import argparse
import math
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

OUT = Path(__file__).resolve().parents[1] / "backend" / "tests" / "fixtures" / "ifc"
NAMESPACE = uuid.UUID("6f1d3c2a-5b7e-4c9d-8e0f-226000000226")
TIME_STAMP = "2026-12-16T00:00:00"
SYSTEM = "COYPU Builder make_ifc_fixtures"

GEOREF_CRS = "EPSG:5514"
GEOREF_E = -743200.0
GEOREF_N = -1043500.0
GEOREF_H = 230.0
GEOREF_ANGLE_DEG = 10.0
GEOREF_SCALE = 0.9999

# The local fixture's documented placement (criterion 2): this insertion point, in the import's CRS, and a
# quarter turn counter-clockwise seen from above.
LOCAL_INSERTION = (-743100.0, -1043400.0, 200.0)
LOCAL_ROTATION_DEG = 90.0

# The column of the IFC4 models: its base corner, the corner nearest the model origin, in model metres.
COLUMN_BASE_CORNER = (8.0, 4.0, 0.0)

# The bridge's map conversion: 45 m left of the Kralupy alignment at station 15 000 m, its x axis along the
# track, the deck about 6 m over the synthetic cutting the capture imports.
BRIDGE_E = -746538.0
BRIDGE_N = -1024618.0
BRIDGE_H = 180.0
BRIDGE_ANGLE_DEG = -77.0

IFC4_LABEL = "ifc4-sample"


def georef_world_point(model_xyz: Sequence[float]) -> tuple[float, float, float]:
    """Where a model point of the georeferenced IFC4 fixture lands in EPSG:5514: E, N, H."""
    x, y, z = (float(value) for value in model_xyz)
    angle = math.radians(GEOREF_ANGLE_DEG)
    cos, sin = math.cos(angle), math.sin(angle)
    east = GEOREF_E + GEOREF_SCALE * (cos * x - sin * y)
    north = GEOREF_N + GEOREF_SCALE * (sin * x + cos * y)
    return east, north, GEOREF_H + GEOREF_SCALE * z


def inserted_point(
    model_xyz: Sequence[float], insertion: Sequence[float], rotation_deg: float
) -> tuple[float, float, float]:
    """Where a model point lands when the model is turned by `rotation_deg` (counter-clockwise seen from
    above) about the vertical axis through its origin, then moved to `insertion`."""
    x, y, z = (float(value) for value in model_xyz)
    angle = math.radians(rotation_deg)
    cos, sin = math.cos(angle), math.sin(angle)
    return (
        float(insertion[0]) + cos * x - sin * y,
        float(insertion[1]) + sin * x + cos * y,
        float(insertion[2]) + z,
    )


class _Model:
    """One IFC file under construction, with GlobalIds from `label` and the fixed header."""

    def __init__(self, schema: str, label: str) -> None:
        import ifcopenshell

        self.ifc = ifcopenshell.file(schema=schema)
        self.schema = schema
        self.label = label
        self.owner = self._owner_history() if schema == "IFC2X3" else None
        self._origin = self.point((0.0, 0.0, 0.0))

    def guid(self, name: str) -> str:
        import ifcopenshell.guid

        return ifcopenshell.guid.compress(uuid.uuid5(NAMESPACE, f"{self.label}/{name}").hex)

    def create(self, ifc_class: str, **attributes: Any) -> Any:
        return self.ifc.create_entity(ifc_class, **attributes)

    def _owner_history(self) -> Any:
        person = self.create("IfcPerson", FamilyName="Sample")
        organisation = self.create("IfcOrganization", Name="Sample organisation")
        user = self.create("IfcPersonAndOrganization", ThePerson=person, TheOrganization=organisation)
        application = self.create(
            "IfcApplication",
            ApplicationDeveloper=organisation,
            Version="1",
            ApplicationFullName=SYSTEM,
            ApplicationIdentifier="make_ifc_fixtures",
        )
        return self.create(
            "IfcOwnerHistory",
            OwningUser=user,
            OwningApplication=application,
            ChangeAction="ADDED",
            CreationDate=1_765_843_200,
        )

    def point(self, xyz: Sequence[float]) -> Any:
        return self.create("IfcCartesianPoint", Coordinates=tuple(float(value) for value in xyz))

    def direction(self, xyz: Sequence[float]) -> Any:
        return self.create("IfcDirection", DirectionRatios=tuple(float(value) for value in xyz))

    def axis(self, location: Sequence[float] = (0.0, 0.0, 0.0), angle_deg: float = 0.0) -> Any:
        if not any(location) and angle_deg == 0.0:
            return self.create("IfcAxis2Placement3D", Location=self._origin)
        attributes: dict[str, Any] = {"Location": self.point(location)}
        if angle_deg != 0.0:
            angle = math.radians(angle_deg)
            attributes["Axis"] = self.direction((0.0, 0.0, 1.0))
            attributes["RefDirection"] = self.direction((math.cos(angle), math.sin(angle), 0.0))
        return self.create("IfcAxis2Placement3D", **attributes)

    def placement(self, relative_to: Any | None, location: Sequence[float] = (0.0, 0.0, 0.0)) -> Any:
        return self.create(
            "IfcLocalPlacement", PlacementRelTo=relative_to, RelativePlacement=self.axis(location)
        )

    def root(self, ifc_class: str, name: str, **attributes: Any) -> Any:
        return self.create(
            ifc_class, GlobalId=self.guid(name), OwnerHistory=self.owner, Name=name, **attributes
        )

    def box(self, body: Any, size: Sequence[float], centre: Sequence[float], base: float = 0.0) -> Any:
        """A body of one rectangle `size[0]` by `size[1]` centred on `centre` in plan, extruded `size[2]` up
        from the height `base`."""
        profile = self.create(
            "IfcRectangleProfileDef",
            ProfileType="AREA",
            Position=self.create(
                "IfcAxis2Placement2D",
                Location=self.create("IfcCartesianPoint", Coordinates=(float(centre[0]), float(centre[1]))),
            ),
            XDim=float(size[0]),
            YDim=float(size[1]),
        )
        solid = self.create(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=self.axis((0.0, 0.0, base)),
            ExtrudedDirection=self.direction((0.0, 0.0, 1.0)),
            Depth=float(size[2]),
        )
        shape = self.create(
            "IfcShapeRepresentation",
            ContextOfItems=body,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=(solid,),
        )
        return self.create("IfcProductDefinitionShape", Representations=(shape,))

    def element(
        self,
        ifc_class: str,
        name: str,
        body: Any,
        relative_to: Any,
        location: Sequence[float],
        size: Sequence[float],
        centre: Sequence[float],
        base: float = 0.0,
        **attributes: Any,
    ) -> Any:
        return self.root(
            ifc_class,
            name,
            ObjectPlacement=self.placement(relative_to, location),
            Representation=self.box(body, size, centre, base),
            **attributes,
        )

    def aggregate(self, parent: Any, children: Sequence[Any], name: str) -> None:
        self.create(
            "IfcRelAggregates",
            GlobalId=self.guid(f"aggregate/{name}"),
            OwnerHistory=self.owner,
            RelatingObject=parent,
            RelatedObjects=tuple(children),
        )

    def contain(self, structure: Any, products: Sequence[Any], name: str) -> None:
        self.create(
            "IfcRelContainedInSpatialStructure",
            GlobalId=self.guid(f"contain/{name}"),
            OwnerHistory=self.owner,
            RelatedElements=tuple(products),
            RelatingStructure=structure,
        )

    def project(self, name: str) -> tuple[Any, Any, Any]:
        """The project, its model context and its body subcontext, in metres and radians."""
        units = self.create(
            "IfcUnitAssignment",
            Units=(
                self.create("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE"),
                self.create("IfcSIUnit", UnitType="PLANEANGLEUNIT", Name="RADIAN"),
            ),
        )
        context = self.create(
            "IfcGeometricRepresentationContext",
            ContextIdentifier="Model",
            ContextType="Model",
            CoordinateSpaceDimension=3,
            Precision=1e-5,
            WorldCoordinateSystem=self.axis(),
            TrueNorth=self.create("IfcDirection", DirectionRatios=(0.0, 1.0)),
        )
        body = self.create(
            "IfcGeometricRepresentationSubContext",
            ContextIdentifier="Body",
            ContextType="Model",
            ParentContext=context,
            TargetView="MODEL_VIEW",
        )
        project = self.root("IfcProject", name, RepresentationContexts=(context,), UnitsInContext=units)
        return project, context, body

    def georeference(self, context: Any, east: float, north: float, height: float, angle_deg: float, scale):
        angle = math.radians(angle_deg)
        crs = self.create("IfcProjectedCRS", Name=GEOREF_CRS, Description="S-JTSK / Krovak East North")
        self.create(
            "IfcMapConversion",
            SourceCRS=context,
            TargetCRS=crs,
            Eastings=east,
            Northings=north,
            OrthogonalHeight=height,
            XAxisAbscissa=math.cos(angle),
            XAxisOrdinate=math.sin(angle),
            Scale=scale,
        )

    def write(self, path: Path) -> None:
        header = self.ifc.header
        header.file_name.name = path.name
        header.file_name.time_stamp = TIME_STAMP
        header.file_name.author = ("Sample",)
        header.file_name.organization = ("Sample organisation",)
        header.file_name.preprocessor_version = SYSTEM
        header.file_name.originating_system = SYSTEM
        header.file_name.authorization = ""
        text = self.ifc.to_string().replace("\r\n", "\n")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


def _spatial(model: _Model, project: Any, facility: str = "IfcBuilding") -> tuple[Any, Any]:
    """The site, the facility (a building with a storey, or a bridge) and their placements; returns the
    structure that contains the elements and its placement."""
    site_placement = model.placement(None)
    site = model.root("IfcSite", "Sample site", ObjectPlacement=site_placement, CompositionType="ELEMENT")
    model.aggregate(project, [site], "project")
    facility_placement = model.placement(site_placement)
    if facility == "IfcBridge":
        bridge = model.root(
            "IfcBridge", "Sample bridge", ObjectPlacement=facility_placement, PredefinedType="GIRDER"
        )
        model.aggregate(site, [bridge], "site")
        return bridge, facility_placement
    building = model.root(
        "IfcBuilding", "Sample building", ObjectPlacement=facility_placement, CompositionType="ELEMENT"
    )
    model.aggregate(site, [building], "site")
    storey_placement = model.placement(facility_placement)
    storey = model.root(
        "IfcBuildingStorey",
        "Ground floor",
        ObjectPlacement=storey_placement,
        CompositionType="ELEMENT",
        Elevation=0.0,
    )
    model.aggregate(building, [storey], "building")
    return storey, storey_placement


def _ifc4_elements(model: _Model, body: Any, storey: Any, placement: Any, variant: bool = False) -> None:
    """Walls A, B and C, the slab, the column and the opening in wall A. The variant moves wall C 0.5 m along
    x, leaves out wall B and adds wall D."""
    wall_class = "IfcWallStandardCase" if model.schema == "IFC2X3" else "IfcWall"
    wall_a = model.element(
        wall_class, "Wall A", body, placement, (0.0, 0.0, 0.0), (6.0, 0.2, 3.0), (3.0, 0.1)
    )
    elements = [wall_a]
    if not variant:
        elements.append(
            model.element(wall_class, "Wall B", body, placement, (0.0, 0.0, 0.0), (0.2, 4.6, 3.0), (0.1, 2.5))
        )
    wall_c_x = 0.5 if variant else 0.0
    elements.append(
        model.element(
            wall_class, "Wall C", body, placement, (wall_c_x, 0.0, 0.0), (6.0, 0.2, 3.0), (3.0, 4.9)
        )
    )
    if variant:
        elements.append(
            model.element(wall_class, "Wall D", body, placement, (0.0, 0.0, 0.0), (0.2, 4.6, 3.0), (5.9, 2.5))
        )
    elements.append(
        model.element(
            "IfcSlab", "Floor slab", body, placement, (0.0, 0.0, 0.0), (6.0, 5.0, 0.3), (3.0, 2.5), -0.3
        )
    )
    elements.append(
        model.element(
            "IfcColumn", "Column 1", body, placement, COLUMN_BASE_CORNER, (0.4, 0.4, 3.0), (0.2, 0.2)
        )
    )
    model.contain(storey, elements, "storey")
    opening = model.element(
        "IfcOpeningElement",
        "Window opening",
        body,
        wall_a.ObjectPlacement,
        (2.0, 0.0, 0.8),
        (1.0, 0.6, 1.2),
        (0.5, 0.1),
    )
    model.create(
        "IfcRelVoidsElement",
        GlobalId=model.guid("voids/wall-a"),
        OwnerHistory=model.owner,
        RelatingBuildingElement=wall_a,
        RelatedOpeningElement=opening,
    )


def _ifc4_model(schema: str, label: str, georeferenced: bool, variant: bool = False) -> _Model:
    model = _Model(schema, label)
    project, context, body = model.project("Sample project")
    if georeferenced:
        model.georeference(context, GEOREF_E, GEOREF_N, GEOREF_H, GEOREF_ANGLE_DEG, GEOREF_SCALE)
    storey, placement = _spatial(model, project)
    _ifc4_elements(model, body, storey, placement, variant)
    return model


def write_context_ifc4_georef(out: Path) -> Path:
    path = out / "context_ifc4_georef.ifc"
    _ifc4_model("IFC4", IFC4_LABEL, georeferenced=True).write(path)
    return path


def write_context_ifc4_local(out: Path) -> Path:
    path = out / "context_ifc4_local.ifc"
    _ifc4_model("IFC4", IFC4_LABEL, georeferenced=False).write(path)
    return path


def write_context_ifc4_variant(path: Path) -> Path:
    """The georeferenced IFC4 model with wall C moved 0.5 m along x, wall B removed and wall D added."""
    _ifc4_model("IFC4", IFC4_LABEL, georeferenced=True, variant=True).write(path)
    return path


def write_context_ifc2x3(out: Path) -> Path:
    path = out / "context_ifc2x3.ifc"
    _ifc4_model("IFC2X3", "ifc2x3-sample", georeferenced=False).write(path)
    return path


def write_context_ifc43_bridge(out: Path) -> Path:
    """A 30 m girder bridge along its x axis: footings and piers at 5 m and 25 m, two girders and a deck on
    them, a railing on each edge, and an embankment before its start."""
    path = out / "context_ifc43_bridge.ifc"
    model = _Model("IFC4X3_ADD2", "bridge-sample")
    project, context, body = model.project("Sample bridge project")
    model.georeference(context, BRIDGE_E, BRIDGE_N, BRIDGE_H, BRIDGE_ANGLE_DEG, 1.0)
    bridge, placement = _spatial(model, project, facility="IfcBridge")
    elements = []
    for index, x in enumerate((5.0, 25.0), start=1):
        elements.append(
            model.element(
                "IfcFooting",
                f"Footing {index}",
                body,
                placement,
                (x, 0.0, -1.0),
                (3.0, 7.0, 1.0),
                (0.0, 0.0),
                PredefinedType="PAD_FOOTING",
            )
        )
        elements.append(
            model.element(
                "IfcColumn",
                f"Pier {index}",
                body,
                placement,
                (x, 0.0, 0.0),
                (1.2, 5.0, 4.8),
                (0.0, 0.0),
                PredefinedType="PIERSTEM",
            )
        )
    for index, y in enumerate((-1.8, 1.8), start=1):
        elements.append(
            model.element(
                "IfcBeam",
                f"Girder {index}",
                body,
                placement,
                (0.0, y, 4.8),
                (30.0, 0.6, 1.2),
                (15.0, 0.0),
                PredefinedType="GIRDER_SEGMENT",
            )
        )
    elements.append(
        model.element(
            "IfcSlab",
            "Deck",
            body,
            placement,
            (0.0, 0.0, 6.0),
            (30.0, 8.0, 0.35),
            (15.0, 0.0),
            PredefinedType="FLOOR",
        )
    )
    for index, y in enumerate((-3.85, 3.85), start=1):
        elements.append(
            model.element(
                "IfcRailing",
                f"Railing {index}",
                body,
                placement,
                (0.0, y, 6.35),
                (30.0, 0.1, 1.1),
                (15.0, 0.0),
                PredefinedType="GUARDRAIL",
            )
        )
    elements.append(
        model.element(
            "IfcGeographicElement",
            "Embankment",
            body,
            placement,
            (-6.0, 0.0, 0.0),
            (6.0, 10.0, 1.5),
            (0.0, 0.0),
            PredefinedType="TERRAIN",
        )
    )
    model.contain(bridge, elements, "bridge")
    model.write(path)
    return path


BOX_CLASSES = ("IfcWall", "IfcSlab", "IfcColumn", "IfcBeam", "IfcBuildingElementProxy")


def write_boxes(path: Path, count: int) -> Path:
    """`count` boxes of 1 m on a 2 m grid, in one storey of a georeferenced IFC4 model, their classes taken
    from BOX_CLASSES in turn (criterion 8's budget model). Each box has its own placement, solid and
    representation; the solids share one profile, frame and direction."""
    model = _Model("IFC4", f"boxes-{count}")
    project, context, body = model.project("Sample box project")
    model.georeference(context, GEOREF_E, GEOREF_N, GEOREF_H, 0.0, 1.0)
    storey, placement = _spatial(model, project)
    profile = model.create(
        "IfcRectangleProfileDef",
        ProfileType="AREA",
        Position=model.create(
            "IfcAxis2Placement2D", Location=model.create("IfcCartesianPoint", Coordinates=(0.5, 0.5))
        ),
        XDim=1.0,
        YDim=1.0,
    )
    frame = model.axis()
    up = model.direction((0.0, 0.0, 1.0))
    side = math.ceil(math.sqrt(count))
    elements = []
    for index in range(count):
        row, column = divmod(index, side)
        solid = model.create(
            "IfcExtrudedAreaSolid", SweptArea=profile, Position=frame, ExtrudedDirection=up, Depth=1.0
        )
        shape = model.create(
            "IfcShapeRepresentation",
            ContextOfItems=body,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=(solid,),
        )
        elements.append(
            model.root(
                BOX_CLASSES[index % len(BOX_CLASSES)],
                f"Box {index}",
                ObjectPlacement=model.placement(placement, (2.0 * column, 2.0 * row, 0.0)),
                Representation=model.create("IfcProductDefinitionShape", Representations=(shape,)),
            )
        )
    model.contain(storey, elements, "storey")
    model.write(path)
    return path


# --- T-223 B: the alignment fixtures ---------------------------------------------------------------------


class HorizontalBuild(NamedTuple):
    """One horizontal segment: its type, its signed radii (positive to the left, 0 for none) and its length.
    The start point and direction follow from the segment before it."""

    kind: str
    start_radius: float
    end_radius: float
    length: float


class VerticalBuild(NamedTuple):
    """One vertical segment from its distance along: its type, horizontal length and grades. The start height
    follows from the segment before it. `kind` is written as `COYPU_Design.VerticalCurveKind` when set."""

    kind: str
    length: float
    start_gradient: float
    end_gradient: float
    curve_kind: str | None = None


class CantBuild(NamedTuple):
    """One cant segment from its distance along: its type, horizontal length and the rails' cant (m) at its
    start and, for a transition, at its end."""

    kind: str
    length: float
    left: float
    right: float
    left_end: float | None = None
    right_end: float | None = None


class AlignmentBuild(NamedTuple):
    """The build script of one synthetic alignment, in model coordinates (metres and radians)."""

    name: str
    start: tuple[float, float]
    direction: float
    height: float
    station_start: float
    horizontal: tuple[HorizontalBuild, ...]
    vertical: tuple[VerticalBuild, ...]
    cant: tuple[CantBuild, ...] = ()
    rail_head_distance: float = 1.5
    breaks: tuple[tuple[float, float, float], ...] = ()  # (distance along, station back, station ahead)
    geometry: bool = True  # False writes the business logic only, with one start referent and no placement


ALIGNMENT_CRS = "EPSG:5514"
ALIGNMENT_E = -745000.0
ALIGNMENT_N = -1037000.0
ALIGNMENT_H = 200.0
ROTATED_ANGLE_DEG = 30.0

LOW_RAIL = AlignmentBuild(
    name="Sample low rail",
    start=(0.0, 0.0),
    direction=0.0,
    height=10.0,
    station_start=500.0,
    horizontal=(
        HorizontalBuild("LINE", 0.0, 0.0, 100.0),
        HorizontalBuild("BLOSSCURVE", 0.0, 400.0, 80.0),
        HorizontalBuild("CIRCULARARC", 400.0, 400.0, 150.0),
        HorizontalBuild("CUBIC", 400.0, 0.0, 60.0),
        HorizontalBuild("LINE", 0.0, 0.0, 120.0),
        HorizontalBuild("BLOSSCURVE", 0.0, -300.0, 70.0),
        HorizontalBuild("CIRCULARARC", -300.0, -300.0, 100.0),
        HorizontalBuild("CLOTHOID", -300.0, -600.0, 50.0),
        HorizontalBuild("CLOTHOID", -600.0, 0.0, 60.0),
        HorizontalBuild("LINE", 0.0, 0.0, 100.0),
        HorizontalBuild("CUBIC", 0.0, -350.0, 50.0),
        HorizontalBuild("CIRCULARARC", -350.0, -350.0, 60.0),
    ),
    vertical=(
        VerticalBuild("CONSTANTGRADIENT", 200.0, 0.005, 0.005),
        VerticalBuild("PARABOLICARC", 200.0, 0.005, -0.003),
        VerticalBuild("CONSTANTGRADIENT", 150.0, -0.003, -0.003),
        VerticalBuild("CIRCULARARC", 120.0, -0.003, 0.009),
        VerticalBuild("CONSTANTGRADIENT", 130.0, 0.009, 0.009),
        VerticalBuild("CONSTANTGRADIENT", 200.0, 0.002, 0.002),
    ),
    cant=(
        CantBuild("CONSTANTCANT", 100.0, 0.0, 0.0),
        CantBuild("LINEARTRANSITION", 80.0, 0.0, 0.0, 0.0, 0.06),
        CantBuild("CONSTANTCANT", 150.0, 0.0, 0.06),
        CantBuild("LINEARTRANSITION", 60.0, 0.0, 0.06, 0.0, 0.0),
        CantBuild("CONSTANTCANT", 120.0, 0.0, 0.0),
        CantBuild("BLOSSCURVE", 70.0, 0.0, 0.0, 0.05, 0.0),
        CantBuild("CONSTANTCANT", 100.0, 0.05, 0.0),
        CantBuild("LINEARTRANSITION", 110.0, 0.05, 0.0, 0.0, 0.0),
        CantBuild("CONSTANTCANT", 210.0, 0.0, 0.0),
    ),
)
"""Every horizontal type, all but the clothoid in both directions (the centreline's is the other), every
vertical type and every cant type on the low rail: the outer rail of a left curve is the right one."""

CENTRELINE = AlignmentBuild(
    name="Sample centreline",
    start=(200.0, 500.0),
    direction=0.5,
    height=20.0,
    station_start=1200.0,
    horizontal=(
        HorizontalBuild("LINE", 0.0, 0.0, 100.0),
        HorizontalBuild("CLOTHOID", 0.0, 250.0, 60.0),
        HorizontalBuild("CIRCULARARC", 250.0, 250.0, 80.0),
        HorizontalBuild("CLOTHOID", 250.0, 0.0, 60.0),
        HorizontalBuild("LINE", 0.0, 0.0, 100.0),
    ),
    vertical=(
        VerticalBuild("CONSTANTGRADIENT", 150.0, 0.01, 0.01),
        VerticalBuild("PARABOLICARC", 100.0, 0.01, -0.005, "circular"),
        VerticalBuild("CONSTANTGRADIENT", 150.0, -0.005, -0.005),
    ),
    cant=(
        CantBuild("CONSTANTCANT", 100.0, 0.0, 0.0),
        CantBuild("LINEARTRANSITION", 60.0, 0.0, 0.0, -0.045, 0.045),
        CantBuild("CONSTANTCANT", 80.0, -0.045, 0.045),
        CantBuild("BLOSSCURVE", 60.0, -0.045, 0.045, 0.0, 0.0),
        CantBuild("CONSTANTCANT", 100.0, 0.0, 0.0),
    ),
    geometry=False,
)
"""A left curve with the centreline pivot (the outer, right, rail up by half and the inner down by half) and a
parabolic vertical curve that records the kernel's circular kind. Its cant keeps the mean of the rails at 0,
which ifcopenshell 0.8.5's `_map_linear_transition` divides by, so it is written without geometry: the
business logic and a start referent without a placement."""

WITH_BREAK = AlignmentBuild(
    name="Sample break",
    start=(0.0, 0.0),
    direction=0.0,
    height=5.0,
    station_start=1000.0,
    horizontal=(
        HorizontalBuild("LINE", 0.0, 0.0, 300.0),
        HorizontalBuild("CIRCULARARC", 500.0, 500.0, 200.0),
        HorizontalBuild("LINE", 0.0, 0.0, 300.0),
    ),
    vertical=(VerticalBuild("CONSTANTGRADIENT", 800.0, 0.004, 0.004),),
    breaks=((400.0, 1400.0, 1450.0),),
)
"""A chainage break 400 m along: 1400 back, 1450 ahead."""

WITH_SINE = AlignmentBuild(
    name="Sample sine",
    start=(0.0, 0.0),
    direction=0.0,
    height=5.0,
    station_start=0.0,
    horizontal=(
        HorizontalBuild("LINE", 0.0, 0.0, 100.0),
        HorizontalBuild("SINECURVE", 0.0, 300.0, 80.0),
        HorizontalBuild("CIRCULARARC", 300.0, 300.0, 100.0),
    ),
    vertical=(VerticalBuild("CONSTANTGRADIENT", 280.0, 0.0, 0.0),),
)
"""A sine transition, which the kernel does not represent: segment 1 of the horizontal layout."""


def kernel_element(kind: str, x: float, y: float, direction: float, rs: float, re: float, length: float):
    """The kernel element of one horizontal segment (model coordinates). A sine curve has none: its end is
    taken from a clothoid of the same radii, which is only where the next segment starts."""
    from coypu_kernel.geometry.arc import CircularArc
    from coypu_kernel.geometry.bloss import BlossCurve
    from coypu_kernel.geometry.clothoid import Clothoid
    from coypu_kernel.geometry.cubic_parabola import CubicParabola
    from coypu_kernel.geometry.line import Line

    def k(radius: float) -> float:
        return 0.0 if radius == 0.0 else 1.0 / radius

    if kind == "LINE":
        return Line(x, y, direction, length)
    if kind == "CIRCULARARC":
        return CircularArc(x, y, direction, length, k(rs))
    if kind in ("CLOTHOID", "SINECURVE"):
        return Clothoid(x, y, direction, length, k(rs), k(re))
    if kind == "BLOSSCURVE":
        return BlossCurve(x, y, direction, length, k(rs), k(re))
    if kind == "CUBIC":
        signed = rs if rs != 0.0 else re
        return CubicParabola(x, y, direction, length, abs(signed), math.copysign(1.0, signed), rs != 0.0)
    raise ValueError(kind)


def horizontal_chain(build: AlignmentBuild) -> list[tuple[HorizontalBuild, float, float, float]]:
    """Each horizontal segment with its start point and direction: the end of the one before it."""
    x, y = build.start
    direction = build.direction
    chain = []
    for segment in build.horizontal:
        chain.append((segment, x, y, direction))
        element = kernel_element(
            segment.kind, x, y, direction, segment.start_radius, segment.end_radius, segment.length
        )
        end = element.end
        x, y, direction = float(end[0]), float(end[1]), float(element.heading_end)
    chain.append((HorizontalBuild("LINE", 0.0, 0.0, 0.0), x, y, direction))
    return chain


def vertical_chain(build: AlignmentBuild) -> list[tuple[VerticalBuild, float, float]]:
    """Each vertical segment with its distance along and start height: the end of the one before it, by the
    parabola of its grades (the kernel evaluates a circular curve as that parabola)."""
    distance, height = 0.0, build.height
    chain = []
    for segment in build.vertical:
        chain.append((segment, distance, height))
        height += (
            segment.start_gradient * segment.length
            + (segment.end_gradient - segment.start_gradient) * segment.length / 2.0
        )
        distance += segment.length
    last = build.vertical[-1]
    chain.append(
        (VerticalBuild("CONSTANTGRADIENT", 0.0, last.end_gradient, last.end_gradient), distance, height)
    )
    return chain


def cant_chain(build: AlignmentBuild) -> list[tuple[CantBuild, float]]:
    """Each cant segment with its distance along, then the zero-length closing segment."""
    distance = 0.0
    chain = []
    for segment in build.cant:
        chain.append((segment, distance))
        distance += segment.length
    if build.cant:
        last = build.cant[-1]
        left = last.left if last.left_end is None else last.left_end
        right = last.right if last.right_end is None else last.right_end
        chain.append((CantBuild("CONSTANTCANT", 0.0, left, right), distance))
    return chain


def _replace_last_segment(model: _Model, layout: Any, parameters: Any) -> None:
    """Sets the closing zero-length segment's parameters, which the API fills from its own geometry."""
    import ifcopenshell.api.alignment

    closing = ifcopenshell.api.alignment.get_layout_segments(layout)[-1]
    old = closing.DesignParameters
    closing.DesignParameters = parameters
    model.ifc.remove(old)


def _alignment(model: _Model, build: AlignmentBuild) -> Any:
    """One alignment written through ifcopenshell's alignment API (`create` and `create_layout_segment`),
    which writes the business logic, the geometry and a station referent at every segment start."""
    import ifcopenshell.api.alignment
    import ifcopenshell.api.pset
    import ifcopenshell.util.element

    alignment = ifcopenshell.api.alignment.create(
        model.ifc,
        build.name,
        include_vertical=True,
        include_cant=bool(build.cant),
        include_geometry=build.geometry,
        start_station=build.station_start,
    )
    if not build.geometry:
        ifcopenshell.api.alignment.add_stationing_referent(
            model.ifc, alignment, 0.0, build.station_start, "Start", alignment
        )
    horizontal = ifcopenshell.api.alignment.get_horizontal_layout(alignment)
    vertical = ifcopenshell.api.alignment.get_vertical_layout(alignment)
    file = model.ifc
    chain = horizontal_chain(build)
    for segment, x, y, direction in chain[:-1]:
        parameters = file.create_entity(
            "IfcAlignmentHorizontalSegment",
            StartPoint=file.create_entity("IfcCartesianPoint", Coordinates=(x, y)),
            StartDirection=direction,
            StartRadiusOfCurvature=segment.start_radius,
            EndRadiusOfCurvature=segment.end_radius,
            SegmentLength=segment.length,
            PredefinedType=segment.kind,
        )
        ifcopenshell.api.alignment.create_layout_segment(file, horizontal, parameters)
    _, x, y, direction = chain[-1]
    _replace_last_segment(
        model,
        horizontal,
        file.create_entity(
            "IfcAlignmentHorizontalSegment",
            StartPoint=file.create_entity("IfcCartesianPoint", Coordinates=(x, y)),
            StartDirection=direction,
            StartRadiusOfCurvature=0.0,
            EndRadiusOfCurvature=0.0,
            SegmentLength=0.0,
            PredefinedType="LINE",
        ),
    )
    vchain = vertical_chain(build)
    for segment, distance, height in vchain:
        radius = None
        if segment.kind == "CIRCULARARC":
            radius = segment.length / abs(segment.end_gradient - segment.start_gradient)
        parameters = file.create_entity(
            "IfcAlignmentVerticalSegment",
            StartDistAlong=distance,
            HorizontalLength=segment.length,
            StartHeight=height,
            StartGradient=segment.start_gradient,
            EndGradient=segment.end_gradient,
            RadiusOfCurvature=radius,
            PredefinedType=segment.kind,
        )
        if segment.length == 0.0:
            _replace_last_segment(model, vertical, parameters)
            continue
        ifcopenshell.api.alignment.create_layout_segment(file, vertical, parameters)
        if segment.curve_kind is not None:
            created = ifcopenshell.api.alignment.get_layout_segments(vertical)[-2]
            pset = ifcopenshell.api.pset.add_pset(file, product=created, name="COYPU_Design")
            ifcopenshell.api.pset.edit_pset(
                file, pset=pset, properties={"VerticalCurveKind": segment.curve_kind}
            )
    if build.cant:
        cant = ifcopenshell.api.alignment.get_cant_layout(alignment)
        cant.RailHeadDistance = build.rail_head_distance
        for segment, distance in cant_chain(build):
            parameters = file.create_entity(
                "IfcAlignmentCantSegment",
                StartDistAlong=distance,
                HorizontalLength=segment.length,
                StartCantLeft=segment.left,
                EndCantLeft=segment.left_end,
                StartCantRight=segment.right,
                EndCantRight=segment.right_end,
                PredefinedType=segment.kind,
            )
            if segment.length == 0.0:
                _replace_last_segment(model, cant, parameters)
                continue
            ifcopenshell.api.alignment.create_layout_segment(file, cant, parameters)
    for distance, back, ahead in build.breaks:
        referent = ifcopenshell.api.alignment.add_stationing_referent(
            file, alignment, distance, ahead, f"Break {back:g}/{ahead:g}", alignment
        )
        found = ifcopenshell.util.element.get_pset(referent, "Pset_Stationing", should_inherit=False)
        ifcopenshell.api.pset.edit_pset(
            file, pset=file.by_id(found["id"]), properties={"IncomingStation": back}
        )
    return alignment


def _alignment_model(label: str, builds: Sequence[AlignmentBuild], angle_deg: float = 0.0) -> _Model:
    """An IFC4X3_ADD2 model in metres and radians, georeferenced to EPSG:5514 at (ALIGNMENT_E, ALIGNMENT_N,
    ALIGNMENT_H) turned by `angle_deg` with the scale 1, holding the alignments of `builds`. Every GlobalId
    the API drew at random is replaced by one from the label and the object's place in the file."""
    model = _Model("IFC4X3_ADD2", label)
    project, context, _body = model.project("Sample alignment project")
    model.create(
        "IfcGeometricRepresentationSubContext",
        ContextIdentifier="Axis",
        ContextType="Model",
        ParentContext=context,
        TargetView="MODEL_VIEW",
    )
    model.georeference(context, ALIGNMENT_E, ALIGNMENT_N, ALIGNMENT_H, angle_deg, 1.0)
    site = model.root(
        "IfcSite", "Sample site", ObjectPlacement=model.placement(None), CompositionType="ELEMENT"
    )
    model.aggregate(project, [site], "project")
    for build in builds:
        _alignment(model, build)
    for relation in model.ifc.by_type("IfcRelationship"):
        if relation.is_a("IfcRelNests"):  # a nest is ordered: the segments' order is the layout's
            continue
        for index, value in enumerate(relation):  # the API fills an unordered relation in set order
            if isinstance(value, tuple) and value and all(hasattr(item, "is_a") for item in value):
                relation[index] = sorted(value, key=lambda item: item.id())
    for index, root in enumerate(sorted(model.ifc.by_type("IfcRoot"), key=lambda item: item.id())):
        root.GlobalId = model.guid(f"root/{index}")
    for alignment in model.ifc.by_type("IfcAlignment"):
        alignment.GlobalId = model.guid(f"alignment/{alignment.Name}")
    return model


def alignment_global_id(label: str, name: str) -> str:
    """The GlobalId the fixture `label` gives its alignment `name`."""
    import ifcopenshell.guid

    return ifcopenshell.guid.compress(uuid.uuid5(NAMESPACE, f"{label}/alignment/{name}").hex)


ALL_TYPES_LABEL = "alignment-all-types"
BREAK_LABEL = "alignment-break"
SINE_LABEL = "alignment-sine"
ROTATED_LABEL = "alignment-rotated"


def write_alignment_all_types(out: Path) -> Path:
    path = out / "alignment_all_types.ifc"
    _alignment_model(ALL_TYPES_LABEL, (LOW_RAIL, CENTRELINE)).write(path)
    return path


def write_alignment_break(out: Path) -> Path:
    path = out / "alignment_break.ifc"
    _alignment_model(BREAK_LABEL, (WITH_BREAK,)).write(path)
    return path


def write_alignment_sine(out: Path) -> Path:
    path = out / "alignment_sine.ifc"
    _alignment_model(SINE_LABEL, (WITH_SINE,)).write(path)
    return path


def write_alignment_rotated(out: Path) -> Path:
    """The low-rail alignment under a map conversion turned by ROTATED_ANGLE_DEG (30°), scale 1."""
    path = out / "alignment_rotated.ifc"
    _alignment_model(ROTATED_LABEL, (LOW_RAIL,), ROTATED_ANGLE_DEG).write(path)
    return path


def rotated_world_point(model_xy: Sequence[float]) -> tuple[float, float]:
    """Where a model point of the rotated fixture lands in EPSG:5514: E, N."""
    x, y = (float(value) for value in model_xy)
    angle = math.radians(ROTATED_ANGLE_DEG)
    cos, sin = math.cos(angle), math.sin(angle)
    return ALIGNMENT_E + cos * x - sin * y, ALIGNMENT_N + sin * x + cos * y


FIXTURES: dict[str, Callable[[Path], Path]] = {
    "context_ifc4_georef.ifc": write_context_ifc4_georef,
    "context_ifc4_local.ifc": write_context_ifc4_local,
    "context_ifc43_bridge.ifc": write_context_ifc43_bridge,
    "context_ifc2x3.ifc": write_context_ifc2x3,
    "alignment_all_types.ifc": write_alignment_all_types,
    "alignment_break.ifc": write_alignment_break,
    "alignment_sine.ifc": write_alignment_sine,
    "alignment_rotated.ifc": write_alignment_rotated,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic IFC fixtures.")
    parser.add_argument("--out", type=Path, default=OUT, help="the folder to write (default: the fixtures)")
    args = parser.parse_args(argv)
    for name, write in FIXTURES.items():
        path = write(args.out)
        print(f"wrote {name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
