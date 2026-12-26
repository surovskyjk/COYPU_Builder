"""The same points through the files (T-309, contract 2): each case's line written, read back and set against
the second method, so a rounding on the way out or in would show."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from accuracy.cases import Case, all_cases
from accuracy.check import within
from coypu_drafting.formats import ChainageFormat, NumberFormats, parse_label, render_label
from coypu_io_drawings import model_dxf
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.view import EntityInfo, ProjectInfo
from coypu_io_landxml.design_csv import read_pis_csv, read_vpis_csv, write_pis_csv, write_vpis_csv
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_io_landxml.writer import write_landxml
from coypu_io_mesh.gltf_scene import SceneExport, SceneMaterial, SceneMesh, SceneNode, build_glb
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import to_xyz
from test_ifc_linear_placement import DESIGN_ID, PROJECT_ID, TIME, _View

CASES = {case.name: case for case in all_cases()}


def _apart(case: Case, alignment: Alignment, name: str, need_mm: float) -> None:
    chain = case.chain
    stations = np.array([chain.station + (chain.end - chain.station) * k / 60 for k in range(61)])
    exact = np.array([chain.at(float(s))[:2] for s in stations])
    found = alignment.horizontal.point(stations)
    within(f"{name}: position", 1e3 * float(np.hypot(*(found - exact).T).max()), need_mm)
    heights = np.array([case.profile.height(float(s)) for s in stations])
    level = float(np.abs(alignment.vertical.elevation(stations) - heights).max())
    within(f"{name}: height", 1e3 * level, need_mm)
    cant = np.abs(alignment.cant.cant(stations) - case.alignment.cant.cant(stations)).max()
    within(f"{name}: cant", float(cant), need_mm)


@pytest.mark.parametrize("tokens", ["positive", "negative"])
@pytest.mark.parametrize("name", list(CASES))
def test_a_line_through_landxml_is_the_line(name, tokens):
    case = CASES[name]
    crs = ProjectCRS("EPSG:5514" if case.chain.e < 0.0 else "EPSG:32633")
    data = write_landxml([case.alignment], crs, krovak_tokens=tokens)
    [raw] = read_landxml(data)
    _apart(case, to_alignment(raw, crs).alignment, "LandXML", 0.001)


class _OneTrack(_View):
    def __init__(self, case: Case) -> None:
        track = EntityInfo(
            DESIGN_ID,
            "alignment_design",
            "track",
            case.name,
            mode="heavy_rail",
            status="new",
            provenance="authored",
            lineage=DESIGN_ID,
            alignment=case.alignment,
        )
        super().__init__((track,))
        self.origin = (round(case.chain.e, -2), round(case.chain.n, -2), 200.0)

    def project(self) -> ProjectInfo:
        return ProjectInfo(PROJECT_ID, "One track", "EPSG:5514", "Bpv", self.origin)


@pytest.fixture(scope="module")
def ifc_files(tmp_path_factory) -> dict[str, tuple[Path, _OneTrack]]:
    pytest.importorskip("ifcopenshell")
    folder = tmp_path_factory.mktemp("accuracy_ifc")
    out = {}
    for name in ("main_line", "reverse_clothoid", "reverse_bloss", "tram"):
        view = _OneTrack(CASES[name])
        export(view, folder / f"{name}.ifc", ExportOptions(time=TIME), CancelToken())
        out[name] = (folder / f"{name}.ifc", view)
    return out


@pytest.mark.parametrize("name", ["main_line", "reverse_clothoid", "reverse_bloss", "tram"])
def test_a_line_through_ifc_is_the_line(ifc_files, name):
    from coypu_io_ifc.alignment_import import read_alignments

    [back] = read_alignments(ifc_files[name][0])
    _apart(CASES[name], back.alignment, "IFC", 0.01)


@pytest.mark.parametrize("name", ["main_line", "reverse_clothoid", "reverse_bloss", "tram"])
def test_another_programs_track_plane_leans_as_ours_on_both_hands(ifc_files, name):
    """ifcopenshell evaluates the exported curve: the axis and a point 3.2 m to the left, where a tilt that
    leans the wrong way in a right curve showed 600 mm (F266). Along a cant ramp the curve's own direction
    climbs with half the cant, so its cross-section leans forward: millimetres along the track."""
    import ifcopenshell
    import ifcopenshell.geom
    from ifcopenshell import ifcopenshell_wrapper as wrapper

    path, view = ifc_files[name]
    case = CASES[name]
    settings = ifcopenshell.geom.settings()
    [curve] = ifcopenshell.open(str(path)).by_type("IfcSegmentedReferenceCurve")
    evaluator = wrapper.function_item_evaluator(settings, wrapper.map_shape(settings, curve.wrapped_data))
    line = case.alignment
    along = np.linspace(0.0, line.station_end - line.station_start, 160)[1:-1]
    poses = np.array([np.asarray(evaluator.evaluate(float(u))).reshape(4, 4) for u in along])
    stations = along + line.station_start
    level = np.abs(np.gradient(line.cant.cant(stations), stations)) < 1e-9  # outside the ramps
    for offset, where in ((0.0, "the axis"), (3.2, "3.2 m to the left")):
        ours = to_xyz(line, stations, offset, 0.0) - np.array(view.origin)
        theirs = poses[:, :3, 3] + offset * poses[:, :3, 1]
        gap = np.abs(theirs - ours)
        within(f"IFC, {where}: height", 1e3 * float(gap[level][:, 2].max()), 0.2)
        within(f"IFC, {where}: plan", 1e3 * float(np.hypot(*gap[level][:, :2].T).max()), 1.0)
        within(f"IFC, {where}: height in ramps", 1e3 * float(gap[~level][:, 2].max(initial=0.0)), 1.0)


def test_a_dxf_holds_the_grid_coordinates_to_a_nanometre(tmp_path):
    import ezdxf

    case = CASES["reverse_clothoid"]
    points = [(*case.chain.at(s)[:2], case.profile.height(s)) for s in (0.0, 123.456, 401.7)]
    layer = model_dxf.ModelLayer("axis", "axis", "#ffffff")
    line = model_dxf.ModelPolyline("axis", np.array(points))
    drawing = model_dxf.ModelDrawing(layers=(layer,), entities=(line,))
    model_dxf.write_model_dxf(drawing, tmp_path / "axis.dxf", three_d=True)
    [back] = ezdxf.readfile(tmp_path / "axis.dxf").modelspace()
    apart = max(math.dist(tuple(v.dxf.location), p) for v, p in zip(back.vertices, points, strict=True))
    within("DXF: position", 1e3 * apart, 1e-5)


FORMATS = NumberFormats(",", ChainageFormat("km", 3, "km "), 2, 2, 1, 2, 0, 4, "%d.%m.%Y")


@pytest.mark.parametrize(
    ("key", "template", "field", "value", "text"),
    [
        ("label.radius", "R = {radius:.0f}", "radius", 303.75, "R = 303,75"),
        ("label.radius", "R = {radius:.0f}", "radius", 300.0000000004, "R = 300"),
        ("band.clothoid", "A = {a:.0f}", "a", math.sqrt(300.0 * 90.0), "A = 164,317"),
        ("band.radius", "R = {radius}", "radius", 1_896.0, "R = 1896"),
    ],
)
def test_a_sheet_never_rounds_a_radius_away(key, template, field, value, text):
    assert render_label(key, parse_label(key, template), {field: value}, FORMATS) == text


def test_a_curve_given_by_its_radius_alone_is_read_and_a_shortened_one_is_named(kralupy_raw, krovak):
    """Both were silent: the curve was left out, and three of the Kralupy line's curves overlap."""
    case = CASES["reverse_clothoid"]
    text = write_landxml([case.alignment], ProjectCRS("EPSG:5514")).decode("utf-8")
    [curve] = re.findall(r"<(?:Para|Circ)Curve[^>]*>[^<]*</(?:Para|Circ)Curve>", text)
    given = f'<CircCurve radius="2500">{re.findall(r">([^<]*)<", curve)[0]}</CircCurve>'
    [raw] = read_landxml(text.replace(curve, given).encode("utf-8"))
    _apart(case, to_alignment(raw, ProjectCRS("EPSG:5514")).alignment, "LandXML, radius alone", 0.001)
    [said] = [w for w in to_alignment(kralupy_raw, krovak).report.warnings if "shortened" in w]
    assert "first at 16601 m" in said


@pytest.mark.parametrize("name", list(CASES))
def test_a_design_through_csv_is_the_same_numbers(name, tmp_path):
    case, crs = CASES[name], ProjectCRS("EPSG:5514")
    write_pis_csv(tmp_path / "pis.csv", case.design, crs=crs)
    write_vpis_csv(tmp_path / "vpis.csv", case.design)
    corners = [
        math.hypot(row.e - pi.e, row.n - pi.n)
        for row, pi in zip(read_pis_csv(tmp_path / "pis.csv", crs=crs), case.design.pis, strict=True)
    ]
    heights = [
        max(abs(row.height - vpi.height), abs(row.station - vpi.station))
        for row, vpi in zip(read_vpis_csv(tmp_path / "vpis.csv"), case.design.vpis, strict=True)
    ]
    within("CSV: the corners and heights", 1e3 * max(*corners, *heights), 1e-6)


def test_a_gltf_vertex_is_within_a_tenth_of_a_millimetre_of_its_node():
    """The file's vertices have 32 bits and stay within 1 024 m of their node, whose place has 64."""
    rng = np.random.default_rng(309)
    places = np.array([29_511.0, 0.0, -14_200.0]) + rng.uniform(-900.0, 900.0, (300, 3))
    mesh = SceneMesh("m", places, np.arange(300).reshape(-1, 3), np.zeros(100, dtype=int), frame="base")
    node = SceneNode("tile", translation=(29_511.0, 0.0, -14_200.0), mesh=mesh)
    data, _stats = build_glb(SceneExport(SceneNode("root", children=(node,)), (SceneMaterial("plain"),)))
    size = int.from_bytes(data[12:16], "little")
    document = json.loads(data[20 : 20 + size])
    [primitive] = document["meshes"][0]["primitives"]
    accessor = document["accessors"][primitive["attributes"]["POSITION"]]
    view = document["bufferViews"][accessor["bufferView"]]
    start = 20 + size + 8 + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    stored = np.frombuffer(data, "<f4", 3 * accessor["count"], start).reshape(-1, 3).astype(np.float64)
    [at] = [n["translation"] for n in document["nodes"] if n["name"] == "tile"]
    gaps = np.linalg.norm(stored[:, None, :] + np.array(at) - places[None, :, :], axis=2).min(axis=0)
    within("glTF: a vertex", 1e3 * float(gaps.max()), 0.1)
