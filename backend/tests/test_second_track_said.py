"""A second track that is missing, or lies elsewhere than its section declares, is said where the user works
(T-317, second repair): at the assignment, at the build, in the section's view, beside the quantities and in
the check run. A section whose text names no other track is said too: its volumes are the wrong ones."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coypu_design.checks.earthworks import DOUBLE_TRACK_CHECK, TARGET_MISSING_CHECK
from coypu_design.quantities.junction_ranges import taken_of
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.second_track import MISSING, SPACING, assigned_facts, facts_of
from coypu_design.sections.sweep import sweep
from test_double_track_volumes import BEDS, laid, partial, tracks
from test_missing_corridor_said import HEIGHT, activate_rules, session  # noqa: F401  the fixture
from test_quantities_counted_once import flat, pack_section, values_of, view_of
from test_reopened_projects import LENGTH_M, NORTH, WEST
from test_sections import load

CZECH = "cz_hr_double_60e2_b91s1"
BLOCK = "other_track:\n  target: other_track\n  side: either\n  spacing: track_spacing\n"


def before_t317(name: str = CZECH):
    """The Czech double as it was: its other track is bound, but the text does not name it."""
    text = pack_section(name).text
    assert text.count(BLOCK) == 1
    return load(text.replace(BLOCK, ""))


def with_section(design: CorridorDesign, section) -> CorridorDesign:
    (region,) = design.regions
    return replace(design, regions=(replace(region, section=section),))


@pytest.mark.parametrize("name", BEDS)
@pytest.mark.parametrize("side", [1, -1])
def test_the_real_and_the_declared_spacing_are_said_with_both_numbers(name, side):
    design = laid(name, *tracks(side, 4.75, 0.0, 1), -3.0)
    for facts in (assigned_facts(design), facts_of(sweep(design, spacing_m=50.0).sections)):
        (fact,) = facts
        assert (fact.kind, fact.follows, fact.s_from, fact.s_to) == (SPACING, True, 0.0, 1600.0)
        assert fact.declared == 4.0 and fact.real == pytest.approx(4.75, abs=1e-6)
    right = laid(name, *tracks(side, 4.0, 0.0, 1), -3.0)
    assert assigned_facts(right) == () == facts_of(sweep(right, spacing_m=50.0).sections)


def test_a_section_that_does_not_follow_the_track_is_said_by_the_facts_too():
    """The other track on the right of a text that draws it on the left is 8 m away from there."""
    design = with_section(laid(CZECH, *tracks(-1, 4.0, 0.0, 1), -3.0), before_t317())
    (fact,) = facts_of(sweep(design, spacing_m=50.0).sections)
    assert (fact.kind, fact.follows, fact.declared) == (SPACING, False, 4.0)
    assert fact.real == pytest.approx(-4.0, abs=1e-6)
    assert assigned_facts(design) == (fact,)


@pytest.mark.parametrize(
    ("part", "spans"),
    [
        ("start", [(500.0, 1600.0)]),
        ("middle", [(0.0, 400.0), (800.0, 1600.0)]),
        ("end", [(0.0, 1100.0)]),
    ],
)
def test_the_missing_stretch_is_said_from_end_to_end(part, spans):
    design = partial(CZECH, 1, part, -3.0)
    for facts in (assigned_facts(design), facts_of(sweep(design, uniform=False).sections)):
        assert [fact.kind for fact in facts] == [MISSING] * len(spans)
        assert [(f.s_from, f.s_to) for f in facts] == [pytest.approx(span, abs=1e-6) for span in spans]


def test_the_quantities_of_a_section_that_leaves_the_track_out_do_not_fail():
    """The slots were taken from the first section of the region, which holds other points than the rest: a
    run raised a keyed refusal or an IndexError. What is laid is measured."""
    for part in ("start", "middle", "end"):
        design = with_section(partial(CZECH, 1, part, -3.0), before_t317())
        held = values_of(view_of(("t", design, ()), ("o", replace(design, regions=()), ())), "t")
        lo, hi = {"start": (0.0, 500.0), "middle": (400.0, 800.0), "end": (1100.0, 1600.0)}[part]
        share = held["layer.ballast_2.volume"] / held["layer.ballast.volume"]
        assert share == pytest.approx((hi - lo) / 1600.0, rel=1e-5)
        assert held["section.rail_length"] == pytest.approx(4.0 * (hi - lo) + 2.0 * (1600.0 - hi + lo))


def test_a_junction_beside_the_missing_track_takes_the_other_half_of_the_bed_too():
    """Where one track is laid, the section's two ballast areas are the halves of its one bed."""
    design = partial(CZECH, 1, "end", -3.0)
    (region,) = design.regions
    members = sweep(design, spacing_m=50.0).sections
    taken = taken_of(region, members, {"": ((200.0, 233.0), (1300.0, 1333.0))})
    first, second = region.section.areas[:2]
    assert (first.code, second.code) == ("ballast", "ballast_2")
    assert taken.of_area(region.section, first) == ((200.0, 233.0), (1300.0, 1333.0))
    assert taken.of_area(region.section, second) == ((200.0, 233.0),)


def test_a_transition_between_two_double_sections_follows_the_real_spacing_from_its_start():
    """The section blended from was resolved with its declared spacing, so the beds stood apart there."""
    alignment, other = tracks(1, 4.75, 0.0, 1)
    section = pack_section(CZECH)
    regions = (
        SectionRegion(0.0, 800.0, section, {"other_track": "o"}),
        SectionRegion(800.0, 1600.0, section, {"other_track": "o"}, {"sub_ballast": "0.4 m"}, 100.0),
    )
    design = CorridorDesign(alignment, regions, targets={"o": other}, heights=flat(197.0))
    for section_ in sweep(design, stations=np.array([801.0, 850.0, 899.0])).sections:
        ends = [section_.point("ballast_in.L.1")[0], section_.point("ballast_in_2.R.1")[0]]
        assert ends == [pytest.approx(2.375, abs=1e-6)] * 2


# --- over the wire ------------------------------------------------------------------------------------------


def two_tracks(session, spacing: float, end: float = LENGTH_M) -> tuple[str, list]:  # noqa: F811
    ids = []
    for name, north, to in (("Main", 0.0, LENGTH_M), ("Second", spacing, end)):
        pis = [{"e": WEST, "n": NORTH + north}, {"e": WEST + to, "n": NORTH + north}]
        vpis = [{"station": s, "height": HEIGHT + 2.0} for s in (0.0, to)]
        params = {"name": name, "mode": "heavy_rail", "pis": pis, "vpis": vpis}
        ids.append(session.call("design.create", params)["design_id"])
    listed = session.call("section.list", {})["sections"]
    ref = next(row["section_ref"] for row in listed if row["name"] == "heavy_rail_ballasted_double")
    region = {"station_from": 0.0, "station_to": LENGTH_M, "section_ref": ref}
    region["bindings"] = {"other_track": ids[1]}
    return ids[0], [region]


def said(notes: list) -> list[tuple]:
    return [(n["key"], n["args"].get("declared"), n["args"].get("real")) for n in notes]


def test_another_spacing_is_said_at_every_place(session):  # noqa: F811
    main, regions = two_tracks(session, -4.75)
    want = [("section.spacing_differs", 4.0, pytest.approx(4.75, abs=1e-6))]
    assigned = session.call("section.assign", {"design_id": main, "regions": regions})
    assert said(assigned["notes"]) == want
    assert "4.750 m away and the section declares 4.000 m" in assigned["notes"][0]["message"]
    built = session.call("corridor.build", {"design_id": main})
    assert said(built["notes"]) == want
    assert said(session.call("corridor.section", {"design_id": main, "station": 100.0})["notes"]) == want
    session.call("quantities.compute", {})
    beside = session.call("quantities.get", {})["notes"]
    assert said(beside) == want and beside[0]["entity_id"] == main
    activate_rules(session)
    session.call("checks.run", {})
    issues = session.call("checks.issues", {})["issues"]
    (issue,) = [row for row in issues if row["check"] == DOUBLE_TRACK_CHECK]
    assert issue["value"] == pytest.approx(0.75, abs=1e-6)
    regions[0]["parameter_overrides"] = {"track_spacing": "4.75 m"}
    assert session.call("section.assign", {"design_id": main, "regions": regions})["notes"] == []


def test_a_second_track_that_ends_is_said_at_every_place(session):  # noqa: F811
    main, regions = two_tracks(session, 4.0, end=250.0)
    assigned = session.call("section.assign", {"design_id": main, "regions": regions})
    built = session.call("corridor.build", {"design_id": main})
    session.call("quantities.compute", {})
    beside = session.call("quantities.get", {})["notes"]
    for notes in (assigned["notes"], built["notes"], beside):
        (note,) = notes
        assert note["key"] == "section.second_track_missing"
        assert note["args"]["station_from"] == pytest.approx(250.0, abs=1e-6)
        assert note["args"]["station_to"] == LENGTH_M
    activate_rules(session)
    session.call("checks.run", {})
    issues = session.call("checks.issues", {})["issues"]
    (issue,) = [row for row in issues if row["check"] == TARGET_MISSING_CHECK]
    assert (issue["s_from"], issue["s_to"]) == (pytest.approx(250.0, abs=1e-6), LENGTH_M)
    assert issue["args"]["target"] == "other_track"
