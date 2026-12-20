"""T-221 A, criteria 1 and 2: the two goldens the client's Sheets canvas is checked against.

`shared/golden/sheet_text.json` holds the composer's width of 20 strings with Czech letters in both faces;
`shared/golden/sheet_composition.json` holds a small synthetic plan sheet as `drawing.compose` sends it, with
the SVG writer's placement of its texts and its image. Both are written by `tools/make_golden.py`; these tests
check that the files are what the backend gives today, and that the SVG part agrees with the composition."""

from __future__ import annotations

import base64
import importlib.util
import json
import math
from pathlib import Path

import pytest

from coypu_drafting.text import em_mm, text_width
from coypu_io_drawings.fonts import load_font_metrics

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "shared" / "golden"
MAKE_GOLDEN = ROOT / "tools" / "make_golden.py"
CZECH_LETTERS = set("ěščřžýáíéůúďťňóĚŠČŘŽÝÁÍÉŮÚĎŤŇÓ")
TOL_MM = 1e-9
SVG_TOL_MM = 1e-3  # the SVG writer prints four decimals
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _golden(name: str) -> dict:
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def _make_golden():
    spec = importlib.util.spec_from_file_location("make_golden", MAKE_GOLDEN)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _same(actual: object, expected: object, path: str = "") -> None:
    if isinstance(expected, float) or isinstance(actual, float):
        assert isinstance(actual, (int, float)) and isinstance(expected, (int, float)), path
        assert abs(float(actual) - float(expected)) <= TOL_MM, f"{path}: {actual} against {expected}"
    elif isinstance(expected, dict):
        assert isinstance(actual, dict) and set(actual) == set(expected), path
        for key in expected:
            _same(actual[key], expected[key], f"{path}.{key}")
    elif isinstance(expected, list):
        assert isinstance(actual, (list, tuple)) and len(actual) == len(expected), path
        for index, (a, b) in enumerate(zip(actual, expected, strict=True)):
            _same(a, b, f"{path}[{index}]")
    else:
        assert actual == expected, f"{path}: {actual!r} against {expected!r}"


def test_the_text_golden_holds_twenty_czech_strings_in_both_faces_at_the_composers_widths():
    golden = _golden("sheet_text.json")
    cases = golden["cases"]
    texts = {case["text"] for case in cases}
    assert len(texts) == 20
    assert all(CZECH_LETTERS & set(text) for text in texts)
    assert {case["face"] for case in cases} == {"regular", "bold"}
    assert len(cases) == 40
    metrics = load_font_metrics()
    for case in cases:
        face = metrics.faces[case["face"]]
        assert abs(em_mm(face, case["height_mm"]) - case["em_mm"]) <= TOL_MM
        assert (
            abs(text_width(metrics, case["text"], case["height_mm"], case["face"]) - case["width_mm"])
            <= TOL_MM
        )


def test_the_composition_golden_is_what_the_backend_composes_today():
    _same(json.loads(json.dumps(_make_golden().sheet_composition())), _golden("sheet_composition.json"))


def test_the_composition_golden_has_two_viewports_an_image_and_a_rotated_text_with_every_point():
    golden = _golden("sheet_composition.json")
    composition = golden["composition"]
    assert len(composition["viewports"]) >= 2
    assert len(composition["images"]) >= 1
    assert any(text["rotation"] != 0.0 for text in composition["texts"])
    assert sum(path["count"] for path in composition["paths"]) == len(golden["points"])
    assert {path["viewport"] for path in composition["paths"]} >= {
        None,
        *(vp["id"] for vp in composition["viewports"]),
    }
    for encoded in golden["images"]:
        assert base64.b64decode(encoded).startswith(PNG_SIGNATURE)
    assert (GOLDEN / "sheet_composition.json").stat().st_size < 200_000


def test_the_svg_writer_places_each_text_at_its_flipped_origin_turned_by_minus_its_rotation():
    golden = _golden("sheet_composition.json")
    height = golden["composition"]["paper"][1]
    placed = {item["text"]: item for item in golden["svg"]["texts"]}
    assert len(placed) == len(golden["composition"]["texts"])
    for text in golden["composition"]["texts"]:
        svg = placed[text["text"]]
        assert svg["x"] == pytest.approx(text["origin"][0], abs=SVG_TOL_MM)
        assert svg["y"] == pytest.approx(height - text["origin"][1], abs=SVG_TOL_MM)
        assert svg["rotate_deg"] == pytest.approx(-math.degrees(text["rotation"]), abs=SVG_TOL_MM)


def test_the_svg_writer_maps_the_image_square_onto_the_quad_with_its_top_left_at_the_fourth_corner():
    golden = _golden("sheet_composition.json")
    height = golden["composition"]["paper"][1]
    for image, svg in zip(golden["composition"]["images"], golden["svg"]["images"], strict=True):
        q = image["quad"]
        corners = [(q[0], height - q[1]), (q[2], height - q[3]), (q[4], height - q[5]), (q[6], height - q[7])]
        a, b, c, d, e, f = svg["matrix"]

        def at(u: float, v: float, a=a, b=b, c=c, d=d, e=e, f=f) -> tuple[float, float]:
            return (a * u + c * v + e, b * u + d * v + f)

        # The unit square's corners (0,0), (1,0), (1,1), (0,1) land on the quad's top-left, top-right,
        # bottom-right and bottom-left: q3, q2, q1, q0 on the flipped paper.
        for uv, corner in (((0, 0), 3), ((1, 0), 2), ((1, 1), 1), ((0, 1), 0)):
            x, y = at(*uv)
            assert x == pytest.approx(corners[corner][0], abs=SVG_TOL_MM)
            assert y == pytest.approx(corners[corner][1], abs=SVG_TOL_MM)
