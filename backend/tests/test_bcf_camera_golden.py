"""T-229 B, acceptance 4 (contract B1, ADR 0024 §2): the cameras of `shared/golden/bcf_camera.json` convert
from world to the BCF engineering coordinates and back within 1e-9 m in position and 1e-12 in direction and
up. The camera about 15 km from the base point keeps 1 mm through a file. The golden's Godot form is the
client's axis mapping of the world form (T-230's client test reads the same file). A camera that is not
finite, has a zero vector or lacks its lens is refused with its key."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from coypu_io_bcf import BcfArchive, BcfTopic, BcfViewpoint, read_bytes, to_bytes
from coypu_kernel.bcf_camera import BcfCamera, Camera, from_bcf, to_bcf
from coypu_kernel.crs import BasePoint, points_to_godot, vector_to_godot
from coypu_kernel.messages import MessageError
from coypu_model.review import Camera as ModelCamera
from coypu_server.review_bcf import from_file_camera, to_file_camera

GOLDEN = Path(__file__).resolve().parents[2] / "shared" / "golden" / "bcf_camera.json"
POSITION_TOL_M = 1e-9
DIRECTION_TOL = 1e-12
FAR_M = 15_000.0
FAR_KEEPS_M = 1e-3


def _golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def _base(golden: dict) -> BasePoint:
    base = golden["base_point"]
    return BasePoint(base["easting"], base["northing"], base["height"])


def _camera(cls: type, entry: dict, form: str):
    values = entry[form]
    return cls(
        kind=entry["kind"],
        position=tuple(values["position"]),
        direction=tuple(values["direction"]),
        up=tuple(values["up"]),
        field_of_view=entry["field_of_view"],
        view_to_world_scale=entry["view_to_world_scale"],
    )


def _close(actual, expected, tolerance: float, what: str) -> None:
    for a, b in zip(actual, expected, strict=True):
        assert abs(a - b) <= tolerance, f"{what}: {actual} against {expected}"


def test_the_golden_holds_twenty_cameras_of_both_kinds_and_one_far_from_the_base_point():
    golden = _golden()
    cameras = golden["cameras"]
    assert len(cameras) == 20
    assert {entry["kind"] for entry in cameras} == {"perspective", "orthogonal"}
    base = _base(golden)
    distances = [
        math.dist(entry["world"]["position"], (base.easting, base.northing, base.height)) for entry in cameras
    ]
    assert max(distances) >= FAR_M - 100.0


@pytest.mark.parametrize("index", range(20))
def test_world_to_bcf_matches_the_golden(index):
    golden = _golden()
    entry = golden["cameras"][index]
    converted = to_bcf(_camera(Camera, entry, "world"), _base(golden))
    expected = entry["bcf"]
    _close(converted.position, expected["position"], POSITION_TOL_M, "position")
    _close(converted.direction, expected["direction"], DIRECTION_TOL, "direction")
    _close(converted.up, expected["up"], DIRECTION_TOL, "up")
    assert converted.kind == entry["kind"]
    assert converted.field_of_view == entry["field_of_view"]
    assert converted.view_to_world_scale == entry["view_to_world_scale"]


@pytest.mark.parametrize("index", range(20))
def test_bcf_to_world_matches_the_golden(index):
    golden = _golden()
    entry = golden["cameras"][index]
    converted = from_bcf(_camera(BcfCamera, entry, "bcf"), _base(golden))
    expected = entry["world"]
    _close(converted.position, expected["position"], POSITION_TOL_M, "position")
    _close(converted.direction, expected["direction"], DIRECTION_TOL, "direction")
    _close(converted.up, expected["up"], DIRECTION_TOL, "up")


def test_the_engineering_axes_are_east_north_up_from_the_base_point():
    """Mutant: `y` and `z` swapped. A camera 30 m north of the base point and 7 m above it."""
    base = BasePoint(-733000.0, -1024800.0, 200.0)
    camera = Camera("perspective", (-733000.0, -1024770.0, 207.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 60.0)
    converted = to_bcf(camera, base)
    assert converted.position == (0.0, 30.0, 7.0)
    assert converted.direction == (0.0, 1.0, 0.0)
    assert converted.up == (0.0, 0.0, 1.0)


def test_the_godot_form_is_the_clients_axis_mapping_of_the_world_form():
    golden = _golden()
    base = _base(golden)
    for entry in golden["cameras"]:
        world = entry["world"]
        godot = entry["godot"]
        position = points_to_godot(np.array([world["position"]]), base, dtype=np.float64)[0]
        _close(position, godot["position"], POSITION_TOL_M, "godot position")
        for name in ("direction", "up"):
            mapped = vector_to_godot(np.array(world[name]), dtype=np.float64)
            _close(mapped, godot[name], DIRECTION_TOL, f"godot {name}")


def test_a_camera_fifteen_kilometres_out_keeps_a_millimetre_through_a_file():
    """The far camera goes through the server's mapping, a written archive and a read, and back to world."""
    golden = _golden()
    base = _base(golden)
    entry = max(
        golden["cameras"],
        key=lambda item: math.dist(item["world"]["position"], (base.easting, base.northing, base.height)),
    )
    world = _camera(ModelCamera, entry, "world")
    viewpoint = BcfViewpoint(guid="00000000-0000-4000-8000-000000000001", camera=to_file_camera(world, base))
    topic = BcfTopic(
        guid="00000000-0000-4000-8000-000000000002",
        title="far",
        topic_type="Issue",
        status="Open",
        created="2026-12-16T00:00:00+00:00",
        created_author="a",
        viewpoints=(viewpoint,),
    )
    read = read_bytes(to_bytes(BcfArchive(topics=(topic,))))
    back = from_file_camera(read.topics[0].viewpoints[0].camera, base)
    assert math.dist(back.position, world.position) <= FAR_KEEPS_M
    _close(back.position, world.position, POSITION_TOL_M, "position through a file")
    _close(back.direction, world.direction, DIRECTION_TOL, "direction through a file")


def test_directions_are_written_as_unit_vectors():
    base = BasePoint(0.0, 0.0, 0.0)
    camera = Camera("orthogonal", (1.0, 2.0, 3.0), (0.0, 3.0, 4.0), (0.0, 0.0, 2.0), view_to_world_scale=12.5)
    converted = to_bcf(camera, base)
    assert converted.direction == (0.0, 0.6, 0.8)
    assert converted.up == (0.0, 0.0, 1.0)
    assert converted.view_to_world_scale == 12.5 and converted.field_of_view is None


@pytest.mark.parametrize(
    ("camera", "key"),
    [
        (Camera("perspective", (math.nan, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 60.0), "not_finite"),
        (Camera("perspective", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 60.0), "zero_vector"),
        (Camera("perspective", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)), "lens"),
        (Camera("orthogonal", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 60.0), "lens"),
        (Camera("fisheye", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), 60.0), "kind"),
    ],
)
def test_a_camera_that_cannot_be_written_is_refused_with_its_key(camera, key):
    with pytest.raises(MessageError) as raised:
        to_bcf(camera, BasePoint(0.0, 0.0, 0.0))
    assert raised.value.key == f"bcf_camera.{key}"
    with pytest.raises(MessageError) as raised:
        from_bcf(camera, BasePoint(0.0, 0.0, 0.0))
    assert raised.value.key == f"bcf_camera.{key}"
