"""Regenerate shared/golden/*.json from the backend implementation.

Run from backend/: `uv run python ../tools/make_golden.py`. Both the pytest suite and the Godot gdUnit4 suite
consume these files, so the client's re-implementations (origin mapping, frame interpolation, trainset chain)
are pinned to the backend's float64 reference.
"""

from __future__ import annotations

import base64
import html
import json
import re
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

from coypu_design.alignment import derive
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    evaluate,
    evaluate_full,
)
from coypu_design.alignment.bands import compute_bands
from coypu_design.alignment.edits import move_pi
from coypu_io_coypu.archive import read_coypu
from coypu_io_coypu.catalogue.vehicles import load_catalogue
from coypu_io_coypu.kinematics_csv import read_stops_csv
from coypu_io_ifc.axes import to_godot, to_model
from coypu_io_landxml.dialects import resolve_coordinates
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.bcf_camera import Camera as WorldCamera
from coypu_kernel.bcf_camera import to_bcf
from coypu_kernel.crs import (
    BasePoint,
    ProjectCRS,
    basis_to_godot,
    points_to_godot,
    quaternion_from_matrix,
    vector_to_godot,
)
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cubic_parabola import (
    CubicParabola,
    arc_length_from_projected,
    projected_length_from_arc,
)
from coypu_kernel.ids import new_id
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode
from coypu_kinematics.table import bake_run_table
from coypu_kinematics.trainset import pose_trainset
from coypu_kinematics.trainset_def import Trainset
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import encode_frame, pack_blobs
from coypu_protocol.messages import Envelope

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "shared" / "golden"
KRALUPY = ROOT / "backend" / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
KRALUPY_COYPU = ROOT / "backend" / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.coypu"
KRALUPY_STOPS_CSV = ROOT / "backend" / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092_stops.csv"
BACKEND_TESTS = ROOT / "backend" / "tests"


def origin_mapping() -> dict:
    base = BasePoint(-733000.0, -1024800.0, 100.0)
    samples = np.array(
        [
            [-733000.0, -1024800.0, 100.0],
            [-732990.0, -1024780.0, 105.0],
            [-733123.456, -1024612.789, 171.25],
            [-700000.0, -1000000.0, 0.0],
        ]
    )
    godot = points_to_godot(samples, base, dtype=np.float64)
    frames_domain = [
        ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]),
        ([0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]),
        ([0.6, 0.8, 0.0], [-0.8, 0.6, 0.0], [0.0, 0.0, 1.0]),
    ]
    basis_rows = []
    for t, left, u in frames_domain:
        m = basis_to_godot(np.array([t]), np.array([left]), np.array([u]))[0]
        basis_rows.append(
            {
                "tangent": t,
                "left": left,
                "up": u,
                "godot_basis_columns": m.T.tolist(),
                "godot_quaternion_xyzw": quaternion_from_matrix(m).tolist(),
            }
        )
    return {
        "base_point": {"easting": base.easting, "northing": base.northing, "height": base.height},
        "points": [{"enh": s.tolist(), "godot": g.tolist()} for s, g in zip(samples, godot, strict=True)],
        "frames": basis_rows,
    }


def frame_eval() -> dict:
    raw = read_landxml(KRALUPY)[0]
    crs = ProjectCRS(f"EPSG:{raw.epsg}")
    aln = to_alignment(raw, crs).alignment
    base = BasePoint.rounded(
        *aln.horizontal.point(aln.station_start)[0], aln.vertical.elevation(aln.station_start)[0]
    )
    stations = np.array([0.0, 3.901454, 53.916823, 1000.0, 5038.0, 9123.45, 16300.0, 18184.971666])
    fr = frames(aln, stations)
    pos = points_to_godot(fr.origin, base, dtype=np.float64)
    quat = quaternion_from_matrix(basis_to_godot(fr.tangent, fr.left, fr.up))
    return {
        "source": KRALUPY.name,
        "crs": f"EPSG:{raw.epsg}",
        "base_point": {"easting": base.easting, "northing": base.northing, "height": base.height},
        "rows": [
            {
                "station": float(s),
                "godot_position": p.tolist(),
                "godot_quaternion_xyzw": q.tolist(),
                "heading": float(h),
                "roll": float(r),
                "pitch": float(pi),
                "cant_mm": float(c),
                "curvature": float(k),
            }
            for s, p, q, h, r, pi, c, k in zip(
                stations, pos, quat, fr.heading, fr.roll, fr.pitch, fr.cant_mm, fr.curvature, strict=True
            )
        ],
    }


def run_table() -> dict:
    project = read_coypu(KRALUPY_COYPU)
    stops = read_stops_csv(KRALUPY_STOPS_CSV)
    run = project.kinematics_run(0, stops=stops)
    table = bake_run_table(run)

    grid_t = np.arange(len(table), dtype=np.float64) * table.dt
    grid_t[-1] = table.duration

    n = len(table)
    max_speed_index = int(np.argmax(table.speed))

    dwell_index = None
    if table.stops:
        stop_station = table.stops[0].station_m
        near = np.nonzero((np.abs(table.station - stop_station) < 0.5) & (table.speed < 0.05))[0]
        if len(near) > 0:
            dwell_index = int(near[len(near) // 2])

    spread = np.linspace(0, n - 1, 18, dtype=np.int64).tolist()
    indices = sorted({*spread, max_speed_index, *([dwell_index] if dwell_index is not None else [])})

    return {
        "source": f"{KRALUPY_COYPU.name} vehicle 0",
        "dt": table.dt,
        "row_count": n,
        "duration": table.duration,
        "max_speed_index": max_speed_index,
        "dwell_index": dwell_index,
        "samples": [
            {
                "index": i,
                "t": float(grid_t[i]),
                "station": float(table.station[i]),
                "speed": float(table.speed[i]),
                "accel": float(table.accel[i]),
            }
            for i in indices
        ],
    }


def _build_tram_loop():
    """`tests/fixtures/synthetic/tram_loop.py` is a test module, not a package under `src/` -- this tool is a
    dev-only script (never shipped, ADR 0008), so a `sys.path` insert is how it reuses that fixture instead
    of hand-writing a second canted alignment that would drift from it (F10)."""
    tests_dir = str(BACKEND_TESTS)
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    from fixtures.synthetic.tram_loop import ELEVATION_M, build_tram_loop

    return build_tram_loop(), ELEVATION_M


def tram_block() -> dict:
    """F10: a second, clearly separated golden block from the synthetic tram loop, which actually cants --
    unlike the Kralupy block above, whose LandXML cant is a documented zero placeholder. This is the block
    that pins mean-roll averaging and the Gram-Schmidt correction in `_car_pose`.

    tram_loop.py's vertical alignment is exactly flat (`VerticalAlignment.constant`) on both the street and
    the loop, so a "cant and non-zero gradient coexist" sample (as F10 originally asked for) does not exist
    anywhere in this fixture. What actually makes the Gram-Schmidt step non-trivial is a *changing* roll or
    curvature between a car's two pivots, not gradient specifically -- verified below: every constant-cant,
    constant-curvature sample (the two "full cant" ones) gives an exact no-op (the projection removed is
    <1e-16, i.e. floating-point noise), while every cant-ramp sample gives a genuine, non-zero correction.
    The two ramp samples are this block's real proof; the loop sample repeats it at a second, tighter (30 m
    vs. 120 m) radius. See the T-112 Follow-up F10 closing report for the numbers.
    """
    (_, alignments), elevation = _build_tram_loop()
    street_id, loop_id = list(alignments.keys())
    street, loop = alignments[street_id], alignments[loop_id]

    spec = load_catalogue()["tram_generic"]
    trainset = Trainset(
        id=new_id(),
        spec_key=spec.key,
        cars=spec.cars[:2],
        coupling_gap_m=spec.coupling_gap_m,
        mode=spec.mode,
        gauge_mm=spec.gauge_mm,
    )
    base = BasePoint(0.0, 0.0, elevation)

    # (alignment label, alignment, station_lead) -- a zero-cant control; cant ramping up then down on the
    # street (the samples that pin mean-roll averaging: lead/trail rolls differ by ~13-14 mrad); full cant
    # inside the street's constant-curvature arc (both pivots equal -- a no-op, included anyway because it
    # is still the direct fix for F10's "every roll is zero" finding); and a tighter-radius ramp on the loop.
    samples = [
        ("street", street, 20.0),
        ("street", street, 65.0),
        ("street", street, 80.0),
        ("street", street, 95.0),
        ("loop", loop, 25.0),
    ]

    payload_samples = []
    for label, aln, station_lead in samples:
        pose = pose_trainset(aln, trainset, station_lead, direction=1)
        cars = []
        for car in pose.cars:
            lead_pos = points_to_godot(car.lead.position[None, :], base, dtype=np.float64)[0]
            trail_pos = points_to_godot(car.trail.position[None, :], base, dtype=np.float64)[0]
            body_pos = points_to_godot(car.origin[None, :], base, dtype=np.float64)[0]
            body_basis = basis_to_godot(car.forward[None, :], car.left[None, :], car.up[None, :])
            body_quat = quaternion_from_matrix(body_basis)[0]
            cars.append(
                {
                    "index": car.index,
                    "lead_pivot": {
                        "station": car.lead.station,
                        "roll": car.lead.roll,
                        "godot_position": lead_pos.tolist(),
                    },
                    "trail_pivot": {
                        "station": car.trail.station,
                        "roll": car.trail.roll,
                        "godot_position": trail_pos.tolist(),
                    },
                    "body": {
                        "godot_position": body_pos.tolist(),
                        "godot_quaternion_xyzw": body_quat.tolist(),
                        "roll": car.roll,
                    },
                }
            )
        payload_samples.append(
            {
                "alignment": label,
                "station_lead": station_lead,
                "direction": 1,
                "clamped": pose.clamped,
                "cars": cars,
            }
        )

    return {
        "source": "tests/fixtures/synthetic/tram_loop.py:build_tram_loop",
        "crs": None,  # arbitrary local metres, not a real projected CRS -- see tram_loop.py
        "base_point": {"easting": base.easting, "northing": base.northing, "height": base.height},
        "trainset": {
            "spec_key": trainset.spec_key,
            "name": trainset.name,
            "mode": trainset.mode.value,
            "gauge_mm": trainset.gauge_mm,
            "coupling_gap_m": trainset.coupling_gap_m,
            "cars": [
                {
                    "name": c.name,
                    "length_m": c.length_m,
                    "width_m": c.width_m,
                    "height_m": c.height_m,
                    "floor_height_m": c.floor_height_m,
                    "bogie_pivot_distance_m": c.bogie_pivot_distance_m,
                    "bogie_wheelbase_m": c.bogie_wheelbase_m,
                    "wheel_diameter_m": c.wheel_diameter_m,
                    "color": c.color,
                }
                for c in trainset.cars
            ],
        },
        "samples": payload_samples,
    }


def trainset_chain() -> dict:
    raw = read_landxml(KRALUPY)[0]
    crs = ProjectCRS(f"EPSG:{raw.epsg}")
    aln = to_alignment(raw, crs).alignment
    base = BasePoint.rounded(
        *aln.horizontal.point(aln.station_start)[0], aln.vertical.elevation(aln.station_start)[0]
    )

    trainset = Trainset.from_spec(load_catalogue()["dmu_br650_cd840"], units=3)

    # (station_lead, direction) -- eight-plus samples chosen to exercise a distinct regime each; see the
    # T-112 closing report for the justification of every station.
    samples = [
        (100.0, 1),  # start of the route
        (8260.0, 1),  # long straight (6615-9905 m), well clear of any transition
        (16850.0, 1),  # sharpest curve on the file, R ~= 300 m
        (16790.0, 1),  # clothoid ramping into that same sharpest curve
        (3850.0, 1),  # consist straddles the arc(14)/clothoid(15)/line(16) boundary
        (16034.09, 1),  # nominal cant-ramp station (Kralupy's cant block is a zero placeholder -- see report)
        (2860.255557, 1),  # vertical curve PVI, horizontally flat
        (18199.971666, 1),  # 15 m past the alignment end: exercises clamping
        (8260.0, -1),  # the long straight again, reversed, to pin the direction sign
    ]

    payload_samples = []
    for station_lead, direction in samples:
        pose = pose_trainset(aln, trainset, station_lead, direction=direction)
        cars = []
        for car in pose.cars:
            lead_pos = points_to_godot(car.lead.position[None, :], base, dtype=np.float64)[0]
            trail_pos = points_to_godot(car.trail.position[None, :], base, dtype=np.float64)[0]
            body_pos = points_to_godot(car.origin[None, :], base, dtype=np.float64)[0]
            body_basis = basis_to_godot(car.forward[None, :], car.left[None, :], car.up[None, :])
            body_quat = quaternion_from_matrix(body_basis)[0]
            cars.append(
                {
                    "index": car.index,
                    "lead_pivot": {"station": car.lead.station, "godot_position": lead_pos.tolist()},
                    "trail_pivot": {"station": car.trail.station, "godot_position": trail_pos.tolist()},
                    "body": {
                        "godot_position": body_pos.tolist(),
                        "godot_quaternion_xyzw": body_quat.tolist(),
                        "roll": car.roll,
                    },
                }
            )
        payload_samples.append(
            {
                "station_lead": station_lead,
                "direction": direction,
                "clamped": pose.clamped,
                "cars": cars,
            }
        )

    return {
        "source": KRALUPY.name,
        "crs": f"EPSG:{raw.epsg}",
        "base_point": {"easting": base.easting, "northing": base.northing, "height": base.height},
        "trainset": {
            "spec_key": trainset.spec_key,
            "name": trainset.name,
            "mode": trainset.mode.value,
            "gauge_mm": trainset.gauge_mm,
            "coupling_gap_m": trainset.coupling_gap_m,
            "cars": [
                {
                    "name": c.name,
                    "length_m": c.length_m,
                    "width_m": c.width_m,
                    "height_m": c.height_m,
                    "floor_height_m": c.floor_height_m,
                    "bogie_pivot_distance_m": c.bogie_pivot_distance_m,
                    "bogie_wheelbase_m": c.bogie_wheelbase_m,
                    "wheel_diameter_m": c.wheel_diameter_m,
                    "color": c.color,
                }
                for c in trainset.cars
            ],
        },
        "samples": payload_samples,
        "tram_block": tram_block(),
    }


def ipc_blob_frame() -> dict:
    """One request frame with a binary blob, as the app's `view.capture_result` sends it (T-146, Part B). The
    client's encoder is checked against the frame, and the backend's codec against both (ADR 0003)."""
    png = bytes(range(256))  # every byte value, the high ones too
    refs, tail = pack_blobs({"png": np.frombuffer(png, dtype=np.uint8)})
    envelope = Envelope(
        v=PROTOCOL_VERSION,
        id="5",
        type="req",
        method="view.capture_result",
        params={"request_id": "0123456789abcdef0123456789abcdef", "part": 0, "parts": 1},
        blobs=refs,
    )
    frame = encode_frame(envelope, tail)
    header_len = struct.unpack_from("<I", frame, 0)[0]
    return {
        "frame": base64.b64encode(frame).decode("ascii"),
        "header_bytes": header_len,
        "png": base64.b64encode(png).decode("ascii"),
    }


TRANSITION_FRACTIONS = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)
"""Where each transition is sampled, as a fraction of its arc length."""

TRANSITION_BLOSS = (
    ("bloss_entry_left", BlossCurve(120.0, -40.0, 0.25, 180.0, 0.0, 1 / 300)),
    ("bloss_exit_right", BlossCurve(-30.0, 15.0, -0.6, 150.0, -1 / 250, 0.0)),
    ("bloss_compound_same_sign", BlossCurve(0.0, 0.0, 0.0, 240.0, 1 / 700, 1 / 200)),
    ("bloss_compound_reversed", BlossCurve(10.0, 5.0, 1.1, 260.0, 1 / 400, -1 / 180)),
)
TRANSITION_CUBIC = (
    ("cubic_entry_left", CubicParabola(50.0, 20.0, 0.3, 120.0, 300.0, 1.0, False)),
    ("cubic_entry_right", CubicParabola(0.0, 0.0, 0.0, 90.0, 220.0, -1.0, False)),
    ("cubic_exit_left", CubicParabola(-40.0, 10.0, -0.2, 110.0, 260.0, 1.0, True)),
    ("cubic_exit_right", CubicParabola(0.0, 0.0, 0.5, 100.0, 180.0, -1.0, True)),
)
TRANSITION_PROJECTED = ((80.0, 300.0), (120.0, 150.0), (300.0, 30.0), (1000.0, 600.0))
"""(arc length, radius) pairs for the cubic parabola's X ↔ length relation."""


def _segment_golden(name: str, seg: BlossCurve | CubicParabola, fields: dict) -> dict:
    samples = []
    for fraction in TRANSITION_FRACTIONS:
        s = fraction * seg.length
        p = seg.point(s)[0]
        samples.append(
            {
                "fraction": fraction,
                "s": float(s),
                "point": [float(p[0]), float(p[1])],
                "heading": float(seg.heading(s)[0]),
                "curvature": float(seg.curvature(s)[0]),
            }
        )
    end = seg.point(seg.length)[0]
    return {
        "name": name,
        **fields,
        "samples": samples,
        "end": {"point": [float(end[0]), float(end[1])], "heading": float(seg.heading_end)},
    }


def transitions() -> dict:
    """T-165: the Bloss and cubic parabola elements, sampled at fixed fractions of their length, plus the
    cubic parabola's X ↔ arc length relation. The test suite rebuilds each element from its parameters and
    compares it with these values."""
    bloss = [
        _segment_golden(
            name,
            seg,
            {
                "start_x": seg.start_x,
                "start_y": seg.start_y,
                "heading_start": seg.heading_start,
                "length": seg.length,
                "curvature_start": seg.curvature_start,
                "curvature_end": seg.curvature_end,
            },
        )
        for name, seg in TRANSITION_BLOSS
    ]
    cubic = [
        _segment_golden(
            name,
            seg,
            {
                "start_x": seg.start_x,
                "start_y": seg.start_y,
                "heading_start": seg.heading_start,
                "length": seg.length,
                "radius": seg.radius,
                "curvature_sign": seg.curvature_sign,
                "is_exit": seg.is_exit,
                "projected_length": seg.projected_length,
                "arc_end_curvature": seg.arc_end_curvature,
            },
        )
        for name, seg in TRANSITION_CUBIC
    ]
    relation = []
    for length, radius in TRANSITION_PROJECTED:
        projected = projected_length_from_arc(length, radius)
        relation.append(
            {
                "length": length,
                "radius": radius,
                "projected_length": projected,
                "length_from_projected": arc_length_from_projected(projected, radius),
            }
        )
    return {
        "source": "tools/make_golden.py:transitions (synthetic parameters, no survey data)",
        "fractions": list(TRANSITION_FRACTIONS),
        "bloss": bloss,
        "cubic_parabola": cubic,
        "projected_length": relation,
    }


def _design_pis(design: AlignmentDesign) -> list[dict]:
    return [
        {
            "e": pi.e,
            "n": pi.n,
            "radius": pi.radius,
            "entry": {"kind": pi.entry.kind, "length": pi.entry.length},
            "exit": {"kind": pi.exit.kind, "length": pi.exit.length},
        }
        for pi in design.pis
    ]


def _design_vpis(design: AlignmentDesign) -> list[dict]:
    return [{"station": v.station, "height": v.height, "radius": v.radius} for v in design.vpis]


def _design_samples(aln, stations) -> list[dict]:
    fr = frames(aln, np.asarray(stations, dtype=np.float64))
    return [
        {
            "station": float(s),
            "origin": fr.origin[i].tolist(),
            "heading": float(fr.heading[i]),
            "curvature": float(fr.curvature[i]),
            "elevation": float(fr.elevation[i]),
            "roll": float(fr.roll[i]),
        }
        for i, s in enumerate(stations)
    ]


def _kralupy_derivation() -> dict:
    raw = read_landxml(KRALUPY)[0]
    crs = ProjectCRS(f"EPSG:{raw.epsg}")
    aln = to_alignment(raw, crs).alignment
    result = derive(aln)
    payload = {
        "source": KRALUPY.name,
        "tolerances": {"position_m": 1e-3, "station_m": 1e-3, "height_m": 1e-4},
        "within_tolerance": result.design is not None,
        "max_deviation": {
            "position_m": result.max_deviation.position_m,
            "station_m": result.max_deviation.station_m,
            "height_m": result.max_deviation.height_m,
        },
        "unrepresented": list(result.unrepresented),
        "element_report": list(result.element_report),
    }
    if result.design is not None:
        payload["pis"] = _design_pis(result.design)
        payload["vpis"] = _design_vpis(result.design)
        payload["curve_cant_count"] = len(result.design.cant)
    return payload


def _synthetic_symmetric() -> AlignmentDesign:
    clo = lambda length: TransitionSpec("clothoid", length)  # noqa: E731
    return AlignmentDesign(
        id="golden-symmetric",
        name="synthetic symmetric",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 300.0, clo(80.0), clo(80.0)),
            PI(1000.0, 1000.0, 400.0, clo(60.0), clo(60.0)),
            PI(0.0, 1000.0, None),
        ),
        vpis=(VPI(0.0, 100.0), VPI(1500.0, 100.0, 4000.0), VPI(2600.0, 100.0)),
        cant=(CurveCant(1, 60.0),),
    )


def _synthetic_asymmetric() -> AlignmentDesign:
    clo = lambda length: TransitionSpec("clothoid", length)  # noqa: E731
    return AlignmentDesign(
        id="golden-asymmetric",
        name="synthetic asymmetric",
        mode=Mode.HEAVY_RAIL,
        station_start=500.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(900.0, 0.0, 250.0, clo(90.0), clo(30.0)),
            PI(1400.0, 600.0, None),
            PI(1400.0, 1500.0, 500.0, clo(40.0), clo(110.0)),
            PI(200.0, 1500.0, None),
        ),
        vpis=(VPI(500.0, 150.0), VPI(1800.0, 152.0, 6000.0), VPI(3200.0, 150.0)),
        cant=(CurveCant(1, 80.0, (60.0, None), (None, None)), CurveCant(3, 45.0)),
    )


def _synthetic_transitions() -> AlignmentDesign:
    bloss = lambda length: TransitionSpec("bloss", length)  # noqa: E731
    cubic = lambda length: TransitionSpec("cubic_parabola", length)  # noqa: E731
    return AlignmentDesign(
        id="golden-transitions",
        name="synthetic transitions",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 300.0, bloss(80.0), bloss(60.0)),
            PI(1000.0, 1000.0, 400.0, cubic(70.0), cubic(50.0)),
            PI(0.0, 1000.0, None),
        ),
        vpis=(VPI(0.0, 100.0), VPI(1500.0, 100.0, 4000.0), VPI(2600.0, 100.0)),
        cant=(CurveCant(1, 60.0, (None, "bloss"), (None, "bloss")), CurveCant(2, 40.0)),
    )


def _synthetic_payload(design: AlignmentDesign) -> dict:
    aln = evaluate(design)
    h = aln.horizontal
    stations = np.linspace(aln.station_start, aln.station_end, 41)
    samples = _design_samples(aln, stations)
    edit = move_pi(design, 1, design.pis[1].e + 25.0, design.pis[1].n - 10.0)
    span_design, span = edit.design, edit.span
    span_aln = evaluate(span_design)
    return {
        "name": design.name,
        "station_start": design.station_start,
        "pis": _design_pis(design),
        "vpis": _design_vpis(design),
        "length": aln.length,
        "station_end": aln.station_end,
        "segment_kinds": [seg.kind for seg in h.segments],
        "stations": h.stations.tolist(),
        "samples": samples,
        "edit": {
            "move_pi": 1,
            "before": list(span.before),
            "after": list(span.after),
            "delta": span.delta,
            "length_after": span_aln.length,
        },
    }


def alignment_design() -> dict:
    """ADR 0015: the Kralupy derivation (within tolerance, pinned PIs and VPIs) and three synthetic designs:
    one symmetric and one asymmetric with cant, and one with Bloss and cubic-parabola transitions and a
    Bloss cant ramp (T-177). Each synthetic design has a move_pi span."""
    return {
        "source_note": "Derived from the Kralupy LandXML; re-evaluated and compared at dense stations.",
        "kralupy": _kralupy_derivation(),
        "synthetic": [
            _synthetic_payload(_synthetic_symmetric()),
            _synthetic_payload(_synthetic_asymmetric()),
            _synthetic_payload(_synthetic_transitions()),
        ],
    }


def bands_payload(result) -> dict:
    """The wire form of a `Bands`: one object per row, the keys those of `alignment.bands`."""
    return {
        "station_from": result.station_from,
        "station_to": result.station_to,
        "horizontal": [
            {"kind": r.kind, "s0": r.s0, "s1": r.s1, "radius": r.radius, "a": r.a, "direction": r.direction}
            for r in result.horizontal
        ],
        "vertical": [
            {"kind": r.kind, "s0": r.s0, "s1": r.s1, "grade_permille": r.grade_permille, "radius": r.radius}
            for r in result.vertical
        ],
        "vpis": [{"station": r.station, "height": r.height} for r in result.vpis],
        "cant": [
            {"s0": r.s0, "s1": r.s1, "d0_mm": r.d0_mm, "d1_mm": r.d1_mm, "shape": r.shape}
            for r in result.cant
        ],
        "ticks": [
            {"station": r.station, "design_height": r.design_height, "ground_height": r.ground_height}
            for r in result.ticks
        ],
        "chainage_breaks": [
            {"station": c.station, "back": c.back, "ahead": c.ahead} for c in result.chainage_breaks
        ],
    }


def bands() -> dict:
    """T-175: the bands of the design derived from the Kralupy LandXML, over the whole line and with no
    terrain, so every tick's ground is null. The client lays its bands strip out on them."""
    raw = read_landxml(KRALUPY)[0]
    crs = ProjectCRS(f"EPSG:{raw.epsg}")
    aln = to_alignment(raw, crs).alignment
    design = derive(aln).design
    return {
        "source_note": "The bands of the Kralupy derivation (alignment.bands), no terrain.",
        "kralupy": bands_payload(compute_bands(aln, evaluate_full(design))),
    }


def ifc_axes() -> dict:
    """T-222: the model and Godot coordinates of an IFC export, from the Kralupy alignment's base point. The
    points are seven stations of the alignment, two positive Křovák token pairs (resolved as the LandXML
    reader resolves them), and one point 30 km from the base. Each gives `(E - E0, N - N0, H - H0)` for IFC
    and Godot's `(E - E0, H - H0, -(N - N0))`."""
    raw = read_landxml(KRALUPY)[0]
    crs = ProjectCRS(f"EPSG:{raw.epsg}")
    aln = to_alignment(raw, crs).alignment
    start = np.array([aln.station_start])
    start_en = aln.horizontal.point(start)[0]
    start_h = float(aln.vertical.elevation(start)[0])
    base = BasePoint.rounded(float(start_en[0]), float(start_en[1]), start_h)
    stations = aln.station_start + np.array([0.0, 40.0, 150.0, 333.0, 500.0, 712.5, 900.0])
    along = aln.horizontal.point(stations)
    heights = aln.vertical.elevation(stations)
    tokens = resolve_coordinates(np.array([[1036100.0, 744900.0], [1036050.5, 744950.25]]), crs, "auto", "NE")
    points = [(float(along[i, 0]), float(along[i, 1]), float(heights[i])) for i in range(len(stations))]
    points += [(float(tokens[i, 0]), float(tokens[i, 1]), 180.0 + i) for i in range(2)]
    points.append((base.easting + 30000.0, base.northing - 30000.0, base.height + 120.0))
    east = np.array([p[0] for p in points])
    north = np.array([p[1] for p in points])
    height = np.array([p[2] for p in points])
    model = to_model(east, north, height, base)
    godot = to_godot(east, north, height, base)
    return {
        "source_note": "The IFC axes at the Kralupy base point: model (E-E0, N-N0, H-H0), z up; Godot.",
        "base_point": {"easting": base.easting, "northing": base.northing, "height": base.height},
        "points": [{"e": p[0], "n": p[1], "h": p[2]} for p in points],
        "model": [[float(model[0][i]), float(model[1][i]), float(model[2][i])] for i in range(len(points))],
        "godot": [[float(godot[0][i]), float(godot[1][i]), float(godot[2][i])] for i in range(len(points))],
    }


def bcf_camera() -> dict:
    """T-229 B: 20 cameras in three forms. `world` is (E, N, H) in the project CRS, the review topic's form;
    `godot` is the client's axes relative to the base point, `(E - E0, H - H0, -(N - N0))`, for a position and
    `(dE, dH, -dN)` for a direction; `bcf` is the IFC export's engineering coordinates, `(E - E0, N - N0,
    H - H0)`. Perspective cameras carry a vertical field of view in degrees, orthogonal ones a view-to-world
    scale. The last camera is about 15 km from the base point."""
    base = BasePoint(-733000.0, -1024800.0, 200.0)
    rng = np.random.default_rng(229)
    cameras = []
    for index in range(20):
        far = index == 19
        offset = (
            np.array([10600.0, -10600.0, 35.0]) if far else rng.uniform([-900, -900, -40], [900, 900, 120])
        )
        position = base.as_array() + offset
        direction = rng.normal(size=3)
        direction /= np.linalg.norm(direction)
        up = np.array([0.0, 0.0, 1.0]) - direction[2] * direction
        up /= np.linalg.norm(up)
        world = WorldCamera(
            kind="orthogonal" if index % 4 == 3 else "perspective",
            position=(float(position[0]), float(position[1]), float(position[2])),
            direction=(float(direction[0]), float(direction[1]), float(direction[2])),
            up=(float(up[0]), float(up[1]), float(up[2])),
            field_of_view=None if index % 4 == 3 else float(30.0 + 2.5 * index),
            view_to_world_scale=float(5.0 + index) if index % 4 == 3 else None,
        )
        engineering = to_bcf(world, base)
        godot_position = points_to_godot(np.array([world.position]), base, dtype=np.float64)[0]
        godot_direction = vector_to_godot(np.array(world.direction), dtype=np.float64)
        godot_up = vector_to_godot(np.array(world.up), dtype=np.float64)
        lens = {"field_of_view": world.field_of_view, "view_to_world_scale": world.view_to_world_scale}
        cameras.append(
            {
                "kind": world.kind,
                **lens,
                "world": {
                    "position": list(world.position),
                    "direction": list(world.direction),
                    "up": list(world.up),
                },
                "godot": {
                    "position": godot_position.tolist(),
                    "direction": godot_direction.tolist(),
                    "up": godot_up.tolist(),
                },
                "bcf": {
                    "position": list(engineering.position),
                    "direction": list(engineering.direction),
                    "up": list(engineering.up),
                },
            }
        )
    return {
        "source_note": "BCF cameras (T-229 B): world (E, N, H), Godot axes from the base point, BCF.",
        "base_point": {"easting": base.easting, "northing": base.northing, "height": base.height},
        "cameras": cameras,
    }


def _sleeper_case(name: str, start: float, end: float, spacing: float, excluded, chunks) -> dict:
    """One sleeper case: the stations, and the members of each chunk `[lo, hi)` (the last also `s = hi`)."""
    from coypu_design.track import in_chunk, sleeper_grid

    stations = sleeper_grid(start, end, spacing, excluded)
    members = []
    for lo, hi, last in chunks:
        mask = in_chunk(stations, lo, hi, last)
        members.append({"lo": lo, "hi": hi, "last": last, "indices": [int(i) for i in np.flatnonzero(mask)]})
    return {
        "name": name,
        "station_start": start,
        "station_end": end,
        "spacing_m": spacing,
        "excluded": [list(item) for item in excluded],
        "stations": [float(s) for s in stations],
        "chunks": members,
    }


def _sleeper_range_case(name: str, ranges, excluded=()) -> dict:
    """One case of a track whose runs differ in spacing (T-279): each run's grid start and its stations."""
    from coypu_design.track import SleeperRun, lay_out, run_stations

    runs = lay_out([SleeperRun(*item) for item in ranges])
    return {
        "name": name,
        "excluded": [list(item) for item in excluded],
        "ranges": [
            {
                "station_from": run.station_from,
                "station_to": run.station_to,
                "spacing_m": run.spacing_m,
                "grid_start": run.grid_start,
                "last": run is runs[-1],
                "stations": [float(s) for s in run_stations(run, run is runs[-1], excluded)],
            }
            for run in runs
        ],
    }


def sleepers() -> dict:
    """T-224 A: the sleeper stations of a track, one rule for the IFC export and the client. A station is
    `station_start + k * spacing_m` (a product, not an accumulated sum), a station inside a closed excluded
    range has no sleeper, and a chunk `[lo, hi)` shows `lo <= s < hi` with the last chunk also `s = hi`. The
    sleeper size and offsets are the same as `coypu_design.track`'s constants."""
    from coypu_design.track import (
        DEFAULT_SPACING_M,
        RAIL_FOOT_DEPTH_M,
        SLEEPER_DROP_M,
        SLEEPER_HEIGHT_M,
        SLEEPER_LENGTH_M,
        SLEEPER_TOP_ABOVE_BALLAST_M,
        SLEEPER_WIDTH_M,
    )

    boundary = 417 * 0.6
    cases = [
        _sleeper_case("plain", 0.0, 100.0, 0.6, (), [(0.0, 100.0, True)]),
        _sleeper_case("off_grid", 0.25, 62.5, 0.6, (), [(0.25, 30.0, False), (30.0, 62.5, True)]),
        _sleeper_case(
            "excluded",
            0.0,
            120.0,
            0.6,
            ((10.2, 20.4), (60.0, 61.2)),
            [(0.0, 60.0, False), (60.0, 120.0, True)],
        ),
        _sleeper_case(
            "chunk_boundary",
            0.0,
            500.0,
            0.6,
            (),
            [(0.0, boundary, False), (boundary, 500.0, True)],
        ),
    ]
    range_cases = [
        _sleeper_range_case("one_spacing", [(0.0, 20.1, 0.6), (20.1, 40.0, 0.6)]),
        _sleeper_range_case("wider", [(0.0, 20.1, 0.6), (20.1, 40.0, 0.7)]),
        _sleeper_range_case("closer", [(0.25, 20.0, 1.2), (20.0, 32.0, 0.5)], ((25.0, 27.0),)),
        _sleeper_range_case("on_a_sleeper", [(0.0, 12.0, 0.6), (12.0, 24.0, 0.65)]),
        _sleeper_range_case("slab_between", [(0.0, 10.0, 0.6), (10.0, 20.0, 0.0), (20.0, 30.0, 0.6)]),
    ]
    return {
        "source_note": "The sleeper stations of a track (T-224 A): station_start + k * spacing_m, closed "
        "excluded ranges removed, chunks [lo, hi) with the last chunk closed at hi.",
        "default_spacing_m": DEFAULT_SPACING_M,
        "sleeper": {
            "length_m": SLEEPER_LENGTH_M,
            "width_m": SLEEPER_WIDTH_M,
            "height_m": SLEEPER_HEIGHT_M,
            "rail_foot_depth_m": RAIL_FOOT_DEPTH_M,
            "top_above_ballast_m": SLEEPER_TOP_ABOVE_BALLAST_M,
            "drop_m": SLEEPER_DROP_M,
        },
        "cases": cases,
        "range_cases": range_cases,
    }


SHEET_TEXTS = (
    "Příčný řez km 6,360",
    "ŽLUŤOUČKÝ KŮŇ ÚPĚL ĎÁBELSKÉ ÓDY",
    "Příliš žluťoučký kůň",
    "Odvodňovací příkop vpravo",
    "Kolej č. 1, nástupiště č. 2",
    "Mostní objekt ev. č. 7",
    "Výhybka č. 14 – odbočná větev",
    "Nivelační bod ŘÍČANY",
    "Ústí tunelu, pražský portál",
    "Šířka koruny pražce 2,60 m",
    "Čáry vlečky: ěščřžýáíéůú",
    "ĚŠČŘŽÝÁÍÉŮÚĎŤŇÓ",
    "Úroveň temene kolejnice",
    "Sklonovník ‰ – 2,5 ‰",
    "Kilometrovník 6,4 (ţ ĺ ľ ŕ)",
    "Zastávka Nelahozeves zámek",
    "Přejezd P 1234, závory",
    "Výška trolejového drátu 5,50 m",
    "Opěrná zeď – úsek ď/ť/ň",
    "Ligatury fi fl ffi: official, řešení",
)
SHEET_TEXT_HEIGHTS_MM = (1.8, 2.5, 3.5, 5.0, 7.0)


def _drawing_fixtures():
    """`tests/drawing_fixtures.py` builds the hand-made composed sheets of the drawing writers' tests; the
    golden reuses it through a `sys.path` insert, as [_build_tram_loop] does, so the golden sheet never drifts
    from it."""
    tests_dir = str(BACKEND_TESTS)
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    import drawing_fixtures

    return drawing_fixtures


def sheet_text() -> dict:
    """T-221 A, criterion 2: the backend's width of 20 strings with Czech letters in both faces, at the em
    size of their cap height, as `coypu_drafting.text` measures them (the sum of the advances, no kerning).
    The client's canvas must give the same widths within 0.05 mm."""
    from coypu_drafting.text import em_mm, text_width
    from coypu_io_drawings.fonts import FONT_FAMILY, load_font_metrics

    metrics = load_font_metrics()
    cases = []
    for index, text in enumerate(SHEET_TEXTS):
        height = SHEET_TEXT_HEIGHTS_MM[index % len(SHEET_TEXT_HEIGHTS_MM)]
        for face in ("regular", "bold"):
            cases.append(
                {
                    "text": text,
                    "face": face,
                    "height_mm": height,
                    "em_mm": em_mm(metrics.faces[face], height),
                    "width_mm": text_width(metrics, text, height, face),
                }
            )
    return {
        "source_note": "Text widths of the drawing composer (T-221 A, criterion 2): "
        "em_mm = height * UPM / cap height, width = the sum of the advances at em_mm, no kerning.",
        "family": FONT_FAMILY,
        "tolerance_mm": 0.05,
        "cases": cases,
    }


def _svg_items(svg: str) -> dict:
    texts = []
    pattern = re.compile(
        r'<text x="([-0-9.]+)" y="([-0-9.]+)"[^>]*?'
        r'(?: transform="rotate\(([-0-9.]+) [^)]*\)")?>([^<]*)</text>'
    )
    for x, y, angle, text in pattern.findall(svg):
        texts.append(
            {"text": html.unescape(text), "x": float(x), "y": float(y), "rotate_deg": float(angle or 0.0)}
        )
    images = [
        {"matrix": [float(value) for value in match.split()]}
        for match in re.findall(r'<image [^>]*transform="matrix\(([^)]*)\)"', svg)
    ]
    return {"texts": texts, "images": images}


def sheet_composition() -> dict:
    """T-221 A, criterion 1: a small synthetic plan sheet as `drawing.compose` sends it, with two plan
    viewports, a base-map image in the first, Czech texts on the paper (one rotated), and the SVG writer's
    placement of its texts and its image on the same paper, y down. The client's draw list must hold one entry
    per path, text and image with the coordinates as received, and place the rotated text and the image as the
    SVG does."""
    from types import SimpleNamespace

    from coypu_drafting.model import Text
    from coypu_io_drawings.fonts import load_font_metrics
    from coypu_io_drawings.svg import write_svg
    from coypu_server.drawing_views import _wire

    fx = _drawing_fixtures()
    metrics = load_font_metrics()
    track = fx._polyline(
        [(fx.PLAN_E - 500.0, fx.PLAN_N), (fx.PLAN_E + 500.0, fx.PLAN_N + 300.0)], "track:axis", "track"
    )
    first = fx._plan_viewport(
        "plan-a", (40.0, 300.0, 400.0, 200.0), 1000, [fx._base_map(), track, fx._piece()]
    )
    second = fx._plan_viewport("plan-b", (480.0, 300.0, 200.0, 120.0), 200, [fx._piece()])
    texts = (
        Text(
            text="Příčný řez km 6,360",
            anchor=(60.0, 200.0),
            height_mm=3.5,
            rotation_rad=0.0,
            justify="bl",
            role="field",
            face="regular",
            layer="annotation",
            key="text:flat",
        ),
        Text(
            text="ŽLUŤOUČKÝ KŮŇ",
            anchor=(300.0, 150.0),
            height_mm=5.0,
            rotation_rad=float(np.radians(30.0)),
            justify="mc",
            role="label",
            face="bold",
            layer="annotation",
            key="text:rotated",
        ),
    )
    composed = fx._composed("sheet-golden", [first, second], texts)
    prepared = SimpleNamespace(
        sheet_id="sheet-golden",
        key=("", "", "", "", "", "content-golden"),
        view=SimpleNamespace(plan_tracks=lambda: ()),
    )
    composition = _wire(composed, prepared, fx.style(), metrics, None)
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "sheet.svg"
        write_svg([composed], target, metrics=metrics)
        svg = target.read_text(encoding="utf-8")
    points = np.asarray(composition.blobs["points"], dtype=np.float32)
    images = [
        base64.b64encode(np.asarray(composition.blobs[image["blob"]], dtype=np.uint8).tobytes()).decode(
            "ascii"
        )
        for image in composition.result["images"]
    ]
    return {
        "source_note": "A synthetic plan sheet as drawing.compose sends it (T-221 A, criterion 1): "
        "`composition` is the answer, `points` the float32 blob as rows, `images` the PNG blobs in base64, "
        "and `svg` the SVG writer's text positions and image matrices on the paper flipped to y down.",
        "composition": composition.result,
        "points": [[float(x), float(y)] for x, y in points.tolist()],
        "images": images,
        "svg": _svg_items(svg),
    }


def main() -> None:
    GOLDEN.mkdir(parents=True, exist_ok=True)
    payloads = (
        ("origin_mapping.json", origin_mapping()),
        ("frame_eval.json", frame_eval()),
        ("run_table.json", run_table()),
        ("trainset_chain.json", trainset_chain()),
        ("ipc_blob_frame.json", ipc_blob_frame()),
        ("transitions.json", transitions()),
        ("alignment_design.json", alignment_design()),
        ("bands.json", bands()),
        ("ifc_axes.json", ifc_axes()),
        ("bcf_camera.json", bcf_camera()),
        ("sleepers.json", sleepers()),
        ("sheet_text.json", sheet_text()),
        ("sheet_composition.json", sheet_composition()),
    )
    for name, payload in payloads:
        (GOLDEN / name).write_text(json.dumps(payload, indent=2), encoding="utf-8", newline="\n")
        print(f"wrote {GOLDEN / name}")


if __name__ == "__main__":
    main()
