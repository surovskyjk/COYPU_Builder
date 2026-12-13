"""T-180's backend: a section edited in a form and as text is one file (contract 4), the volumes in bins for
the volumes band (contract 5), the chunks a span-local build names (contract 2), and the surfaces stopping at
a structure (the T-195 amendment).

`section.update_parameters` changes only the lines of the parameters it sets, `section.replace_text` checks
and replaces the whole text, and `section.duplicate` copies a built-in section so it can be edited. Each is a
command: an undo restores the text byte for byte, also after a save and a reopen, and a refusal names its line
and column and changes nothing.
"""

from __future__ import annotations

import difflib
import sqlite3

import numpy as np
import pytest

from coypu_design.earthworks import FLAG_STRUCTURE
from coypu_design.sections.edit import copy_name, parameter_rows, set_parameters, unit_of
from coypu_design.sections.evaluate import CLEAR, Clearance, CorridorDesign, SectionRegion
from coypu_design.sections.surfaces import changed_chunks, chunk_members, surface_chunks
from coypu_design.sections.sweep import sweep
from coypu_design.sections.volumes import binned_volumes
from coypu_params import DefinitionError, Dimension
from coypu_protocol.codec import frame_size
from coypu_server import app as server_app
from coypu_server import handlers
from coypu_server import sections as corridor_sections
from test_corridor_sweep import FLAT, flat, long_design, use_ground
from test_document_edits import Wire
from test_parallel_tracks import _create_params
from test_sections import PHASE_ONE, line_design, load, straight, user_section, whole

# A section with comments, a derived parameter and a ratio: what a form must leave as it found it.
COMMENTED = """\
# A synthetic test section; its numbers are round and taken from nothing.
schema: coypu/section/1
name: commented
mode: heavy_rail
parameters:
  # the half width of the formation
  half_width: 3 m   # measured from the axis
  depth: 0.8 m
  edge_depth: depth + half_width * crossfall
  crossfall: 4 %
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -depth}
      - {code: edge, dx: half_width, dy: -edge_depth}
    links:
      - {from: 0, to: 1, code: formation}
daylight:
  from: edge
  max_reach_m: 40
  cut:
    slope: "1:1.5"
  fill:
    slope: "1:1.5"
"""


def _rows(wire) -> dict[str, list]:
    conn = sqlite3.connect(wire.project.working.path)
    try:
        return {
            table: sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
            for table in ("entity", "definition")
        }
    finally:
        conn.close()


async def _assigned(wire, monkeypatch, tmp_path, text: str = COMMENTED) -> tuple[str, str, float, float]:
    ref = user_section(monkeypatch, tmp_path, text, "commented.yaml")
    design_id, start, end = await line_design(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    return design_id, ref, start, end


def _region_refs(wire, design_id: str) -> list[str]:
    return [r.section for r in wire.project.design_entry(design_id).section_regions]


def _changed_lines(before: str, after: str) -> list[str]:
    return [
        line
        for line in difflib.ndiff(before.splitlines(), after.splitlines())
        if line.startswith(("- ", "+ "))
    ]


# --- the domain: the form's writer --------------------------------------------------------------------------


def test_a_parameter_set_in_the_form_changes_exactly_its_line_and_keeps_every_comment():
    loader = corridor_sections.loader()
    edited = set_parameters(loader, COMMENTED, {"half_width": "3.5 m"}, source="commented.yaml")
    assert _changed_lines(COMMENTED, edited) == [
        "-   half_width: 3 m   # measured from the axis",
        "+   half_width: 3.5 m   # measured from the axis",
    ]
    assert "# the half width of the formation" in edited and edited.startswith("# A synthetic test section")
    rows = {row.name: row for row in parameter_rows(loader.load(edited, source="x"))}
    assert rows["half_width"].expression == "3.5 m" and rows["half_width"].value == 3.5
    assert rows["edge_depth"].expression == "depth + half_width * crossfall"  # an expression, as typed
    assert rows["edge_depth"].value == pytest.approx(0.8 + 3.5 * 0.04, abs=1e-12)
    assert (rows["half_width"].unit, rows["crossfall"].unit) == ("m", "")


@pytest.mark.parametrize(
    ("values", "line", "needle"),
    [
        ({"depth": "0.8 kg"}, 9, "addition needs equal dimensions"),  # a unit error, where it shows
        ({"depth": "edge_depth - 1 m"}, 8, "cycle"),
        ({"depth": "0.8 +"}, 8, "end of the expression"),
        ({"width": "3 m"}, 7, "no parameter 'width'"),
    ],
)
def test_a_refused_form_change_names_its_line_and_column_and_returns_nothing(values, line, needle):
    with pytest.raises(DefinitionError) as caught:
        set_parameters(corridor_sections.loader(), COMMENTED, values, source="commented.yaml")
    assert caught.value.line == line and caught.value.column >= 1
    assert needle in caught.value.message


def test_the_unit_of_a_dimension_and_the_name_of_a_copy():
    assert unit_of(Dimension()) == ""
    assert unit_of(Dimension(length=1)) == "m"
    assert unit_of(Dimension(length=2)) == "m^2"
    assert copy_name("double", {"double"}) == "double_copy"
    assert copy_name("double", {"double", "double_copy"}) == "double_copy_2"
    assert len(copy_name("x" * 64, set())) == 64


# --- the commands ------------------------------------------------------------------------------------------


async def test_section_get_text_reads_a_built_in_as_read_only_and_the_projects_own_as_editable(
    monkeypatch, tmp_path
):
    wire = Wire()
    design_id, ref, _start, _end = await _assigned(wire, monkeypatch, tmp_path)
    listed = (await wire.ok("section.list"))["sections"]
    double = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_double")
    builtin = await wire.ok("section.get_text", {"section_ref": double})
    assert (builtin["source"], builtin["read_only"]) == ("builtin", True)
    assert builtin["text"].startswith("# A synthetic example section")
    own = await wire.ok("section.get_text", {"section_ref": ref})
    assert (own["name"], own["source"], own["read_only"], own["text"]) == (
        "commented",
        "project",
        False,
        COMMENTED,
    )
    names = [p["name"] for p in own["parameters"]]
    assert names == ["half_width", "depth", "edge_depth", "crossfall"]
    await wire.refused("section.get_text", {"section_ref": "0" * 64}, "E_NOT_FOUND")
    refused = await wire.refused(
        "section.update_parameters", {"section_ref": double, "values": {}}, "E_BAD_PARAMS"
    )
    assert "built-in" in refused


async def test_update_parameters_then_text_are_one_file_and_each_undo_restores_it_byte_for_byte(
    monkeypatch, tmp_path
):
    """Acceptance 2: the form changes one line and keeps the comments; the text editor's change shows in the
    form; an undo of each restores the text before it byte for byte."""
    wire = Wire()
    design_id, ref, _start, _end = await _assigned(wire, monkeypatch, tmp_path)
    before_rows, revision = _rows(wire), wire.project.revision
    formed = await wire.ok(
        "section.update_parameters", {"section_ref": ref, "values": {"half_width": "3.5 m"}}
    )
    assert formed["previous_ref"] == ref and formed["designs"] == [design_id]
    assert wire.project.revision == revision + 1 == formed["revision"]
    text = (await wire.ok("section.get_text", {"section_ref": formed["section_ref"]}))["text"]
    assert len(_changed_lines(COMMENTED, text)) == 2 and text.count("#") == COMMENTED.count("#")
    assert _region_refs(wire, design_id) == [formed["section_ref"]]
    assert set(wire.project.definitions) == {formed["section_ref"]}  # the old text is named no more

    typed = text.replace("depth: 0.8 m", "depth: 0.9 m")
    replaced = await wire.ok("section.replace_text", {"section_ref": formed["section_ref"], "text": typed})
    form = await wire.ok("section.get_text", {"section_ref": replaced["section_ref"]})
    assert form["text"] == typed
    assert {p["name"]: p["expression"] for p in form["parameters"]}["depth"] == "0.9 m"

    await wire.ok("history.undo")
    assert wire.project.definitions[_region_refs(wire, design_id)[0]].text == text
    await wire.ok("history.undo")
    assert wire.project.definitions[_region_refs(wire, design_id)[0]].text == COMMENTED
    assert _rows(wire) == before_rows
    await wire.ok("history.redo")
    await wire.ok("history.redo")
    assert wire.project.definitions[_region_refs(wire, design_id)[0]].text == typed


async def test_the_three_edits_undo_and_redo_after_a_save_and_a_reopen(monkeypatch, tmp_path):
    wire = Wire()
    design_id, ref, _start, _end = await _assigned(wire, monkeypatch, tmp_path)
    formed = await wire.ok("section.update_parameters", {"section_ref": ref, "values": {"depth": "0.7 m"}})
    typed = formed["text"].replace("crossfall: 4 %", "crossfall: 5 %")
    replaced = await wire.ok("section.replace_text", {"section_ref": formed["section_ref"], "text": typed})
    listed = (await wire.ok("section.list"))["sections"]
    double = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_double")
    copied = await wire.ok("section.duplicate", {"section_ref": double})
    assert copied["designs"] == [] and copied["section_ref"] in wire.project.definitions
    path = tmp_path / "edited.coypub"
    await wire.ok("project.save", {"path": str(path)})
    await wire.ok("project.new", {"crs": "EPSG:5514"})  # lets the file's lock go
    opened = Wire()
    await opened.ok("project.open", {"path": str(path)})

    def text_of(w) -> str:
        return w.project.definitions[_region_refs(w, design_id)[0]].text

    assert text_of(opened) == typed
    await opened.ok("history.undo")  # the duplicate
    assert copied["section_ref"] not in opened.project.definitions
    await opened.ok("history.undo")  # the text
    assert text_of(opened) == formed["text"]
    await opened.ok("history.undo")  # the form
    assert text_of(opened) == COMMENTED and _region_refs(opened, design_id) == [ref]
    for want in (formed["text"], typed):
        await opened.ok("history.redo")
        assert text_of(opened) == want
    await opened.ok("history.redo")
    assert opened.project.definitions[copied["section_ref"]].text == copied["text"]
    assert replaced["section_ref"] == _region_refs(opened, design_id)[0]


@pytest.mark.parametrize(
    ("method", "params", "line"),
    [
        ("section.update_parameters", {"values": {"depth": "0.8 kg"}}, 9),  # a unit error
        ("section.update_parameters", {"values": {"depth": "edge_depth"}}, 8),  # a cycle
        ("section.replace_text", {"text": COMMENTED.replace("  depth: 0.8 m", "  depth: [0.8 m")}, 9),
    ],
)
async def test_a_refusal_names_its_sentence_line_and_column_and_changes_nothing(
    monkeypatch, tmp_path, method, params, line
):
    wire = Wire()
    design_id, ref, _start, _end = await _assigned(wire, monkeypatch, tmp_path)
    before, revision = _rows(wire), wire.project.revision
    reply, _blobs, _events = await wire.call(method, {"section_ref": ref, **params})
    assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS"
    assert reply.error.key == corridor_sections.REFUSED_KEY
    assert reply.error.args["line"] == line and reply.error.args["column"] >= 1
    assert reply.error.args["sentence"] in reply.error.message
    assert _rows(wire) == before and wire.project.revision == revision
    assert _region_refs(wire, design_id) == [ref]


async def test_duplicate_to_edit_copies_a_built_in_and_the_design_names_the_copy(monkeypatch, tmp_path):
    wire = Wire()
    design_id, start, end = await line_design(wire)
    listed = (await wire.ok("section.list"))["sections"]
    single = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    region = {"station_from": start, "station_to": end, "section_ref": single}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    copied = await wire.ok("section.duplicate", {"section_ref": single, "design_id": design_id})
    assert copied["designs"] == [design_id] and _region_refs(wire, design_id) == [copied["section_ref"]]
    text = await wire.ok("section.get_text", {"section_ref": copied["section_ref"]})
    assert (text["name"], text["read_only"]) == ("heavy_rail_ballasted_single_copy", False)
    original = (await wire.ok("section.get_text", {"section_ref": single}))["text"]
    assert len(_changed_lines(original, text["text"])) == 4  # the name and the title, nothing else
    await wire.ok(
        "section.update_parameters",
        {"section_ref": copied["section_ref"], "values": {"ballast_depth": "0.7 m"}},
    )
    assert single in wire.project.definitions  # the built-in's text stays: it is not the edited one
    await wire.ok("history.undo")
    await wire.ok("history.undo")
    assert _region_refs(wire, design_id) == [single]


async def test_an_edit_marks_the_built_corridor_stale(monkeypatch, tmp_path):
    use_ground(monkeypatch, flat)
    wire = Wire()
    design_id, ref, _start, _end = await _assigned(wire, monkeypatch, tmp_path)
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is False
    await wire.ok("section.update_parameters", {"section_ref": ref, "values": {"half_width": "4 m"}})
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is True
    await wire.ok("history.undo")
    assert (await wire.ok("corridor.volumes", {"design_id": design_id}))["stale"] is False


# --- volumes in bins ---------------------------------------------------------------------------------------


def test_volume_bins_sum_to_the_totals_and_the_mass_haul_runs_through_them():
    stations = np.array([0.0, 40.0, 100.0, 150.0, 230.0, 250.0, 250.0, 330.0])
    regions = np.array([0, 0, 0, 0, 0, 0, 1, 1])
    cut = np.array([2.0, 4.0, 0.0, 6.0, 6.0, 2.0, 1.0, 3.0])
    fill = np.array([0.0, 1.0, 5.0, 0.0, 2.0, 0.0, 0.0, 4.0])
    flags = np.array([0, 0, 0, FLAG_STRUCTURE, 0, 0, 0, 0])
    bins = binned_volumes(stations, regions, cut, fill, flags, 100.0)
    assert [(b.station_from, b.station_to) for b in bins] == [
        (0.0, 100.0),
        (100.0, 200.0),
        (200.0, 300.0),
        (300.0, 400.0),
    ]
    # by hand: 0-40 cut 120 fill 20; 40-100 cut 120 fill 180; 100-150, 150-230 in a structure: none;
    # 230-250 cut 80 fill 20; across regions at 250: none; 250-330 cut 160 fill 160, 50 m of it in 250-300
    assert [b.cut_m3 for b in bins] == pytest.approx([240.0, 0.0, 80.0 + 100.0, 60.0], abs=1e-12)
    assert [b.fill_m3 for b in bins] == pytest.approx([200.0, 0.0, 20.0 + 100.0, 60.0], abs=1e-12)
    assert [b.mass_haul_m3 for b in bins] == pytest.approx([40.0, 40.0, 100.0, 100.0], abs=1e-12)


async def test_corridor_volumes_bins_sum_to_its_totals(monkeypatch, tmp_path):
    use_ground(monkeypatch, flat)
    wire = Wire()
    design_id, _ref, start, end = await _assigned(wire, monkeypatch, tmp_path)
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    volumes = await wire.ok("corridor.volumes", {"design_id": design_id, "bin_m": 100.0})
    bins = volumes["bins"]
    assert bins[0]["station_from"] <= start and bins[-1]["station_to"] >= end and volumes["bin_m"] == 100.0
    total = volumes["volumes"]
    assert sum(b["fill_m3"] for b in bins) == pytest.approx(total["fill_m3"], rel=1e-12)
    assert sum(b["cut_m3"] for b in bins) == pytest.approx(total["cut_m3"], abs=1e-9)
    assert bins[-1]["mass_haul_m3"] == pytest.approx(total["cut_m3"] - total["fill_m3"], rel=1e-12)
    await wire.refused("corridor.volumes", {"design_id": design_id, "bin_m": 0.0}, "E_BAD_PARAMS")


async def test_a_whole_surface_over_the_frame_limit_is_refused_with_how_to_page_it(monkeypatch, tmp_path):
    """Finding 2: `corridor.surface_mesh` without `chunk_index` never builds a reply over the frame limit.
    It is refused before it is encoded, with a sentence that says to page by chunk, and every chunk comes."""
    use_ground(monkeypatch, flat)
    wire = Wire()
    design_id, _ref, _start, _end = await _assigned(wire, monkeypatch, tmp_path)
    built = await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    count = built["chunk_count"]
    assert count >= 2
    whole = {"design_id": design_id, "code": "formation"}
    reply, blobs, _events = await wire.call("corridor.surface_mesh", whole)
    whole_size = frame_size(reply.result, blobs, method="corridor.surface_mesh")
    chunk_sizes = []
    for i in range(count):
        reply, blobs, _events = await wire.call("corridor.surface_mesh", {**whole, "chunk_index": i})
        chunk_sizes.append(frame_size(reply.result, blobs, method="corridor.surface_mesh"))
    limit = (max(chunk_sizes) + whole_size) // 2
    assert max(chunk_sizes) < limit < whole_size
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", limit)
    packed: list[int] = []  # the replies whose mesh blobs were packed for encoding
    real = server_app.pack_blobs
    monkeypatch.setattr(server_app, "pack_blobs", lambda blobs: packed.append(len(blobs)) or real(blobs))
    message = await wire.refused("corridor.surface_mesh", whole, "E_BAD_PARAMS")
    assert packed == []
    assert message == (
        f"the whole surface 'formation' would need {whole_size} bytes, more than the limit of {limit} bytes; "
        f"request it a chunk at a time, chunk_index 0 to {count - 1}"
    )
    for i in range(count):
        await wire.ok("corridor.surface_mesh", {**whole, "chunk_index": i})
    assert packed == [4] * count
    monkeypatch.setattr(handlers, "MAX_FRAME_BYTES", min(chunk_sizes) - 1)
    message = await wire.refused("corridor.surface_mesh", {**whole, "chunk_index": 0}, "E_BAD_PARAMS")
    assert message.startswith("chunk 0 of the surface 'formation' would need")
    assert packed == [4] * count


# --- the chunks a span-local build names --------------------------------------------------------------------


async def test_a_build_after_a_pi_drag_names_exactly_the_chunks_whose_meshes_changed(monkeypatch, tmp_path):
    """Contract 2: a span-local build names the chunks to refetch. Every chunk it does not name has the same
    mesh, blob for blob, as before; the ones it names are fewer than all."""
    use_ground(monkeypatch, flat)
    ref = user_section(monkeypatch, tmp_path, FLAT, "flat.yaml")
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", _create_params(long_design())))["design_id"]
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    region = {"station_from": info["station_start"], "station_to": info["station_end"], "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    build = {"design_id": design_id, "spacing_m": 5.0}
    first = await wire.ok("corridor.build", build)
    assert first["changed_chunks"] is None

    async def meshes() -> dict[int, dict]:
        reply, blobs, _events = await wire.call(
            "corridor.surface_mesh", {"design_id": design_id, "code": "top"}
        )
        assert reply.type == "res"
        return {
            c["chunk_index"]: {k: v.tobytes() for k, v in blobs.items() if k.endswith(f"_{c['chunk_index']}")}
            for c in reply.result["chunks"]
        }

    old = await meshes()
    edit = {"kind": "move_pi", "index": 18, "e": 9000.0, "n": 30.0}
    await wire.ok("design.edit", {"design_id": design_id, "edit": edit, "keep_chainage": True})
    rebuilt = await wire.ok("corridor.build", build)
    named = rebuilt["changed_chunks"]
    new = await meshes()
    print(f"\nspan-local build: {len(named)} of {rebuilt['chunk_count']} chunks named")
    assert 0 < len(named) < rebuilt["chunk_count"]
    for index, blobs in new.items():
        if index not in named:
            assert blobs == old[index], f"chunk {index} changed but is not named"
    assert any(new[index] != old.get(index) for index in named)
    again = await wire.ok("corridor.build", build)
    assert again["changed_chunks"] == []


def test_changed_chunks_names_a_chunk_whose_section_was_recomputed():
    alignment = straight(1000.0)
    design = CorridorDesign(alignment, (whole(alignment, load(PHASE_ONE)),), heights=None)
    grid = np.arange(0.0, 1000.0 + 1e-9, 10.0)
    built = sweep(design, stations=grid)
    assert changed_chunks(built.sections, built.sections) == ()
    swapped = list(built.sections)
    swapped[60] = sweep(design, stations=np.array([600.0])).sections[0]  # same values, a new object
    assert changed_chunks(built.sections, swapped) == (2,)
    assert len(chunk_members(built.sections)) == 4


# --- surfaces stop at a structure (T-195 amendment) ---------------------------------------------------------


def _rolling(e, n):
    e = np.asarray(e, dtype=np.float64)
    return 196.0 + 6.0 * np.sin(e / 90.0) + 0.002 * np.asarray(n), np.zeros(len(e), dtype=np.int16)


def test_no_surface_joins_a_section_inside_a_bridges_cleared_range():
    alignment = straight(1000.0)
    clear = (Clearance(300.0, 600.0, CLEAR),)
    design = CorridorDesign(
        alignment, (whole(alignment, load(PHASE_ONE)),), heights=_rolling, structures=clear
    )
    built = sweep(design, stations=np.arange(0.0, 1000.0 + 1e-9, 5.0))
    for code in ("top", "formation"):
        for chunk in surface_chunks(built.sections, code, chunk_length_m=100.0):
            uv_station = chunk.uvs[:, 1] + chunk.station_start
            inside = (uv_station > 300.0 + 1e-9) & (uv_station < 600.0 - 1e-9)
            assert not inside.any(), f"{code} chunk {chunk.chunk_index} has a vertex inside the bridge"
            if chunk.station_end <= 300.0 or chunk.station_start >= 600.0:
                assert len(chunk.indices) > 0  # outside, the surfaces are drawn


def test_one_chunk_alone_is_the_same_as_that_chunk_of_the_whole_surface():
    """The client fetches a corridor one chunk at a time: each chunk alone has exactly the arrays it has in
    the whole surface, across region boundaries, a structure's range and uneven spacing."""
    alignment = straight(1000.0)
    clear = (Clearance(430.0, 520.0, CLEAR),)
    section = load(PHASE_ONE)
    regions = (SectionRegion(0.0, 400.0, section), SectionRegion(400.0, 1000.0, section))
    design = CorridorDesign(alignment, regions, heights=_rolling, structures=clear)
    extra = [99.5, 100.0, 100.5, 400.0, 1000.0]
    stations = np.unique(np.concatenate([np.arange(0.0, 1000.0 + 1e-9, 7.0), extra]))
    built = sweep(design, stations=stations)
    for code in ("top", "formation", "slope"):
        whole_surface = surface_chunks(built.sections, code, chunk_length_m=100.0)
        assert len(whole_surface) == 10
        for chunk in whole_surface:
            (alone,) = surface_chunks(
                built.sections, code, chunk_length_m=100.0, chunk_index=chunk.chunk_index
            )
            for name in ("vertices", "normals", "uvs", "indices", "tile_origin"):
                assert np.array_equal(getattr(alone, name), getattr(chunk, name)), (
                    code,
                    chunk.chunk_index,
                    name,
                )
            assert (alone.station_start, alone.station_end) == (chunk.station_start, chunk.station_end)
