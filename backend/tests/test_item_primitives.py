"""T-273, contracts 1, 3 and 5: the frustum, the sphere, the tube, the plate and the text. Each is closed,
wound clockwise from outside like the others, and holds the volume its polyhedron has by hand; a bad size, a
bad corner or a letter without a shape is refused with its key. Every glyph of the table is triangulated, its
holes left open, by triangles that all have an area, so they cover it exactly once."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from coypu_design.checks.objects import primitive_bounds
from coypu_design.placement import errors, glyph_data, glyphs
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import load_item, polygon_area
from coypu_design.placement.primitives import Mesh, item_mesh, volume


def item_text(geometry: str, extra: str = "") -> str:
    return (
        "schema: coypu/item/1\nname: probe\nkind: equipment\nmodes: [heavy_rail]\n"
        f"{extra}geometry:\n  - {geometry}\n"
        "anchoring: lrs\nheight_ref: top_of_rail\nfollows: level\n"
        "licence: CC0-1.0\nattribution: COYPU Builder project\n"
    )


def _mesh(geometry: str, extra: str = "", **parameters: float | str) -> Mesh:
    return item_mesh(load_item(item_text(geometry, extra), source="probe.yaml").resolve(parameters))


def _volume(mesh: Mesh) -> float:
    return volume(mesh.positions, mesh.triangles)


def _bounds(mesh: Mesh) -> tuple[np.ndarray, np.ndarray]:
    return mesh.positions.min(axis=0), mesh.positions.max(axis=0)


def assert_closed(mesh: Mesh) -> None:
    """Every edge is walked as often one way as the other, by position; every triangle has an area; and its
    winding is clockwise about the normals of its corners."""
    _, where = np.unique(np.round(mesh.positions, 9), axis=0, return_inverse=True)
    corners = where.reshape(-1)[mesh.triangles]
    edges: Counter[tuple[int, int]] = Counter()
    for a, b, c in corners.tolist():
        edges.update([(a, b), (b, c), (c, a)])
    assert all(edges[b, a] == count for (a, b), count in edges.items())
    tri = mesh.positions[mesh.triangles]
    face = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    assert np.linalg.norm(face, axis=1).min() > 0.0
    assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0, atol=1e-12)
    assert np.all(np.einsum("ij,ikj->ik", face, mesh.normals[mesh.triangles]) < 0.0)


def _circle(n: int) -> float:
    """The area of the polygon of n corners in a unit circle."""
    return n / 2.0 * math.sin(2.0 * math.pi / n)


# --- the round solids ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bottom", "top", "segments"), [(0.5, 0.2, 12), (0.5, 0.0, 16), (0.0, 0.3, 5), (1.0, 1.0, 3)]
)
def test_a_frustum_is_closed_and_has_its_volume(bottom, top, segments):
    mesh = _mesh(f"frustum: {{radius_bottom: {bottom}, radius_top: {top}, height: 2, segments: {segments}}}")
    assert_closed(mesh)
    by_hand = _circle(segments) * 2.0 / 3.0 * (bottom**2 + bottom * top + top**2)
    assert _volume(mesh) == pytest.approx(by_hand, abs=1e-9)
    low, high = _bounds(mesh)
    assert low[2] == 0.0 and high[2] == 2.0
    assert high[0] == pytest.approx(max(bottom, top), abs=1e-12)


def test_a_frustums_side_is_smooth():
    """The normal of the side leans by the slope: 0.3 m over 0.4 m gives a radial part of 0.8 and a rise of
    0.6, and both rings of a corner share it."""
    mesh = _mesh("frustum: {radius_bottom: 0.5, radius_top: 0.2, height: 0.4, segments: 8}")
    side = np.abs(mesh.normals[:, 2]) < 0.99
    assert np.allclose(mesh.normals[side][:, 2], 0.6, atol=1e-12)
    assert np.allclose(np.hypot(*mesh.normals[side][:, :2].T), 0.8, atol=1e-12)


@pytest.mark.parametrize(
    ("top", "bottom", "rings"), [(0, 180, 8), (0, 90, 4), (90, 180, 3), (0, 60, 1), (45, 120, 5)]
)
def test_a_sphere_part_is_closed_and_has_the_volume_of_its_bands(top, bottom, rings):
    mesh = _mesh(f"sphere: {{radius: 2 m, segments: 12, rings: {rings}, from: {top}, to: {bottom}}}")
    assert_closed(mesh)
    angles = [math.radians(top + (bottom - top) * i / rings) for i in range(rings + 1)]
    circles = [(2.0 * math.sin(a), 2.0 * math.cos(a)) for a in angles]
    by_hand = sum(
        _circle(12) * (z0 - z1) / 3.0 * (r0 * r0 + r0 * r1 + r1 * r1)
        for (r0, z0), (r1, z1) in zip(circles, circles[1:], strict=False)
    )
    assert _volume(mesh) == pytest.approx(by_hand, abs=1e-9)
    low, high = _bounds(mesh)
    assert high[2] == pytest.approx(2.0 * math.cos(math.radians(top)), abs=1e-12)
    assert low[2] == pytest.approx(2.0 * math.cos(math.radians(bottom)), abs=1e-12)


def test_a_sphere_is_whole_by_default_and_nears_the_true_volume():
    mesh = _mesh("sphere: {radius: 1 m, segments: 128, rings: 64}")
    assert _volume(mesh) == pytest.approx(4.0 / 3.0 * math.pi, rel=2e-3)
    default = _mesh("sphere: {radius: 1 m}")
    assert_closed(default)
    assert len(default.triangles) == 2 * 16 * (8 - 1)


def test_a_tube_is_closed_and_holds_the_ring():
    mesh = _mesh("tube: {radius: 0.5, inner_radius: 0.4, height: 3 m, segments: 24}")
    assert_closed(mesh)
    assert _volume(mesh) == pytest.approx(_circle(24) * (0.25 - 0.16) * 3.0, abs=1e-9)


# --- the plate ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("outline", "area", "size"),
    [
        ("rectangle: {width: 0.6, height: 0.4}", 0.24, (0.6, 0.4)),
        ("triangle: {width: 0.9, height: 0.8}", 0.36, (0.9, 0.8)),
        ("diamond: {width: 0.7, height: 0.5}", 0.175, (0.7, 0.5)),
        ("circle: {radius: 0.3, segments: 40}", _circle(40) * 0.09, (0.6, 0.6)),
        ("polygon: [[0, 0], [0.4, 0], [0.4, 0.1], [0.1, 0.1], [0.1, 0.5], [0, 0.5]]", 0.08, (0.4, 0.5)),
    ],
)
def test_a_plate_is_closed_and_is_its_outline_times_its_thickness(outline, area, size):
    mesh = _mesh(f"plate: {{outline: {{{outline}}}, thickness: 5 mm}}")
    assert_closed(mesh)
    assert _volume(mesh) == pytest.approx(area * 0.005, abs=1e-9)
    low, high = _bounds(mesh)
    assert (high - low)[1:] == pytest.approx(size, abs=1e-12)
    assert (low[0], high[0]) == pytest.approx((0.0, 0.005), abs=1e-15)  # its face is at x = 0, towards -x


def test_a_polygon_given_the_other_way_round_is_the_same_plate():
    there = _mesh("plate: {outline: {polygon: [[0, 0], [1, 0], [0, 1]]}, thickness: 0.1}")
    back = _mesh("plate: {outline: {polygon: [[0, 1], [1, 0], [0, 0]]}, thickness: 0.1}")
    assert_closed(back)
    assert _volume(back) == pytest.approx(_volume(there), abs=1e-12)


@pytest.mark.parametrize("corner", [0.05, 0.2])
def test_a_plates_corners_are_rounded_by_arcs_of_four_edges(corner):
    """A rectangle 0.6 x 0.4: each corner loses the square r x r and gains four triangles of 22.5 degrees. At
    0.2 the short sides are used up, and the arcs meet."""
    mesh = _mesh(
        f"plate: {{outline: {{rectangle: {{width: 0.6, height: 0.4}}}}, thickness: 0.01, corner: {corner}}}"
    )
    assert_closed(mesh)
    sector = 4 * 0.5 * corner**2 * math.sin(math.radians(22.5))
    area = 0.24 - 4 * (corner**2 - sector)
    assert _volume(mesh) == pytest.approx(area * 0.01, abs=1e-9)
    low, high = _bounds(mesh)
    assert (high - low)[1:] == pytest.approx([0.6, 0.4], abs=1e-12)


def test_an_inner_corner_is_rounded_the_other_way():
    outline = "polygon: [[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]]"
    mesh = _mesh(f"plate: {{outline: {{{outline}}}, thickness: 1, corner: 0.2}}")
    assert_closed(mesh)
    lost = 0.04 - 4 * 0.5 * 0.04 * math.sin(math.radians(22.5))
    assert _volume(mesh) == pytest.approx(3.0 - 5 * lost + lost, abs=1e-9)


# --- the text -----------------------------------------------------------------------------------------------


def test_the_text_of_the_criterion_is_closed_has_its_holes_and_its_capital_height():
    mesh = _mesh('text: {value: "ŽĎÁR 8", height: 0.25, depth: 0.004, align: left}')
    assert_closed(mesh)
    faces = glyphs.text_faces("ŽĎÁR 8", 0.25, "left", None)
    assert sum(len(face.rings) - 1 for face in faces) == 5  # Ď 1, Á 1, R 1, 8 2
    area = sum(polygon_area(face.points[start:stop]) for face in faces for start, stop in face.rings)
    assert _volume(mesh) == pytest.approx(area * 0.004, abs=1e-9)
    low, high = _bounds(mesh)
    assert low[0] == pytest.approx(-0.004, abs=1e-15) and high[0] == 0.0  # raised from x = 0 towards -x
    assert high[1] == pytest.approx(0.0, abs=1e-12) and low[1] < -0.8  # it runs along -y from y = 0
    plain = _bounds(_mesh('text: {value: "HZ", height: 0.25, depth: 0.004}'))
    assert (plain[0][2], plain[1][2]) == pytest.approx((0.0, 0.25), abs=1e-12)


def test_a_text_reads_from_the_minus_x_side():
    """The upright of an L is at its start, so at the larger y: the left of someone who looks along +x."""
    mesh = _mesh('text: {value: "L", height: 1, depth: 0.1, align: left}')
    top = mesh.positions[mesh.positions[:, 2] > 0.9]
    low, high = _bounds(mesh)
    assert high[1] == pytest.approx(0.0, abs=1e-12)
    assert top[:, 1].min() > (low[1] + high[1]) / 2.0


@pytest.mark.parametrize(("align", "span"), [("left", (-1, 0)), ("centre", (-0.5, 0.5)), ("right", (0, 1))])
def test_the_alignment_places_the_drawn_letters(align, span):
    mesh = _mesh(f'text: {{value: "Praha", height: 0.2, depth: 0.01, align: {align}}}')
    low, high = _bounds(mesh)
    width = high[1] - low[1]
    assert (low[1], high[1]) == pytest.approx((span[0] * width, span[1] * width), abs=1e-12)


def test_a_long_text_is_narrowed_and_a_short_one_is_not():
    free = _bounds(_mesh('text: {value: "Neratovice", height: 0.2, depth: 0.01}'))
    held = _bounds(_mesh('text: {value: "Neratovice", height: 0.2, depth: 0.01, max_width: 0.5}'))
    assert held[1][1] - held[0][1] == pytest.approx(0.5, abs=1e-12) and free[1][1] - free[0][1] > 0.6
    assert held[1][2] == pytest.approx(free[1][2], abs=1e-12)
    wide = _bounds(_mesh('text: {value: "Neratovice", height: 0.2, depth: 0.01, max_width: 9}'))
    assert wide[0] == pytest.approx(free[0], abs=1e-12)


def test_the_table_holds_the_czech_letters_the_digits_and_the_signs():
    wanted = "ÁČĎÉĚÍŇÓŘŠŤÚŮÝŽáčďéěíňóřšťúůýžÄÖÜäöüßŁłŃ0123456789 .,:;!?-–/()+%&"
    assert set(wanted) <= glyphs.characters()


def test_every_glyph_is_covered_exactly_once():
    """Triangles that all have an area and together make the outline's own area cover it once, holes left
    open. The outlines are whole font units, so the areas are exact."""
    for character in sorted(glyphs.characters()):
        for face in glyphs.glyph_faces(character):
            tri = face.points[face.triangles]
            ab, ac = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
            doubled = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
            assert doubled.min() > 0.0, character
            own = [polygon_area(face.points[a:b]) for a, b in face.rings]
            assert own[0] > 0.0 and all(area < 0.0 for area in own[1:]), character
            assert 0.5 * doubled.sum() == pytest.approx(sum(own), abs=1e-6), character


def test_the_outlines_are_the_fonts_own():
    """The table against the bundled font: the advance widths and the capital height are its, and an outline
    stays within the flattening's reach of the glyph's box."""
    ttlib = pytest.importorskip("fontTools.ttLib")
    import io

    from coypu_io_drawings.fonts import font_bytes

    font = ttlib.TTFont(io.BytesIO(font_bytes("bold")))
    assert font["OS/2"].sCapHeight == glyph_data.CAP_HEIGHT
    names = font.getBestCmap()
    for character in "AŽgq8ß":
        glyph = glyphs.glyph(character)
        assert glyph.advance == font["hmtx"][names[ord(character)]][0]
        box = font["glyf"][names[ord(character)]]
        points = np.vstack([ring for face in glyph.faces for ring in face])
        assert points.min(axis=0) == pytest.approx([box.xMin, box.yMin], abs=7.0)
        assert points.max(axis=0) == pytest.approx([box.xMax, box.yMax], abs=7.0)


@pytest.mark.parametrize(
    "geometry",
    [
        "frustum: {radius_bottom: 0.2, radius_top: 0.5, height: 2}",
        "sphere: {radius: 0.5}",
        "sphere: {radius: 0.5, from: 120, to: 150}",
        "tube: {radius: 0.5, inner_radius: 0.4, height: 2}",
        "plate: {outline: {diamond: {width: 0.7, height: 0.5}}, thickness: 0.02}",
        'text: {value: "Žg", height: 0.2, depth: 0.01, align: right}',
    ],
)
def test_the_bounds_the_checks_read_are_the_meshs_own(geometry):
    item = load_item(item_text(geometry), source="probe.yaml").resolve()
    (box,) = primitive_bounds(item.primitives[0])
    low, high = _bounds(item_mesh(item))
    assert box.lo == pytest.approx(tuple(low), abs=1e-12)
    assert box.hi == pytest.approx(tuple(high), abs=1e-12)


# --- the contract's examples --------------------------------------------------------------------------------


def _documented() -> list[str]:
    page = Path(__file__).resolve().parents[2] / "docs" / "data-contracts" / "placement.md"
    return re.findall(r"```yaml\n(.*?)```", page.read_text(encoding="utf-8"), re.DOTALL)


def test_the_contracts_examples_load():
    """The asset tasks copy from `placement.md`: every primitive line of its list builds as it is written, and
    the whole example is a closed item with five kinds of primitive."""
    lines = next(block for block in _documented() if "- frustum:" in block and "schema:" not in block)
    shapes = [line for line in lines.splitlines() if line.startswith("- ")]
    assert {line[2:].partition(":")[0] for line in shapes} == {"frustum", "sphere", "tube", "plate", "text"}
    for line in shapes:
        assert_closed(_mesh(line.removeprefix("- ")))
    whole = next(block for block in _documented() if "name: palette_example" in block)
    item = load_item(whole, source="placement.md")
    resolved = item.resolve({"station_name": "Praha"})
    assert {p.kind for p in resolved.primitives} == {"frustum", "sphere", "tube", "plate", "text"}
    assert_closed(item_mesh(resolved))


# --- refusals -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("geometry", "key"),
    [
        ("frustum: {radius_bottom: 0, radius_top: 0, height: 1}", errors.PRIMITIVE_SIZE),
        ("frustum: {radius_bottom: -1, radius_top: 1, height: 1}", errors.PRIMITIVE_SIZE),
        ("frustum: {radius_bottom: 1, radius_top: 1, height: 0}", errors.PRIMITIVE_SIZE),
        ("frustum: {radius_bottom: 1, radius_top: 1, height: 1, segments: 2}", errors.PRIMITIVE_SEGMENTS),
        ("sphere: {radius: 0}", errors.PRIMITIVE_SIZE),
        ("sphere: {radius: 1, from: 90, to: 90}", errors.PRIMITIVE_SIZE),
        ("sphere: {radius: 1, to: 181}", errors.PRIMITIVE_SIZE),
        ("sphere: {radius: 1, from: -1}", errors.PRIMITIVE_SIZE),
        ("sphere: {radius: 1, rings: 1}", errors.PRIMITIVE_SEGMENTS),
        ("sphere: {radius: 1, rings: 129}", errors.PRIMITIVE_SEGMENTS),
        ("tube: {radius: 1, inner_radius: 1, height: 1}", errors.PRIMITIVE_SIZE),
        ("tube: {radius: 1, inner_radius: 0, height: 1}", errors.PRIMITIVE_SIZE),
        ("plate: {outline: {rectangle: {width: 0, height: 1}}, thickness: 1}", errors.PRIMITIVE_SIZE),
        ("plate: {outline: {circle: {radius: 1}}, thickness: 0}", errors.PRIMITIVE_SIZE),
        ("plate: {outline: {circle: {radius: 1}}, thickness: 1, corner: 0.1}", errors.PRIMITIVE_SIZE),
        (
            "plate: {outline: {rectangle: {width: 1, height: 0.4}}, thickness: 1, corner: 0.21}",
            errors.PRIMITIVE_SIZE,
        ),
        (
            "plate: {outline: {polygon: [[0, 0], [1, 1], [1, 0], [0, 1]]}, thickness: 1}",
            errors.PROFILE,
        ),
        ("plate: {outline: {}, thickness: 1}", errors.DEFINITION),
        ('text: {value: "A", height: 0, depth: 1}', errors.PRIMITIVE_SIZE),
        ('text: {value: "A", height: 1, depth: 0}', errors.PRIMITIVE_SIZE),
        ('text: {value: "A", height: 1, depth: 1, max_width: 0}', errors.PRIMITIVE_SIZE),
        ('text: {value: "A", height: 1, depth: 1, align: middle}', errors.DEFINITION),
        ('text: {value: "駅", height: 1, depth: 1}', errors.GLYPH),
    ],
)
def test_a_bad_value_is_refused_with_its_key(geometry, key):
    with pytest.raises(PlacementError) as caught:
        load_item(item_text(geometry), source="probe.yaml")
    assert caught.value.key == key


@pytest.mark.parametrize(
    "geometry",
    ["text: {value: speed, height: 1, depth: 1}", "tube: {radius: 1 s, inner_radius: 0.5, height: 1}"],
)
def test_a_text_that_names_a_number_and_a_time_for_a_length_are_refused(geometry):
    with pytest.raises(PlacementError) as caught:
        _mesh(geometry, "parameters: {speed: 80}\n")
    assert caught.value.key == errors.EXPRESSION
    assert caught.value.args_map["path"].startswith("geometry/0/")


def test_an_outline_the_wrong_way_round_is_refused_and_not_drawn():
    """The triangulation takes outlines counter-clockwise; every corner of this square turns the other way."""
    square = np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0]])
    with pytest.raises(glyphs.FaceError):
        glyphs.triangulate_rings(square, [(0, 4)])
    assert len(glyphs.triangulate_rings(square[::-1], [(0, 4)])) == 2
