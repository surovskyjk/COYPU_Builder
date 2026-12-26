"""The wire rule of ADR 0026 §3 (T-233, Part A): every float32 position a display method sends is tile-local,
or relative to a float64 origin that comes with it, or is one of the documented exceptions (frame and run
tables, the previews and ghosts). `DISPLAY_PAYLOADS` classes every method that returns blobs; a method added
later without a row fails `test_every_blob_method_is_classed`.

The classes:
- `tile_origin`: each chunk's positions are relative to that chunk's `tile_origin`;
- `origin`: the positions are relative to the `origin` of the group, tile or mesh the reply names;
- `table`: float32 relative to the project base point, bounded by ADR 0026 §3's static error (the frame and
  run tables, and the ghosts and previews);
- `none`: the blob carries no world position (speeds, heights, images, an item's own frame, an assembly's
  frame);
- `f64`: float64 relative to the base point (`camera_path.bake`'s positions, T-235 B).
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
import msgspec
import numpy as np

from coypu_io_gis.pointcloud import register_pointcloud_readers
from coypu_io_gis.realitymesh import register_reality_mesh_readers
from coypu_io_gis.sources import registry
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_protocol import messages as wire
from coypu_protocol.spec import BlobSpec, MethodSpec, Stability
from coypu_server import placement_scene
from coypu_server.context import tile_of
from fixtures.synthetic.junctions import point_on
from fixtures.synthetic.placement import bend_session, call, kralupy, ok, rows_of
from fixtures.synthetic.scan import station_scan, write_las
from fixtures.synthetic.survey_mesh import survey, write_glb
from fixtures.synthetic.systems import activate, rule_params
from fixtures.synthetic.vector import write_geojson

BRIDGE = "bridge_beam_spans_max30"
TURNOUT = "heavy_rail_turnout_r500_1in12"

CLASSES = frozenset({"tile_origin", "origin", "table", "none", "f64"})

DISPLAY_PAYLOADS: dict[str, str] = {
    "alignment.frame_table": "table",
    "alignment.track_mesh": "tile_origin",
    "alignment.ground_profile": "none",
    "terrain.tile": "none",
    "context.tile": "origin",
    "context.mesh": "origin",
    "basemap.get": "origin",
    "imagery.tile": "none",
    "speeds.get": "none",
    "run.get": "none",
    "view.capture": "none",
    "view.capture_result": "none",
    "design.preview": "table",
    "design.get": "table",
    "object.preview": "table",
    "generator.preview": "table",
    "object.mesh": "none",
    "object.instances": "origin",
    "structure.preview": "origin",
    "structure.mesh": "origin",
    "cable.scene": "origin",
    "drainage.scene": "origin",
    "drainage.preview": "origin",
    "junction.preview": "table",
    "generator.mesh": "tile_origin",
    "junction.mesh": "tile_origin",
    "assembly.preview": "none",
    "dxf.preview": "none",  # T-283: a dialog's plan picture about the drawing's middle, never in the 3D view
    "drawing.compose": "none",  # T-215 B: paper millimetres, bounded by the sheet, and PNG bytes
    "drawing.font": "none",  # the font file's bytes
    "review.snapshot": "none",  # T-229 A: PNG bytes
    "material.image": "none",  # T-278: a material's PNG or JPEG bytes
    "review.attach_snapshot": "none",
    "camera_path.bake": "f64",  # T-235 B: a camera path's poses, float64 relative to the base point
    "pointcloud.tiles": "f64",  # T-314: the tiles' origins, float64, and each tile's box from its own
    "pointcloud.tile": "origin",
    "realitymesh.tiles": "f64",  # T-319: the same for the photogrammetric meshes
    "realitymesh.tile": "origin",
    "pointcloud.section": "none",  # offsets and heights in the section's own frame
    "label.model": "f64",  # T-275: the kilometre marks of every track, float64 relative to the base point
}

# The far object of the precision checks: about 15 km from the base point, to the north-east.
FAR_OFFSET_M = 10500.0
MAX_TILE_LOCAL_M = 1024.0


def _blob_methods(specs: tuple[MethodSpec, ...] = wire.METHODS) -> set[str]:
    return {spec.name for spec in specs if spec.blobs}


def unclassed(specs: tuple[MethodSpec, ...], table: dict[str, str]) -> set[str]:
    """The methods that return blobs and have no row in `table`."""
    return _blob_methods(specs) - table.keys()


def test_every_blob_method_is_classed():
    assert unclassed(wire.METHODS, DISPLAY_PAYLOADS) == set()


def test_an_unclassed_blob_method_is_reported():
    planted = MethodSpec(
        name="planted.preview",
        summary="A method added without a row.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=None,
        blobs=(BlobSpec("positions", "<f4", "(n, 3)", "Positions."),),
    )
    assert unclassed((*wire.METHODS, planted), DISPLAY_PAYLOADS) == {"planted.preview"}


def test_no_row_names_a_method_without_blobs():
    assert DISPLAY_PAYLOADS.keys() - _blob_methods() == set()


def test_every_class_is_one_of_the_known_classes():
    assert set(DISPLAY_PAYLOADS.values()) <= CLASSES


def test_an_instance_group_defaults_to_the_origin_and_decodes_its_tile():
    bare = wire.InstanceGroupDTO(mesh_key="k", first=0, count=1)
    assert bare.tile == (0, 0)
    assert bare.origin == (0.0, 0.0, 0.0)
    decoded = msgspec.convert(
        {
            "mesh_key": "k",
            "first": 0,
            "count": 1,
            "object_ids": ["a"],
            "tile": [1, -2],
            "origin": [512.0, 0.0, -1024.0],
        },
        type=wire.InstanceGroupDTO,
    )
    assert decoded.tile == (1, -2)
    assert decoded.origin == (512.0, 0.0, -1024.0)


async def _far_object_session():
    """A bollard about 15 km from the base point, in a session whose base point is the bend's."""
    session, _design_id = await bend_session()
    base = session.project.base_point
    placed = await ok(
        session,
        "object.place",
        {
            "ref": "bollard",
            "placement": {
                "kind": "world",
                "e": base.easting + FAR_OFFSET_M,
                "n": base.northing + FAR_OFFSET_M,
                "h": 200.0,
            },
        },
    )
    return session, placed["object_id"]


async def test_object_instances_of_a_far_object_are_split_and_tile_local():
    """Criterion 1 of T-233: the far object's group comes with its tile and origin, and every translation in
    the blob is within 1 024 m of that origin, about 15 km from the base point."""
    session, object_id = await _far_object_session()
    reply, blobs = await call(session, "object.instances", {})
    assert len(reply["groups"]) == 1
    group = reply["groups"][0]
    assert list(group["object_ids"]) == [object_id]
    posed = placement_scene.scene(session.project, placement_scene.objects_of(session.project))
    world = posed.worlds[posed.ids.index(object_id)]
    assert tuple(group["tile"]) == tile_of((float(world[0, 3]), float(world[1, 3])))
    origin = np.asarray(group["origin"], dtype=np.float64)
    assert np.linalg.norm(origin) > 14000.0
    assert np.abs(rows_of(blobs)[:, :, 3]).max() <= MAX_TILE_LOCAL_M


async def test_object_instances_origin_plus_translation_is_the_backend_position():
    """A golden check of the far object: `origin + t`, in float64, matches the object's base-relative position
    in Godot axes within 1e-4 m (a float32 `t` of up to 1 024 m has a half-ULP of 6.1e-5 m)."""
    session, object_id = await _far_object_session()
    project = session.project
    reply, blobs = await call(session, "object.instances", {})
    group = reply["groups"][0]
    origin = np.asarray(group["origin"], dtype=np.float64)
    translation = origin + rows_of(blobs)[group["first"], :, 3]
    posed = placement_scene.scene(project, placement_scene.objects_of(project))
    world = posed.worlds[posed.ids.index(object_id)]
    expected = (world[:3, 3] - project.base_point.as_array()) @ placement_scene.GODOT_AXES.T
    assert np.allclose(translation, expected, rtol=0.0, atol=1e-4)


async def test_the_tile_request_keeps_the_far_group_with_its_origin():
    """The `tile` parameter keeps its meaning: asked for the far object's tile, it returns the same group,
    origin and rows."""
    session, _object_id = await _far_object_session()
    everything, everything_blobs = await call(session, "object.instances", {})
    group = everything["groups"][0]
    tiled, tiled_blobs = await call(session, "object.instances", {"tile": list(group["tile"])})
    assert tiled["groups"] == everything["groups"]
    assert np.array_equal(rows_of(tiled_blobs), rows_of(everything_blobs))


# The Kralupy far end, about 15 km from the base point: the audit's objects, junction, structure and swept
# generator sit on the design's last kilometre, which runs to station 18 185 m.
# the design's last kilometre, which runs to station 18 185 m.
FAR_STATION_M = 18000.0
TURNOUT_STATION_M = 17600.0
STRUCTURE_RANGE_M = (17900.0, 18150.0)
GENERATOR_RANGE_M = (17250.0, 17450.0)
BUILDING_HALF_M = 20.0
ORIGIN_METHODS = frozenset(
    name for name, kind in DISPLAY_PAYLOADS.items() if kind in ("tile_origin", "origin")
)


async def _far_kralupy(tmp_path: Path, monkeypatch) -> tuple:
    """Kralupy with an object, a junction, a structure, a swept platform, a building source and a base map at
    its far end. Returns the session, the design id, the ids of what was placed and the buildings' tile."""
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()
    register_builtin_readers()
    register_pointcloud_readers()
    register_reality_mesh_readers()
    session, design = await kralupy(tmp_path / "far.coypub")
    east, north, height = point_on(session, design, FAR_STATION_M)
    placed = await ok(
        session,
        "object.place",
        {"ref": "bollard", "placement": {"kind": "world", "e": east + 3.0, "n": north + 2.0, "h": height}},
    )
    junction = await ok(
        session,
        "junction.place",
        {"family": TURNOUT, "placement": {"main": design, "station": TURNOUT_STATION_M, "hand": "left"}},
    )
    structure = await ok(
        session,
        "structure.place",
        {
            "alignment_id": design,
            "s_from": STRUCTURE_RANGE_M[0],
            "s_to": STRUCTURE_RANGE_M[1],
            "family": BRIDGE,
        },
    )
    await activate(session, "heavy_rail")
    generator = await ok(
        session,
        "generator.create",
        rule_params("example_platform", [(design, *GENERATOR_RANGE_M)], side=1),
    )
    tx, ty = tile_of((east, north))
    square = [
        [east - BUILDING_HALF_M, north - BUILDING_HALF_M],
        [east + BUILDING_HALF_M, north - BUILDING_HALF_M],
        [east + BUILDING_HALF_M, north + BUILDING_HALF_M],
        [east - BUILDING_HALF_M, north + BUILDING_HALF_M],
        [east - BUILDING_HALF_M, north - BUILDING_HALF_M],
    ]
    buildings = write_geojson(
        tmp_path / "buildings.geojson",
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "id": "far",
                    "geometry": {"type": "Polygon", "coordinates": [square]},
                    "properties": {"name": "far"},
                }
            ],
        },
    )
    imported = await call(
        session,
        "import.run",
        {"settings": {"horizontal_crs": "EPSG:5514"}, "kind": "buildings", "path": str(buildings)},
    )
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    doc.modelspace().add_line(
        (east - 50.0, north - 50.0, 0.0), (east + 400.0, north + 300.0, 0.0), dxfattribs={"layer": "ROADS"}
    )
    drawing = tmp_path / "far.dxf"
    doc.saveas(drawing)
    base_map = await call(
        session,
        "import.run",
        {"settings": {"horizontal_crs": "EPSG:5514"}, "kind": "basemap", "path": str(drawing)},
    )
    scan = tmp_path / "far.las"
    write_las(scan, [station_scan(5000, origin=(east, north, height))])  # T-314
    await call(
        session,
        "import.run",
        {"settings": {"horizontal_crs": "EPSG:5514"}, "kind": "pointcloud", "path": str(scan)},
    )
    clouds, _ = await call(session, "pointcloud.list", {})
    survey_file = write_glb(tmp_path / "far.glb", survey(8, 40.0, 16))  # T-319
    place = {"horizontal_crs": "EPSG:5514", "insertion_point": [east, north, height]}
    params = {"settings": place, "kind": "reality_mesh", "path": str(survey_file)}
    await call(session, "import.run", params)
    meshes, _ = await call(session, "realitymesh.list", {})
    # a cable route 2 km long (T-282), so one origin for it all would be too far from its ends
    trench = {
        "kind": "along",
        "type": "trench_cable",
        "alignment_id": design,
        "s_from": FAR_STATION_M - 2000.0,
        "s_to": FAR_STATION_M,
        "offset": 5.0,
    }
    route = await ok(session, "cable.add_route", {"pieces": [trench]})
    laid = {"route_id": route["id"], "system": "telecom", "from_m": 0.0, "to_m": 1900.0}
    await ok(session, "cable.add", {"cable": laid})
    # a drain 2 km long (T-330)
    nodes = [
        {
            "kind": "manhole",
            "part": "manhole_1000",
            "id": name,
            "alignment_id": design,
            "s": s,
            "y": 4.0,
            "invert": {"from": "track", "value": -1.5},
        }
        for name, s in (("a", FAR_STATION_M - 2000.0), ("b", FAR_STATION_M))
    ]
    drain = {"kind": "drain", "part": "drain_150", "from_id": "a", "to_id": "b"}
    await ok(session, "drainage.add_path", {"nodes": nodes, "links": [drain]})
    ids = {
        "object": placed["object_id"],
        "junction": junction["junction_id"],
        "structure": structure["structure_id"],
        "generator": generator["generator_id"],
        "buildings": imported[0]["source_id"],
        "basemap": base_map[0]["source_id"],
        "cloud": clouds["clouds"][0]["id"],
        "mesh": meshes["meshes"][0]["id"],
    }
    return session, design, ids, (tx, ty)


def _origin_relative_positions(method: str, reply, blobs) -> list[np.ndarray]:
    """The float32 position blobs of one display method, each relative to the origin its reply names."""
    if method == "object.instances":
        rows = rows_of(blobs)
        return [rows[group["first"] : group["first"] + group["count"], :, 3] for group in reply["groups"]]
    if method in ("structure.mesh", "structure.preview"):
        return [np.asarray(blobs["vertices"])]
    if method in ("context.tile", "pointcloud.tile", "realitymesh.tile"):
        return [np.asarray(blobs["xyz"])]
    if method == "context.mesh":
        return [np.asarray(value) for key, value in blobs.items() if key.endswith(".positions")]
    if method == "basemap.get":
        return [np.asarray(blobs[key]) for key in ("line_xyz", "point_xyz", "text_xyz")]
    return [np.asarray(value) for key, value in blobs.items() if key.startswith("vertices_")]


async def test_every_origin_method_is_within_1024m_of_its_origin_on_the_far_kralupy_scene(
    tmp_path, monkeypatch
):
    """Contract 2 of T-233: on Kralupy with an object, a junction, a structure, a swept generator, a building
    source and a base map about 15 km from the base point, every value of every position blob of every
    `origin` and `tile_origin` method is within 1 024 m of its origin. Each method must return a non-empty
    blob, so the check cannot pass on nothing."""
    session, design, ids, (tx, ty) = await _far_kralupy(tmp_path, monkeypatch)
    calls = [
        ("object.instances", {}),
        ("junction.mesh", {"id": ids["junction"]}),
        ("generator.mesh", {"id": ids["generator"]}),
        ("structure.mesh", {"id": ids["structure"]}),
        ("cable.scene", {}),
        ("drainage.scene", {}),
        (
            "drainage.preview",
            {
                "nodes": [
                    {
                        "kind": "manhole",
                        "part": "manhole_1000",
                        "alignment_id": design,
                        "s": FAR_STATION_M,
                        "invert": {"from": "track", "value": -1.5},
                        "top": {"from": "track", "value": 0.0},
                    }
                ],
                "seq": 1,
            },
        ),
        (
            "structure.preview",
            {
                "alignment_id": design,
                "s_from": STRUCTURE_RANGE_M[0],
                "s_to": STRUCTURE_RANGE_M[1],
                "family": BRIDGE,
                "seq": 1,
            },
        ),
        ("alignment.track_mesh", {"alignment_id": design}),
        ("context.tile", {"kind": "buildings", "tx": tx, "ty": ty}),
        ("context.mesh", {"kind": "buildings", "tx": tx, "ty": ty}),
        ("basemap.get", {"source_id": ids["basemap"]}),
        ("pointcloud.tiles", {"cloud_id": ids["cloud"]}),
        ("pointcloud.tile", {"cloud_id": ids["cloud"], "tile": 0}),
        ("realitymesh.tiles", {"mesh_id": ids["mesh"]}),
        ("realitymesh.tile", {"mesh_id": ids["mesh"], "tile": 0}),
    ]
    audited: set[str] = set()
    for method, params in calls:
        reply, blobs = await call(session, method, params)
        if method in (
            "pointcloud.tiles",
            "realitymesh.tiles",
        ):  # their origins are float64; the tile below is the display payload
            continue
        if method == "object.instances":
            far_group = max(reply["groups"], key=lambda group: float(np.linalg.norm(group["origin"])))
            assert np.linalg.norm(far_group["origin"]) > 14000.0
        parts = [part for part in _origin_relative_positions(method, reply, blobs) if part.size]
        assert parts, f"{method} returned no position"
        largest = max(float(np.abs(part).max()) for part in parts)
        assert largest <= MAX_TILE_LOCAL_M, f"{method} sends a position {largest:.1f} m from its origin"
        print(f"{method}: largest position {largest:.2f} m from its origin")
        audited.add(method)
    assert audited == ORIGIN_METHODS, f"not audited: {sorted(ORIGIN_METHODS - audited)}"


async def test_object_instances_groups_are_ordered_by_mesh_key_and_tile(tmp_path, monkeypatch):
    """The backend sends the groups of `object.instances` sorted by (mesh key, tile), the order the client
    layer builds them in (T-233)."""
    session, design, _ids, _tile = await _far_kralupy(tmp_path, monkeypatch)
    east, north, height = point_on(session, design, FAR_STATION_M)
    # The next two bollards are created further west, in earlier tiles, so creation order runs
    # against tile order: a reply in creation order would be out of (mesh key, tile) order.
    for offset in (600.0, 1200.0):
        await ok(
            session,
            "object.place",
            {
                "ref": "bollard",
                "placement": {"kind": "world", "e": east - offset, "n": north + 2.0, "h": height},
            },
        )
    reply, _blobs = await call(session, "object.instances", {})
    keys = [(group["mesh_key"], tuple(group["tile"])) for group in reply["groups"]]
    assert len(keys) >= 3
    assert keys == sorted(keys)
