"""T-235 Part B (contract 5 and 7, criteria 5, 6, 7 and 11): a camera path baked into a pose table.

Keyframes: the path passes through each keyframe at its time, agrees with a centripetal Catmull-Rom written
here in its Hermite form, and turns by spherical interpolation. Along a track: the camera sits on the track
frame plus its offset and looks at the look-ahead point. Following a run: the cab eye is the client's cab rig
on T-112's golden trainset chain. Baking 36 000 frames takes at most 1 s.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation, Slerp

from coypu_design import camera_path as cp
from coypu_design.camera_path import BakeContext, RunSource
from coypu_io_coypu.catalogue.vehicles import load_catalogue
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import BasePoint, ProjectCRS, vector_from_godot, vector_to_godot
from coypu_kernel.lrs import frames, to_xyz
from coypu_kernel.messages import MessageError
from coypu_kinematics.run import KinematicsRun, RunDirection
from coypu_kinematics.trainset_def import Trainset
from coypu_server.camera_path_views import lead_body
from timing_budget import assert_within_budget, measuring

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "shared" / "golden" / "trainset_chain.json"
KRALUPY = Path(__file__).parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
BASE = (-733000.0, -1024800.0, 200.0)

UNEVEN = [
    (0.0, (-733000.0, -1024800.0, 210.0)),
    (1.0, (-732998.0, -1024790.0, 211.0)),
    (1.5, (-732960.0, -1024785.0, 214.0)),
    (4.0, (-732950.0, -1024700.0, 214.5)),
    (4.2, (-732951.0, -1024699.0, 214.5)),
    (7.0, (-732700.0, -1024300.0, 240.0)),
]
"""Keyframes with uneven times and very uneven distances (2 m beside 400 m), each at a whole frame of 30
fps."""


def _keyframes_spec(points=UNEVEN, **extra) -> cp.CameraPathSpec:
    keys = []
    for index, (t, position) in enumerate(points):
        keys.append(
            {
                "t": t,
                "position": list(position),
                "heading_deg": 37.0 * index,
                "pitch_deg": -5.0 + 3.0 * index,
                "roll_deg": 4.0 * index - 8.0,
                "fov_deg": 40.0 + 5.0 * index,
            }
        )
    return cp.spec_of({"name": "Uneven", "kind": "keyframes", "keyframes": keys, **extra})


def _context() -> BakeContext:
    return BakeContext(base=BASE)


def _to_enh(godot: np.ndarray, base=BASE) -> np.ndarray:
    return vector_from_godot(godot) + np.asarray(base)


# --- the reference spline: centripetal Catmull-Rom in its Hermite form ----------------------------


def _ratio(d: np.ndarray, dt: float) -> np.ndarray:
    return np.zeros(3) if dt == 0.0 else d / dt


def _reference_catmull_rom(points: np.ndarray, times: np.ndarray, t: float) -> np.ndarray:
    """Yuksel's tangents of the centripetal spline on the segment holding `t`, the end points duplicated; a
    zero knot interval drops its term, as its two points are the same."""
    padded = np.vstack([points[:1], points, points[-1:]])
    i = min(int(np.searchsorted(times, t, side="right")) - 1, len(points) - 2)
    p0, p1, p2, p3 = padded[i], padded[i + 1], padded[i + 2], padded[i + 3]
    d01 = math.sqrt(np.linalg.norm(p1 - p0))
    d12 = math.sqrt(np.linalg.norm(p2 - p1))
    d23 = math.sqrt(np.linalg.norm(p3 - p2))
    m1 = d12 * (_ratio(p1 - p0, d01) - _ratio(p2 - p0, d01 + d12) + _ratio(p2 - p1, d12))
    m2 = d12 * (_ratio(p2 - p1, d12) - _ratio(p3 - p1, d12 + d23) + _ratio(p3 - p2, d23))
    u = (t - times[i]) / (times[i + 1] - times[i])
    h00, h10 = 2 * u**3 - 3 * u**2 + 1, u**3 - 2 * u**2 + u
    h01, h11 = -2 * u**3 + 3 * u**2, u**3 - u**2
    return h00 * p1 + h10 * m1 + h01 * p2 + h11 * m2


# --- criterion 5: keyframes ----------------------------------------------------------------------


def test_the_path_passes_through_each_keyframe_at_its_time():
    spec = _keyframes_spec()
    table = cp.bake(spec, _context(), 30)
    for t, position in UNEVEN:
        k = round(t * 30)
        got = _to_enh(table.position[k])
        assert np.max(np.abs(got - np.asarray(position))) <= 1e-9, (t, got, position)


def test_the_positions_agree_with_a_reference_centripetal_catmull_rom_on_uneven_keyframes():
    spec = _keyframes_spec()
    table = cp.bake(spec, _context(), 30)
    points = np.array([position for _t, position in UNEVEN]) - np.asarray(BASE)
    times = np.array([t for t, _position in UNEVEN])
    worst = 0.0
    for k in range(table.frame_count):
        reference = _reference_catmull_rom(points, times, k / 30.0)
        got = vector_from_godot(table.position[k])
        worst = max(worst, float(np.max(np.abs(got - reference))))
    assert worst <= 1e-9, worst


def test_a_uniform_catmull_rom_differs_from_the_centripetal_one_on_these_keyframes():
    """The reference test above tells the two apart: the uniform spline is metres away here."""
    points = np.array([position for _t, position in UNEVEN]) - np.asarray(BASE)
    times = np.array([t for t, _position in UNEVEN])
    t = np.linspace(0.0, 7.0, 211)
    centripetal = cp.catmull_rom(points, times, t)
    uniform = cp.catmull_rom(points, times, t, alpha=0.0)
    assert np.max(np.abs(centripetal - uniform)) > 0.5


def test_the_orientations_at_keyframe_times_equal_the_keyframes():
    spec = _keyframes_spec()
    table = cp.bake(spec, _context(), 30)
    expected = cp.keyframe_quaternions(spec)
    for index, (t, _position) in enumerate(UNEVEN):
        got = table.rotation[round(t * 30)]
        sign = 1.0 if np.dot(got, expected[index]) >= 0.0 else -1.0
        assert np.max(np.abs(got - sign * expected[index])) <= 1e-9, (index, got, expected[index])


def test_the_orientations_between_keyframes_are_the_spherical_interpolation():
    spec = _keyframes_spec()
    table = cp.bake(spec, _context(), 30)
    keys = cp.keyframe_quaternions(spec)
    times = np.array([t for t, _position in UNEVEN])
    reference = Slerp(times, Rotation.from_quat(keys))
    t = np.arange(table.frame_count) / 30.0
    norms = np.linalg.norm(table.rotation, axis=1)
    assert np.max(np.abs(norms - 1.0)) <= 1e-12
    difference = Rotation.from_quat(table.rotation) * reference(t).inv()
    assert np.max(difference.magnitude()) <= 1e-9


def test_the_field_of_view_is_linear_between_keyframes():
    spec = _keyframes_spec()
    table = cp.bake(spec, _context(), 30)
    # between 1.5 s (50°) and 4.0 s (55°), at 2.5 s
    assert table.fov_deg[75] == pytest.approx(52.0, abs=1e-9)
    assert table.fov_deg[0] == pytest.approx(40.0, abs=1e-12)


@pytest.mark.parametrize("fps", cp.FPS_CHOICES)
def test_the_frame_count_is_the_floor_of_duration_times_fps_plus_one(fps):
    for duration in (7.0, 7.01, 10.0, 0.5):
        points = [(0.0, (0.0, 0.0, 0.0)), (duration, (10.0, 0.0, 0.0))]
        spec = _keyframes_spec(points)
        table = cp.bake(spec, BakeContext(base=(0.0, 0.0, 0.0)), fps)
        assert table.frame_count == math.floor(duration * fps) + 1
        assert table.position.shape == (table.frame_count, 3)
        assert table.rotation.shape == (table.frame_count, 4)


def test_a_ten_second_path_at_30_fps_has_301_frames_and_more_than_36000_frames_are_refused():
    spec = _keyframes_spec([(0.0, (0.0, 0.0, 0.0)), (10.0, (1.0, 0.0, 0.0))])
    assert cp.bake(spec, BakeContext(base=(0.0, 0.0, 0.0)), 30).frame_count == 301
    long = _keyframes_spec([(0.0, (0.0, 0.0, 0.0)), (1200.0, (1.0, 0.0, 0.0))])
    with pytest.raises(MessageError) as refused:
        cp.bake(long, BakeContext(base=(0.0, 0.0, 0.0)), 30)
    assert refused.value.key == "camera_path.too_many_frames"
    assert refused.value.message_args["count"] == 36001
    with pytest.raises(MessageError) as bad:
        cp.bake(spec, BakeContext(base=(0.0, 0.0, 0.0)), 29)
    assert bad.value.key == "camera_path.bad_fps"


def test_heading_is_clockwise_from_north_and_a_positive_roll_lowers_the_right_side():
    east = cp.quaternions(cp.heading_forward(90.0, 0.0), np.array([0.0, 0.0, 1.0]))[0]
    rotation = Rotation.from_quat(east)
    forward_godot = rotation.apply([0.0, 0.0, -1.0])
    assert np.allclose(vector_from_godot(forward_godot), [1.0, 0.0, 0.0], atol=1e-12)
    rolled = Rotation.from_quat(
        cp.quaternions(cp.heading_forward(0.0, 0.0), np.array([0.0, 0.0, 1.0]), math.radians(10.0))[0]
    )
    right = vector_from_godot(rolled.apply([1.0, 0.0, 0.0]))
    assert right[2] < 0.0  # the right side goes down
    assert right[2] == pytest.approx(-math.sin(math.radians(10.0)), abs=1e-12)


def test_a_look_at_replaces_the_heading_and_pitch():
    spec = cp.spec_of(
        {
            "name": "Look",
            "kind": "keyframes",
            "keyframes": [
                {"t": 0.0, "position": [0.0, 0.0, 0.0], "heading_deg": 0.0, "look_at": [10.0, 0.0, 10.0]},
                {"t": 1.0, "position": [1.0, 0.0, 0.0], "heading_deg": 0.0},
            ],
        }
    )
    table = cp.bake(spec, BakeContext(base=(0.0, 0.0, 0.0)), 30)
    forward = vector_from_godot(Rotation.from_quat(table.rotation[0]).apply([0.0, 0.0, -1.0]))
    assert np.allclose(forward, np.array([1.0, 0.0, 1.0]) / math.sqrt(2.0), atol=1e-12)


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"keyframes": [{"t": 0.0, "position": [0, 0, 0]}]}, "camera_path.keyframe_count"),
        (
            {"keyframes": [{"t": 0.5, "position": [0, 0, 0]}, {"t": 1.0, "position": [1, 0, 0]}]},
            "camera_path.first_time",
        ),
        (
            {"keyframes": [{"t": 0.0, "position": [0, 0, 0]}, {"t": 0.0, "position": [1, 0, 0]}]},
            "camera_path.time_order",
        ),
        ({"kind": "orbit"}, "camera_path.bad_kind"),
        ({"fov_deg": 179.0}, "camera_path.fov_range"),
        ({"name": ""}, "camera_path.not_text"),
        (
            {"keyframes": [{"t": 0.0, "position": [0, 0, float("nan")]}, {"t": 1.0, "position": [1, 0, 0]}]},
            "camera_path.not_number",
        ),
    ],
)
def test_a_spec_that_does_not_check_is_refused_with_its_key(change, key):
    raw = {
        "name": "P",
        "kind": "keyframes",
        "keyframes": [{"t": 0.0, "position": [0, 0, 0]}, {"t": 1.0, "position": [1, 0, 0]}],
    }
    raw.update(change)
    with pytest.raises(MessageError) as refused:
        cp.spec_of(raw)
    assert refused.value.key == key


def test_a_spec_reads_back_as_the_same_record():
    spec = _keyframes_spec()
    assert cp.spec_of(cp.spec_data(spec)) == spec
    assert cp.spec_data(cp.spec_of(cp.spec_data(spec))) == cp.spec_data(spec)


# --- criterion 6: along a track on Kralupy -------------------------------------------------------


@pytest.mark.parametrize("bank", [True, False])
def test_along_track_on_kralupy_rides_the_track_frame_plus_its_offset_and_looks_ahead(kralupy, bank):
    aln = kralupy.alignment
    base = BasePoint.rounded(
        *aln.horizontal.point(aln.station_start)[0], aln.vertical.elevation(aln.station_start)[0]
    )
    origin = (base.easting, base.northing, base.height)
    s_from, s_to, speed, look = 1200.0, 16800.0, 13.0, 60.0
    y, z = 2.5, 4.0
    spec = cp.spec_of(
        {
            "name": "Ride",
            "kind": "along_track",
            "along_track": {
                "alignment_id": "k",
                "s_from": s_from,
                "s_to": s_to,
                "y": y,
                "z": z,
                "speed_mps": speed,
                "look_ahead_m": look,
                "bank": bank,
            },
        }
    )
    assert spec.duration_s == pytest.approx((s_to - s_from) / speed)
    table = cp.bake(spec, BakeContext(base=origin, alignments={"k": aln}), 25)
    picks = np.linspace(0, table.frame_count - 1, 20).astype(int)
    stations = s_from + speed * picks / 25.0
    if bank:
        expected = to_xyz(aln, stations, y, z)
        ahead = to_xyz(aln, stations + look, y, z)
    else:
        fr = frames(aln, stations)
        fa = frames(aln, stations + look)
        left = np.column_stack([-np.sin(fr.heading), np.cos(fr.heading), np.zeros(20)])
        left_a = np.column_stack([-np.sin(fa.heading), np.cos(fa.heading), np.zeros(20)])
        expected = fr.origin + y * left + z * np.cross(fr.tangent, left)
        ahead = fa.origin + y * left_a + z * np.cross(fa.tangent, left_a)
    got = _to_enh(table.position[picks], origin)
    assert np.max(np.abs(got - expected)) <= 1e-6
    views = vector_from_godot(Rotation.from_quat(table.rotation[picks]).apply([0.0, 0.0, -1.0]))
    wanted = (ahead - expected) / np.linalg.norm(ahead - expected, axis=1, keepdims=True)
    angles = np.arccos(np.clip(np.sum(views * wanted, axis=1), -1.0, 1.0))
    assert np.max(angles) <= 1e-6


def test_along_track_backwards_looks_towards_the_lower_stations(kralupy):
    aln = kralupy.alignment
    spec = cp.spec_of(
        {
            "name": "Back",
            "kind": "along_track",
            "along_track": {"alignment_id": "k", "s_from": 9000.0, "s_to": 8000.0, "speed_mps": 10.0},
        }
    )
    origin = tuple(aln.horizontal.point(9000.0)[0]) + (200.0,)
    table = cp.bake(spec, BakeContext(base=origin, alignments={"k": aln}), 30)
    view = vector_from_godot(Rotation.from_quat(table.rotation[0]).apply([0.0, 0.0, -1.0]))
    tangent = frames(aln, 9000.0).tangent[0]
    assert np.dot(view, tangent) < -0.9
    last = _to_enh(table.position[-1], origin)
    assert np.allclose(last[:2], aln.horizontal.point(8000.0)[0], atol=1e-6)


def test_along_track_outside_the_alignment_is_refused(kralupy):
    spec = cp.spec_of(
        {
            "name": "Out",
            "kind": "along_track",
            "along_track": {"alignment_id": "k", "s_from": 100.0, "s_to": 18500.0, "speed_mps": 100.0},
        }
    )
    with pytest.raises(MessageError) as refused:
        cp.bake(spec, BakeContext(base=(0.0, 0.0, 0.0), alignments={"k": kralupy.alignment}), 24)
    assert refused.value.key == "camera_path.station_outside"


# --- criterion 7: the cab eye on T-112's golden chain --------------------------------------------


@pytest.fixture(scope="module")
def golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def golden_alignment():
    raw = read_landxml(KRALUPY)[0]
    return to_alignment(raw, ProjectCRS(f"EPSG:{raw.epsg}")).alignment


def _run_through(station: float, direction: int) -> KinematicsRun:
    """A run at `station` at 10 s, moving 10 m/s the way `direction` says."""
    d = float(direction)
    return KinematicsRun(
        station_m=np.array([station - 100.0 * d, station + 100.0 * d]),
        time_s=np.array([0.0, 20.0]),
        speed_ms=np.array([10.0, 10.0]),
        accel_ms2=np.zeros(2),
        direction=RunDirection(direction),
    )


def _client_cab(body: dict, car: dict) -> tuple[np.ndarray, np.ndarray]:
    """The client's cab rig on a golden car body: the rig takes the body's transform, and the camera sits at
    `CabCamera.eye_offset(spec)` in it, with no rotation of its own."""
    forward_m = max(car["length_m"] * 0.5 - 0.6, 0.0)
    lateral_m = max(car["width_m"] * 0.5 - 0.3, 0.0)
    up_m = car["floor_height_m"] + 1.6
    rotation = Rotation.from_quat(body["godot_quaternion_xyzw"])
    position = np.asarray(body["godot_position"]) + rotation.apply([lateral_m, up_m, -forward_m])
    return position, np.asarray(body["godot_quaternion_xyzw"])


def test_the_cab_view_equals_the_clients_cab_rig_on_the_golden_trainset_chain(golden, golden_alignment):
    base = golden["base_point"]
    origin = (base["easting"], base["northing"], base["height"])
    trainset = Trainset.from_spec(load_catalogue()[golden["trainset"]["spec_key"]], units=3)
    car = golden["trainset"]["cars"][0]
    for sample in golden["samples"]:
        run = _run_through(sample["station_lead"], sample["direction"])
        source = RunSource(
            lead_body=lead_body(golden_alignment, trainset, sample["direction"], run),
            length_m=car["length_m"],
            width_m=car["width_m"],
            floor_height_m=car["floor_height_m"],
            duration_s=20.0,
        )
        spec = cp.spec_of(
            {"name": "Cab", "kind": "follow_run", "follow_run": {"run_id": "r", "t_from": 10.0, "t_to": 11.0}}
        )
        table = cp.bake(spec, BakeContext(base=origin, runs={"r": source}), 30)
        position, quaternion = _client_cab(sample["cars"][0]["body"], car)
        assert np.max(np.abs(table.position[0] - position)) <= 1e-3, sample["station_lead"]
        turn = Rotation.from_quat(table.rotation[0]) * Rotation.from_quat(quaternion).inv()
        assert math.degrees(turn.magnitude()) <= 0.01, sample["station_lead"]


def test_the_lead_body_is_the_golden_chains_lead_car(golden, golden_alignment):
    """The vectorised lead car of the bake poses the car as the trainset chain does, both ways."""
    base = golden["base_point"]
    origin = np.array([base["easting"], base["northing"], base["height"]])
    trainset = Trainset.from_spec(load_catalogue()[golden["trainset"]["spec_key"]], units=3)
    for sample in golden["samples"]:
        run = _run_through(sample["station_lead"], sample["direction"])
        pose = lead_body(golden_alignment, trainset, sample["direction"], run)(np.array([10.0]))
        expected = sample["cars"][0]["body"]
        got = vector_to_godot(pose.origin[0] - origin, dtype=np.float64)
        assert np.max(np.abs(got - expected["godot_position"])) <= 1e-9, sample["station_lead"]
        basis = cp._basis_quaternions(pose.forward, -pose.left, pose.up)[0]
        turn = Rotation.from_quat(basis) * Rotation.from_quat(expected["godot_quaternion_xyzw"]).inv()
        assert turn.magnitude() <= 1e-9, sample["station_lead"]


def test_the_chase_view_rides_behind_the_lead_car_without_roll(golden, golden_alignment):
    trainset = Trainset.from_spec(load_catalogue()[golden["trainset"]["spec_key"]], units=3)
    car = trainset.cars[0]
    run = _run_through(16850.0, 1)
    body_of = lead_body(golden_alignment, trainset, 1, run)
    source = RunSource(body_of, car.length_m, car.width_m, car.floor_height_m, 20.0)
    spec = cp.spec_of(
        {
            "name": "Chase",
            "kind": "follow_run",
            "follow_run": {
                "run_id": "r",
                "t_from": 10.0,
                "t_to": 11.0,
                "view": "chase",
                "chase": {"back_m": 30.0},
            },
        }
    )
    origin = (-733000.0, -1024800.0, 200.0)
    table = cp.bake(spec, BakeContext(base=origin, runs={"r": source}), 30)
    body = body_of(np.array([10.0]))
    position = _to_enh(table.position[0], origin)
    behind = body.origin[0] - position
    assert np.dot(behind, body.forward[0]) == pytest.approx(30.0, abs=1e-6)
    right = vector_from_godot(Rotation.from_quat(table.rotation[0]).apply([1.0, 0.0, 0.0]))
    assert abs(right[2]) <= 1e-12  # level: no roll


# --- criterion 11: the budget --------------------------------------------------------------------


def _long_specs(kralupy) -> list[tuple[cp.CameraPathSpec, BakeContext]]:
    keys = [
        {"t": 60.0 * i, "position": [10.0 * i, 3.0 * i * i, 1.0 * i], "heading_deg": 7.0 * i}
        for i in range(11)
    ]
    keys[-1]["t"] = 35999.0 / 60.0
    frames_spec = cp.spec_of({"name": "Long", "kind": "keyframes", "keyframes": keys})
    track = cp.spec_of(
        {
            "name": "Track",
            "kind": "along_track",
            "along_track": {
                "alignment_id": "k",
                "s_from": 300.0,
                "s_to": 300.0 + 35999.0 / 60.0 * 25.0,
                "speed_mps": 25.0,
            },
        }
    )
    trainset = Trainset.from_spec(load_catalogue()["dmu_br650_cd840"], units=3)
    car = trainset.cars[0]
    run = KinematicsRun(
        station_m=np.linspace(300.0, 15300.0, 15001),
        time_s=np.linspace(0.0, 700.0, 15001),
        speed_ms=np.full(15001, 15000.0 / 700.0),
        accel_ms2=np.zeros(15001),
    )
    source = RunSource(
        lead_body(kralupy.alignment, trainset, 1, run), car.length_m, car.width_m, car.floor_height_m, 700.0
    )
    follow = cp.spec_of(
        {
            "name": "Follow",
            "kind": "follow_run",
            "follow_run": {"run_id": "r", "t_from": 10.0, "t_to": 10.0 + 35999.0 / 60.0},
        }
    )
    context = BakeContext(base=(0.0, 0.0, 0.0), alignments={"k": kralupy.alignment}, runs={"r": source})
    return [(frames_spec, context), (track, context), (follow, context)]


def test_baking_36000_frames_takes_at_most_one_second(kralupy):
    for spec, context in _long_specs(kralupy):
        assert cp.frame_count(spec.duration_s, 60) == 36000
        samples = []
        with measuring():
            for _ in range(5):
                started = time.perf_counter()
                table = cp.bake(spec, context, 60)
                samples.append((time.perf_counter() - started) * 1000.0)
        assert table.frame_count == 36000
        assert_within_budget(samples, 1000.0, f"baking 36000 frames of {spec.kind}", inclusive=True)
