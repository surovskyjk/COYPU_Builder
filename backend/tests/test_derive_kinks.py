"""T-256: heading kinks found and named, and deriving within a chosen tolerance (ADR 0015 §7, F325 to F327).

The domain side: the kinks the derivation, the LandXML reader and the check `alignment.heading_kink` find, the
refusal `design.derive_kinks` that comes before the PI solve, the tolerance a derivation records and its note,
and the project setting `import.kink_deg`. Every alignment is synthetic (`fixtures.synthetic.kinks`).
"""

from __future__ import annotations

import math

import pytest

from coypu_design.alignment.derive import (
    DEFAULT_KINK_DEG,
    KINKS_LISTED,
    Kink,
    derive,
    heading_kinks,
    kink_warning,
)
from coypu_design.checks import run
from coypu_design.checks.alignment import KINK
from coypu_design.checks.registry import StaticView
from coypu_document import settings as project_settings
from coypu_io_landxml import read_landxml, to_alignment, write_landxml
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.messages import MessageError
from fixtures.synthetic import kinks as synthetic

KROVAK = ProjectCRS("EPSG:5514")
ANGLE_TOL_DEG = 1e-9


def _tolerances(tol_m: float) -> dict[str, float]:
    """The four tolerances the Derive dialog sends for a position tolerance (contract 2)."""
    factor = tol_m / 1e-3
    return {
        "pos_tol": tol_m,
        "sta_tol": tol_m,
        "sta_rel": min(1e-7 * factor, 0.01),
        "h_tol": min(1e-4 * factor, 0.05),
    }


def _read_back(alignment: Alignment, kink_deg: float | None = None):
    """`alignment` written to LandXML and imported again, with its conversion report."""
    (raw,) = read_landxml(write_landxml([alignment], KROVAK))
    return to_alignment(raw, KROVAK, kink_deg=kink_deg)


def _stations(kinks: tuple[Kink, ...]) -> list[float]:
    return [kink.station_m for kink in kinks]


# --- acceptance 1: two kinks named by the import, the check and the derivation ----------------------------


def test_two_kinks_of_half_a_degree_and_two_hundredths_are_found_at_their_joints():
    aln = synthetic.two_kinks()
    kinks = heading_kinks(aln.horizontal)
    assert [kink.index for kink in kinks] == [synthetic.FIRST_EXIT_JOINT, synthetic.SECOND_EXIT_JOINT]
    assert [kink.angle_deg for kink in kinks] == pytest.approx([0.5, 0.02], abs=ANGLE_TOL_DEG)
    joints = aln.horizontal.stations
    assert _stations(kinks) == pytest.approx(
        [joints[synthetic.FIRST_EXIT_JOINT], joints[synthetic.SECOND_EXIT_JOINT]], abs=1e-9
    )


def test_the_import_gives_one_keyed_warning_listing_both_stations_and_angles():
    conversion = _read_back(synthetic.two_kinks())
    kinks = conversion.report.kinks
    (warning,) = [text for text in conversion.report.warnings if "kink" in text]
    keyed = conversion.report.keyed[warning]
    assert keyed.key == "alignment.heading_kink"
    assert keyed.message_args["count"] == 2
    assert keyed.message_args["threshold_deg"] == DEFAULT_KINK_DEG
    for kink, angle in zip(kinks, ("0.500°", "0.020°"), strict=True):
        assert f"{kink.station_m:.3f} m ({angle})" in warning
    assert warning.startswith("the alignment has 2 heading kink(s) above 0.01°")


def test_the_check_lists_every_kink_of_an_imported_alignment_as_a_warning():
    aln = synthetic.two_kinks()
    result = run(StaticView({}, imports={"imported": aln}), None)
    issues = [issue for issue in result.issues if issue.check == KINK]
    assert [issue.s_from for issue in issues] == pytest.approx(_stations(heading_kinks(aln.horizontal)))
    assert [issue.value for issue in issues] == pytest.approx([0.5, 0.02], abs=ANGLE_TOL_DEG)
    for issue in issues:
        assert issue.severity == "warning"
        assert issue.objects == ("imported",)
        assert issue.args["design"] == "imported"
        assert issue.limit == DEFAULT_KINK_DEG
        assert issue.key == "check.alignment.heading_kink"
    assert len({issue.id for issue in issues}) == 2


def test_the_check_reads_the_views_threshold_and_runs_only_in_a_full_run():
    aln = synthetic.two_kinks()
    loose = run(StaticView({}, imports={"imported": aln}, kink_deg=0.1), None)
    assert [issue.value for issue in loose.issues if issue.check == KINK] == pytest.approx([0.5])
    live = run(StaticView({}, imports={"imported": aln}), None, span=(("imported", 0.0, 3000.0),))
    assert [issue for issue in live.issues if issue.check == KINK] == []


def test_derive_refuses_the_kinks_with_their_key_naming_the_first_and_the_count():
    aln = synthetic.two_kinks()
    result = derive(aln)
    assert result.design is None
    assert result.refusal is not None and result.refusal.key == "design.derive_kinks"
    first = heading_kinks(aln.horizontal)[0]
    args = result.refusal.message_args
    assert args["count"] == 2
    assert args["station"] == pytest.approx(first.station_m, abs=1e-9)
    assert args["angle_deg"] == pytest.approx(0.5, abs=ANGLE_TOL_DEG)
    assert result.unrepresented == [result.refusal.message]
    assert f"0.500° at {first.station_m:.3f} m" in result.refusal.message
    assert result.kinks == heading_kinks(aln.horizontal)


def test_without_the_kink_rule_the_same_file_is_refused_for_a_deviation_elsewhere():
    """F326's report: the kink was refused as a position deviation of a curve, never named."""
    result = derive(synthetic.two_kinks(), kink_deg=5.0)
    assert result.design is None and result.refusal is None
    assert result.max_deviation.position_m > 0.1
    assert not any("kink" in text for text in result.unrepresented)


# --- acceptance 2: no kink, no change ----------------------------------------------------------------------


def test_the_same_alignment_without_kinks_derives_to_within_a_micrometre():
    result = derive(synthetic.clean())
    assert result.design is not None, result.unrepresented
    assert result.kinks == () and result.refusal is None
    assert result.max_deviation.position_m <= 1e-6
    assert result.max_deviation.station_m <= 1e-6
    assert result.notes == ()
    assert result.tolerance_m == pytest.approx(1e-3, abs=1e-15)
    assert _read_back(synthetic.clean()).report.warnings == []


# --- acceptance 3: lengths off by 0.8 mm -------------------------------------------------------------------


def test_lengths_off_by_under_a_millimetre_are_refused_at_1_mm_and_derive_at_5_mm():
    aln = synthetic.lengths_off()
    strict = derive(aln, **_tolerances(1e-3))
    assert strict.design is None
    assert strict.element_report, "the refusal names the elements it is off at"
    assert 1e-3 < strict.max_deviation.station_m < 5e-3
    loose = derive(aln, **_tolerances(5e-3))
    assert loose.design is not None, loose.element_report
    assert loose.tolerance_m == pytest.approx(5e-3, abs=1e-15)
    assert loose.notes == ("derived within a position tolerance of 5 mm, above the default of 1 mm",)


def test_the_default_tolerance_adds_no_note_and_a_refused_derivation_none():
    assert derive(synthetic.clean(), **_tolerances(1e-3)).notes == ()
    refused = derive(synthetic.lengths_off(elements=tuple(range(9)), off_m=0.002), **_tolerances(5e-3))
    assert refused.design is None
    assert refused.notes == ()


# --- acceptance 4: the overlap a kink makes ----------------------------------------------------------------


def test_curves_that_overlap_because_of_a_kink_are_refused_for_the_kink():
    """F327: the pair 295 m apart derives without its kink. With a 0.5° kink, and the kink rule off, the solve
    finds the two curves overlapping; with the rule on, the refusal is `design.derive_kinks`."""
    assert derive(synthetic.clean(synthetic.CLOSE_GAP_M)).design is not None
    aln = synthetic.overlapping()
    without_rule = derive(aln, kink_deg=5.0)
    assert without_rule.design is None
    assert any("overlap" in text for text in without_rule.unrepresented), without_rule.unrepresented
    result = derive(aln)
    assert result.refusal is not None and result.refusal.key == "design.derive_kinks"
    assert result.refusal.message_args["count"] == 1
    assert not any("overlap" in text for text in result.unrepresented)


# --- what is and is not a kink ----------------------------------------------------------------------------


def test_a_jump_at_or_below_the_threshold_is_not_a_kink_and_the_threshold_is_the_callers():
    aln = synthetic.with_kinks(synthetic.clean(), ((synthetic.FIRST_EXIT_JOINT, 0.005),))
    assert heading_kinks(aln.horizontal) == ()
    assert derive(aln, **_tolerances(5e-3)).refusal is None
    (kink,) = heading_kinks(aln.horizontal, 0.001)
    assert kink.angle_deg == pytest.approx(0.005, abs=ANGLE_TOL_DEG)
    assert derive(aln, kink_deg=0.001).refusal is not None


def test_two_straights_meeting_at_an_angle_are_a_corner_not_a_kink():
    """A corner of two straights is a PI without a curve, which the design keeps exactly."""
    first = Line(0.0, 0.0, 0.0, 500.0)
    second = Line(500.0, 0.0, math.radians(3.0), 400.0)
    aln = Alignment.flat(HorizontalAlignment([first, second]))
    assert heading_kinks(aln.horizontal) == ()
    result = derive(aln)
    assert result.design is not None, result.unrepresented
    assert len(result.design.pis) == 3 and result.design.pis[1].radius is None


def test_the_warning_names_ten_kinks_and_counts_the_rest():
    kinks = tuple(Kink(i, 100.0 * i, 0.5) for i in range(1, 14))
    warning = kink_warning(kinks)
    assert warning.message.count(" m (0.500°)") == KINKS_LISTED
    assert warning.message.endswith("1000.000 m (0.500°), and 3 more")
    assert warning.message_args["count"] == 13
    assert "1100.000 m" not in warning.message


def test_the_import_setting_sets_the_readers_threshold():
    conversion = _read_back(synthetic.two_kinks(), kink_deg=0.1)
    assert [kink.angle_deg for kink in conversion.report.kinks] == pytest.approx([0.5], abs=ANGLE_TOL_DEG)
    assert "above 0.1°" in conversion.report.warnings[-1]


# --- the project setting -----------------------------------------------------------------------------------


def test_the_kink_setting_takes_degrees_above_zero_up_to_ten():
    key = project_settings.IMPORT_KINK_DEG
    assert project_settings.stored_text(key, 0.05) == "0.05"
    assert project_settings.stored_text(key, 2) == "2.0"
    assert project_settings.stored_text(key, None) is None
    assert project_settings.kink_deg({key: "0.05"}) == pytest.approx(0.05)
    assert project_settings.kink_deg({}) is None
    for bad in (0, -0.1, 10.5, math.nan, math.inf, True, "0.1"):
        with pytest.raises(MessageError) as raised:
            project_settings.stored_text(key, bad)
        assert raised.value.key == "setting.bad_value"
