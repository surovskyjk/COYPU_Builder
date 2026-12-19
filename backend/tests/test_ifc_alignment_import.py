"""The IFC 4.3 alignment reader (ADR 0024 §11, T-223 Part B, contract 5 and acceptance 4) and layer 3 of the
validation (contract 7). The fixtures are written by ifcopenshell's alignment API in
`tools/make_ifc_fixtures.py`, not by our exporter; the expected kernel elements, profiles and cants are
built here from the same build script, independently of the reader.
"""

from __future__ import annotations

import importlib.util
import math
import re
from dataclasses import fields
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("ifcopenshell")

import ifcopenshell  # noqa: E402
import ifcopenshell.api.root  # noqa: E402

from coypu_io_ifc import alignment_import  # noqa: E402
from coypu_io_ifc.validate import ALIGNMENT_LAYER, validate  # noqa: E402
from coypu_io_ifc.view import BreakInfo  # noqa: E402
from coypu_kernel.geometry.cant import RampShape, RotationPivot  # noqa: E402
from coypu_kernel.geometry.horizontal import HorizontalAlignment  # noqa: E402
from coypu_kernel.messages import MessageError  # noqa: E402

FIXTURES_IFC = Path(__file__).parent / "fixtures" / "ifc"
ALL_TYPES = FIXTURES_IFC / "alignment_all_types.ifc"
WITH_BREAK = FIXTURES_IFC / "alignment_break.ifc"
SINE = FIXTURES_IFC / "alignment_sine.ifc"
ROTATED = FIXTURES_IFC / "alignment_rotated.ifc"
TOOL = Path(__file__).resolve().parents[2] / "tools" / "make_ifc_fixtures.py"
PARAMETER_TOLERANCE = 1e-9
POSITION_TOLERANCE_M = 1e-6
STEP_M = 1.0
# A rebuilt fixture's floats may differ from the committed file's in their last bits: the sine fixture's
# values come from the platform's libm, one ulp apart between Windows and Linux (CI run 50413721300).
FIXTURE_FLOAT_RELATIVE = 1e-12
_STEP_REAL = re.compile(r"-?\d+\.\d*(?:E[-+]?\d+)?")


def _tool():
    spec = importlib.util.spec_from_file_location("make_ifc_fixtures_t223b", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fx = _tool()
OFFSET = (fx.ALIGNMENT_E, fx.ALIGNMENT_N, fx.ALIGNMENT_H)


def _read(path: Path) -> dict[str, alignment_import.ImportedAlignment]:
    return {item.name: item for item in alignment_import.read_alignments(path)}


def _expected_elements(build, offset: tuple[float, float] = (0.0, 0.0)) -> list[Any]:
    """The kernel elements of the build script's horizontal segments, moved by `offset`."""
    return [
        fx.kernel_element(
            segment.kind,
            x + offset[0],
            y + offset[1],
            direction,
            segment.start_radius,
            segment.end_radius,
            segment.length,
        )
        for segment, x, y, direction in fx.horizontal_chain(build)[:-1]
    ]


def _same_element(read: Any, expected: Any) -> None:
    assert type(read) is type(expected)
    for item in fields(expected):
        if not item.init:
            continue
        got, want = getattr(read, item.name), getattr(expected, item.name)
        if item.name == "heading_start":
            difference = math.remainder(float(got) - float(want), 2.0 * math.pi)
            assert abs(difference) <= PARAMETER_TOLERANCE, (item.name, got, want)
        elif isinstance(want, bool):
            assert got is want, item.name
        else:
            assert abs(float(got) - float(want)) <= PARAMETER_TOLERANCE, (item.name, got, want)


def _expected_height(build, distance: float) -> float:
    """The build script's profile at `distance` along: each segment the parabola of its grades."""
    for segment, start, height in fx.vertical_chain(build):
        if segment.length > 0.0 and distance <= start + segment.length + 1e-12:
            u = distance - start
            g1, g2 = segment.start_gradient, segment.end_gradient
            return height + g1 * u + (g2 - g1) * u * u / (2.0 * segment.length) + fx.ALIGNMENT_H
    raise AssertionError(distance)


def _stations(alignment) -> np.ndarray:
    count = int(math.floor(alignment.length / STEP_M)) + 1
    return np.append(alignment.station_start + STEP_M * np.arange(count), alignment.station_end)


# --- the fixtures ------------------------------------------------------------------------------------------


def _step_mismatch(got: str, want: str) -> str | None:
    """Where two STEP texts differ, or None. Everything but the reals must be equal character for character;
    each real may differ by `FIXTURE_FLOAT_RELATIVE` of its size (and as much absolutely near zero)."""
    got_text, want_text = _STEP_REAL.split(got), _STEP_REAL.split(want)
    if got_text != want_text:
        got_lines, want_lines = got.splitlines(), want.splitlines()
        line = next((i for i, (a, b) in enumerate(zip(got_lines, want_lines, strict=False)) if a != b), None)
        if line is None:
            return f"text differs: {len(got_lines)} lines against {len(want_lines)}"
        return f"text differs at line {line + 1}"
    for a, b in zip(_STEP_REAL.findall(got), _STEP_REAL.findall(want), strict=True):
        x, y = float(a), float(b)
        if abs(x - y) > FIXTURE_FLOAT_RELATIVE * max(1.0, abs(x), abs(y)):
            return f"{a} against {b}"
    return None


def test_the_committed_fixtures_are_the_build_scripts_output(tmp_path):
    for name, write in fx.FIXTURES.items():
        written = write(tmp_path)
        got = written.read_text(encoding="ascii")
        want = (FIXTURES_IFC / name).read_text(encoding="ascii")
        assert _step_mismatch(got, want) is None, (name, _step_mismatch(got, want))


def test_the_fixture_comparison_allows_only_the_last_bits_of_a_real():
    line = "#7=IFCCARTESIANPOINT((179.87551366759271,3.0111233779963453,0.));"
    assert _step_mismatch(line.replace("963453", "963458"), line) is None
    assert _step_mismatch(line.replace("3.0111233779963453", "3.0111233779"), line) is not None
    assert _step_mismatch(line.replace("#7=", "#8="), line) is not None
    assert _step_mismatch(line.replace("POINT", "POINTS"), line) is not None
    assert _step_mismatch(line.replace(",0.))", ",0.,1.))"), line) is not None


def test_a_text_with_an_extra_last_line_gives_the_line_counts():
    text = "#7=IFCCARTESIANPOINT((1.,2.,0.));\n#8=IFCDIRECTION((1.,0.));\n"
    extra = text + "#9=IFCDIRECTION((0.,1.));\n"
    assert _step_mismatch(extra, text) == "text differs: 3 lines against 2"
    assert _step_mismatch(text, extra) == "text differs: 2 lines against 3"
    assert _step_mismatch(text.replace("#8=", "#6="), text) == "text differs at line 2"


def test_the_fixture_headers_name_only_samples_and_the_generator():
    for path in (ALL_TYPES, WITH_BREAK, SINE, ROTATED):
        header = path.read_bytes().split(b"ENDSEC;", 1)[0].decode("ascii")
        assert "('Sample'),('Sample organisation'),'COYPU Builder make_ifc_fixtures'" in header


# --- acceptance 4: every type, read to the build script's kernel elements -----------------------------------


@pytest.mark.parametrize("build", [fx.LOW_RAIL, fx.CENTRELINE], ids=["low_rail", "centreline"])
def test_every_horizontal_segment_reads_to_the_build_scripts_kernel_element(build):
    read = _read(ALL_TYPES)[build.name].alignment.horizontal.segments
    expected = _expected_elements(build, OFFSET[:2])
    assert len(read) == len(expected)
    for got, want in zip(read, expected, strict=True):
        _same_element(got, want)


def test_the_fixture_covers_every_horizontal_type_in_both_directions():
    kinds = {
        (segment.kind, math.copysign(1.0, segment.start_radius + segment.end_radius))
        for build in (fx.LOW_RAIL, fx.CENTRELINE)
        for segment in build.horizontal
        if segment.kind != "LINE"
    }
    for kind in ("CIRCULARARC", "CLOTHOID", "CUBIC", "BLOSSCURVE"):
        assert {(kind, 1.0), (kind, -1.0)} <= kinds, kind


@pytest.mark.parametrize("build", [fx.LOW_RAIL, fx.CENTRELINE], ids=["low_rail", "centreline"])
def test_the_vertical_profile_reads_to_the_build_script(build):
    alignment = _read(ALL_TYPES)[build.name].alignment
    stations = _stations(alignment)
    expected = [_expected_height(build, s - build.station_start) for s in stations]
    assert np.max(np.abs(alignment.vertical.elevation(stations) - expected)) <= PARAMETER_TOLERANCE


def test_vertical_curves_keep_their_kind_and_radius():
    read = _read(ALL_TYPES)
    low = read[fx.LOW_RAIL.name].alignment.vertical.curves
    assert [(curve.kind, curve.station, curve.length) for curve in low] == [
        ("parabolic", 800.0, 200.0),
        ("circular", 1110.0, 120.0),
    ]
    assert low[1].radius == pytest.approx(120.0 / 0.012, abs=PARAMETER_TOLERANCE)
    (centre,) = read[fx.CENTRELINE.name].alignment.vertical.curves
    assert (centre.kind, centre.station, centre.length) == ("circular", 1400.0, 100.0)


@pytest.mark.parametrize(
    ("build", "pivot"),
    [(fx.LOW_RAIL, RotationPivot.LOW_RAIL), (fx.CENTRELINE, RotationPivot.CENTERLINE)],
    ids=["low_rail", "centreline"],
)
def test_the_cant_reads_to_the_build_script(build, pivot):
    cant = _read(ALL_TYPES)[build.name].alignment.cant
    chain = fx.cant_chain(build)
    stations = [build.station_start + distance for _segment, distance in chain]
    values = [abs(segment.right - segment.left) * 1000.0 for segment, _distance in chain]
    shapes = [RampShape.BLOSS if segment.kind == "BLOSSCURVE" else RampShape.LINEAR for segment, _ in chain]
    assert np.max(np.abs(np.asarray(cant.stations) - stations)) <= PARAMETER_TOLERANCE
    assert np.max(np.abs(np.asarray(cant.cant_mm) - values)) <= PARAMETER_TOLERANCE
    assert cant.pivot is pivot
    assert list(cant.ramp_shapes) == shapes[:-1]
    assert cant.superelevation_base_mm == pytest.approx(build.rail_head_distance * 1000.0)


def test_the_start_station_comes_from_the_referents_and_nothing_is_warned():
    read = _read(ALL_TYPES)
    for build in (fx.LOW_RAIL, fx.CENTRELINE):
        item = read[build.name]
        assert item.alignment.station_start == pytest.approx(build.station_start, abs=PARAMETER_TOLERANCE)
        assert item.breaks == ()
        assert item.warnings == ()
        assert item.global_id == fx.alignment_global_id(fx.ALL_TYPES_LABEL, build.name)


def test_a_referent_with_an_incoming_station_is_a_chainage_break():
    item = _read(WITH_BREAK)[fx.WITH_BREAK.name]
    assert item.alignment.station_start == pytest.approx(1000.0, abs=PARAMETER_TOLERANCE)
    assert item.breaks == (BreakInfo(1400.0, 1400.0, 1450.0),)


def test_the_rotated_map_conversion_is_applied_to_every_position():
    item = _read(ROTATED)[fx.LOW_RAIL.name]
    alignment = item.alignment
    model = HorizontalAlignment(tuple(_expected_elements(fx.LOW_RAIL)), fx.LOW_RAIL.station_start)
    stations = _stations(alignment)
    expected = np.array([fx.rotated_world_point(point) for point in model.point(stations)])
    assert np.max(np.linalg.norm(alignment.horizontal.point(stations) - expected, axis=1)) <= (
        POSITION_TOLERANCE_M
    )
    heights = [_expected_height(fx.LOW_RAIL, s - fx.LOW_RAIL.station_start) for s in stations]
    assert np.max(np.abs(alignment.vertical.elevation(stations) - heights)) <= POSITION_TOLERANCE_M


def test_a_sine_segment_refuses_the_whole_file_naming_the_segment():
    with pytest.raises(MessageError) as caught:
        alignment_import.read_alignments(SINE)
    assert caught.value.key == "ifc.unsupported_segment"
    assert caught.value.message_args == {
        "alignment": fx.WITH_SINE.name,
        "layout": "horizontal",
        "index": 1,
        "type": "SINECURVE",
    }


def test_the_file_declares_its_crs_and_a_different_project_crs_is_refused():
    file = alignment_import.read_alignment_file(ALL_TYPES)
    assert (file.declared_crs, file.georeferenced, file.origin) == (fx.ALIGNMENT_CRS, True, OFFSET)
    alignment_import.check_crs(file, fx.ALIGNMENT_CRS)
    with pytest.raises(MessageError) as caught:
        alignment_import.check_crs(file, "EPSG:32633")
    assert (caught.value.key, caught.value.message_args) == (
        "ifc.crs_mismatch",
        {"file": fx.ALIGNMENT_CRS, "project": "EPSG:32633"},
    )
    alignment_import.check_crs(file, "EPSG:32633", given="EPSG:32633")


# --- the edge cases of the reader --------------------------------------------------------------------------


def _edited(tmp_path: Path, source: Path, edit) -> Path:
    model = ifcopenshell.open(str(source))
    edit(model)
    path = tmp_path / f"edited_{source.name}"
    model.write(str(path))
    return path


def _remove_map_conversion(model) -> None:
    for operation in model.by_type("IfcMapConversion"):
        target = operation.TargetCRS
        model.remove(operation)
        model.remove(target)


def test_a_file_without_a_map_conversion_is_read_in_project_coordinates_with_a_warning(tmp_path):
    path = _edited(tmp_path, ALL_TYPES, _remove_map_conversion)
    file = alignment_import.read_alignment_file(path)
    assert (file.crs_name, file.georeferenced, file.origin) == (None, False, (0.0, 0.0, 0.0))
    item = {entry.name: entry for entry in file.alignments}[fx.LOW_RAIL.name]
    for got, want in zip(item.alignment.horizontal.segments, _expected_elements(fx.LOW_RAIL), strict=True):
        _same_element(got, want)
    assert [warning.key for warning in item.warnings] == ["ifc.no_map_conversion"]


def _remove_referents(model) -> None:
    for referent in model.by_type("IfcReferent"):
        ifcopenshell.api.root.remove_product(model, product=referent)


def test_an_alignment_without_referents_starts_at_0_with_a_warning(tmp_path):
    path = _edited(tmp_path, WITH_BREAK, _remove_referents)
    item = _read(path)[fx.WITH_BREAK.name]
    assert item.alignment.station_start == 0.0
    assert item.breaks == ()
    assert [warning.key for warning in item.warnings] == ["ifc.no_stationing"]


def test_cant_rails_on_neither_pivot_are_refused(tmp_path):
    def lift_both(model) -> None:
        for segment in model.by_type("IfcAlignmentCantSegment"):
            if segment.PredefinedType == "CONSTANTCANT" and segment.StartCantRight:
                segment.StartCantLeft = 0.01
                return

    with pytest.raises(MessageError) as caught:
        alignment_import.read_alignments(_edited(tmp_path, ALL_TYPES, lift_both))
    assert caught.value.key == "ifc.cant_pivot"


def test_a_relative_or_missing_path_is_refused(tmp_path):
    with pytest.raises(MessageError) as relative:
        alignment_import.read_alignments(Path("plan.ifc"))
    assert relative.value.key == "ifc.input_not_absolute"
    with pytest.raises(MessageError) as missing:
        alignment_import.read_alignments(tmp_path / "missing.ifc")
    assert missing.value.key == "ifc.file_not_found"


# --- contract 7: validation layer 3 ------------------------------------------------------------------------


def _change_arc_radius(model) -> None:
    for segment in model.by_type("IfcAlignmentHorizontalSegment"):
        if segment.PredefinedType == "CIRCULARARC":
            segment.StartRadiusOfCurvature = segment.EndRadiusOfCurvature = 420.0
            return


def test_layer_3_finds_nothing_when_the_file_holds_the_expected_alignments():
    expected = {item.global_id: item.alignment for item in alignment_import.read_alignments(ALL_TYPES)}
    report = validate(ALL_TYPES, expected=expected)
    assert [f for f in report.findings if f.layer == ALIGNMENT_LAYER] == []


def test_layer_3_names_the_segment_that_does_not_read_back(tmp_path):
    expected = {item.global_id: item.alignment for item in alignment_import.read_alignments(ALL_TYPES)}
    report = validate(_edited(tmp_path, ALL_TYPES, _change_arc_radius), expected=expected)
    found = [(f.key, f.args, f.global_id) for f in report.findings if f.layer == ALIGNMENT_LAYER]
    gid = fx.alignment_global_id(fx.ALL_TYPES_LABEL, fx.LOW_RAIL.name)
    assert found == [
        ("ifc.alignment_roundtrip", {"alignment": fx.LOW_RAIL.name, "layout": "horizontal", "index": 2}, gid)
    ]


def test_layer_3_reports_an_expected_alignment_the_file_lacks():
    (item,) = alignment_import.read_alignments(WITH_BREAK)
    report = validate(ALL_TYPES, expected={item.global_id: item.alignment})
    found = [(f.key, f.args["layout"]) for f in report.findings if f.layer == ALIGNMENT_LAYER]
    assert found == [("ifc.alignment_roundtrip", "alignment")]


def test_layer_3_turns_a_refusal_of_the_reader_into_a_finding():
    report = validate(SINE)
    found = [(f.key, f.args) for f in report.findings if f.layer == ALIGNMENT_LAYER]
    assert found == [
        (
            "ifc.unsupported_segment",
            {"alignment": fx.WITH_SINE.name, "layout": "horizontal", "index": 1, "type": "SINECURVE"},
        )
    ]
