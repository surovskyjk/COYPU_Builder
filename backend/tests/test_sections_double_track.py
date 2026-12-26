"""T-261 contract item 6 and criterion 5: a double-track section that names its other track.

The synthetic pack's `pack_double_right` writes its bed between the tracks on the left and names its other
track on the right, so the sweep mirrors it; its spacing parameter takes the bound track's real offset at each
station. A declared spacing that differs from the real one by more than 5 mm gives the warning
`earthworks.double_track` with the station range; a design bound only as another's other track is reported by
the earthworks and drainage checks under the design that owns the regions."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.checks import StaticView, run
from coypu_design.checks.earthworks import CORRIDOR_NOT_BUILT, DOUBLE_TRACK_CHECK, SPACING_TOLERANCE_M
from coypu_design.checks.issues import NotChecked
from coypu_design.earthworks import station_grid
from coypu_design.rules import load_pack
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_design.sections.targets import PolylineLine
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from test_checks_earthworks import BASE, ground, pack_of
from test_sections import load, whole

SECTION = (Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic" / "sections").joinpath(
    "pack_double_right.yaml"
)
TEXT = SECTION.read_bytes().decode("utf-8")
LENGTH = 600.0


def _evaluation(design_id: str, north: float, north_end: float | None = None):
    design = AlignmentDesign(
        id=design_id,
        name=design_id,
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, north, None), PI(LENGTH, north if north_end is None else north_end, None)),
        vpis=(VPI(0.0, 200.0), VPI(LENGTH, 200.0)),
    )
    return evaluate_full(design)


def _corridor(
    other_north: float, text: str = TEXT, other_end: float | None = None, declared: str | None = None
):
    main = _evaluation("d", 0.0)
    other = _evaluation("t", other_north, other_end)
    overrides = {} if declared is None else {"track_spacing": declared}
    region = whole(main.alignment, load(text), bindings={"other_track": "t"}, parameter_overrides=overrides)
    design = CorridorDesign(main.alignment, (region,), targets={"t": other.alignment}, heights=ground(199.0))
    stations = station_grid(0.0, LENGTH, 10.0)
    return main, other, sweep(design, stations=stations)


def _point(section, code: str) -> np.ndarray:
    return np.array([section.offset[i] for i, c in enumerate(section.code) if c == code])


def test_the_section_names_its_other_track_on_the_right_and_loads():
    section = load(TEXT)
    assert section.other_track is not None
    assert (section.other_track.target, section.other_track.side, section.other_track.spacing) == (
        "other_track",
        "right",
        "track_spacing",
    )
    assert section.other_track.sign == -1


def test_the_one_sided_components_are_mirrored_to_the_right_with_the_real_spacing():
    """Criterion 5: the other track 4 m to the right; the bed between the tracks, written on the left, lies
    on the right and reaches half the real spacing; the outer bed lies on the left."""
    _main, _other, corridor = _corridor(-4.0)
    for section in corridor.sections:
        middle = _point(section, "bed_middle")
        edge = _point(section, "bed_edge")
        assert middle.shape == (1,) and abs(middle[0] + 2.0) <= 1e-6
        assert edge.shape == (1,) and abs(edge[0] - 3.0) <= 1e-6
        role, sign, declared, real = section.other_track
        assert (role, sign, declared) == ("other_track", -1, 4.0)
        assert abs(real + 4.0) <= 1e-9
        assert abs(section.parameters["track_spacing"] - 4.0) <= 1e-6


def test_the_spacing_follows_the_bound_tracks_real_offset_at_each_station():
    """The other track diverges from 4 m to 6 m; at each station the bed between reaches half the real
    spacing."""
    _main, _other, corridor = _corridor(-4.0, other_end=-6.0)
    for section in corridor.sections:
        real = -section.other_track[3]
        assert abs(_point(section, "bed_middle")[0] + real / 2.0) <= 1e-5
    reals = [-section.other_track[3] for section in corridor.sections]
    assert reals[0] == pytest.approx(4.0, abs=1e-6) and reals[-1] == pytest.approx(6.0, abs=1e-6)


def _checked(main, corridor, pack=None):
    view = StaticView({"d": main}, corridors={"d": corridor})
    return run(view, pack or pack_of(BASE))


def test_a_spacing_that_matches_gives_no_warning():
    main, _other, corridor = _corridor(-4.0)
    result = _checked(main, corridor)
    assert [issue for issue in result.issues if issue.check == DOUBLE_TRACK_CHECK] == []


def test_a_spacing_10_mm_off_gives_one_warning_with_the_station_range():
    """Criterion 5: the other track 4.01 m to the right of a section that declares 4 m: one warning over the
    whole range, valued at the 10 mm difference."""
    main, _other, corridor = _corridor(-4.01)
    (issue,) = [issue for issue in _checked(main, corridor).issues if issue.check == DOUBLE_TRACK_CHECK]
    assert issue.severity == "warning"
    assert (issue.s_from, issue.s_to) == (0.0, LENGTH)
    assert issue.value == pytest.approx(0.01, abs=1e-6)
    assert issue.limit == SPACING_TOLERANCE_M and issue.unit == "m"
    assert issue.objects == ("d",)
    assert issue.args["declared"] == 4.0


def test_a_spacing_4_mm_off_is_within_the_tolerance():
    main, _other, corridor = _corridor(-4.004)
    assert [issue for issue in _checked(main, corridor).issues if issue.check == DOUBLE_TRACK_CHECK] == []


def test_the_warning_covers_only_the_stations_off_by_more_than_5_mm():
    """The other track runs from 4 m to 4.02 m: the spacing differs by more than 5 mm only past 150 m."""
    main, _other, corridor = _corridor(-4.0, other_end=-4.02)
    (issue,) = [issue for issue in _checked(main, corridor).issues if issue.check == DOUBLE_TRACK_CHECK]
    assert issue.s_from == pytest.approx(160.0) and issue.s_to == LENGTH
    assert issue.value == pytest.approx(0.02, abs=1e-6)


def test_a_region_that_declares_another_spacing_is_warned_about():
    main, _other, corridor = _corridor(-4.0, declared="4.5 m")
    (issue,) = [issue for issue in _checked(main, corridor).issues if issue.check == DOUBLE_TRACK_CHECK]
    assert issue.value == pytest.approx(0.5, abs=1e-6) and issue.args["declared"] == 4.5


def test_the_other_track_on_the_wrong_side_is_warned_about():
    main, _other, corridor = _corridor(4.0)
    (issue,) = [issue for issue in _checked(main, corridor).issues if issue.check == DOUBLE_TRACK_CHECK]
    assert issue.value == pytest.approx(8.0, abs=1e-6)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("  target: other_track\n  side: right", "  target: nothing\n  side: right"),
        ("  spacing: track_spacing", "  spacing: no_such"),
        ("  spacing: track_spacing", "  spacing: bed_depth_ratio"),
        ("  side: right", "  side: both"),
    ],
)
def test_an_other_track_that_names_no_target_or_parameter_is_refused(old, new):
    text = TEXT.replace(old, new)
    if "bed_depth_ratio" in new:
        text = text.replace("  outer_half: 3 m\n", "  outer_half: 3 m\n  bed_depth_ratio: 2\n")
    with pytest.raises(DefinitionError):
        load(text)


def test_a_section_without_an_other_track_keeps_its_sides():
    text = TEXT.split("other_track:\n", 1)[0] + "components:" + TEXT.split("\ncomponents:", 1)[1]
    section = load(text)
    assert section.other_track is None
    assert section.sides(section.component("bed_between"), 1) == (1,)


# --- bound designs in the checks ----------------------------------------------------------------------------


def test_a_design_bound_as_another_designs_other_track_is_reported_under_its_owner():
    """Criterion 5: `t` has no regions of its own and `d` binds it; with no build of `d`, every earthworks
    and drainage check is not checked naming `d`, never `t`; with `d` built, `t` gives no entry."""
    main = _evaluation("d", 0.0)
    other = _evaluation("t", -4.0)
    pack = load_pack(
        "schema: coypu/rules/1\nname: t\nmodes: [heavy_rail]\ncommon:\n"
        + "".join(f"  {name}: {value}\n" for name, value in BASE.items())
        + "bands:\n  - v_max_kmh: 160\n    limits:\n      radius.min: 300 m\n"
    )
    unbuilt = StaticView({"d": main, "t": other}, owners={"t": "d"})
    result = run(unbuilt, pack)
    entries = [entry for entry in result.not_checked if entry.limit == CORRIDOR_NOT_BUILT]
    assert entries and all(entry.objects == ("d",) for entry in entries)
    checks = {entry.check for entry in entries}
    assert {"earthworks.cut_slope", "drainage.gradient"} <= checks
    assert len(entries) == len(checks)  # one entry per check: the bound design adds none of its own
    _main, _other, corridor = _corridor(-4.0)
    built = StaticView({"d": main, "t": other}, corridors={"d": corridor}, owners={"t": "d"})
    after = run(built, pack)
    assert [entry for entry in after.not_checked if entry.limit == CORRIDOR_NOT_BUILT] == []
    assert (
        NotChecked("earthworks.cut_slope", CORRIDOR_NOT_BUILT, "corridor_not_built", ("t",))
        not in after.not_checked
    )


def test_a_point_target_of_a_mirrored_component_turns_with_it():
    """T-260's targets on a mirrored section (integration with T-261): the outer bed, written on the right
    with its edge aiming at a line on the right, lies on the left, and so does the line its edge follows."""
    old = "      - code: bed_edge\n        dx: outer_half\n        dy: -bed_depth\n"
    assert old in TEXT
    text = TEXT.replace(old, old + "        target_offset: {to: edge, side: right, min: 1 m, max: 20 m}\n")
    main = _evaluation("d", 0.0)
    other = _evaluation("t", -4.0)
    region = whole(main.alignment, load(text), bindings={"other_track": "t"})
    edge = PolylineLine((np.array([[-10.0, 7.0, np.nan], [LENGTH + 10.0, 7.0, np.nan]]),))
    design = CorridorDesign(
        main.alignment, (region,), targets={"t": other.alignment}, lines={"edge": edge}, heights=ground(199.0)
    )
    corridor = sweep(design, stations=station_grid(0.0, LENGTH, 100.0))
    for section in corridor.sections:
        found = _point(section, "bed_edge")
        assert found.shape == (1,) and abs(found[0] - 7.0) <= 1e-6
