"""T-251 contract 1: the frame of a linear placement's Axis and RefDirection, in the default run.

A small synthetic export has one graded track with a curve and three objects on it: one in the track frame,
one turned about its z axis and one rolled about its x axis. The track has no cant: ifcopenshell 0.8 rolls a
canted frame by another angle than the kernel (a finding of T-251), which is not what this test is about.
ifcopenshell evaluates each `IfcLinearPlacement` for real (its `IfcPointByDistanceExpression` on the exported
3D curve, through `geom.create_shape`), and the result must be the object's world pose and its
`CartesianPosition`, to 1e-6 m in position and 1e-9 in the directions. The export writes the directions in
the world frame, as ifcopenshell 0.8 reads them; the slow cross-check of `test_ifc_acceptance.py` checks the
same on the fixture of scenario 1's size.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("ifcopenshell")

import ifcopenshell  # noqa: E402
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.placement  # noqa: E402

from coypu_design.alignment.alignment_design import (  # noqa: E402
    PI,
    VPI,
    AlignmentDesign,
    TransitionSpec,
    evaluate_full,
)
from coypu_io_ifc.export import ExportOptions, export  # noqa: E402
from coypu_io_ifc.guid import global_id  # noqa: E402
from coypu_io_ifc.view import EntityInfo, ItemMesh, ObjectPart, ProjectInfo, VariantInfo  # noqa: E402
from coypu_kernel.cancel import CancelToken  # noqa: E402
from coypu_kernel.lrs import frames  # noqa: E402
from coypu_kernel.modes import Mode  # noqa: E402
from coypu_server.ifc_elements import linear_pose  # noqa: E402

E0, N0, H0 = -745000.0, -1036000.0, 180.0
ORIGIN = (E0, N0, H0)
PROJECT_ID = "0c1d2e3f-0000-4000-8000-000000000001"
DESIGN_ID = "0c1d2e3f-0000-4000-8000-0000000000d1"
TIME = "2026-12-20T10:00:00"
STATION_START = 500.0
GRADE = 0.015
MESH_KEY = "tetra"
POSITION_TOLERANCE_M = 1e-6
DIRECTION_TOLERANCE = 1e-9


def _rotation_z(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _rotation_x(angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


OBJECTS = {
    # name: (the fraction of the track's length, (longitudinal, lateral, vertical) in the track frame, the
    # object's axes in the track frame)
    "track frame": (0.35, (0.0, 3.2, 0.4), np.eye(3)),
    "turned": (0.5, (0.7, -2.9, 0.0), _rotation_z(math.radians(35.0))),
    "rolled": (0.65, (-0.4, 4.1, 1.2), _rotation_z(math.radians(-20.0)) @ _rotation_x(0.12)),
}
OBJECT_IDS = {
    name: f"0c1d2e3f-0000-4000-8000-0000000000{index:02x}" for index, name in enumerate(OBJECTS, start=0xA1)
}


def _alignment():
    """A graded track with a curve to the left between two clothoids, so its 3D curve's frame turns and
    climbs."""
    design = AlignmentDesign(
        DESIGN_ID,
        "Graded track",
        Mode.HEAVY_RAIL,
        STATION_START,
        pis=(
            PI(E0, N0, None),
            PI(
                E0 + 400.0,
                N0,
                450.0,
                entry=TransitionSpec("clothoid", 80.0),
                exit=TransitionSpec("clothoid", 80.0),
            ),
            PI(E0 + 750.0, N0 + 350.0, None),
        ),
        vpis=(VPI(STATION_START, H0), VPI(STATION_START + 700.0, H0 + GRADE * 700.0)),
    )
    return evaluate_full(design).alignment


def _world(alignment, station: float, offsets: tuple[float, float, float], axes: np.ndarray) -> np.ndarray:
    frame = frames(alignment, np.array([station]))
    track = np.column_stack([frame.tangent[0], frame.left[0], frame.up[0]])
    world = np.eye(4)
    world[:3, :3] = track @ axes
    world[:3, 3] = frame.origin[0] + track @ np.asarray(offsets)
    return world


class _View:
    """An `IfcExportView` of one track design and the objects on it."""

    def __init__(self, entities: tuple[EntityInfo, ...]) -> None:
        self._entities = entities

    def project(self) -> ProjectInfo:
        return ProjectInfo(PROJECT_ID, "Linear placements", "EPSG:5514", "Bpv", ORIGIN)

    def variant(self) -> VariantInfo:
        return VariantInfo("v-base", "Base")

    def cursor_revision(self) -> int:
        return 3

    def entities(self) -> tuple[EntityInfo, ...]:
        return self._entities

    def stages(self) -> tuple[()]:
        return ()

    def terrain_tiles(self, buffer_m: float) -> None:
        return None

    def item_meshes(self) -> dict[str, ItemMesh]:
        vertices = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        triangles = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        return {MESH_KEY: ItemMesh(MESH_KEY, vertices, triangles)}


@pytest.fixture(scope="module")
def exported(tmp_path_factory) -> tuple[Path, dict[str, np.ndarray]]:
    alignment = _alignment()
    start, end = float(alignment.horizontal.station_start), float(alignment.horizontal.station_end)
    track = EntityInfo(
        DESIGN_ID,
        "alignment_design",
        "track",
        "Graded track",
        mode="heavy_rail",
        status="new",
        provenance="authored",
        lineage=DESIGN_ID,
        alignment=alignment,
    )
    entities = [track]
    worlds = {}
    for name, (fraction, offsets, axes) in OBJECTS.items():
        station = start + fraction * (end - start)
        world = _world(alignment, station, offsets, axes)
        worlds[name] = world
        entities.append(
            EntityInfo(
                OBJECT_IDS[name],
                "object",
                "item",
                name,
                item_ifc=("IfcColumn", None),
                pose=linear_pose(alignment, DESIGN_ID, station, world),
                parts=(ObjectPart("", name, np.eye(4), MESH_KEY),),
            )
        )
    path = tmp_path_factory.mktemp("linear_placement") / "linear_placement.ifc"
    export(_View(tuple(entities)), path, ExportOptions(time=TIME), CancelToken())
    return path, worlds


def _product(file, name: str):
    return file.by_guid(global_id(OBJECT_IDS[name]))


def test_the_track_turns_and_climbs_where_the_objects_stand():
    """The frames differ from the world axes and from each other, so a placement read in the wrong frame is
    off at every object."""
    alignment = _alignment()
    start, end = float(alignment.horizontal.station_start), float(alignment.horizontal.station_end)
    stations = np.array([start + fraction * (end - start) for fraction, _o, _a in OBJECTS.values()])
    frame = frames(alignment, stations)
    assert np.all(frame.tangent[:, 2] > 0.01)
    headings = np.arctan2(frame.tangent[:, 1], frame.tangent[:, 0])
    assert np.all(np.diff(headings) > 0.05)


def test_each_linear_placement_evaluates_to_its_objects_world_pose(exported):
    """Mutant 1 of T-251: the directions written in the track frame. ifcopenshell reads them in the world
    frame, so every object's axes, and its body, are off by far more than the tolerance."""
    path, worlds = exported
    file = ifcopenshell.open(str(path))
    base = np.array(ORIGIN)
    for name, world in worlds.items():
        placement = _product(file, name).ObjectPlacement
        assert placement.is_a("IfcLinearPlacement"), name
        assert placement.PlacementRelTo is None, name
        assert placement.RelativePlacement.Location.is_a("IfcPointByDistanceExpression"), name
        evaluated = ifcopenshell.util.placement.get_local_placement(placement)
        position_gap = np.max(np.abs(evaluated[:3, 3] - (world[:3, 3] - base)))
        direction_gap = np.max(np.abs(evaluated[:3, :3] - world[:3, :3]))
        assert position_gap <= POSITION_TOLERANCE_M, (name, position_gap)
        assert direction_gap <= DIRECTION_TOLERANCE, (name, direction_gap)


def test_each_linear_placement_equals_its_cartesian_position(exported):
    path, _worlds = exported
    file = ifcopenshell.open(str(path))
    for name in OBJECTS:
        placement = _product(file, name).ObjectPlacement
        evaluated = ifcopenshell.util.placement.get_local_placement(placement)
        fallback = ifcopenshell.util.placement.get_axis2placement(placement.CartesianPosition)
        assert np.max(np.abs(evaluated[:3, 3] - fallback[:3, 3])) <= POSITION_TOLERANCE_M, name
        assert np.max(np.abs(evaluated[:3, :3] - fallback[:3, :3])) <= DIRECTION_TOLERANCE, name


def test_each_body_lies_where_the_world_pose_puts_its_mesh(exported):
    """The geometry iterator's path (the one the IFC context reader takes): the body in world coordinates."""
    path, worlds = exported
    file = ifcopenshell.open(str(path))
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    local = _View(()).item_meshes()[MESH_KEY].vertices
    base = np.array(ORIGIN)
    for name, world in worlds.items():
        shape = ifcopenshell.geom.create_shape(settings, _product(file, name))
        vertices = np.asarray(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
        expected = local @ world[:3, :3].T + world[:3, 3] - base
        gaps = np.min(np.linalg.norm(vertices[:, None, :] - expected[None, :, :], axis=2), axis=1)
        assert len(vertices) >= len(expected), name
        assert np.max(gaps) <= POSITION_TOLERANCE_M, (name, float(np.max(gaps)))
        reverse = np.min(np.linalg.norm(expected[:, None, :] - vertices[None, :, :], axis=2), axis=1)
        assert np.max(reverse) <= POSITION_TOLERANCE_M, (name, float(np.max(reverse)))
