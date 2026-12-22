"""T-266 contract 2 and criterion 3: an issue names the pack entry it compares against (`rule`) and carries
that entry's source (`source`, `typical`, `source_note`).

Each check family is run once on a pack whose `sources:` names the limit it breaks: the alignment checks (a
common limit and a band's), the earthworks and drainage checks, the junction spacing, the track spacing, the
gauge (the outline's `gauges.<name>`) and the clash tolerance (a typical value). The bundled Czech pack is run
on designs that break its cant, fill slope, formation width, drainage, track spacing and gauge. An issue of no
pack limit has no rule, and an entry the pack does not cite leaves the source empty.
"""

from __future__ import annotations

from importlib import resources

import pytest

from coypu_design.alignment.alignment_design import CurveCant
from coypu_design.checks import JunctionExtent, StaticView, run
from coypu_design.checks.clash import CHECK as CLASH
from coypu_design.checks.clearance import CHECK as GAUGE
from coypu_design.rules import load_pack
from coypu_design.rules.pack import band_key
from coypu_design.sources import Source
from fixtures.synthetic.check_objects import curve, of, straight, upright, view
from test_checks_alignment import PACK as ALIGNMENT_PACK
from test_checks_alignment import _design, _pis
from test_checks_alignment import _run as alignment_run
from test_checks_earthworks import BASE, alignment, built, ground, section_with, view_of
from test_checks_junctions import PACK as JUNCTION_PACK
from test_checks_junctions import pack_with
from test_checks_spacing import _pack as spacing_pack
from test_checks_spacing import _straight

CZ_RULES = resources.files("coypu_design").joinpath("packs/cz_rail/rules/cz_heavy_rail.yaml")
CZ_TEXT = CZ_RULES.read_bytes().decode("utf-8")
CZ = load_pack(CZ_TEXT, source="cz_heavy_rail.yaml")


def _with_sources(text: str, block: str) -> str:
    return text.rstrip("\n") + "\nsources:\n" + block


def _example_text() -> str:
    folder = resources.files("coypu_design.rules").joinpath("catalogue")
    return folder.joinpath("example_heavy_rail.yaml").read_bytes().decode("utf-8")


def _only(issues, check: str):
    found = [issue for issue in issues if issue.check == check]
    assert len(found) == 1, found
    return found[0]


def _expect(issue, rule: str, source: Source | None) -> None:
    assert issue.rule == rule
    if source is None:
        assert (issue.source, issue.typical, issue.source_note) == ("", False, "")
    else:
        assert (issue.source, issue.typical, issue.source_note) == (source.ref, source.typical, source.note)


# --- the alignment family -----------------------------------------------------------------------------------


def test_a_common_limit_the_pack_cites_gives_its_rule_and_source():
    text = _with_sources(ALIGNMENT_PACK, '  cant.max: {ref: "Rule book A, art. 1", note: "the maximum"}\n')
    design = _design(cant=(CurveCant(1, 160.0), CurveCant(2, 100.0)))
    issue = _only(alignment_run(design, text).issues, "cant.max")
    _expect(issue, "cant.max", Source("Rule book A, art. 1", False, "the maximum"))


def test_a_band_limit_is_keyed_by_its_band_and_takes_the_bands_source():
    """R 700 m picks the 160 km/h band (test_checks_alignment): the key is `bands.160.radius.min`. Mutant: the
    common key (`radius.min`) finds no entry and the source stays empty."""
    text = _with_sources(ALIGNMENT_PACK, '  bands.160.radius.min: "Rule book B, table 2"\n')
    issue = _only(alignment_run(_design(pis=_pis(r1=700.0)), text).issues, "radius.min")
    _expect(issue, band_key(160.0, "radius.min"), Source("Rule book B, table 2"))
    assert issue.rule == "bands.160.radius.min"


def test_a_limit_the_pack_does_not_cite_has_its_rule_and_no_source():
    design = _design(cant=(CurveCant(1, 160.0), CurveCant(2, 100.0)))
    issue = _only(alignment_run(design).issues, "cant.max")
    _expect(issue, "cant.max", None)


def test_the_bundled_pack_gives_a_cant_issue_its_cited_source():
    design = _design(cant=(CurveCant(1, 160.0), CurveCant(2, 100.0)))
    issue = _only(alignment_run(design, CZ_TEXT).issues, "cant.max")
    _expect(issue, "cant.max", CZ.sources["cant.max"])
    assert issue.source and not issue.typical


# --- the earthworks family ----------------------------------------------------------------------------------


def test_the_earthworks_and_drainage_issues_carry_the_sources_of_their_limits():
    block = (
        '  fill_slope.max: "Sheet F, art. 4"\n'
        '  formation.min_width: {ref: "Sheet W", typical: true, note: "rounded"}\n'
        '  drainage.flat_length.max: "Sheet D, art. 14"\n'
    )
    limits = {
        **BASE,
        "fill_slope.max": "1:2",
        "formation.min_width": "7 m",
        "drainage.flat_length.max": "100 m",
    }
    pack = load_pack(_with_sources(_pack_text(limits), block))
    ev = alignment()
    fill = run(view_of(ev, built(ev, section_with("1:1.5"), ground(190.0))), pack)
    _expect(_only(fill.issues, "earthworks.fill_slope"), "fill_slope.max", Source("Sheet F, art. 4"))
    formation = _only(fill.issues, "earthworks.formation")
    _expect(formation, "formation.min_width", Source("Sheet W", True, "rounded"))
    cut = run(view_of(ev, built(ev, section_with("1:1.5"), ground(205.0))), pack)
    drainage = [issue for issue in cut.issues if issue.check == "drainage.gradient"]
    assert drainage
    for issue in drainage:
        _expect(issue, "drainage.flat_length.max", Source("Sheet D, art. 14"))


def test_the_bundled_pack_gives_the_earthworks_issues_their_cited_sources():
    """A 6 m wide formation in a fill at 1:1 (steeper than 1:1.25, narrower than 6.2 m), and the same flat
    formation in a cut, flat over more than 0 m."""
    ev = alignment()
    fill = run(view_of(ev, built(ev, section_with("1:1"), ground(190.0))), CZ)
    for check, rule in (
        ("earthworks.fill_slope", "fill_slope.max"),
        ("earthworks.formation", "formation.min_width"),
    ):
        _expect(_only(fill.issues, check), rule, CZ.sources[rule])
    cut = run(view_of(ev, built(ev, section_with("1:1.5"), ground(205.0))), CZ)
    drainage = [issue for issue in cut.issues if issue.check == "drainage.gradient"]
    assert drainage
    for issue in drainage:
        _expect(issue, "drainage.flat_length.max", CZ.sources["drainage.flat_length.max"])


def _pack_text(limits: dict[str, str]) -> str:
    lines = "".join(f"  {name}: {value}\n" for name, value in limits.items())
    return (
        "schema: coypu/rules/1\nname: earthworks test\nmodes: [heavy_rail]\ncommon:\n"
        + lines
        + "bands:\n  - v_max_kmh: 160\n    limits:\n      radius.min: 300 m\n"
    )


# --- the junction spacing, the track spacing --------------------------------------------------------------


def test_a_junction_spacing_issue_carries_the_source_of_its_limit():
    pack = load_pack(_with_sources(JUNCTION_PACK, '  junction_spacing.min: "Rule book J, art. 9"\n'))
    ev = straight("d", 2000.0)
    extents = (JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "d", 190.0, 260.0))
    result = run(StaticView({"d": ev}, junction_extents=extents), pack)
    _expect(_only(result.issues, "junction.spacing"), "junction_spacing.min", Source("Rule book J, art. 9"))


def test_a_track_spacing_issue_carries_the_source_of_its_limit():
    pack = load_pack(_with_sources(spacing_pack("4 m"), '  track_spacing.min: "Rule book S, art. 2"\n'))
    a = _straight("a", (0.0, 0.0), (1000.0, 0.0))
    b = _straight("b", (200.0, 3.0), (700.0, 3.0))
    issue = _only(run(StaticView({"a": a, "b": b}), pack).issues, "track_spacing.min")
    _expect(issue, "track_spacing.min", Source("Rule book S, art. 2"))


def test_the_bundled_pack_gives_a_track_spacing_issue_its_cited_source():
    a = _straight("a", (0.0, 0.0), (1000.0, 0.0))
    b = _straight("b", (200.0, 3.0), (700.0, 3.0))
    issue = _only(run(StaticView({"a": a, "b": b}), CZ).issues, "track_spacing.min")
    _expect(issue, "track_spacing.min", CZ.sources["track_spacing.min"])
    assert issue.source and not issue.typical


# --- the gauge and the clash --------------------------------------------------------------------------------


def test_a_gauge_issue_names_its_outline_and_carries_the_outlines_source():
    block = '  gauges.example_outline: {ref: "Annex A", note: "read off the dimensioned drawing"}\n'
    pack = load_pack(_with_sources(_example_text(), block))
    ev = straight()
    issue = _only(run(view({"d": ev}, [upright("m1", ev.alignment, 500.0, 1.5)]), pack).issues, GAUGE)
    _expect(issue, "gauges.example_outline", Source("Annex A", False, "read off the dimensioned drawing"))


def test_the_bundled_pack_gives_a_mast_inside_its_recording_envelope_the_annexs_source():
    """A mast face 2.0 m from the axis lies inside EP 2,2 (2.20 m wide from 0.30 m up)."""
    ev = straight()
    issue = _only(of(run(view({"d": ev}, [upright("m1", ev.alignment, 500.0, 2.0)]), CZ), GAUGE), GAUGE)
    _expect(issue, "gauges.ep_2_2_45", CZ.sources["gauges.ep_2_2_45"])
    assert "read off the dimensioned drawing" in issue.source


def test_a_clash_issue_carries_the_typical_flag_of_its_tolerance():
    block = '  clash.tolerance: {typical: true, note: "an app setting"}\n'
    pack = load_pack(_with_sources(_example_text(), block))
    ev = straight()
    a = upright("mast-a", ev.alignment, 500.0, 3.0)
    b = upright("mast-b", ev.alignment, 500.2, 3.0)
    issue = _only(run(view({"d": ev}, [a, b]), pack).issues, CLASH)
    _expect(issue, "clash.tolerance", Source("", True, "an app setting"))


@pytest.mark.parametrize("check", ["junction.in_transition"])
def test_an_issue_of_no_pack_limit_has_no_rule(check):
    ev = curve()
    extents = (JunctionExtent("j1", "d", 0.0, ev.alignment.station_end),)
    result = run(StaticView({"d": ev}, junction_extents=extents), pack_with())
    found = [issue for issue in result.issues if issue.check == check]
    assert found and all(issue.rule == "" and issue.source == "" for issue in found)
