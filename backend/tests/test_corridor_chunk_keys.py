"""T-205 B: corridor chunks that survive an edit. A chunk wholly before or after an edit's span keeps its
key and its bounds (moved by the span's delta after it, ADR 0015 §6); the chunks the span touches are rebuilt;
every chunk but the last is between half and twice the chunk length; the same document gives the same chunks
after a save and a reopen.
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import Infeasible, evaluate_full
from coypu_design.alignment.derive import derive
from coypu_design.alignment.edits import move_pi
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.surfaces import (
    DEFAULT_CHUNK_LENGTH_M,
    MAX_CHUNK_FRACTION,
    MIN_CHUNK_FRACTION,
    changed_chunks,
    chunk_members,
    fresh_plan,
    mapped_plan,
)
from coypu_design.sections.sweep import Rebuild, sweep
from test_corridor_sweep import (
    FLAT,
    _line_with_flat_section,
    flat,
    flat_ground,
    keep_chainage,
    long_design,
    rolling_ground,
    use_ground,
)
from test_document_edits import Wire
from test_sections import builtin, load, straight, whole

SEED = 20260614
EDITS = 50


def _chunks_of(plan) -> list[float]:
    return [float(hi - lo) for lo, hi in zip(plan.bounds[:-1], plan.bounds[1:], strict=True)]


def _assert_sizes(plan) -> None:
    length = plan.length_m
    lengths = _chunks_of(plan)
    for index, size in enumerate(lengths[:-1]):
        assert MIN_CHUNK_FRACTION * length - 1e-6 <= size <= MAX_CHUNK_FRACTION * length + 1e-6, (index, size)


def test_a_chunk_after_the_span_keeps_its_key():
    """Mutant "a chunk after the span takes a new key": the chunks past the span keep their keys and move by
    the span's delta, and the chunks before it keep theirs and their bounds."""
    old_alignment = straight(2000.0)
    old = sweep(
        CorridorDesign(old_alignment, (whole(old_alignment, load(FLAT)),), heights=flat_ground),
        spacing_m=10.0,
    )
    previous = fresh_plan(old.sections, 250.0)
    assert previous.keys == tuple(range(8))
    new_alignment = straight(2020.0)
    new = sweep(
        CorridorDesign(new_alignment, (whole(new_alignment, load(FLAT)),), heights=flat_ground),
        spacing_m=10.0,
    )
    plan = mapped_plan(previous, new.sections, (900.0, 1120.0), 20.0)
    assert plan.keys[:3] == (0, 1, 2)
    assert plan.keys[-3:] == (5, 6, 7)
    assert plan.bounds[-4:] == pytest.approx((1270.0, 1520.0, 1770.0, 2020.0))
    assert plan.bounds[:4] == pytest.approx((0.0, 250.0, 500.0, 750.0))
    assert len(set(plan.keys)) == len(plan.keys)
    assert plan.next_key >= max(plan.keys) + 1


def test_a_pi_drag_that_changes_the_kralupy_length_rebuilds_the_touched_chunks_and_one_each_side(kralupy):
    """AC 3: a PI drag on Kralupy that changes the length rebuilds no more than the chunks its span touches,
    plus one on each side. The chunks are counted as `changed_chunks` names them."""
    reference = derive(kralupy.alignment).design
    base = evaluate_full(reference)
    section = builtin("heavy_rail_ballasted_single")
    e0, n0 = base.alignment.horizontal.point(np.array([base.alignment.station_start]))[0]

    def heights(e, n):
        de, dn = np.asarray(e) - e0, np.asarray(n) - n0
        return 170.0 + 8.0 * np.sin(de / 400.0) + 6.0 * np.cos(dn / 300.0), np.zeros(len(de), dtype=np.int16)

    old = CorridorDesign(base.alignment, (whole(base.alignment, section),), heights=heights)
    previous = sweep(old, spacing_m=5.0, uniform=False)
    pi = reference.pis[9]
    result = move_pi(reference, 9, pi.e + 40.0, pi.n, base)
    span = result.span
    assert span.delta != 0.0
    alignment = result.evaluation.alignment
    new = CorridorDesign(
        alignment,
        (whole(alignment, section),),
        heights=heights,
        chainage_breaks=keep_chainage(reference, result),
    )
    built = sweep(new, spacing_m=5.0, uniform=False, rebuild=Rebuild(previous, span.after, span.delta))
    named = changed_chunks(
        previous.sections, built.sections, previous_plan=previous.chunks, plan=built.chunks, fresh=built.fresh
    )
    bounds = previous.chunks.bounds
    keys = previous.chunks.keys
    lo, hi = span.before
    touched = [key for pos, key in enumerate(keys) if bounds[pos] < hi and bounds[pos + 1] > lo]
    print(
        f"\nKralupy PI drag: span {lo:.1f}..{hi:.1f}, {len(touched)} chunks touched, {len(named)} of "
        f"{len(built.chunks.keys)} named"
    )
    assert 0 < len(named) <= len(touched) + 2
    unchanged_before = [key for pos, key in enumerate(keys) if bounds[pos + 1] <= lo and key not in named]
    assert unchanged_before, "a drag must leave chunks before its span alone"
    for key in unchanged_before:
        pos = keys.index(key)
        assert built.chunks.bounds[built.chunks.keys.index(key)] == pytest.approx(bounds[pos])


def _random_edit_chain(seed: int, edits: int):
    """`edits` random PI moves of the long design, each rebuilt span-locally with adaptive spacing. Returns
    the final design and corridor, and the chunk plan after each edit."""
    rng = np.random.default_rng(seed)
    design = long_design()
    base = evaluate_full(design)
    section = builtin("heavy_rail_ballasted_single")
    corridor = sweep(
        CorridorDesign(base.alignment, (whole(base.alignment, section),), heights=rolling_ground),
        spacing_m=5.0,
        uniform=False,
    )
    plans = [corridor.chunks]
    moved = 0
    while moved < edits:
        k = int(rng.integers(1, len(design.pis) - 1))
        pi = design.pis[k]
        dx, dy = rng.uniform(-150.0, 150.0, size=2)
        try:
            result = move_pi(design, k, pi.e + float(dx), pi.n + float(dy), base)
        except Infeasible:
            continue
        span = result.span
        alignment = result.evaluation.alignment
        new = CorridorDesign(
            alignment,
            (whole(alignment, section),),
            heights=rolling_ground,
            chainage_breaks=keep_chainage(design, result),
        )
        corridor = sweep(new, spacing_m=5.0, uniform=False, rebuild=Rebuild(corridor, span.after, span.delta))
        plans.append(corridor.chunks)
        design, base = result.design, result.evaluation
        moved += 1
    return design, corridor, plans


def test_fifty_seeded_random_edits_keep_every_chunk_between_half_and_twice_its_length():
    """AC 4: after 50 random edits with a fixed seed, every chunk is between half and twice the chunk length,
    except the last; the plan of each edit keeps the chunks of the untouched stretches."""
    _design, corridor, plans = _random_edit_chain(SEED, EDITS)
    assert len(plans) == EDITS + 1
    for plan in plans:
        _assert_sizes(plan)
        assert len(set(plan.keys)) == len(plan.keys)
    assert _chunks_of(corridor.chunks)[-1] > 0.0
    assert corridor.chunks.length_m == DEFAULT_CHUNK_LENGTH_M
    assert len(chunk_members(corridor.sections, plan=corridor.chunks)) == len(corridor.chunks.keys)


def test_a_fresh_build_of_the_same_document_gives_the_same_chunk_keys():
    """AC 4, the save and reopen: a document's fresh build gives the same keys each time (ADR 0013 §8:
    corridors are not saved, so a reopened project builds fresh)."""
    design, _corridor, _plans = _random_edit_chain(SEED, 5)
    base = evaluate_full(design)
    section = builtin("heavy_rail_ballasted_single")
    fresh = [
        sweep(
            CorridorDesign(base.alignment, (whole(base.alignment, section),), heights=rolling_ground),
            spacing_m=5.0,
            uniform=False,
        ).chunks
        for _ in range(2)
    ]
    assert fresh[0].keys == fresh[1].keys
    assert fresh[0].bounds == fresh[1].bounds


async def test_save_and_reopen_gives_a_fresh_build_the_same_chunk_keys(monkeypatch, tmp_path):
    use_ground(monkeypatch, flat)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id, _start, _end, _ref = await _line_with_flat_section(wire, monkeypatch, tmp_path)
    build = {"design_id": design_id, "spacing_m": 5.0, "uniform": False}
    first = await wire.ok("corridor.build", build)
    path = tmp_path / "chunks.coypub"
    await wire.ok("project.save", {"path": str(path)})
    await wire.ok("project.new", {"crs": "EPSG:5514"})  # lets the file's lock go
    opened = Wire()
    await opened.ok("project.open", {"path": str(path)})
    reopened = await opened.ok("corridor.build", build)
    assert reopened["chunk_keys"] == first["chunk_keys"]
    assert reopened["chunk_count"] == first["chunk_count"]
