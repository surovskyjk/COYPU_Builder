"""T-197, criteria 1, 3 and 8 (the P3.M2 exit for catenary) and the catenary mutants of criterion 9.

On Kralupy's design over its whole length, with the example heavy-rail pack, the masts keep every span within
`max_span`, within `sqrt(8·R·(max_offset − stagger))` on a curve (R the smallest radius within the span), and
at least `min_span`; every wire's mid-span offset, measured by projecting its chord's midpoint with
`lrs.project_xy`, stays within `max_offset`; and the march equals a re-march done here. A PI drag regenerates
the catenary in the same command, keeping the GUIDs of matched slots, and the regeneration stays within its
budget."""

from __future__ import annotations

import math
import statistics
import time
from functools import cache
from importlib import resources

import numpy as np
import pytest

from coypu_design.placement.assembly import flatten_full, load_any
from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix, lrs_pose
from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, load_layout, run_rule, wires
from coypu_design.systems.layout import RANGE_TOO_SHORT, RuleError
from coypu_kernel.lrs import frames, project_xy
from coypu_server import placement_scene, rule_generators
from fixtures.synthetic.placement import bend_design, kralupy, ok, saved
from fixtures.synthetic.systems import (
    activate,
    by_role,
    example_pack_text,
    max_curvature,
    objects,
    pack_limits,
    remarch,
    rule_params,
    wire_ends,
)

LIMITS = pack_limits(example_pack_text("example_heavy_rail.yaml"))
PACK_LIMITS = {
    "catenary.stagger_m": LIMITS["stagger"],
    "catenary.max_offset_m": LIMITS["max_offset"],
    "catenary.max_span_m": LIMITS["max_span"],
    "catenary.min_span_m": LIMITS["min_span"],
}
REGEN_BUDGET_MS = 150.0
EDITED_PI = 4  # the Kralupy curve of R about 364 m
PI_SHIFT_M = -40.0


def _example(name: str):
    text = (resources.files("coypu_design.systems") / "catalogue" / f"{name}.yaml").read_bytes().decode()
    return load_layout(text, source=name)


def _run(alignment, s_from: float, s_to: float, limits=None):
    spec = RuleSpec("r", (TrackRange("d", s_from, s_to),))
    inputs = RuleInputs(spec, {"d": alignment}, {"d": "heavy_rail"}, limits or PACK_LIMITS)
    return run_rule(_example("example_catenary"), inputs)


async def _kralupy_catenary(tmp_path):
    path = tmp_path / "catenary.coypub"
    session, design_id = await kralupy(path)
    await activate(session, "heavy_rail")
    alignment = placement_scene.alignment_of(session.project, design_id)
    created = await ok(
        session,
        "generator.create",
        rule_params("example_catenary", [(design_id, alignment.station_start, alignment.station_end)]),
    )
    return session, path, design_id, created


async def test_kralupy_catenary_meets_the_span_rule_and_equals_a_re_march(tmp_path):
    """Criterion 1: every span within max_span, within the versine bound on curves (R the smallest radius
    within the span) and at least min_span; every wire's mid-span offset within max_offset (1e-9); the
    stations equal an independent re-march (1e-9)."""
    session, _path, design_id, created = await _kralupy_catenary(tmp_path)
    alignment = placement_scene.alignment_of(session.project, design_id)
    found = objects(session, created["generator_id"])
    masts = by_role(found, "mast")
    stations = [mast["placement"]["s"] for mast in masts]
    print(f"Kralupy catenary: {len(masts)} masts over {alignment.length:.1f} m")
    assert 280 <= len(masts) <= 450
    expected = remarch(alignment, alignment.station_start, alignment.station_end, LIMITS)
    assert stations == pytest.approx(expected, abs=1e-9, rel=0.0)

    budget = LIMITS["max_offset"] - LIMITS["stagger"]
    curved = 0
    for a, b in zip(stations, stations[1:], strict=False):
        span = b - a
        assert span <= LIMITS["max_span"] + 1e-9
        assert span >= LIMITS["min_span"] - 1e-9
        kappa = max_curvature(alignment, a, b)
        if kappa > 0.0:
            assert span <= math.sqrt(8.0 * budget / kappa) + 1e-9
            curved += 1 if span < LIMITS["max_span"] - 1e-6 else 0
    assert curved >= 40  # the versine bound, not max_span, governs on the tighter curves

    wires_ = by_role(found, "wire")
    assert len(wires_) == len(masts) - 1
    worst = 0.0
    previous_end = None
    for wire in wires_:
        start, end = wire_ends(alignment, wire)
        if previous_end is not None:
            assert np.max(np.abs(start - previous_end)) <= 1e-9
        previous_end = end
        middle = 0.5 * (start + end)
        _s, offset = project_xy(alignment, middle[None, :2])
        worst = max(worst, abs(float(offset[0])))
    print(f"largest mid-span offset: {worst:.4f} m of {LIMITS['max_offset']} m")
    assert worst <= LIMITS["max_offset"] + 1e-9


def test_stagger_alternates_on_straights_and_lies_outside_on_curves():
    """Mutant 'stagger not alternated': successive masts on a straight take opposite staggers, and a mast on a
    curve takes the stagger to the curve's outside (right of a left curve)."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    run = _run(alignment, alignment.station_start, alignment.station_end)
    masts = sorted(
        (spec for key, spec in run.slots.items() if key.startswith("mast@")),
        key=lambda spec: spec.placement.s,
    )
    stations = [spec.placement.s for spec in masts]
    wire_y = {
        spec.placement.s: spec.placement.y for key, spec in run.slots.items() if key.startswith("wire@")
    }
    kappa = alignment.horizontal.curvature(np.asarray(stations))
    on_straight = 0
    on_curve = 0
    for index in range(len(stations) - 1):
        y = wire_y[stations[index]]
        assert abs(abs(y) - LIMITS["stagger"]) <= 1e-12
        if kappa[index] != 0.0:
            assert math.copysign(1.0, y) == -math.copysign(1.0, kappa[index])
            on_curve += 1
        if index > 0 and kappa[index] == 0.0 and kappa[index - 1] == 0.0:
            assert wire_y[stations[index]] == -wire_y[stations[index - 1]]
            on_straight += 1
    assert on_straight >= 20 and on_curve >= 20


def test_slot_keys_are_semantic_so_a_new_mast_renumbers_only_the_masts_after_it():
    """Mutant 'slots keyed by index across kinds': masts are `mast@<design>:<k>` and wires
    `wire@<design>:<k>`; a longer range adds masts at its end, and every slot of the shorter run keeps its
    key, role and placement."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    short = _run(alignment, 0.0, 1500.0)
    longer = _run(alignment, 0.0, 1600.0)
    for key, spec in short.slots.items():
        role, rest = key.split("@")
        assert role == spec.role
        design, k = rest.split(":")
        assert design == "d" and int(k) >= 0
    masts = [key for key in short.slots if key.startswith("mast@")]
    assert sorted(masts) == sorted(f"mast@d:{k}" for k in range(len(masts)))
    kept = [key for key in short.slots if key in longer.slots]
    assert len(kept) >= len(short.slots) - 3  # only the last span and its mast are re-marched
    for key in kept[:-3]:
        assert longer.slots[key] == short.slots[key]


def test_the_versine_bound_governs_on_a_tight_curve():
    """Mutant 'the versine bound ignored': on the R 500 curve of the synthetic plan every span is
    sqrt(8·R·(max_offset − stagger)), well under max_span."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    run = _run(alignment, alignment.station_start, alignment.station_end)
    stations = sorted(spec.placement.s for key, spec in run.slots.items() if key.startswith("mast@"))
    kappa = np.abs(alignment.horizontal.curvature(np.asarray(stations)))
    bound = math.sqrt(8.0 * 500.0 * (LIMITS["max_offset"] - LIMITS["stagger"]))
    tight = [b - a for a, b, k in zip(stations, stations[1:], kappa, strict=False) if k > 1.0 / 600.0]
    assert len(tight) >= 5
    for span in tight[:-1]:
        assert span <= bound + 1e-9
        assert span < LIMITS["max_span"] - 10.0


def test_the_last_span_is_split_so_none_is_under_the_minimum():
    """A range that leaves a short last span has its last two spans split evenly, each at least min_span."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    run = _run(alignment, 0.0, 2.0 * LIMITS["max_span"] + 5.0)
    stations = sorted(spec.placement.s for key, spec in run.slots.items() if key.startswith("mast@"))
    spans = np.diff(stations)
    assert spans.min() >= LIMITS["min_span"]
    assert spans[-1] == pytest.approx(spans[-2], abs=1e-9)
    assert stations[-1] == 2.0 * LIMITS["max_span"] + 5.0


def test_a_range_shorter_than_the_minimum_span_is_refused():
    _design, evaluation = bend_design()
    with pytest.raises(RuleError) as caught:
        _run(evaluation.alignment, 100.0, 100.0 + LIMITS["min_span"] - 1.0)
    assert caught.value.key == RANGE_TOO_SHORT
    assert caught.value.args_map["limit"] == LIMITS["min_span"]


def test_the_fixed_point_is_the_largest_span_that_meets_its_own_bound():
    """`span_at` returns L with L ≤ bound(L) and bound(L + 1e-6) < L + 1e-6 wherever it is under max_span."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    limits = wires.SpanLimits.of(PACK_LIMITS)
    curvature = wires.Curvature(alignment.horizontal)
    end = alignment.station_end
    for s in np.linspace(2900.0, 3400.0, 41).tolist():
        span = wires.span_at(curvature, s, limits, end)
        assert span <= wires.span_bound(curvature, s, span, limits, end) + 1e-12
        if span < limits.max_span - 1e-6:
            assert wires.span_bound(curvature, s, span + 1e-6, limits, end) < span + 1e-6


async def test_a_pi_drag_regenerates_the_catenary_keeping_matched_guids(tmp_path):
    """Criterion 3: the PI drag regenerates the catenary in the same command. Every matched slot key keeps its
    object and GUID; the masts and wires before the part of the track the edit moved keep their placements
    too, and the masts are re-marched on the new track (they equal an independent re-march). One undo restores
    the file byte for byte."""
    session, path, design_id, created = await _kralupy_catenary(tmp_path)
    generator_id = created["generator_id"]
    before = objects(session, generator_id)
    original = placement_scene.alignment_of(session.project, design_id)
    saved_before = await saved(session, path)
    design = await ok(session, "design.get", {"design_id": design_id})
    pi = design["pis"][EDITED_PI]
    edit = {"kind": "move_pi", "index": EDITED_PI, "e": pi["e"] + PI_SHIFT_M, "n": pi["n"]}
    reply = await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
    span = reply["span"]
    moved = placement_scene.alignment_of(session.project, design_id)
    after = objects(session, generator_id)
    probe = np.arange(original.station_start, span["before_end"], 1.0)
    apart = np.hypot(*(original.horizontal.point(probe) - moved.horizontal.point(probe)).T)
    changed_from = float(probe[np.argmax(apart > 1e-9)])  # where the new track leaves the old one
    assert 500.0 < changed_from < 3500.0  # the curve before the dragged PI turns with it

    stations = [mast["placement"]["s"] for mast in by_role(after, "mast")]
    assert stations == pytest.approx(
        remarch(moved, moved.station_start, moved.station_end, LIMITS), abs=1e-9, rel=0.0
    )
    untouched = 0
    for key, item in before.items():
        if key not in after:
            continue
        assert after[key]["guid"] == item["guid"]
        assert after[key]["id"] == item["id"]
        role = key.split("@")[0]
        place = item["placement"]
        reach = place["s"] + (item["parameters"].get("length", 0.0) if role == "wire" else 0.0)
        if reach + LIMITS["max_span"] < changed_from:
            assert after[key]["placement"] == place
            untouched += 1
    assert untouched >= 20
    changed = [key for key in after if key in before and after[key]["placement"] != before[key]["placement"]]
    assert changed  # the masts in and after the span were re-marched

    await ok(session, "history.undo")
    assert await saved(session, path) == saved_before


async def test_regenerating_kralupy_catenary_in_a_design_edit_is_within_budget(tmp_path):
    """Criterion 8: the rule's regeneration of Kralupy's whole catenary inside a `design.edit` takes at most
    150 ms in process (median of 10 edits); the commit's total, with T-191's follow and the recording, is
    printed."""
    session, _path, design_id, created = await _kralupy_catenary(tmp_path)
    masts = len(by_role(objects(session, created["generator_id"]), "mast"))
    design = await ok(session, "design.get", {"design_id": design_id})
    pi = design["pis"][1]
    original = rule_generators.follow_spans
    regen: list[float] = []

    def timed(*args, **kwargs):
        started = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            regen.append((time.perf_counter() - started) * 1000.0)

    rule_generators.follow_spans = timed
    totals: list[float] = []
    try:
        for step in range(10):
            edit = {
                "kind": "move_pi",
                "index": 1,
                "e": pi["e"] - (5.0 if step % 2 == 0 else 4.0),
                "n": pi["n"],
            }
            started = time.perf_counter()
            await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
            totals.append((time.perf_counter() - started) * 1000.0)
    finally:
        rule_generators.follow_spans = original
    assert len(regen) == 10
    print(
        f"catenary of {masts} masts: regeneration median {statistics.median(regen):.1f} ms, "
        f"design.edit total median {statistics.median(totals):.1f} ms"
    )
    assert statistics.median(regen) <= REGEN_BUDGET_MS


def test_every_mast_and_wire_stands_on_the_frames_of_its_station():
    """The supports of the wires stand level above the track centre: `y` across in plan and the contact
    height above the top of rail, as the frames place them."""
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    run = _run(alignment, 0.0, 800.0)
    height = _example("example_catenary").values()["contact_height"]
    for key, spec in run.slots.items():
        if not key.startswith("wire@"):
            continue
        fr = frames(alignment, np.array([spec.placement.s]))
        support = wires.supports(alignment, [spec.placement.s], [spec.placement.y], height)[0]
        assert support[2] == pytest.approx(fr.origin[0, 2] + height, abs=1e-12)
        across = np.array([-math.sin(fr.heading[0]), math.cos(fr.heading[0])])
        assert float(np.dot(support[:2] - fr.origin[0, :2], across)) == pytest.approx(
            spec.placement.y, abs=1e-9
        )


# --- T-300: the wires hang on their masts -------------------------------------------------------------------


@cache
def _catalogue():
    folder = resources.files("coypu_design.placement") / "catalogue"
    loaded = [load_any(path.read_bytes().decode("utf-8"), source=path.name) for path in folder.iterdir()]
    return {d.name: d for d in loaded}


@cache
def _attach_points(ref: str, given: tuple) -> dict:
    library, parameters = _catalogue(), dict(given)
    definition = library[ref]
    if isinstance(definition, Item):
        return definition.resolve(parameters).attach_points
    return flatten_full(
        definition, parameters, lambda _kind, ref: (library[ref].sha256, library[ref])
    ).attach_points


def _world(alignment, spec, name: str) -> np.ndarray:
    """Where the attach point `name` of a placed object is, in project coordinates."""
    points = _attach_points(spec.ref, spec.parameters)
    return (lrs_pose(alignment, spec.placement, "level") @ as_matrix(points[name]))[:3, 3]


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("height", [5.0, 6.2])
@pytest.mark.parametrize("offset", [2.5, 3.0, 7.0])
@pytest.mark.parametrize(
    ("rule", "held"),
    [("example_catenary", "cantilever.contact"), ("example_tram_catenary", "hanger.end")],
)
def test_the_contact_wire_meets_the_arm_of_every_mast(rule, held, offset, height, side):
    """At three offsets, two heights and both sides, on straights and a curve: each wire starts and ends
    within 1 mm of the end of its masts' arms, and the messenger within 1 mm of the end of their stays."""
    library = _catalogue()
    layout = _example(rule)
    alignment = bend_design()[1].alignment
    roles = {
        role: frozenset(parameter.name for parameter in library[ref].parameters)
        for role, ref in layout.places.items()
    }
    run = run_rule(
        layout,
        RuleInputs(
            RuleSpec("r", (TrackRange("d", 0.0, 800.0),), side=side),
            {"d": alignment},
            {"d": layout.mode},
            PACK_LIMITS,
            {"mast_offset": offset, "contact_height": height, "ground_drop": 0.9},
            role_parameters=roles,
        ),
    )
    pairs = [("wire", held)]
    if "messenger" in layout.places:
        pairs.append(("messenger", "cantilever.messenger"))
    masts = [key for key in run.slots if key.startswith("mast@")]
    assert len(masts) > 5
    for role, arm in pairs:
        for k in range(len(masts) - 1):
            wire = run.slots[f"{role}@d:{k}"]
            for end, mast in (("start", k), ("end", k + 1)):
                gap = _world(alignment, wire, end) - _world(alignment, run.slots[f"mast@d:{mast}"], arm)
                assert np.linalg.norm(gap) <= 1e-3, (role, k, end)
    for key in masts:
        top = _world(alignment, run.slots[key], "foundation.top")
        rail = frames(alignment, np.array([run.slots[key].placement.s])).origin[0, 2]
        assert top[2] - rail == pytest.approx(-0.9, abs=1e-9)


def test_the_droppers_run_from_the_contact_wire_to_the_messenger():
    """Each dropper of a span that rises 0.4 m stands on the contact wire and ends on the messenger."""
    length, rise, system = 48.0, 0.4, 1.4
    item = _catalogue()["catenary_messenger_wire"]
    resolved = item.resolve({"length": length, "rise": rise, "system_height": system})
    sweep, *droppers = resolved.primitives
    path = np.array(sweep.path)
    sag = min(system / 2.0, length / 60.0)
    f = path[:, 0] / length
    assert np.allclose(path[:, 2], system + rise * f - 4.0 * sag * f * (1.0 - f), atol=1e-12)
    assert len(droppers) == 7
    for dropper in droppers:
        x, _y, z = as_matrix(dropper.transform)[:3, 3]
        assert z == pytest.approx(rise * x / length, abs=1e-12)
        assert z + dropper.height == pytest.approx(np.interp(x, path[:, 0], path[:, 2]), abs=1e-12)
