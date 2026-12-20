"""T-224 B, contract 5 and acceptance 5 and 6: the placed objects of the IFC export.

The Kralupy model of `ifc_b_support` is exported through `ifc.export`. A track-anchored object's
`CartesianPosition` is compared with the world pose the viewport gives it (`placement_scene.poses`), and its
distance expression is evaluated by the kernel on the alignment read back from the file. The containers are
also tested on a small file made here, for the class the model has no object of.
"""

from __future__ import annotations

import uuid
from collections import Counter

import numpy as np
import pytest

from coypu_document import placement_rows
from coypu_io_ifc import elements_objects, spatial
from coypu_io_ifc.alignment_import import alignments_of
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id, global_id_for_path
from coypu_io_ifc.psets import PropertyWriter
from coypu_io_ifc.view import EntityInfo, ObjectPose, ProjectInfo
from coypu_kernel.lrs import frames
from coypu_server import placement_scene
from coypu_server.ifc_view import snapshot_of
from ifc_b_support import BModel, build, export_file

ifcopenshell = pytest.importorskip("ifcopenshell")
element_util = pytest.importorskip("ifcopenshell.util.element")

POSITION_TOLERANCE_M = 1e-6
AXIS_TOLERANCE = 1e-9
TIME = "2026-12-19T10:00:00"


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    built = build(tmp_path_factory.mktemp("objects_model"), junctions=False)
    try:
        out = tmp_path_factory.mktemp("objects_export") / "kralupy_objects.ifc"
        reply = export_file(built, out)
        assert reply["deferred"] == [] and reply["unmapped"] == []
        yield built, ifcopenshell.open(str(out))
    finally:
        built.close()


def _record(built: BModel, object_id: str) -> placement_rows.ObjectRecord:
    return placement_rows.object_of(built.project.design[object_id].data)


def _world(built: BModel, object_id: str) -> np.ndarray:
    record = _record(built, object_id)
    flat = placement_scene.Library(built.project).flattened(record.ref, record.refs, record.parameter_map())
    world, ok = placement_scene.poses(built.project, [(record.placement, flat.root.follows)])
    assert ok[0]
    return world[0]


def _base(built: BModel) -> np.ndarray:
    base = built.project.base_point
    return np.zeros(3) if base is None else np.array([base.easting, base.northing, base.height])


def _product(built: BModel, file, object_id: str):
    return file.by_guid(global_id(_record(built, object_id).guid))


def _vector(direction) -> np.ndarray:
    ratios = np.asarray(direction.DirectionRatios, dtype=np.float64)
    return ratios / np.linalg.norm(ratios)


# --- acceptance 5 -------------------------------------------------------------------------------------------


def test_the_seeded_objects_cartesian_position_is_their_world_pose(kralupy):
    built, file = kralupy
    base = _base(built)
    assert len(built.seeded) == 200
    for object_id in built.seeded:
        product = _product(built, file, object_id)
        placement = product.ObjectPlacement
        assert placement.is_a("IfcLinearPlacement"), object_id
        cartesian = placement.CartesianPosition
        world = _world(built, object_id)
        location = np.asarray(cartesian.Location.Coordinates, dtype=np.float64) + base
        assert np.max(np.abs(location - world[:3, 3])) <= POSITION_TOLERANCE_M, object_id
        assert np.allclose(_vector(cartesian.Axis), world[:3, 2], rtol=0.0, atol=AXIS_TOLERANCE)
        assert np.allclose(_vector(cartesian.RefDirection), world[:3, 0], rtol=0.0, atol=AXIS_TOLERANCE)


def test_the_distance_expression_on_the_exported_alignment_gives_the_same_pose(kralupy):
    """Mutant B: the distance expression given the station. A quarter of the objects stand on the parallel
    track, whose stations start at 4 000 m. The placement's Axis and RefDirection are the object's world axes
    (T-251 contract 1)."""
    built, file = kralupy
    read = alignments_of(file)
    by_curve = {}
    for alignment in file.by_type("IfcAlignment"):
        curve = next(
            rep.Items[0]
            for rep in alignment.Representation.Representations
            if rep.RepresentationType == "Curve3D"
        )
        imported = next(item for item in read.alignments if item.global_id == alignment.GlobalId)
        by_curve[curve.id()] = imported.alignment
    origin = np.asarray(read.origin, dtype=np.float64)
    off_start = 0
    for object_id in built.seeded:
        relative = _product(built, file, object_id).ObjectPlacement.RelativePlacement
        expression = relative.Location
        alignment = by_curve[expression.BasisCurve.id()]
        off_start += alignment.station_start != 0.0
        s = alignment.station_start + float(expression.DistanceAlong.wrappedValue)
        frame = frames(alignment, np.array([s]))
        point = (
            frame.origin[0]
            + expression.OffsetLateral * frame.left[0]
            + expression.OffsetVertical * frame.up[0]
            + expression.OffsetLongitudinal * frame.tangent[0]
        )
        if not read.georeferenced:
            point = point + origin
        world = _world(built, object_id)
        assert np.max(np.abs(point - world[:3, 3])) <= POSITION_TOLERANCE_M, object_id
        assert np.allclose(_vector(relative.Axis), world[:3, 2], rtol=0.0, atol=AXIS_TOLERANCE)
        assert np.allclose(_vector(relative.RefDirection), world[:3, 0], rtol=0.0, atol=AXIS_TOLERANCE)
    assert off_start >= 40


def test_a_world_anchored_object_is_placed_relative_to_the_site(kralupy):
    built, file = kralupy
    product = _product(built, file, built.world)
    placement = product.ObjectPlacement
    assert placement.is_a("IfcLocalPlacement")
    (site,) = file.by_type("IfcSite")
    assert placement.PlacementRelTo == site.ObjectPlacement
    world = _world(built, built.world)
    location = np.asarray(placement.RelativePlacement.Location.Coordinates, dtype=np.float64) + _base(built)
    assert np.max(np.abs(location - world[:3, 3])) <= POSITION_TOLERANCE_M
    assert np.allclose(_vector(placement.RelativePlacement.RefDirection), world[:3, 0], atol=AXIS_TOLERANCE)
    assert element_util.get_container(product) == site


def test_identical_masts_share_one_representation_map(kralupy):
    built, file = kralupy
    array = built.generators["array"]
    masts = [
        _product(built, file, row_id)
        for row_id, row in built.project.design.items()
        if row.kind == placement_rows.OBJECT_KIND and _record(built, row_id).generator == array
    ]
    assert len(masts) >= 20
    sources = Counter()
    for mast in masts:
        (representation,) = mast.Representation.Representations
        (item,) = representation.Items
        assert item.is_a("IfcMappedItem")
        sources[item.MappingSource.id()] += 1
    assert sources.most_common(1)[0][1] >= 20
    maps = {item.MappingSource.id() for item in file.by_type("IfcMappedItem")}
    assert len(file.by_type("IfcRepresentationMap")) >= len(maps)


# --- contract 5 ---------------------------------------------------------------------------------------------


def _part_of(product) -> object:
    return element_util.get_container(product)


def test_each_object_is_in_its_container(kralupy):
    built, file = kralupy
    design = str(uuid.UUID(built.model.design_id))
    namespace = str(uuid.UUID(built.project.project_id))
    lineside = file.by_guid(global_id_for_path(namespace, elements_objects.lineside_path(design)))
    assert (lineside.PredefinedType, element_util.get_aggregate(lineside).is_a()) == (
        "LINESIDE",
        "IfcRailway",
    )
    mast = _product(built, file, built.seeded[0])
    assert _part_of(mast) == lineside
    platform_id = built.generators["example_platform"]
    platform = file.by_guid(global_id_for_path(namespace, elements_objects.platform_path(platform_id)))
    assert (platform.PredefinedType, platform.ObjectType) == ("USERDEFINED", "PLATFORM")
    sections = [
        _product(built, file, row_id)
        for row_id, row in built.project.design.items()
        if row.kind == placement_rows.OBJECT_KIND and _record(built, row_id).generator == platform_id
    ]
    assert sections and all(_part_of(item) == platform for item in sections)
    assert all(item.is_a("IfcSlab") and item.Representation is not None for item in sections)


def test_an_assembly_is_a_mast_that_aggregates_its_parts_by_their_paths(kralupy):
    built, file = kralupy
    namespace = str(uuid.UUID(built.project.project_id))
    rule = built.generators["example_catenary"]
    assemblies = [
        row_id
        for row_id, row in built.project.design.items()
        if row.kind == placement_rows.OBJECT_KIND
        and _record(built, row_id).generator == rule
        and _record(built, row_id).ref_kind == "assembly"
    ]
    assert assemblies
    for row_id in assemblies:
        product = _product(built, file, row_id)
        assert (product.is_a(), product.PredefinedType) == ("IfcElementAssembly", "MAST")
        parts = element_util.get_parts(product)
        assert len(parts) >= 2
        record = _record(built, row_id)
        flat = placement_scene.Library(built.project).flattened(
            record.ref, record.refs, record.parameter_map()
        )
        expected = {
            global_id_for_path(namespace, elements_objects.assembly_part_path(row_id, instance.part))
            for instance in flat.instances
        }
        assert {part.GlobalId for part in parts} == expected
        for part in parts:
            assert part.ObjectPlacement.PlacementRelTo == product.ObjectPlacement
            identity = element_util.get_psets(part)["COYPU_Identity"]["EntityId"]
            assert uuid.UUID(identity) == uuid.UUID(row_id)


def test_wire_spans_are_contact_wire_segments_in_the_lineside_part(kralupy):
    built, file = kralupy
    wires = file.by_type("IfcCableSegment")
    assert wires
    for wire in wires:
        assert wire.PredefinedType == "CONTACTWIRESEGMENT"
        assert _part_of(wire).PredefinedType == "LINESIDE"


def test_a_generated_object_names_its_generator_and_slot(kralupy):
    built, file = kralupy
    array = built.generators["array"]
    for row_id, row in built.project.design.items():
        if row.kind != placement_rows.OBJECT_KIND or _record(built, row_id).generator != array:
            continue
        record = _record(built, row_id)
        design = element_util.get_psets(_product(built, file, row_id))["COYPU_Design"]
        assert uuid.UUID(design["Generator"]) == uuid.UUID(array)
        assert design["Slot"] == record.slot


def test_regenerating_the_catenary_array_keeps_every_masts_global_id(kralupy, tmp_path):
    """Mutant B: a mast's GlobalId taken from its slot index alone. A second array, on the parallel track,
    has the same slot keys. Every object's GlobalId is its guid's, the GlobalIds are unique, and a mast that
    keeps its slot keeps its GlobalId."""
    built, _file = kralupy
    array = built.generators["array"]

    def masts() -> dict[str, str]:
        view = snapshot_of(built.project, None)
        out = tmp_path / f"masts_{len(list(tmp_path.iterdir()))}.ifc"
        export(view, out, ExportOptions(time=TIME, overwrite=True))
        file = ifcopenshell.open(str(out))
        found = {}
        for row_id, row in built.project.design.items():
            if row.kind != placement_rows.OBJECT_KIND:
                continue
            record = _record(built, row_id)
            product = file.by_guid(global_id(record.guid))
            assert element_util.get_psets(product)["COYPU_Identity"]["EntityId"] == str(uuid.UUID(row_id))
            if record.generator == array:
                found[record.slot] = product.GlobalId
        products = file.by_type("IfcProduct")
        assert len({product.GlobalId for product in products}) == len(products)
        return found

    second = {
        "kind": "array",
        "alignment": built.model.parallel_id,
        "s_from": 4200.0,
        "s_to": 4800.0,
        "spacing": 50.0,
    }
    built.call(
        "generator.create", {"kind": "array", "ref": "catenary_mast_h", "spec": second, "name": "second"}
    )
    before = masts()
    spec = {
        "kind": "array",
        "alignment": built.model.design_id,
        "s_from": 3900.0,
        "s_to": 6500.0,
        "spacing": 50.0,
    }
    built.call("generator.set", {"id": array, "spec": spec})
    after = masts()
    assert len(after) > len(before)
    assert {slot: after[slot] for slot in before} == before


def test_an_item_of_a_track_element_class_goes_in_its_tracks_part():
    """No starter item is a track element; a small file tests the rule."""
    project = ProjectInfo("0b1e0000-0000-4000-8000-000000000001", "objects", "EPSG:5514", None, None)
    track = "0b1e0000-0000-4000-8000-0000000000a1"
    file = spatial.new_file(ifcopenshell, "test", TIME, "objects.ifc")
    skeleton = spatial.build(file, project, {"heavy_rail"})
    part = spatial.add_part(skeleton, track, "IfcRailwayPart", "TRACK", "Track")
    writer = elements_objects.ObjectWriter(
        skeleton, PropertyWriter(file, skeleton.project_id), np.zeros(3), {}, {}, "Base", 0
    )
    pose = ObjectPose(world=np.eye(4), track=track)
    entity = EntityInfo(
        id="0b1e0000-0000-4000-8000-0000000000b1", kind="object", role="item", name="x", pose=pose
    )
    assert writer.container(entity, "IfcTrackElement") == part
    lineside = writer.container(entity, "IfcColumn")
    assert (lineside.is_a(), lineside.PredefinedType) == ("IfcRailwayPart", "LINESIDE")
    world = EntityInfo(id="0b1e0000-0000-4000-8000-0000000000b2", kind="object", role="item", name="y")
    assert writer.container(world, "IfcColumn") == skeleton.site
