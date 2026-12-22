"""T-260 over the wire: `section.targets`, a region's daylight surface (assigned, refused, saved), a point
that follows a base map's line in `corridor.section` and `corridor.build`, and the parameters that drive each
link.

The line design runs east along N = 0 to its curve near E = 1340 m, so a base map line along N = 10 m is 10 m
to its left wherever the section line crosses it. Every drawing is written at test time into the pytest
folder.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
import pytest

from coypu_design.earthworks import FLAG_NO_GROUND
from coypu_design.sections.evaluate import FLAG_POINT_TARGET_MISSING
from coypu_document import design_codec
from coypu_io_gis.sources import registry
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel.crs import BasePoint
from coypu_protocol.spec import ErrorCode
from test_corridor_sweep import FILL, SLOPE, flat, use_ground
from test_document_edits import Wire
from test_sections import LINE_PARAMS, user_section

UTM = "EPSG:32633"
LINE_N = 10.0
LINE_E = (100.0, 1200.0)
TOL_M = 1e-6
REF = "0" * 64

SHOULDER = """\
schema: coypu/section/1
name: shoulder_to_line
mode: heavy_rail
parameters:
  half: 3 m
  depth: 0.8 m
  fill_slope: "1:1.5"
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -depth}
      - {code: formation_edge, dx: half, dy: -depth}
    links:
      - {from: 0, to: 1, code: formation}
      - {from: 0, to: 1, code: top}
  - id: shoulder
    side: left
    attach: formation_edge
    plane: level
    points:
      - code: shoulder
        dx: 1 m
        dy: 0 m
        target_offset: {to: edge, side: left, min: 0.5 m, max: 30 m}
    links:
      - {from: attach, to: 0, code: top}
daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  cut: {slope: "1:1.5"}
  fill: {slope: fill_slope}
"""


@pytest.fixture(autouse=True)
def readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_vector_readers()


def _drawing(path: Path) -> None:
    doc = ezdxf.new("R2013")
    doc.header["$INSUNITS"] = 6
    doc.modelspace().add_line(
        (LINE_E[0], LINE_N, 0.0), (LINE_E[1], LINE_N, 0.0), dxfattribs={"layer": "EDGE"}
    )
    doc.saveas(path)


async def _project(wire: Wire, monkeypatch, tmp_path) -> dict:
    """A UTM project with the line design, a parallel 8 m to its left with the shoulder section, a base map
    with the one line, and the shoulder section's reference."""
    use_ground(monkeypatch, flat)
    ref = user_section(monkeypatch, tmp_path, SHOULDER, "shoulder.yaml")
    await wire.ok("project.new", {"crs": UTM})
    wire.project.base_point = BasePoint(600.0, 0.0, 200.0)
    design_id = (await wire.ok("design.create", LINE_PARAMS))["design_id"]
    parallel = {"reference_id": design_id, "side": 1, "rule": {"d": 8.0}}
    other = (await wire.ok("design.add_parallel", parallel))["design_id"]
    infos = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}
    path = tmp_path / "edge.dxf"
    _drawing(path)
    params = {"path": str(path), "kind": "basemap", "settings": {"horizontal_crs": UTM}, "name": "Edge"}
    source_id = (await wire.ok("import.run", params))["source_id"]
    region = {"station_from": infos[other]["station_start"], "station_to": infos[other]["station_end"]}
    await wire.ok("section.assign", {"design_id": other, "regions": [{**region, "section_ref": ref}]})
    return {
        "design": design_id,
        "other": other,
        "source": source_id,
        "ref": ref,
        "other_name": infos[other]["name"],
        "start": infos[design_id]["station_start"],
        "end": infos[design_id]["station_end"],
    }


async def _assign(wire: Wire, made: dict, **extra) -> dict:
    region = {"station_from": made["start"], "station_to": made["end"], "section_ref": made["ref"], **extra}
    return await wire.ok("section.assign", {"design_id": made["design"], "regions": [region]})


async def test_section_targets_names_the_alignments_the_lines_and_the_surfaces(monkeypatch, tmp_path):
    """Contract 3: every alignment, the base map with lines (no level: its heights are not the file's), and
    the stack and the other design as surfaces, never the design itself; a built design's surface says so."""
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    got = await wire.ok("section.targets", {"design_id": made["design"]})
    assert {(a["id"], a["kind"], a["has_level"]) for a in got["alignments"]} == {
        (made["design"], "design", True),
        (made["other"], "design", True),
    }
    assert [(line["id"], line["kind"], line["name"], line["has_level"]) for line in got["lines"]] == [
        (made["source"], "basemap", "Edge", False)
    ]
    assert [(s["id"], s["kind"], s["built"]) for s in got["surfaces"]] == [
        ("stack", "stack", True),
        (made["other"], "design", False),
    ]
    await wire.ok("corridor.build", {"design_id": made["other"], "spacing_m": 10.0})
    again = await wire.ok("section.targets", {"design_id": made["design"]})
    assert [(s["id"], s["built"]) for s in again["surfaces"]] == [("stack", True), (made["other"], True)]
    reply, _blobs, _events = await wire.call("section.targets", {"design_id": "nope"})
    assert (reply.error.code, reply.error.key) == (ErrorCode.NOT_FOUND, "section.targets_unknown_design")


async def test_a_shoulder_follows_a_base_map_line_and_the_build_reports_each_missing_range_once(
    monkeypatch, tmp_path
):
    """Contract 2 over the wire: bound to the base map, the shoulder sits on the line at N = 10 m; where the
    section line misses the line it keeps its own 1 m, is flagged, and the build names each range once."""
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    await _assign(wire, made, bindings={"edge": made["source"]})
    on = await wire.ok("corridor.section", {"design_id": made["design"], "station": made["start"] + 600.0})
    assert on["offset"][on["key"].index("shoulder.L.0")] == pytest.approx(LINE_N, abs=TOL_M)
    assert not on["flags"] & FLAG_POINT_TARGET_MISSING and on["notes"] == []
    off = await wire.ok("corridor.section", {"design_id": made["design"], "station": made["start"] + 1250.0})
    assert off["offset"][off["key"].index("shoulder.L.0")] == pytest.approx(3.0 + 1.0, abs=TOL_M)
    assert off["flags"] & FLAG_POINT_TARGET_MISSING
    assert [note["key"] for note in off["notes"]] == ["section.target_missing"]
    built = await wire.ok("corridor.build", {"design_id": made["design"], "spacing_m": 10.0})
    ranges = [(n["key"], n["station_from"], n["station_to"]) for n in built["notes"]]
    assert [key for key, _a, _b in ranges] == ["section.target_missing"] * 2
    (_k, first_from, first_to), (_k2, second_from, second_to) = ranges
    assert first_from == pytest.approx(made["start"]) and first_to < made["start"] + LINE_E[0]
    assert made["start"] + LINE_E[1] - 10.0 < second_from and second_to == pytest.approx(made["end"])
    assert "from station" in built["notes"][0]["message"]


async def test_an_unbound_line_name_is_missing_everywhere_and_reported_as_one_range(monkeypatch, tmp_path):
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    await _assign(wire, made)
    built = await wire.ok("corridor.build", {"design_id": made["design"], "spacing_m": 50.0})
    assert [(n["station_from"], n["station_to"]) for n in built["notes"]] == [
        (pytest.approx(made["start"]), pytest.approx(made["end"]))
    ]


async def test_a_region_daylights_to_another_designs_surface_once_it_is_built(monkeypatch, tmp_path):
    """Contract 1: before the other design is built its surface has no data, so the section finds no ground
    and says where it looked; once built, the left daylight meets it."""
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    bound = {"bindings": {"edge": made["source"]}}
    reply = await _assign(wire, made, daylight_surface=made["other"], **bound)
    assert reply["regions"][0]["daylight_surface"] == made["other"]
    station = {"design_id": made["design"], "station": made["start"] + 600.0}
    before = await wire.ok("corridor.section", station)
    assert before["flags"] & FLAG_NO_GROUND
    assert [n["key"] for n in before["notes"]] == ["section.no_surface_data"]
    assert before["notes"][0]["args"]["surface"] == made["other_name"]
    await wire.ok("corridor.build", {"design_id": made["other"], "spacing_m": 10.0})
    after = await wire.ok("corridor.section", station)
    # the left fill slope meets the other's right slope where 199.2 - (x - 3) / 1.5 = 197.87 + (x - 3) / 1.5
    assert after["daylight_offset"][0] == pytest.approx(4.0, abs=1e-3)
    stacked = await _assign(wire, made, **bound)
    assert stacked["regions"][0]["daylight_surface"] == "stack"
    on_stack = await wire.ok("corridor.section", station)
    run = 3.0 + SLOPE * FILL  # the right slope reaches the flat ground at this offset
    assert on_stack["daylight_offset"][1] == pytest.approx(-run, abs=1e-6)
    assert on_stack["daylight_offset"][0] != pytest.approx(after["daylight_offset"][0], abs=1e-3)


@pytest.mark.parametrize("which", ["unknown", "itself", "basemap"])
async def test_section_assign_refuses_a_surface_a_region_cannot_daylight_to(monkeypatch, tmp_path, which):
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    surface = {"unknown": "nope", "itself": made["design"], "basemap": made["source"]}[which]
    region = {"station_from": made["start"], "station_to": made["end"], "section_ref": made["ref"]}
    reply, _blobs, _events = await wire.call(
        "section.assign", {"design_id": made["design"], "regions": [{**region, "daylight_surface": surface}]}
    )
    assert (reply.error.code, reply.error.key) == (ErrorCode.BAD_PARAMS, "section.daylight_surface")
    assert reply.error.args == {"surface": surface}


async def test_a_daylight_surface_survives_a_save_and_an_open(monkeypatch, tmp_path):
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    await _assign(wire, made, daylight_surface=made["other"])
    path = tmp_path / "targets.coypub"
    await wire.ok("project.save", {"path": str(path)})
    opened = Wire()
    await opened.ok("project.open", {"path": str(path)})
    entry = opened.project.design_entry(made["design"])
    assert [r.daylight_surface for r in entry.section_regions] == [made["other"]]


def test_a_region_on_the_stack_is_stored_as_it_was_before_t260_and_a_named_one_reads_back():
    """Criterion 3's rows: a stack region writes no `daylight_surface` member; a named one does and reads
    back; a stored member naming the stack, or an empty one, is refused."""
    plain = design_codec.RegionRecord(0.0, 100.0, REF)
    assert set(design_codec.region_to_builtin(plain)) == {
        "station_from",
        "station_to",
        "section",
        "bindings",
        "overrides",
        "transition_m",
    }
    named = design_codec.RegionRecord(0.0, 100.0, REF, daylight_surface="other")
    stored = design_codec.region_to_builtin(named)
    assert stored["daylight_surface"] == "other"
    assert design_codec.region_from_builtin(stored, "region") == named
    for bad in ("stack", ""):
        with pytest.raises(design_codec.DesignCodecError, match="daylight_surface"):
            design_codec.region_from_builtin({**stored, "daylight_surface": bad}, "region")


async def test_corridor_section_names_the_parameters_that_drive_each_link(monkeypatch, tmp_path):
    """Contract 4's data: the formation by its points, the shoulder by the point it hangs from and its
    target's bounds' names (none here: literal), the fill slope by `fill_slope`."""
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    await _assign(wire, made, bindings={"edge": made["source"]})
    got = await wire.ok("corridor.section", {"design_id": made["design"], "station": made["start"] + 600.0})
    assert len(got["link_parameters"]) == len(got["link_code"])
    by_code: dict[str, list] = {}
    for code, names in zip(got["link_code"], got["link_parameters"], strict=True):
        by_code.setdefault(code, []).append(names)
    assert by_code["formation"] == [["half", "depth"]] * 2
    assert by_code["top"] == [["half", "depth"]] * 3  # the formation's two and the shoulder's
    assert by_code["slope"] and all(names == ["fill_slope"] for names in by_code["slope"])


async def test_corridor_section_names_a_built_in_sections_fill_slope(monkeypatch, tmp_path):
    """T-257's built-ins give their slopes as parameters: a fill slope of a built-in section is driven by
    `fill_slope`, which the corridor Inspector then offers."""
    wire = Wire()
    made = await _project(wire, monkeypatch, tmp_path)
    listed = (await wire.ok("section.list"))["sections"]
    ref = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": made["start"], "station_to": made["end"], "section_ref": ref}
    await wire.ok("section.assign", {"design_id": made["design"], "regions": [region]})
    got = await wire.ok("corridor.section", {"design_id": made["design"], "station": made["start"] + 600.0})
    slopes = [n for c, n in zip(got["link_code"], got["link_parameters"], strict=True) if c == "slope"]
    assert slopes and all(names == ["fill_slope"] for names in slopes)
