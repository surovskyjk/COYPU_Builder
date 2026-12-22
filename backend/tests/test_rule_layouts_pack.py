"""T-261 contract items 2 to 4 and criteria 2 to 4, in the pure engine: the layout rules of the synthetic
pack (`fixtures/synthetic/packs/basic`) run on synthetic straight tracks.

A platform takes its height and edge from its own parameters, so a 0.55 m and a 0.76 m platform run under one
pack; a portal spans two tracks with the tracks' offsets and the contact height passed to it; a support avoids
a platform and each move is reported; masts take their offset per station range; main and shunting signals
read their own approach limits; posts stand at every 1000 m and 100 m with their station on the board."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, load_layout, run_rule
from coypu_design.systems.engine import Obstacle, OffsetRange
from coypu_design.systems.layout import (
    APPROACH_DISTANCE,
    MAST_BLOCKED,
    MAST_MOVED,
    PARAMETER,
    ROLE,
    SIGNAL_TYPE,
    RuleError,
    approach_limit,
)
from coypu_design.systems.posts import board_text
from coypu_kernel.modes import Mode
from coypu_model.anchor import LrsAnchor

PACK = Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic"
LIMITS = {
    "catenary.stagger_m": 0.2,
    "catenary.max_offset_m": 0.5,
    "catenary.max_span_m": 60.0,
    "catenary.min_span_m": 20.0,
    "platform.edge_offset_m": 1.6,
    "platform.height_above_rail_m": 0.3,
    "signals.approach_distance_m": 100.0,
    "signals.main.approach_distance_m": 200.0,
    "signals.shunting.approach_distance_m": 50.0,
}
SPACING = 4.0


def _layout(name: str):
    path = PACK / "layouts" / f"{name}.yaml"
    return load_layout(path.read_bytes().decode("utf-8"), source=path.name)


def _straight(design_id: str, north: float = 0.0, length: float = 2000.0):
    design = AlignmentDesign(
        id=design_id,
        name=design_id,
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, north, None), PI(length, north, None)),
        vpis=(VPI(0.0, 200.0), VPI(length, 200.0)),
    )
    return evaluate_full(design).alignment


def _inputs(spec, alignments, *, roles=None, obstacles=(), limits=None, parameters=None, network=None):
    return RuleInputs(
        spec,
        alignments,
        dict.fromkeys(alignments, "heavy_rail"),
        LIMITS if limits is None else limits,
        parameters or {},
        network,
        roles or {},
        obstacles,
    )


# --- platforms (criterion 2) --------------------------------------------------------------------------------


PLATFORM_ROLES = {"section": frozenset({"length", "width", "depth"})}


def _platform(name: str, **kwargs):
    spec = RuleSpec("r", (TrackRange("a", 100.0, 300.0),))
    return run_rule(_layout(name), _inputs(spec, {"a": _straight("a")}, roles=PLATFORM_ROLES, **kwargs))


def test_platforms_of_two_heights_take_their_own_parameters_under_one_pack():
    """A 0.55 m and a 0.76 m platform under a pack of 0.3 m: each stands at its own height and edge."""
    (low,) = _platform("pack_platform_low").slots.values()
    (high,) = _platform("pack_platform_high").slots.values()
    assert low.placement == LrsAnchor("a", 100.0, 1.65, 0.55, 0.0)
    assert high.placement == LrsAnchor("a", 100.0, 1.7, 0.76, 0.0)
    assert dict(low.parameters) == {"length": 200.0, "width": 3.0}
    assert dict(high.parameters) == {"length": 200.0, "width": 4.0}


def test_a_generator_override_moves_a_platform_and_the_pack_is_the_default():
    """The generator's value wins over the rule's; a rule without the parameter reads the pack."""
    (moved,) = _platform("pack_platform_low", parameters={"height_above_rail": 0.38}).slots.values()
    assert moved.placement.z == 0.38
    text = (PACK / "layouts" / "pack_platform_low.yaml").read_bytes().decode("utf-8")
    plain = text.replace("  height_above_rail: 0.55 m\n", "").replace("  edge_offset: 1.65 m\n", "")
    rule = load_layout(plain, source="plain")
    assert rule.optional == ("edge_offset", "height_above_rail")
    spec = RuleSpec("r", (TrackRange("a", 100.0, 300.0),))
    (only,) = run_rule(rule, _inputs(spec, {"a": _straight("a")})).slots.values()
    assert only.placement == LrsAnchor("a", 100.0, 1.6, 0.3, 0.0)


def test_a_platform_rule_with_its_own_values_needs_no_pack_limit():
    """A limit a parameter covers is not read from the pack, so a pack without it does not refuse the run."""
    limits = {key: value for key, value in LIMITS.items() if not key.startswith("platform.")}
    (only,) = _platform("pack_platform_high", limits=limits).slots.values()
    assert only.placement.z == 0.76


def test_a_platform_passes_its_height_to_a_definition_that_takes_it():
    roles = {"section": frozenset({"length", "width", "height_above_rail", "edge_offset"})}
    spec = RuleSpec("r", (TrackRange("a", 100.0, 300.0),))
    run = run_rule(_layout("pack_platform_low"), _inputs(spec, {"a": _straight("a")}, roles=roles))
    (only,) = run.slots.values()
    assert dict(only.parameters) == {
        "edge_offset": 1.65,
        "height_above_rail": 0.55,
        "length": 200.0,
        "width": 3.0,
    }


# --- catenary: portals, offsets per range, avoided objects (criterion 3) ------------------------------------


PORTAL_ROLES = {
    "portal": frozenset({"left_y", "right_y", "track_offset", "contact_height", "system_height"}),
    "mast": frozenset({"contact_height", "system_height"}),
}


def _portal_run(second_north: float, **kwargs):
    alignments = {"a": _straight("a"), "b": _straight("b", second_north)}
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0), TrackRange("b", 0.0, 600.0)), **kwargs)
    return run_rule(_layout("pack_portal_rule"), _inputs(spec, alignments, roles=PORTAL_ROLES))


def test_a_portal_spans_two_tracks_with_their_offsets_and_the_contact_height():
    """Criterion 3: the second track 4 m to the left; each portal on the first track's centre takes the
    track offset, its masts mast_offset beyond each outer track, and the rule's contact and system heights."""
    run = _portal_run(SPACING)
    portals = sorted(
        (spec for key, spec in run.slots.items() if key.startswith("portal@")), key=lambda x: x.placement.s
    )
    assert len(portals) == 11  # 600 m in ten spans of the 60 m maximum
    for spec in portals:
        assert spec.ref == "pack_portal"
        assert (spec.placement.y, spec.placement.z) == (0.0, 0.0)
        values = dict(spec.parameters)
        assert values["track_offset"] == pytest.approx(SPACING, abs=1e-9)
        assert values["left_y"] == pytest.approx(SPACING + 3.0, abs=1e-9)
        assert values["right_y"] == pytest.approx(-3.0, abs=1e-9)
        assert values["contact_height"] == 5.6 and values["system_height"] == 1.4
        assert "stagger" not in values  # the definition does not declare it
    wires_a = [key for key in run.slots if key.startswith("wire@a:")]
    wires_b = [key for key in run.slots if key.startswith("wire@b:")]
    assert len(wires_a) == len(wires_b) == len(portals) - 1
    assert run.moved == []


def test_a_portal_over_a_track_on_the_right_puts_its_masts_either_side():
    run = _portal_run(-SPACING)
    values = dict(run.slots["portal@a:0"].parameters)
    assert values["track_offset"] == pytest.approx(-SPACING, abs=1e-9)
    assert (values["left_y"], values["right_y"]) == pytest.approx((3.0, -SPACING - 3.0), abs=1e-9)


def test_a_portal_names_two_designs():
    alignments = {"a": _straight("a")}
    spec = RuleSpec("r", (TrackRange("a", 0.0, 300.0), TrackRange("a", 300.0, 600.0)))
    with pytest.raises(RuleError):
        run_rule(_layout("pack_portal_rule"), _inputs(spec, alignments, roles=PORTAL_ROLES))


def test_masts_take_their_offset_per_station_range():
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0),), offsets=(OffsetRange("a", 200.0, 400.0, 4.5),))
    run = run_rule(_layout("pack_catenary"), _inputs(spec, {"a": _straight("a")}, roles=PORTAL_ROLES))
    masts = [spec for key, spec in run.slots.items() if key.startswith("mast@")]
    inside = [m.placement.y for m in masts if 200.0 <= m.placement.s <= 400.0]
    outside = [m.placement.y for m in masts if not 200.0 <= m.placement.s <= 400.0]
    assert inside and outside
    assert set(inside) == {4.5} and set(outside) == {3.0}


def test_masts_pass_the_contact_height_to_their_assembly():
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0),))
    run = run_rule(_layout("pack_catenary"), _inputs(spec, {"a": _straight("a")}, roles=PORTAL_ROLES))
    for key, spec in run.slots.items():
        if key.startswith("mast@"):
            assert dict(spec.parameters) == {"contact_height": 5.6, "system_height": 1.4}


PLATFORM_OBSTACLE = Obstacle("a", 225.0, 255.0, 1.65, 4.65, "platform")


def _masts(run) -> list[float]:
    return sorted(spec.placement.s for key, spec in run.slots.items() if key.startswith("mast@"))


def test_an_avoiding_rule_moves_a_mast_off_a_platform_and_reports_the_move():
    """Criterion 3: a mast that would stand in a platform's range on the mast side moves to the next allowed
    position, clear of the platform by the margin, and the run reports each move with its stations."""
    alignment = _straight("a")
    plain = RuleSpec("r", (TrackRange("a", 0.0, 600.0),))
    before = _masts(run_rule(_layout("pack_catenary"), _inputs(plain, {"a": alignment})))
    assert any(224.0 < s < 256.0 for s in before)  # one mast stands in the platform's range
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0),), avoid=True)
    run = run_rule(_layout("pack_catenary"), _inputs(spec, {"a": alignment}, obstacles=(PLATFORM_OBSTACLE,)))
    after = _masts(run)
    assert not any(224.0 + 1e-9 < s < 256.0 - 1e-9 for s in after)
    assert run.moved, "a moved mast is reported"
    for report in run.moved:
        assert report.key == MAST_MOVED
        assert report.slot.startswith("mast@a:")
        assert 224.0 < report.args["from"] < 256.0
        assert report.args["to"] in after
        assert report.args["design"] == "a"
    gaps = [b - a for a, b in zip(after, after[1:], strict=False)]
    assert min(gaps) >= 20.0 - 1e-9 and max(gaps) <= 60.0 + 1e-9  # the span rule still holds


def test_an_obstacle_on_the_other_side_moves_no_mast():
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0),), avoid=True)
    other = Obstacle("a", 225.0, 255.0, -1.65, -4.65, "platform")
    run = run_rule(_layout("pack_catenary"), _inputs(spec, {"a": _straight("a")}, obstacles=(other,)))
    assert run.moved == []


def test_without_avoid_the_obstacles_are_ignored():
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0),))
    run = run_rule(
        _layout("pack_catenary"), _inputs(spec, {"a": _straight("a")}, obstacles=(PLATFORM_OBSTACLE,))
    )
    assert run.moved == []


def test_an_obstacle_longer_than_a_span_blocks_the_run_with_its_key():
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0),), avoid=True)
    long = Obstacle("a", 100.0, 400.0, 1.65, 4.65, "platform")
    with pytest.raises(RuleError) as caught:
        run_rule(_layout("pack_catenary"), _inputs(spec, {"a": _straight("a")}, obstacles=(long,)))
    assert caught.value.key == MAST_BLOCKED


def test_a_portal_avoids_a_platform_between_the_tracks():
    """A platform beside the first track under the portal's left mast moves the portal, reported under its
    portal slot."""
    alignments = {"a": _straight("a"), "b": _straight("b", -SPACING)}
    spec = RuleSpec("r", (TrackRange("a", 0.0, 600.0), TrackRange("b", 0.0, 600.0)), avoid=True)
    run = run_rule(
        _layout("pack_portal_rule"),
        _inputs(spec, alignments, roles=PORTAL_ROLES, obstacles=(PLATFORM_OBSTACLE,)),
    )
    stations = sorted(spec.placement.s for key, spec in run.slots.items() if key.startswith("portal@"))
    assert not any(224.0 + 1e-9 < s < 256.0 - 1e-9 for s in stations)
    assert run.moved and all(item.slot.startswith("portal@a:") for item in run.moved)


# --- signals by type (criterion 4) --------------------------------------------------------------------------


def test_main_and_shunting_signals_read_their_own_approach_limits():
    main, shunting = _layout("pack_signals_main"), _layout("pack_signals_shunting")
    assert (main.signal_type, shunting.signal_type) == ("main", "shunting")
    assert approach_limit(main) == "signals.main.approach_distance_m"
    assert approach_limit(shunting) == "signals.shunting.approach_distance_m"
    assert main.limits == ("signals.main.approach_distance_m",)
    plain = _signals_rule()
    assert approach_limit(plain) == APPROACH_DISTANCE


def _signals_rule():
    text = (PACK / "layouts" / "pack_signals_main.yaml").read_bytes().decode("utf-8")
    text = text.replace("signal_type: main\n", "").replace("signals.main.approach", "signals.approach")
    return load_layout(text, source="plain")


def test_a_signal_type_on_another_kind_of_rule_is_refused():
    text = (PACK / "layouts" / "pack_posts.yaml").read_bytes().decode("utf-8")
    with pytest.raises(RuleError) as caught:
        load_layout(text.replace("kind: posts\n", "kind: posts\nsignal_type: main\n"), source="bad")
    assert caught.value.key == SIGNAL_TYPE


def test_an_unknown_signal_type_is_refused():
    text = (PACK / "layouts" / "pack_signals_main.yaml").read_bytes().decode("utf-8")
    with pytest.raises(RuleError):
        load_layout(text.replace("signal_type: main", "signal_type: distant"), source="bad")


def test_a_typed_signals_rule_without_its_limit_in_the_pack_is_refused():
    from test_rule_signals import _network, _turnout

    network = _network(_turnout(500.0, 1, design="a", end=2000.0))
    spec = RuleSpec("r", (TrackRange("a", 0.0, 2000.0),))
    limits = {key: value for key, value in LIMITS.items() if key != "signals.shunting.approach_distance_m"}
    with pytest.raises(RuleError):
        run_rule(
            _layout("pack_signals_shunting"),
            _inputs(spec, {"a": _straight("a")}, limits=limits, network=network),
        )


def test_main_and_shunting_signals_stand_at_their_own_distances():
    """Criterion 4: one turnout at 500 m; the main signals stand 200 m before it, the shunting ones 50 m."""
    from test_rule_signals import _network, _turnout

    network = _network(_turnout(500.0, 1, design="a", end=2000.0))
    spec = RuleSpec("r", (TrackRange("a", 0.0, 2000.0),))
    found = {}
    for name in ("pack_signals_main", "pack_signals_shunting"):
        run = run_rule(_layout(name), _inputs(spec, {"a": _straight("a")}, network=network))
        found[name] = sorted({round(item.placement.s, 9) for item in run.slots.values()})
    assert found == {"pack_signals_main": [300.0], "pack_signals_shunting": [450.0]}


# --- posts (criterion 4) ------------------------------------------------------------------------------------


POST_ROLES = {"kilometre": frozenset({"height"}), "hectometre": frozenset({"height", "station"})}


def _posts(s_from: float, s_to: float, *, side: int = 1, parameters=None, rule=None):
    spec = RuleSpec("r", (TrackRange("a", s_from, s_to),), side)
    alignment = _straight("a", length=3000.0)
    inputs = _inputs(spec, {"a": alignment}, roles=POST_ROLES, parameters=parameters)
    return run_rule(rule or _layout("pack_posts"), inputs)


def test_posts_stand_every_1000_m_and_100_m_with_their_texts():
    """Criterion 4: from 950 m to 2250 m, kilometre posts at 1000 and 2000 m, hectometre posts at every other
    hundred, each with its station in kilometres on its board."""
    run = _posts(950.0, 2250.0)
    kilometres = {key: spec for key, spec in run.slots.items() if key.startswith("kilometre@")}
    hectometres = {key: spec for key, spec in run.slots.items() if key.startswith("hectometre@")}
    assert sorted(kilometres) == ["kilometre@a:1000", "kilometre@a:2000"]
    assert [spec.text for spec in kilometres.values()] == ["1", "2"]
    expected = [s for s in range(1000, 2201, 100) if s % 1000]
    assert sorted(spec.placement.s for spec in hectometres.values()) == expected
    assert hectometres["hectometre@a:1100"].text == "1.1"
    assert hectometres["hectometre@a:2200"].text == "2.2"
    for spec in run.slots.values():
        assert (spec.placement.y, spec.placement.z, spec.placement.heading_offset) == (2.5, 0.0, 0.0)
    assert dict(hectometres["hectometre@a:1100"].parameters) == {"station": 1100.0}
    assert kilometres["kilometre@a:1000"].parameters == ()
    assert run.slots["kilometre@a:1000"].ref == "pack_km_post"
    assert run.slots["hectometre@a:1100"].ref == "pack_hm_post"


def test_posts_on_the_right_are_turned_and_the_spacing_is_a_parameter():
    run = _posts(0.0, 3000.0, side=-1, parameters={"kilometre_every": 500.0, "hectometre_every": 250.0})
    assert sorted(key for key in run.slots if key.startswith("kilometre@")) == sorted(
        f"kilometre@a:{s}" for s in (0, 500, 1000, 1500, 2000, 2500, 3000)
    )
    assert sorted(spec.placement.s for key, spec in run.slots.items() if key.startswith("hectometre@")) == [
        250.0 + 500.0 * k for k in range(6)
    ]
    for spec in run.slots.values():
        assert spec.placement.y == -2.5 and spec.placement.heading_offset == math.pi


def test_posts_without_a_hectometre_role_place_kilometre_posts_only():
    text = (PACK / "layouts" / "pack_posts.yaml").read_bytes().decode("utf-8")
    rule = load_layout(text.replace("  hectometre: pack_hm_post\n", ""), source="km")
    run = _posts(0.0, 3000.0, rule=rule)
    assert sorted(run.slots) == [f"kilometre@a:{s}" for s in (0, 1000, 2000, 3000)]


def test_a_posts_spacing_must_be_positive():
    with pytest.raises(RuleError) as caught:
        _posts(0.0, 3000.0, parameters={"kilometre_every": 0.0})
    assert caught.value.key == PARAMETER


def test_a_posts_rule_refuses_a_role_it_does_not_know():
    text = (PACK / "layouts" / "pack_posts.yaml").read_bytes().decode("utf-8")
    with pytest.raises(RuleError) as caught:
        load_layout(text.replace("  hectometre: pack_hm_post\n", "  metre: pack_hm_post\n"), source="bad")
    assert caught.value.key == ROLE


@pytest.mark.parametrize(
    ("station", "text"), [(0.0, "0"), (1000.0, "1"), (3100.0, "3.1"), (12250.0, "12.25"), (-200.0, "-0.2")]
)
def test_a_board_writes_the_station_in_kilometres(station, text):
    assert board_text(station) == text
