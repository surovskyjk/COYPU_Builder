"""T-179: section files (`section/1`), a section at a station, cant, targets and hostile input.

The references are independent of the code under test: closed forms for cant (`asin(D / base)`, the rail heads
D apart) and for level parts, and for targets a bisection on the target's own continuous geometry, never the
crossing the evaluation solves by Newton's method.
"""

from __future__ import annotations

import hashlib
import math
import sqlite3
from importlib import resources

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Infeasible,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.derive import derive
from coypu_design.alignment.parallel import LEFT, RIGHT, SpacingRule, WideningRow, derive_parallel_full
from coypu_design.sections.evaluate import (
    FLAG_TARGET_MISSING,
    CorridorDesign,
    SectionRegion,
    check_regions,
    parameters_at,
    section_at,
)
from coypu_design.sections.schema import SCHEMA_FILE, SectionError, SectionLoader, resolve
from coypu_design.sections.sweep import sweep
from coypu_document import design_codec
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from coypu_protocol import paths
from test_document_edits import Wire

PACKAGE = resources.files("coypu_design.sections")
SCHEMA_TEXT = PACKAGE.joinpath(SCHEMA_FILE).read_text(encoding="utf-8")
LOADER = SectionLoader(SCHEMA_TEXT)
BUILT_IN = (
    "heavy_rail_ballasted_single",
    "heavy_rail_ballasted_double",
    "tram_embedded",
    "tram_grass",
    "trolleybus_road",
)

CANT_MM = 150.0
BASE_M = 1.5  # the default rail base (CLAUDE.md, ADR 0006)
EXACT = 1e-12  # criterion 2
TARGET_TOL_M = 1e-6  # criterion 3
SPACING_M = 4.0
WIDENING = WideningRow(300.5, 0.1)  # widens Kralupy's one 300 m arc by 0.1 m; T-178 refuses it on longer arcs


def load(text: str, source: str = "test.yaml"):
    return LOADER.load(text, source=source)


def catalogue_text(name: str) -> str:
    return PACKAGE.joinpath("catalogue", f"{name}.yaml").read_text(encoding="utf-8")


def builtin(name: str):
    return load(catalogue_text(name), source=f"{name}.yaml")


# Phase 1's default template (`earthworks.FormationTemplate`) as a section file.
PHASE_ONE = """\
schema: coypu/section/1
name: phase_one
mode: heavy_rail
parameters:
  formation_width: 6 m
  formation_depth: 0.8 m
components:
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -formation_depth}
      - {code: formation_edge, dx: formation_width / 2, dy: -formation_depth}
    links:
      - {from: 0, to: 1, code: formation}
daylight:
  from: formation_edge
  max_reach_m: 60
  sample_spacing_m: 0.5
  cut: {slope: "1:1.5"}
  fill: {slope: "1:1.5"}
"""

# A section with known local offsets for the cant checks: track-plane rails and ballast, a level formation,
# and a level cess attached to a track-plane point.
CANT_SECTION = """\
schema: coypu/section/1
name: cant_check
mode: heavy_rail
parameters:
  rail: 0.75 m
components:
  - id: rails
    side: both
    plane: track
    points:
      - {code: rail_head, dx: rail, dy: 0 m}
  - id: ballast
    side: both
    plane: track
    points:
      - {dx: 0 m, dy: -0.2 m}
      - {dx: 1.7 m, dy: -0.2 m}
      - {code: toe, dx: 2.4 m, dy: -0.65 m}
    links:
      - {from: 0, to: 1, code: top}
      - {from: 1, to: 2, code: top}
  - id: formation
    side: both
    plane: level
    points:
      - {dx: 0 m, dy: -0.8 m}
      - {code: edge, dx: 3.5 m, dy: -0.9 m}
    links:
      - {from: 0, to: 1, code: formation}
  - id: cess
    side: both
    attach: toe
    plane: level
    points:
      - {dx: 1.1 m, dy: -0.25 m}
    links:
      - {from: attach, to: 0, code: top}
"""
TRACK_LOCAL = {
    "rails": [(0.75, 0.0)],
    "ballast": [(0.0, -0.2), (1.7, -0.2), (2.4, -0.65)],
}
LEVEL_LOCAL = {"formation": [(0.0, -0.8), (3.5, -0.9)]}
CESS_LOCAL = (1.1, -0.25)


def straight(length: float = 1000.0, elevation: float = 200.0, station_start: float = 0.0):
    design = AlignmentDesign(
        id="straight",
        name="Straight",
        mode=Mode.HEAVY_RAIL,
        station_start=station_start,
        pis=(PI(0.0, 0.0, None), PI(length, 0.0, None)),
        vpis=(VPI(station_start, elevation), VPI(station_start + length, elevation)),
    )
    return evaluate_full(design).alignment


def canted(cant_mm: float = CANT_MM):
    """A curve to the left, R = 500 m between 100 m clothoids, with `cant_mm` of cant, on a level profile."""
    design = AlignmentDesign(
        id="canted",
        name="Canted",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(1000.0, 0.0, 500.0, TransitionSpec("clothoid", 100.0), TransitionSpec("clothoid", 100.0)),
            PI(1600.0, 700.0, None),
        ),
        vpis=(VPI(0.0, 200.0), VPI(1500.0, 200.0)),
        cant=(CurveCant(1, cant_mm),),
    )
    return evaluate_full(design).alignment


def arcs(alignment) -> list[tuple[float, float, CircularArc]]:
    h = alignment.horizontal
    return [
        (float(a), float(b), seg)
        for a, b, seg in zip(h.stations[:-1], h.stations[1:], h.segments, strict=True)
        if isinstance(seg, CircularArc)
    ]


def whole(alignment, section, **kw) -> SectionRegion:
    return SectionRegion(alignment.station_start, alignment.station_end, section, **kw)


# --- the schema and the catalogue ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", BUILT_IN)
def test_built_in_sections_load_and_say_they_are_synthetic_examples(name):
    text = catalogue_text(name)
    section = builtin(name)
    assert section.name == name
    assert section.sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert text.startswith("# A synthetic example section")
    assert "not taken from any standard" in text
    assert "Example only" in section.note
    assert "\r" not in text
    values = resolve(section, {})
    assert values.daylight is not None


def test_built_in_sections_cover_the_modes_and_the_double_track_targets_other_track():
    modes = {name: builtin(name).mode for name in BUILT_IN}
    assert modes == {
        "heavy_rail_ballasted_single": "heavy_rail",
        "heavy_rail_ballasted_double": "heavy_rail",
        "tram_embedded": "light_rail_tram",
        "tram_grass": "light_rail_tram",
        "trolleybus_road": "trolleybus",
    }
    assert builtin("heavy_rail_ballasted_double").roles == frozenset({"other_track"})
    assert all(not builtin(name).roles for name in BUILT_IN if name != "heavy_rail_ballasted_double")


def test_parameters_are_expressions_with_units_and_overrides_replace_them():
    section = builtin("heavy_rail_ballasted_single")
    values = resolve(section, {})
    assert values.parameters["formation_crossfall"] == pytest.approx(0.04, abs=1e-15)
    # formation_edge_depth = formation_depth + formation_half_width * formation_crossfall
    assert values.parameters["formation_edge_depth"] == pytest.approx(0.8 + 3.5 * 0.04, abs=1e-15)
    wider = resolve(section, {"formation_half_width": "4.5 m"})
    assert wider.parameters["formation_edge_depth"] == pytest.approx(0.8 + 4.5 * 0.04, abs=1e-15)
    with pytest.raises(SectionError, match="no_such"):
        resolve(section, {"no_such": "1 m"})
    with pytest.raises(SectionError, match="formation_half_width"):
        resolve(section, {"formation_half_width": "2"})


# --- criterion 7: hostile input ----------------------------------------------------------------------------


def _refused(text: str) -> DefinitionError:
    with pytest.raises(DefinitionError) as caught:
        load(text)
    return caught.value


def test_a_unit_error_is_refused_with_its_position():
    error = _refused(PHASE_ONE.replace("formation_depth: 0.8 m", "formation_depth: '0.8'"))
    assert "unit" in str(error)
    assert error.line == PHASE_ONE.splitlines().index("      - {dx: 0 m, dy: -formation_depth}") + 1
    error = _refused(PHASE_ONE.replace("formation_width: 6 m", "formation_width: 6 m + 2"))
    assert "formation_width" in str(error)


def test_an_attach_to_an_unknown_code_is_refused_naming_it():
    text = CANT_SECTION.replace("attach: toe", "attach: no_such_code")
    error = _refused(text)
    assert "no_such_code" in str(error)
    assert error.line == text.splitlines().index("    attach: no_such_code") + 1


def test_a_cycle_between_parameters_is_refused_naming_it():
    text = PHASE_ONE.replace(
        "  formation_width: 6 m\n", "  formation_width: 2 * half\n  half: formation_width / 2\n"
    )
    error = _refused(text)
    assert "cycle" in str(error)
    assert "formation_width" in str(error) and "half" in str(error)


def test_the_t171_caps_apply_to_section_files():
    assert "anchor" in str(_refused(PHASE_ONE.replace("mode: heavy_rail", "mode: &m heavy_rail")))
    assert "bytes" in str(_refused(PHASE_ONE + "#" * (1024 * 1024)))
    assert "newer" in str(_refused(PHASE_ONE.replace("coypu/section/1", "coypu/section/2")))
    many = "".join(f"  p{i}: {i} m\n" for i in range(201))
    assert _refused(PHASE_ONE.replace("parameters:\n", "parameters:\n" + many))


def test_a_target_role_must_be_bound_to_an_alignment_it_is_given():
    alignment = straight()
    double = builtin("heavy_rail_ballasted_double")
    with pytest.raises(SectionError, match="other_track"):
        check_regions(CorridorDesign(alignment, (whole(alignment, double),)))
    region = whole(alignment, double, bindings={"other_track": "missing"})
    with pytest.raises(SectionError, match="missing"):
        check_regions(CorridorDesign(alignment, (region,)))


def test_regions_out_of_order_or_off_the_alignment_are_refused():
    alignment = straight()
    section = load(PHASE_ONE)
    with pytest.raises(SectionError, match="overlaps"):
        check_regions(
            CorridorDesign(alignment, (SectionRegion(0, 600, section), SectionRegion(500, 1000, section)))
        )
    with pytest.raises(SectionError, match="must lie on the alignment"):
        check_regions(CorridorDesign(alignment, (SectionRegion(0, 1200, section),)))
    with pytest.raises(SectionError, match="no section is assigned"):
        section_at(CorridorDesign(alignment, (SectionRegion(0, 400, section),)), 700.0)


# --- criterion 2: cant -------------------------------------------------------------------------------------


def _canted_section(pivot: RotationPivot):
    alignment = canted()
    (a, b, _arc), *_ = arcs(alignment)
    s = (a + b) / 2.0
    design = CorridorDesign(alignment, (whole(alignment, load(CANT_SECTION)),), pivot=pivot)
    return alignment, s, section_at(design, s)


@pytest.mark.parametrize("pivot", list(RotationPivot))
def test_track_plane_points_rotate_by_the_frame_roll_about_the_pivot(pivot):
    alignment, s, x = _canted_section(pivot)
    fr = frames(alignment, np.array([s]), pivot)
    roll = float(fr.roll[0])
    centre_h = float(fr.origin[0, 2])
    assert abs(abs(roll) - math.asin(CANT_MM / 1000.0 / BASE_M)) <= EXACT  # the closed form of ADR 0006
    left, right = x.point("rails.L.0"), x.point("rails.R.0")
    assert (
        abs((right[1] - left[1]) - CANT_MM / 1000.0) <= EXACT
    )  # a left curve: the outer, right rail is high
    c, sn = math.cos(roll), math.sin(roll)
    for component, points in TRACK_LOCAL.items():
        for j, (dx, dy) in enumerate(points):
            for mark, side in (("L", 1.0), ("R", -1.0)):
                offset, height = x.point(f"{component}.{mark}.{j}")
                assert abs(offset - (side * dx * c - dy * sn)) <= EXACT
                assert abs(height - centre_h - (side * dx * sn + dy * c)) <= EXACT


@pytest.mark.parametrize("pivot", list(RotationPivot))
def test_level_points_do_not_rotate(pivot):
    alignment, s, x = _canted_section(pivot)
    elevation = float(frames(alignment, np.array([s]), pivot).elevation[0])
    for component, points in LEVEL_LOCAL.items():
        for j, (dx, dy) in enumerate(points):
            for mark, side in (("L", 1.0), ("R", -1.0)):
                offset, height = x.point(f"{component}.{mark}.{j}")
                assert abs(offset - side * dx) <= EXACT
                assert abs(height - (elevation + dy)) <= EXACT
    for mark, side in (("L", 1.0), ("R", -1.0)):
        toe, cess = x.point(f"ballast.{mark}.2"), x.point(f"cess.{mark}.0")
        assert abs(cess[0] - toe[0] - side * CESS_LOCAL[0]) <= EXACT
        assert abs(cess[1] - toe[1] - CESS_LOCAL[1]) <= EXACT


def test_the_pivot_moves_the_track_plane_as_adr_0006_says():
    alignment, s, centre = _canted_section(RotationPivot.CENTERLINE)
    _, _, low = _canted_section(RotationPivot.LOW_RAIL)
    elevation = float(frames(alignment, np.array([s])).elevation[0])
    # About the centre line, the track plane's centre stays on the profile; about the low rail, the low
    # (inner, left) rail head does, and the whole track plane rises by (base / 2) * D / base = D / 2.
    rails = [centre.point("rails.L.0")[1], centre.point("rails.R.0")[1]]
    assert abs(sum(rails) / 2.0 - elevation) <= EXACT
    assert abs(low.point("rails.L.0")[1] - elevation) <= EXACT
    rise = CANT_MM / 1000.0 / 2.0
    for component, points in TRACK_LOCAL.items():
        for j in range(len(points)):
            for mark in ("L", "R"):
                key = f"{component}.{mark}.{j}"
                assert abs(low.point(key)[0] - centre.point(key)[0]) <= EXACT
                assert abs(low.point(key)[1] - centre.point(key)[1] - rise) <= EXACT
    for key in ("formation.L.0", "formation.L.1", "formation.R.1"):
        assert low.point(key) == centre.point(key)


def test_without_cant_the_track_plane_is_level():
    alignment = canted(0.0)
    (a, b, _arc), *_ = arcs(alignment)
    x = section_at(CorridorDesign(alignment, (whole(alignment, load(CANT_SECTION)),)), (a + b) / 2.0)
    assert x.roll == 0.0
    assert x.point("rails.L.0")[1] == x.point("rails.R.0")[1]


# --- criterion 3: targets ----------------------------------------------------------------------------------


def crossing_by_bisection(alignment, target, stations: np.ndarray):
    """Where the section line at each station crosses `target`, by bisection on the target's own continuous
    geometry within 80 m of the station: (target station, signed offset, bracketed)."""
    h, th = alignment.horizontal, target.horizontal
    c = h.point(stations)
    heading = h.heading(stations)
    tangent = np.column_stack([np.cos(heading), np.sin(heading)])
    normal = np.column_stack([-np.sin(heading), np.cos(heading)])
    lo = np.clip(stations - 80.0, th.stations[0], th.station_end)
    hi = np.clip(stations + 80.0, th.stations[0], th.station_end)

    def along(t):
        return ((th.point(t) - c) * tangent).sum(axis=1)

    bracketed = (along(lo) < 0.0) & (along(hi) > 0.0)
    for _ in range(100):
        mid = (lo + hi) / 2.0
        below = along(mid) < 0.0
        lo, hi = np.where(below, mid, lo), np.where(below, hi, mid)
    t = (lo + hi) / 2.0
    return t, ((th.point(t) - c) * normal).sum(axis=1), bracketed


@pytest.fixture(scope="module", params=[LEFT, RIGHT], ids=["left", "right"])
def widened_pair(kralupy, request):
    """Kralupy's derived design and its parallel track 4 m to one side, widened by 0.1 m on the 300 m arc."""
    reference = derive(kralupy.alignment).design
    derived = derive_parallel_full(reference, SpacingRule(SPACING_M, (WIDENING,)), request.param)
    assert not isinstance(derived, Infeasible), derived
    return evaluate_full(reference).alignment, derived.alignment, request.param


def _target_stations(alignment) -> np.ndarray:
    """Every 5 m, and every 0.5 m over the widened arc and its transitions."""
    grid = np.arange(alignment.station_start, alignment.station_end, 5.0)
    tight = [(a, b) for a, b, arc in arcs(alignment) if 1.0 / abs(arc.curvature) <= WIDENING.max_radius_m]
    assert len(tight) == 1
    a, b = tight[0]
    dense = np.arange(a - 150.0, b + 150.0, 0.5)
    return np.unique(np.concatenate([grid, dense]))


def test_the_second_track_sits_at_the_derived_tracks_actual_offset(widened_pair):
    alignment, target, side = widened_pair
    double = builtin("heavy_rail_ballasted_double")
    region = whole(alignment, double, bindings={"other_track": "parallel"})
    design = CorridorDesign(alignment, (region,), targets={"parallel": target})
    stations = _target_stations(alignment)
    corridor = sweep(design, stations=stations)
    t, offset, bracketed = crossing_by_bisection(alignment, target, stations)
    assert bracketed.mean() > 0.99
    worst = 0.0
    for k in np.nonzero(bracketed)[0]:
        x = corridor.sections[k]
        assert x.station == stations[k]
        assert not x.flags & FLAG_TARGET_MISSING
        axis = (x.point("rails_2.L.0")[0] + x.point("rails_2.R.0")[0]) / 2.0
        (role, target_station, target_offset, _level) = x.targets[0]
        assert role == "other_track"
        worst = max(worst, abs(axis - offset[k]), abs(target_offset - offset[k]), abs(target_station - t[k]))
    assert worst <= TARGET_TOL_M
    (a, b, _arc), *_ = [item for item in arcs(alignment) if 1.0 / abs(item[2].curvature) <= 300.5]
    middle = int(np.argmin(np.abs(stations - (a + b) / 2.0)))
    assert abs(abs(offset[middle]) - (SPACING_M + WIDENING.e_m)) <= TARGET_TOL_M  # the widened arc
    assert np.sign(offset[middle]) == side


def test_a_target_the_section_line_misses_is_left_out_and_flagged():
    alignment = straight(1000.0)
    short = straight(300.0, station_start=0.0)
    listed = builtin("heavy_rail_ballasted_double").text
    block = "other_track:\n  target: other_track\n  side: either\n  spacing: track_spacing\n"
    assert listed.count(block) == 1
    double = load(listed.replace(block, ""))
    region = whole(alignment, double, bindings={"other_track": "short"})
    design = CorridorDesign(alignment, (region,), targets={"short": short})
    x = section_at(design, 800.0)
    assert x.flags & FLAG_TARGET_MISSING
    assert not any(key.startswith("rails_2") for key in x.key)
    assert "rails.L.0" in x.key
    assert math.isnan(x.targets[0][1])


def test_parameters_at_a_station_are_the_regions_resolved_parameters():
    alignment = straight()
    section = builtin("heavy_rail_ballasted_single")
    design = CorridorDesign(
        alignment, (whole(alignment, section, parameter_overrides={"ballast_shoulder": "0.5 m"}),)
    )
    params = parameters_at(design, 100.0)
    assert params["ballast_shoulder"] == 0.5
    x = section_at(design, 100.0)
    assert abs(x.point("ballast_l.L.2")[0] - (1.3 + 0.5)) <= EXACT


# --- over the wire (Part B): section.list and section.assign ------------------------------------------------

LINE_ELEVATION = 200.0
LINE_PARAMS = {
    "name": "Line",
    "pis": [
        {"e": 0.0, "n": 0.0, "radius": None},
        {
            "e": 1500.0,
            "n": 0.0,
            "radius": 900.0,
            "entry": {"kind": "clothoid", "length": 80.0},
            "exit": {"kind": "clothoid", "length": 80.0},
        },
        {"e": 3000.0, "n": 400.0, "radius": None},
    ],
    "vpis": [{"station": 0.0, "height": LINE_ELEVATION}, {"station": 3000.0, "height": LINE_ELEVATION}],
}
"""A design with one curve and no cant on a level profile: a level section on flat ground has one area all
along it."""


def user_section(monkeypatch, tmp_path, text: str, file: str = "user.yaml") -> str:
    """Writes `text` into a per-user sections folder of this test's own and returns its SHA-256, computed
    here from the bytes, the reference `section.list` must give."""
    home = tmp_path / "home"
    monkeypatch.setenv(paths.HOME_ENV, str(home))
    folder = home / "config" / "sections"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / file).write_bytes(text.encode("utf-8"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def line_design(wire) -> tuple[str, float, float]:
    """A project with `LINE_PARAMS` as its one design: its id and its stations."""
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", LINE_PARAMS))["design_id"]
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    return design_id, info["station_start"], info["station_end"]


def _design_rows(wire) -> dict[str, list]:
    """The working copy's design and definition rows: what an assignment changes."""
    conn = sqlite3.connect(wire.project.working.path)
    try:
        return {
            table: sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
            for table in ("entity", "definition")
        }
    finally:
        conn.close()


async def test_section_list_gives_the_built_ins_the_users_own_and_a_bad_file_with_its_error(
    monkeypatch, tmp_path
):
    own = user_section(monkeypatch, tmp_path, PHASE_ONE)
    user_section(monkeypatch, tmp_path, PHASE_ONE.replace("1:1.5", "1:x"), "broken.yaml")
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    listed = (await wire.ok("section.list"))["sections"]
    builtins = {s["name"]: s for s in listed if s["source"] == "builtin"}
    assert set(builtins) == set(BUILT_IN)
    for name, info in builtins.items():
        data = PACKAGE.joinpath("catalogue", f"{name}.yaml").read_bytes()
        assert info["section_ref"] == hashlib.sha256(data).hexdigest()
        assert info["error"] is None
    assert builtins["heavy_rail_ballasted_double"]["roles"] == ["other_track"]
    users = {s["name"]: s for s in listed if s["source"] == "user"}
    assert users["phase_one"]["section_ref"] == own
    assert users["phase_one"]["parameters"] == ["formation_width", "formation_depth"]
    broken = users["broken.yaml"]
    assert broken["section_ref"] is None
    assert broken["error"].startswith("broken.yaml:")


async def test_section_assign_undoes_and_redoes_byte_for_byte_and_the_project_keeps_the_text(
    monkeypatch, tmp_path
):
    ref = user_section(monkeypatch, tmp_path, PHASE_ONE)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    before = _design_rows(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref, "parameter_overrides": {}}
    region["parameter_overrides"] = {"formation_width": "8 m"}
    reply = await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    assert reply["regions"][0]["section_ref"] == ref
    assigned = _design_rows(wire)
    assert assigned != before
    assert [row[0] for row in assigned["definition"]] == [ref]
    assert assigned["definition"][0][5] == PHASE_ONE  # the exact text, under its SHA-256
    entry = wire.project.design_entry(design_id)
    assert [r.overrides for r in entry.section_regions] == [(("formation_width", "8 m"),)]
    await wire.ok("history.undo")
    assert _design_rows(wire) == before
    assert wire.project.definitions == {}
    assert wire.project.design_entry(design_id).section_regions == ()
    await wire.ok("history.redo")
    assert _design_rows(wire) == assigned
    assert set(wire.project.definitions) == {ref}
    assert wire.project.design_entry(design_id).section_regions == entry.section_regions
    edit = {"kind": "move_pi", "index": 1, "e": 1500.0, "n": 5.0}
    span = (await wire.ok("design.edit", {"design_id": design_id, "edit": edit}))["span"]
    assert span["before_end"] == end and span["delta"] != 0.0  # the span runs to the end and changes it
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    (followed,) = wire.project.design_entry(design_id).section_regions
    assert followed.station_from == start  # before the span: stays
    assert followed.station_to == end + span["delta"] == info["station_end"]  # past it: moves by delta
    assert followed.overrides == (("formation_width", "8 m"),) and followed.section == ref
    await wire.ok("history.undo")
    assert wire.project.design_entry(design_id).section_regions == entry.section_regions
    await wire.ok("section.assign", {"design_id": design_id, "regions": []})
    cleared = _design_rows(wire)
    assert cleared["entity"] == before["entity"]  # a design without sections has its row from before T-179
    assert cleared["definition"] == assigned["definition"]  # the text stays, for the history and a reuse


async def test_a_csv_import_onto_a_reference_regenerates_its_derived_track_and_its_regions_follow(
    monkeypatch, tmp_path
):
    """Integration 6: `design.import_csv` onto a design runs the hooks of `design.edit` in one command: its
    derived track is regenerated and keeps its record, and its section regions follow the change of length. A
    derived track itself is refused, as `design.edit` refuses it."""
    ref = user_section(monkeypatch, tmp_path, PHASE_ONE)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    parallel = {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}}
    derived_id = (await wire.ok("design.add_parallel", parallel))["design_id"]
    regions_before = wire.project.design_entry(design_id).section_regions
    derived_before = wire.project.design_entry(derived_id)
    pis_path = tmp_path / "pis.csv"
    await wire.ok("design.export_csv", {"design_id": design_id, "pis_path": str(pis_path)})
    lines = pis_path.read_bytes().decode("utf-8").split("\n")
    header = next(i for i, line in enumerate(lines) if line and not line.startswith("#"))
    east = lines[header].split(",").index("e")
    last = max(i for i, line in enumerate(lines) if i > header and line and not line.startswith("#"))
    cells = lines[last].split(",")
    cells[east] = repr(float(cells[east]) * 1.05)  # the last PI moves 150 m along the line: a longer design
    lines[last] = ",".join(cells)
    pis_path.write_bytes("\n".join(lines).encode("utf-8"))
    revision = wire.project.revision
    reply = await wire.ok("design.import_csv", {"design_id": design_id, "pis_path": str(pis_path)})
    assert reply["created"] is False and wire.project.revision == revision + 1  # one command
    info = {a["alignment_id"]: a for a in (await wire.ok("project.get"))["alignments"]}[design_id]
    assert info["station_end"] > end + 100.0
    (followed,) = wire.project.design_entry(design_id).section_regions
    assert followed.station_from == start and followed.station_to == info["station_end"]
    assert followed.section == ref
    derived = wire.project.design_entry(derived_id)
    assert derived.derived == derived_before.derived  # still derived, with its rule
    assert derived.design != derived_before.design  # and regenerated in the same command
    await wire.ok("history.undo")
    assert wire.project.design_entry(design_id).section_regions == regions_before
    assert wire.project.design_entry(derived_id).design == derived_before.design
    message = await wire.refused("design.import_csv", {"design_id": derived_id, "pis_path": str(pis_path)})
    assert "detach it to edit it" in message


async def test_a_variant_copy_binds_its_regions_to_the_copies_of_their_designs(tmp_path):
    """Integration 7: a region bound to a design of the variant names that design's copy in a variant
    copied from it, so the copy sweeps against its own track; an imported alignment is not copied and keeps
    its id."""
    wire = Wire()
    design_id, start, end = await line_design(wire)
    parallel = {"reference_id": design_id, "side": 1, "rule": {"d": 4.0}}
    other = (await wire.ok("design.add_parallel", parallel))["design_id"]
    double = next(
        s["section_ref"]
        for s in (await wire.ok("section.list"))["sections"]
        if s["name"] == "heavy_rail_ballasted_double"
    )
    bindings = {"other_track": other}
    region = {"station_from": start, "station_to": end, "section_ref": double, "bindings": bindings}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    variant = (await wire.ok("variant.create", {"name": "B"}))["id"]
    await wire.ok("variant.activate", {"id": variant})
    copies = {entry.lineage: design for design, entry in wire.project.alignment_designs().items()}
    copy = copies[wire.project.design_entry(design_id).lineage]
    other_copy = copies[wire.project.design_entry(other).lineage]
    assert copy != design_id and other_copy != other
    (bound,) = wire.project.design_entry(copy).section_regions
    assert dict(bound.bindings) == {"other_track": other_copy}
    (original,) = wire.project.design_entry(design_id).section_regions
    assert dict(original.bindings) == {"other_track": other}
    kept = design_codec.remap_ids(
        wire.project.design[design_id].data, lambda identity: f"copy-of-{identity}", frozenset({"elsewhere"})
    )
    assert design_codec.regions_from_text(kept)[0].bindings == (("other_track", other),)


async def test_section_assign_refuses_a_region_that_cannot_be_swept_and_records_nothing(
    monkeypatch, tmp_path
):
    ref = user_section(monkeypatch, tmp_path, PHASE_ONE)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    double = next(
        s["section_ref"]
        for s in (await wire.ok("section.list"))["sections"]
        if s["name"] == "heavy_rail_ballasted_double"
    )
    rows, revision = _design_rows(wire), wire.project.revision
    whole_line = {"station_from": start, "station_to": end}
    refusals = [
        ({**whole_line, "section_ref": "0" * 64}, "E_NOT_FOUND", "no section has the SHA-256"),
        ({**whole_line, "section_ref": double}, "E_BAD_PARAMS", "needs the target 'other_track'"),
        (
            {**whole_line, "section_ref": double, "bindings": {"other_track": "nowhere"}},
            "E_BAD_PARAMS",
            "which is not an alignment here",
        ),
        ({"station_from": start, "station_to": end + 50.0, "section_ref": ref}, "E_BAD_PARAMS", "must lie"),
        (
            {**whole_line, "section_ref": ref, "parameter_overrides": {"formation_width": "8"}},
            "E_BAD_PARAMS",
            "formation_width",
        ),
    ]
    for region, code, words in refusals:
        message = await wire.refused("section.assign", {"design_id": design_id, "regions": [region]}, code)
        assert words in message, message
    overlapping = [
        {"station_from": start, "station_to": start + 600.0, "section_ref": ref},
        {"station_from": start + 500.0, "station_to": end, "section_ref": ref},
    ]
    message = await wire.refused("section.assign", {"design_id": design_id, "regions": overlapping})
    assert "overlaps" in message
    assert _design_rows(wire) == rows and wire.project.revision == revision
    assert wire.project.definitions == {}


async def test_assigned_sections_survive_a_save_and_an_open_and_stay_listed_when_the_file_is_gone(
    monkeypatch, tmp_path
):
    ref = user_section(monkeypatch, tmp_path, PHASE_ONE)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    regions = [
        {"station_from": start, "station_to": start + 1000.0, "section_ref": ref},
        {
            "station_from": start + 1000.0,
            "station_to": end,
            "section_ref": ref,
            "parameter_overrides": {"formation_width": "8 m"},
            "transition_m": 50.0,
        },
    ]
    assigned = (await wire.ok("section.assign", {"design_id": design_id, "regions": regions}))["regions"]
    path = tmp_path / "sections.coypub"
    await wire.ok("project.save", {"path": str(path)})
    (tmp_path / "home" / "config" / "sections" / "user.yaml").unlink()
    opened = Wire()
    await opened.ok("project.open", {"path": str(path)})
    assert opened.project.definitions[ref].text == PHASE_ONE
    entry = opened.project.design_entry(design_id)
    reread = [
        {
            "station_from": r.station_from,
            "station_to": r.station_to,
            "section_ref": r.section,
            "bindings": dict(r.bindings),
            "parameter_overrides": dict(r.overrides),
            "transition_m": r.transition_m,
            "daylight_surface": r.daylight_surface,
            "parameter_profiles": dict(r.profiles),
        }
        for r in entry.section_regions
    ]
    assert reread == assigned
    listed = [s for s in (await opened.ok("section.list"))["sections"] if s["section_ref"] == ref]
    assert [(s["name"], s["source"]) for s in listed] == [("phase_one", "project")]


async def test_a_definition_row_whose_text_is_not_its_sha256_or_a_region_naming_no_sha256_is_refused_on_open(
    monkeypatch, tmp_path
):
    ref = user_section(monkeypatch, tmp_path, PHASE_ONE)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    path = tmp_path / "sections.coypub"
    await wire.ok("project.save", {"path": str(path)})
    tampered = tmp_path / "tampered.coypub"
    tampered.write_bytes(path.read_bytes())
    conn = sqlite3.connect(tampered)
    try:
        conn.execute("UPDATE definition SET text = text || ' '")
        conn.commit()
    finally:
        conn.close()
    reply, _blobs, _events = await Wire().call("project.open", {"path": str(tampered)})
    assert reply.type == "err" and "does not match its SHA-256" in reply.error.message
    renamed = tmp_path / "renamed.coypub"
    renamed.write_bytes(path.read_bytes())
    conn = sqlite3.connect(renamed)
    try:
        (data,) = conn.execute("SELECT data FROM entity WHERE id = ?", (design_id,)).fetchone()
        conn.execute("UPDATE entity SET data = ? WHERE id = ?", (data.replace(ref, "not-a-sha"), design_id))
        conn.commit()
    finally:
        conn.close()
    reply, _blobs, _events = await Wire().call("project.open", {"path": str(renamed)})
    assert reply.type == "err" and "SHA-256 in lower-case hex" in reply.error.message


async def test_one_definition_table_holds_sections_items_and_rule_packs_through_undo_redo_and_a_reopen(
    monkeypatch, tmp_path
):
    """Integration 6: one `definition` table and one recorder group for it. A section (T-179), an item
    (T-191), a junction family (T-187, integration 7) and an imported model (T-192, integration 7) are the
    document's definitions: the command that adds one records its row, an undo takes it out of the table and
    the project, a redo puts it back, and a save and an open keep them all. A rule pack (T-189) is written
    once by its content outside the commands: an undo leaves its row, and the document never holds it."""
    from test_checks_live import _spacing_pack
    from test_junction_commands import LONG_TURNOUT
    from test_model_import_job import body as model_body
    from test_object_commands import LAMP

    ref = user_section(monkeypatch, tmp_path, PHASE_ONE)
    wire = Wire()
    design_id, start, end = await line_design(wire)
    region = {"station_from": start, "station_to": end, "section_ref": ref}
    await wire.ok("section.assign", {"design_id": design_id, "regions": [region]})
    item = (await wire.ok("catalogue.import", {"text": LAMP}))["sha256"]
    await wire.ok("rules.import", {"text": _spacing_pack()})
    family = (await wire.ok("junction.family_import", {"text": LONG_TURNOUT}))["sha256"]
    await wire.ok("model.import", model_body("box.gltf"))

    def kinds() -> dict[str, str]:
        return {row[0]: row[1] for row in _design_rows(wire)["definition"]}

    assert sorted(kinds().values()) == ["item", "junction", "model", "rules", "section"]
    model = next(sha for sha, kind in kinds().items() if kind == "model")
    assert set(wire.project.definitions) == {ref, item, family, model}
    pack = next(sha for sha, kind in kinds().items() if kind == "rules")
    await wire.ok("history.undo")  # model.import
    assert model not in kinds() and set(wire.project.definitions) == {ref, item, family}
    await wire.ok("history.undo")  # junction.family_import
    assert family not in kinds() and set(wire.project.definitions) == {ref, item}
    await wire.ok("history.undo")  # rules.import: the pack's row stays, unused
    assert pack in kinds()
    await wire.ok("history.undo")  # catalogue.import
    assert item not in kinds() and set(wire.project.definitions) == {ref}
    await wire.ok("history.undo")  # section.assign
    assert ref not in kinds() and wire.project.definitions == {}
    for _ in range(5):
        await wire.ok("history.redo")
    assert set(wire.project.definitions) == {ref, item, family, model}
    assert sorted(kinds().values()) == ["item", "junction", "model", "rules", "section"]
    path = tmp_path / "definitions.coypub"
    await wire.ok("project.save", {"path": str(path)})
    opened = Wire()
    await opened.ok("project.open", {"path": str(path)})
    assert set(opened.project.definitions) == {ref, item, family, model}
    assert opened.project.definitions[ref].text == PHASE_ONE and opened.project.definitions[item].text == LAMP
    assert opened.project.definitions[family].text == LONG_TURNOUT
    assert opened.project.definitions[model].text == wire.project.definitions[model].text
