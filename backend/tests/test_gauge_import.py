"""T-264 contract 3: a gauge outline imported from a DXF or a CSV into a rule pack.

The outlines are synthetic boxes and polygons drawn here with round values; none is taken from a standard.
A closed polyline of a DXF in metres imports as a gauge of the active example pack's project copy, and a
design's clearance check then measures a mast against it. Each refusal of the contract has its key: an open
polyline, fewer than three points, an outline that crosses itself, a drawing not in metres (naming its
`$INSUNITS`) and a name the pack holds already.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_design.checks.clearance import CHECK
from coypu_design.rules import load_pack
from coypu_design.rules.gauges import with_gauge
from coypu_io_gis.vector.gauge_outline import checked, crossing, read_outline
from coypu_kernel.messages import MessageError
from coypu_server import check_view
from fixtures.synthetic.placement import ok, refused
from fixtures.synthetic.systems import activate, design, new_project

ezdxf = pytest.importorskip("ezdxf")

WIDE = [(-3.0, 0.0), (3.0, 0.0), (3.0, 5.0), (-3.0, 5.0)]
"""A box 6 m wide and 5 m high: wider than the example outline (1.7 m each side)."""
BOW_TIE = [(-2.0, 0.0), (2.0, 0.0), (-2.0, 4.0), (2.0, 4.0)]
# A lopsided bow tie: it crosses itself and still encloses an area, so only the crossing test refuses it.
LOPSIDED = [(-2.0, 0.0), (2.0, 0.0), (-1.0, 4.0), (1.0, 4.0)]
MAST = "catenary_mast_h"


def _dxf(path: Path, points, *, closed: bool = True, units: int = 6, layer: str = "GAUGE", kind="lw") -> Path:
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = units
    space = drawing.modelspace()
    if kind == "lw":
        space.add_lwpolyline(points, close=closed, dxfattribs={"layer": layer})
    else:
        space.add_polyline2d(points, close=closed, dxfattribs={"layer": layer})
    drawing.saveas(path)
    return path


def _csv(path: Path, rows: str) -> Path:
    with open(path, "w", encoding="utf-8", newline="") as stream:
        stream.write(rows)
    return path


def _key(error: BaseException) -> str:
    return getattr(error, "key", "")


# --- the reader ---------------------------------------------------------------------------------------------


def test_a_closed_lwpolyline_and_a_closed_polyline_in_metres_read_as_their_points(tmp_path):
    lw = read_outline(_dxf(tmp_path / "lw.dxf", WIDE), "GAUGE")
    poly = read_outline(_dxf(tmp_path / "poly.dxf", WIDE, kind="poly"), "gauge")
    assert lw == poly == tuple(WIDE)
    assert read_outline(_dxf(tmp_path / "unitless.dxf", WIDE, units=0), None) == tuple(WIDE)


def test_a_csv_of_pairs_with_a_header_reads_in_its_order(tmp_path):
    rows = "offset,height\n# a synthetic box\n-3,0\n3,0\n3;5\n".replace(";", ",") + "-3,5\n-3,0\n"
    assert read_outline(_csv(tmp_path / "box.csv", rows)) == tuple(WIDE)
    semicolons = _csv(tmp_path / "semi.csv", "-3;0\n3;0\n3;5\n-3;5\n")
    assert read_outline(semicolons) == tuple(WIDE)


def test_an_open_polyline_is_refused_with_its_key(tmp_path):
    with pytest.raises(MessageError) as caught:
        read_outline(_dxf(tmp_path / "open.dxf", WIDE, closed=False), "GAUGE")
    assert caught.value.key == "gauge.open" and caught.value.message_args["layer"] == "GAUGE"


def test_fewer_than_three_points_are_refused_with_their_key(tmp_path):
    with pytest.raises(MessageError) as caught:
        read_outline(_dxf(tmp_path / "two.dxf", [(-1.0, 0.0), (1.0, 0.0)]), None)
    assert caught.value.key == "gauge.too_few" and caught.value.message_args["count"] == 2
    with pytest.raises(MessageError) as table:
        read_outline(_csv(tmp_path / "two.csv", "-1,0\n1,0\n-1,0\n"))
    assert table.value.key == "gauge.too_few"


def test_a_self_crossing_outline_is_refused_with_its_key(tmp_path):
    assert crossing(BOW_TIE) == 1 and crossing(WIDE) is None
    with pytest.raises(MessageError) as caught:
        read_outline(_dxf(tmp_path / "bow.dxf", BOW_TIE), None)
    assert caught.value.key == "gauge.self_crossing"
    assert crossing(LOPSIDED) == 1
    with pytest.raises(MessageError) as lopsided:
        checked(LOPSIDED)
    assert lopsided.value.key == "gauge.self_crossing" and lopsided.value.message_args["index"] == 2
    with pytest.raises(MessageError) as flat:
        checked([(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)])
    assert flat.value.key == "gauge.self_crossing"


@pytest.mark.parametrize(("code", "units"), [(4, "millimetres"), (1, "inches")])
def test_a_drawing_not_in_metres_is_refused_naming_its_insunits(tmp_path, code, units):
    with pytest.raises(MessageError) as caught:
        read_outline(_dxf(tmp_path / "mm.dxf", WIDE, units=code), None)
    assert caught.value.key == "gauge.units"
    assert caught.value.message_args["code"] == code and caught.value.message_args["units"] == units
    assert "$INSUNITS" in caught.value.message and units in caught.value.message


def test_two_closed_outlines_without_a_layer_are_refused_and_a_layer_picks_one(tmp_path):
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 6
    drawing.modelspace().add_lwpolyline(WIDE, close=True, dxfattribs={"layer": "A"})
    drawing.modelspace().add_lwpolyline([(-1, 0), (1, 0), (0, 2)], close=True, dxfattribs={"layer": "B"})
    path = tmp_path / "two.dxf"
    drawing.saveas(path)
    with pytest.raises(MessageError) as caught:
        read_outline(path, None)
    assert caught.value.key == "gauge.ambiguous" and caught.value.message_args["layers"] == "A, B"
    assert read_outline(path, "B") == ((-1.0, 0.0), (1.0, 0.0), (0.0, 2.0))


# --- the pack's text ----------------------------------------------------------------------------------------


def _example() -> tuple[str, object]:
    item = next(item for item in check_view.builtin_packs() if item.file == "example_heavy_rail.yaml")
    return item.text, item.pack


def test_the_gauge_goes_into_the_pack_text_keeping_its_comments_and_can_become_the_default():
    text, pack = _example()
    written, added = with_gauge(text, pack, "wide_box", WIDE, default=True, rename="copy")
    assert added.gauges["wide_box"] == tuple(WIDE) and added.gauge_default == "wide_box"
    assert added.gauges["example_outline"] == pack.gauges["example_outline"]
    assert added.name == "copy" and "# an example structure gauge outline" in written
    assert load_pack(written, source="again").hash == added.hash
    kept, plain = with_gauge(text, pack, "wide_box", WIDE)
    assert plain.gauge_default == "example_outline"


def test_a_name_the_pack_holds_is_refused_with_its_key():
    text, pack = _example()
    with pytest.raises(MessageError) as caught:
        with_gauge(text, pack, "example_outline", WIDE)
    assert caught.value.key == "gauge.name_taken" and caught.value.message_args["name"] == "example_outline"


def test_a_pack_with_no_gauges_and_no_common_table_takes_both():
    text = "schema: coypu/rules/1\nname: bare\nmodes: [heavy_rail]\n"
    pack = load_pack(text, source="bare")
    written, added = with_gauge(text, pack, "wide_box", WIDE, default=True)
    assert added.gauges == {"wide_box": tuple(WIDE)} and added.gauge_default == "wide_box"


# --- the command and the clearance check -----------------------------------------------------------------


async def _project(tmp_path: Path):
    session = await new_project()
    pack = await activate(session, "heavy_rail")
    first = await design(session, "Track 1", [(0.0, 0.0, None), (600.0, 0.0, None)], "heavy_rail")
    placement = {"kind": "lrs", "alignment_id": first, "s": 300.0, "y": 2.5}
    await ok(session, "object.place", {"ref": MAST, "placement": placement})
    return session, pack


async def _gauge_issues(session) -> list[dict]:
    await ok(session, "checks.run")
    issues = (await ok(session, "checks.issues"))["issues"]
    return [issue for issue in issues if issue["check"] == CHECK]


async def test_an_imported_gauge_made_the_default_is_the_one_the_clearance_check_uses(tmp_path):
    session, pack = await _project(tmp_path)
    assert await _gauge_issues(session) == [], "the mast at 2.5 m is clear of the example outline"
    path = _dxf(tmp_path / "wide.dxf", WIDE)
    params = {"pack": pack["hash"], "name": "wide_box", "path": str(path), "layer": "GAUGE", "default": True}
    reply = await ok(session, "rules.import_gauge", params)
    assert reply["pack_name"] == "example heavy rail (project copy)" and reply["replaced"] == pack["hash"]
    assert list(reply["active_for"]) == ["heavy_rail"] and reply["default"] is True and reply["points"] == 4
    listed = (await ok(session, "rules.list"))["packs"]
    copy = next(item for item in listed if item["hash"] == reply["hash"])
    assert copy["source"] == "project" and list(copy["active_for"]) == ["heavy_rail"]
    (issue,) = await _gauge_issues(session)
    assert issue["value"] < 0, "the mast is inside the 3 m box"
    await ok(session, "history.undo")
    assert await _gauge_issues(session) == []
    active = (await ok(session, "rules.list"))["active"]
    assert [item["hash"] for item in active] == [pack["hash"]]


async def test_a_gauge_kept_by_name_leaves_the_default_and_a_second_import_of_the_name_is_refused(tmp_path):
    session, pack = await _project(tmp_path)
    path = _csv(tmp_path / "wide.csv", "".join(f"{y},{z}\n" for y, z in WIDE))
    params = {"pack": pack["hash"], "name": "wide_box", "path": str(path)}
    reply = await ok(session, "rules.import_gauge", params)
    assert reply["default"] is False
    assert await _gauge_issues(session) == [], "the pack's default outline is still the example one"
    copy = check_view.pack_by_hash(session.project, reply["hash"])
    assert copy is not None and copy.gauges["wide_box"] == tuple(WIDE)
    error = await refused(session, "rules.import_gauge", {**params, "pack": reply["hash"]})
    assert error.key == "gauge.name_taken"


async def test_the_command_refuses_each_outline_with_its_key_and_changes_nothing(tmp_path):
    session, pack = await _project(tmp_path)
    revision = session.project.revision
    cases = {
        "gauge.open": _dxf(tmp_path / "open.dxf", WIDE, closed=False),
        "gauge.too_few": _csv(tmp_path / "two.csv", "0,0\n1,0\n"),
        "gauge.self_crossing": _dxf(tmp_path / "bow.dxf", BOW_TIE),
        "gauge.units": _dxf(tmp_path / "mm.dxf", [(y * 1000, z * 1000) for y, z in WIDE], units=4),
    }
    for key, path in cases.items():
        params = {"pack": pack["hash"], "name": "g", "path": str(path)}
        error = await refused(session, "rules.import_gauge", params)
        assert error.key == key, (key, error.message)
    taken = {"pack": pack["hash"], "name": "example_outline", "path": str(_dxf(tmp_path / "ok.dxf", WIDE))}
    assert (await refused(session, "rules.import_gauge", taken)).key == "gauge.name_taken"
    relative = {"pack": pack["hash"], "name": "g", "path": "wide.dxf"}
    assert (await refused(session, "rules.import_gauge", relative)).key == "gauge.path_not_absolute"
    unknown = {"pack": "0" * 64, "name": "g", "path": str(tmp_path / "ok.dxf")}
    assert (await refused(session, "rules.import_gauge", unknown)).key == "gauge.unknown_pack"
    assert session.project.revision == revision
