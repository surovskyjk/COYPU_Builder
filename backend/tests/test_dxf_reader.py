"""T-183 Part A, the DXF reader: geometry, units, the Křovák sign, block transforms, robustness and limits.

Every fixture is synthetic and written by `tools/make_dxf_fixtures.py`. The expected values are computed here,
by the arithmetic of the drawings, and never by the reader. The geometry tests use UTM 33N as the project CRS,
which has no sign rule, so a drawing's coordinates are its project coordinates; the Křovák tests use
EPSG:5514.
"""

from __future__ import annotations

import math
import threading
import time
from pathlib import Path

import ezdxf
import numpy as np
import pytest

from coypu_io_gis import jobs
from coypu_io_gis.sources import registry
from coypu_io_gis.sources.runner import run_import
from coypu_io_gis.vector import dxf as dxf_module
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_model.basemap import BaseMapLayer, BaseMapPoint, BaseMapPolyline, BaseMapText
from coypu_model.sources import BBoxClip, ImportSettings, SourceKind

FIXTURES = Path(__file__).parent / "fixtures" / "dxf"
UTM = "EPSG:32633"
KROVAK = "EPSG:5514"


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    """Each test has its own registry, with the vector readers on it."""
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def read(path: Path, *, crs: str = UTM, clip=None, **settings):
    """The import of one drawing as a base map, with the settings given and the CRS as its own."""
    values = {"horizontal_crs": crs, "clip": clip, **settings}
    return run_import(
        path, SourceKind.BASEMAP, ImportSettings(**values), ProjectCRS(crs), {}, format_id="dxf"
    )


def payloads_of(outcome, kind):
    return [p for p in outcome.payloads.values() if isinstance(p, kind)]


def polylines_on(outcome, layer: str) -> list[BaseMapPolyline]:
    return [p for p in payloads_of(outcome, BaseMapPolyline) if p.layer == layer]


def circle_error(points: np.ndarray, centre: tuple[float, float], radius: float) -> float:
    """The largest distance from a chord's midpoint to the circle: a flattening's sagitta error."""
    mids = (points[:-1, :2] + points[1:, :2]) / 2
    distances = np.hypot(mids[:, 0] - centre[0], mids[:, 1] - centre[1])
    return float(np.max(np.abs(distances - radius)))


def closed(line: BaseMapPolyline) -> bool:
    return bool(np.allclose(line.points[0], line.points[-1]))


def test_lines_and_points_keep_their_coordinates_and_layers():
    outcome = read(FIXTURES / "basic.dxf")
    straight = [line for line in polylines_on(outcome, "PARCELS") if len(line.points) == 2]
    assert any(np.allclose(line.points[:, :2], [[100.0, 200.0], [300.0, 200.0]]) for line in straight)
    points = payloads_of(outcome, BaseMapPoint)
    assert len(points) == 1
    assert points[0].layer == "LABELS"
    assert np.allclose(points[0].point[:2], [1000.0, 200.0])


def test_a_bulge_is_flattened_to_the_chord_tolerance_and_bulges_the_right_way():
    outcome = read(FIXTURES / "basic.dxf", arc_tolerance_m=0.05)
    line = next(p for p in polylines_on(outcome, "PARCELS") if np.isclose(p.points[0, 0], 400.0))
    start = int(np.nonzero(np.isclose(line.points[:, 0], 500.0) & np.isclose(line.points[:, 1], 200.0))[0][0])
    arc = line.points[start:]
    # the semicircle from (500, 200) to (600, 200), counter-clockwise, runs south of the chord
    assert circle_error(arc, (550.0, 200.0), 50.0) <= 0.05 + 1e-9
    assert np.allclose(arc[-1], [600.0, 200.0, 0.0], atol=1e-9)
    assert arc[:, 1].min() < 200.0 - 49.0


def test_an_arc_and_a_circle_are_flattened_to_the_chord_tolerance():
    outcome = read(FIXTURES / "basic.dxf", arc_tolerance_m=0.05)
    arc = next(p for p in polylines_on(outcome, "UTILITY") if np.isclose(p.points[0, 0], 840.0))
    assert np.allclose(arc.points[-1, :2], [800.0, 240.0], atol=1e-9)
    assert circle_error(arc.points, (800.0, 200.0), 40.0) <= 0.05 + 1e-9
    circle = next(p for p in polylines_on(outcome, "UTILITY") if closed(p))
    assert circle_error(circle.points, (900.0, 200.0), 30.0) <= 0.05 + 1e-9


def test_a_finer_tolerance_gives_more_vertices_and_a_smaller_error():
    coarse = read(FIXTURES / "basic.dxf", arc_tolerance_m=0.5)
    fine = read(FIXTURES / "basic.dxf", arc_tolerance_m=0.005)
    count = lambda outcome: sum(len(p.points) for p in polylines_on(outcome, "UTILITY"))  # noqa: E731
    assert count(fine) > count(coarse)
    circle = next(p for p in polylines_on(fine, "UTILITY") if closed(p))
    assert circle_error(circle.points, (900.0, 200.0), 30.0) <= 0.005 + 1e-9


def test_text_and_mtext_are_read_with_anchor_string_height_and_rotation():
    outcome = read(FIXTURES / "basic.dxf")
    texts = payloads_of(outcome, BaseMapText)
    parcel = next(t for t in texts if t.text == "Parcel 12")
    assert np.allclose(parcel.anchor[:2], [100.0, 400.0])
    assert math.isclose(parcel.height_m, 2.0, rel_tol=1e-9)
    assert math.isclose(parcel.rotation_deg, 30.0, abs_tol=1e-6)
    assert any("Line one" in t.text for t in texts)


def test_colours_come_from_the_layer_aci_or_the_entity_true_colour():
    outcome = read(FIXTURES / "basic.dxf")
    red = next(p for p in polylines_on(outcome, "PARCELS") if len(p.points) == 2)
    assert red.colour == (255, 0, 0)  # ACI 1 from the PARCELS layer
    circle = next(p for p in polylines_on(outcome, "UTILITY") if closed(p))
    assert circle.colour == (0x00, 0xA0, 0xFF)  # the entity's own true colour


def test_each_layer_gets_one_record_with_its_colour():
    outcome = read(FIXTURES / "basic.dxf")
    layers = {p.name: p.colour for p in payloads_of(outcome, BaseMapLayer)}
    assert set(layers) == {"PARCELS", "UTILITY", "LABELS"}
    assert layers["PARCELS"] == (255, 0, 0)


def test_nested_inserts_follow_their_full_transform_exactly():
    outcome = read(FIXTURES / "nested_inserts.dxf")
    found = [line.points[:, :2] for line in polylines_on(outcome, "CELLS")]

    def apply_block(point, insert, rotation, scale):
        """DXF's order for one insert: scale about the block's origin, rotate, then move to the insert
        point."""
        x, y = point[0] * scale[0], point[1] * scale[1]
        c, s = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
        return np.array([x * c - y * s + insert[0], x * s + y * c + insert[1]])

    def in_outer_rotated(point):
        return apply_block(point, (10.0, 0.0), 90.0, (2.0, 3.0))

    def in_outer_mirrored(point):
        return np.array([-point[0] - 5.0, point[1] + 4.0])  # xscale -1 mirrors x, then the insert moves it

    def top(point):
        return apply_block(point, (1000.0, 2000.0), 30.0, (1.5, 1.5))

    expected = []
    for start, end in (((0.0, 0.0), (1.0, 0.0)), ((0.0, 0.0), (0.0, 2.0))):
        for inside in (in_outer_rotated, in_outer_mirrored):
            expected.append(np.array([top(inside(np.array(start))), top(inside(np.array(end)))]))
    for wanted in expected:
        assert any(
            line.shape == wanted.shape and np.allclose(line, wanted, atol=1e-9, rtol=0) for line in found
        ), f"no line matches {wanted.tolist()}"


def test_a_minsert_array_gives_every_element_exactly():
    outcome = read(FIXTURES / "nested_inserts.dxf")
    starts = set()
    for line in polylines_on(outcome, "CELLS"):
        if len(line.points) == 2 and np.allclose(line.points[1, :2] - line.points[0, :2], [4.0, 0.0]):
            starts.add((round(float(line.points[0, 0]), 9), round(float(line.points[0, 1]), 9)))
    expected = {(20.0 * col, 5000.0 + 10.0 * row) for row in range(2) for col in range(3)}
    assert starts == expected


def test_millimetres_are_scaled_to_metres_and_an_override_wins():
    outcome = read(FIXTURES / "units_mm.dxf")
    line = next(p for p in payloads_of(outcome, BaseMapPolyline) if len(p.points) == 2)
    assert np.allclose(line.points[:, :2], [[1000.0, 2000.0], [1001.0, 2000.0]], atol=1e-12)
    arc = next(p for p in payloads_of(outcome, BaseMapPolyline) if len(p.points) > 2)
    assert circle_error(arc.points, (1000.0, 2100.0), 0.5) <= 0.05 + 1e-9
    overridden = read(FIXTURES / "units_mm.dxf", drawing_unit_m=1.0)
    line = next(p for p in payloads_of(overridden, BaseMapPolyline) if len(p.points) == 2)
    assert np.allclose(line.points[:, :2], [[1000000.0, 2000000.0], [1001000.0, 2000000.0]], atol=1e-6)


def test_positive_and_negative_krovak_tokens_give_the_same_east_and_north():
    positive = read(FIXTURES / "krovak_positive.dxf", crs=KROVAK)
    negative = read(FIXTURES / "krovak_negative.dxf", crs=KROVAK)
    point_p = payloads_of(positive, BaseMapPoint)[0].point
    point_n = payloads_of(negative, BaseMapPoint)[0].point
    assert np.allclose(point_p[:2], [-740000.0, -1050000.0], atol=1e-6)
    assert np.allclose(point_n[:2], [-740000.0, -1050000.0], atol=1e-6)


def test_coordinate_order_ne_swaps_the_axes():
    outcome = read(FIXTURES / "basic.dxf", coordinate_order="NE")
    line = next(p for p in polylines_on(outcome, "PARCELS") if len(p.points) == 2)
    assert np.allclose(line.points[:, :2], [[200.0, 100.0], [200.0, 300.0]])


def test_a_damaged_drawing_is_recovered_and_the_repair_is_a_warning():
    outcome = read(FIXTURES / "damaged.dxf")
    assert len(payloads_of(outcome, BaseMapPolyline)) == 2
    assert any("repair" in warning for warning in outcome.warnings)


def test_a_sound_drawing_is_read_without_recover(monkeypatch):
    calls: list[Path] = []
    real = ezdxf.recover.readfile

    def spy(path, *args, **kwargs):
        calls.append(Path(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(ezdxf.recover, "readfile", spy)
    outcome = read(FIXTURES / "basic.dxf")
    assert payloads_of(outcome, BaseMapPolyline)
    assert calls == []
    assert not any("repair" in warning for warning in outcome.warnings)


def test_a_damaged_drawing_goes_through_recover_and_its_repairs_are_counted(monkeypatch):
    calls: list[Path] = []
    real = ezdxf.recover.readfile

    def spy(path, *args, **kwargs):
        calls.append(Path(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(ezdxf.recover, "readfile", spy)
    outcome = read(FIXTURES / "damaged.dxf")
    assert calls == [FIXTURES / "damaged.dxf"]
    assert any("1 repair(s) were made" in warning for warning in outcome.warnings)


def test_a_cp1250_text_reads_its_czech_letters():
    outcome = read(FIXTURES / "cp1250.dxf")
    assert [t.text for t in payloads_of(outcome, BaseMapText)] == ["Žluťoučký kůň ř"]


def test_a_self_referencing_block_is_refused_by_name():
    with pytest.raises(ValueError, match="'LOOP' refers to itself"):
        read(FIXTURES / "self_reference.dxf")


def test_sixteen_levels_are_read_and_seventeen_are_refused_by_name():
    assert payloads_of(read(FIXTURES / "nest16.dxf"), BaseMapPolyline)
    with pytest.raises(ValueError, match="'LEVEL16' is nested deeper than 16 levels"):
        read(FIXTURES / "nest17.dxf")


def test_a_dwg_file_is_refused_with_the_plain_message(tmp_path):
    path = tmp_path / "drawing.dxf"
    path.write_bytes(b"AC1015" + b"\x00" * 64)
    with pytest.raises(ValueError) as caught:
        read(path)
    assert str(caught.value) == dxf_module.DWG_REFUSAL
    assert "Save it as DXF in your CAD application, then import the DXF." in str(caught.value)


def test_a_file_over_the_size_limit_is_refused_naming_the_limit(monkeypatch):
    monkeypatch.setattr(dxf_module, "MAX_DXF_BYTES", 100)
    with pytest.raises(ValueError, match="more than the limit of 100 bytes"):
        read(FIXTURES / "basic.dxf")


def test_a_result_over_a_limit_is_refused_naming_the_limit(monkeypatch):
    monkeypatch.setattr(dxf_module, "MAX_TEXTS", 1)
    with pytest.raises(ValueError, match="more than 1 texts"):
        read(FIXTURES / "basic.dxf")


def test_the_clip_cuts_a_line_at_its_boundary_and_drops_what_lies_outside():
    outcome = read(FIXTURES / "basic.dxf", clip=BBoxClip(150.0, 0.0, 250.0, 1000.0))
    line = next(p for p in polylines_on(outcome, "PARCELS") if len(p.points) == 2)
    assert np.allclose(line.points[:, :2], [[150.0, 200.0], [250.0, 200.0]], atol=1e-9)
    assert not payloads_of(outcome, BaseMapPoint)  # the point at x = 1000 is outside the box
    assert not [p for p in polylines_on(outcome, "PARCELS") if np.isclose(p.points[0, 0], 400.0)]


def test_a_layer_filter_keeps_only_the_named_layers():
    outcome = read(FIXTURES / "basic.dxf", layers=("PARCELS",))
    layers = {p.layer for p in payloads_of(outcome, BaseMapPolyline)} | {
        t.layer for t in payloads_of(outcome, BaseMapText)
    }
    assert layers == {"PARCELS"}


def test_a_cancel_during_the_walk_is_honoured_within_a_second(monkeypatch, tmp_path):
    path = tmp_path / "many.dxf"
    _write_lines(path, 60_000)
    token = CancelToken(None, "many.dxf")
    monkeypatch.setattr(jobs, "default_token", lambda name: token)
    cancelled_at: list[float] = []
    original = dxf_module.Walker.run

    def run_then_cancel(self, scale):
        token.cancel()
        cancelled_at.append(time.monotonic())
        original(self, scale)

    monkeypatch.setattr(dxf_module.Walker, "run", run_then_cancel)
    with pytest.raises(Exception) as caught:
        read(path)
    assert time.monotonic() - cancelled_at[0] < 1.0
    assert (
        "cancelled" in str(caught.value)
        or "Cancelled" in type(caught.value).__name__
        or "cancel" in str(caught.value)
    )


def test_a_cancel_while_ezdxf_loads_the_drawing_is_honoured_within_a_second(monkeypatch):
    """T-163 Part B: ezdxf reads a drawing in one call, so the reader waits for it on its token; a cancel ends
    the wait at once although the load itself runs on."""
    token = CancelToken(None, "basic.dxf")
    monkeypatch.setattr(jobs, "default_token", lambda name: token)
    release = threading.Event()
    original = dxf_module._recover

    def slow_recover(path, name):
        release.wait(30.0)
        return original(path, name)

    monkeypatch.setattr(dxf_module, "_recover", slow_recover)
    threading.Timer(0.2, token.cancel).start()
    try:
        start = time.monotonic()
        with pytest.raises(Exception) as caught:
            read(FIXTURES / "basic.dxf")
        assert time.monotonic() - start < 1.0
    finally:
        release.set()
    assert "cancelled" in str(caught.value)


def _write_lines(path: Path, count: int) -> None:
    """A drawing of `count` short lines, written by the test in its own folder."""
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i in range(count):
        msp.add_line((float(i % 1000), float(i // 1000)), (float(i % 1000) + 0.5, float(i // 1000)))
    doc.saveas(path)
