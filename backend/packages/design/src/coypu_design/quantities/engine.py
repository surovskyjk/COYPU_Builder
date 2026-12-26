"""The quantity engine (T-211 contract 1, ADR 0027 §1): a variant's quantity records from a `QuantityView`.

`compute` is pure and reads the model only through the view. It produces one record per measure of each
track design, corridor and placed object (see `measures_track` and `measures_items`), sorted by entity,
code and station, and lists the entities that declare no measure in this run. The result is keyed by the
history position the view reports, so that the caller can cache it (ADR 0013 §4)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.context import Context
from coypu_design.quantities.junction_ballast import junction_ballast
from coypu_design.quantities.measures_cables import cable_records
from coypu_design.quantities.measures_items import item_records
from coypu_design.quantities.measures_junctions import junction_records
from coypu_design.quantities.measures_structures import structure_records, unmeasured_piers
from coypu_design.quantities.measures_track import corridor_records, structure_length, track_records
from coypu_design.quantities.records import (
    REASON_NO_MEASURE,
    REASON_STRUCTURE,
    NotMeasured,
    Quantity,
    QuantityResult,
)
from coypu_design.quantities.view import (
    KIND_CABLES,
    KIND_DESIGN,
    KIND_GENERATOR,
    KIND_JUNCTION,
    KIND_OBJECT,
    KIND_STRUCTURE,
    QuantityView,
)
from coypu_kernel.messages import keyed

TRACK: Final = "track"
CORRIDOR: Final = "corridor"
ITEMS: Final = "items"
JUNCTIONS: Final = "junctions"
STRUCTURES: Final = "structures"
CABLES: Final = "cables"
ALL_MEASURES: Final = frozenset({TRACK, CORRIDOR, ITEMS, JUNCTIONS, STRUCTURES, CABLES})
FAMILIES: Final = (TRACK, CORRIDOR, ITEMS, JUNCTIONS, STRUCTURES, CABLES)
"""The families in the order a run computes them."""
"""The measure families: Part A's tracks, corridors and items, and Part B's junctions and structures (ADR 0027
§2), and the cables' (T-282)."""


def _check(measures: Iterable[str]) -> frozenset[str]:
    chosen = frozenset(measures)
    unknown = sorted(chosen - ALL_MEASURES)
    if unknown:
        raise keyed(MESSAGES, "quantities.unknown_measure", name=unknown[0])
    return chosen


def _sort_key(record: Quantity) -> tuple:
    return (
        record.entity_id,
        record.code,
        record.s_from is None,
        0.0 if record.s_from is None else record.s_from,
        0.0 if record.s_to is None else record.s_to,
        "" if record.track_id is None else record.track_id,
        record.dimension,
        record.value,
        record.source,
    )


def _not_measured(view: QuantityView) -> tuple[NotMeasured, ...]:
    found: list[NotMeasured] = []
    for entity in view.entities():
        if entity.kind in (KIND_OBJECT, KIND_GENERATOR, KIND_JUNCTION, KIND_STRUCTURE, *KIND_CABLES):
            continue
        if entity.kind == KIND_DESIGN and not entity.generated:
            continue
        found.append(NotMeasured(entity.entity_id, entity.entity_id, entity.kind, REASON_NO_MEASURE))
    found.extend(unmeasured_piers(view.structures()))
    for track in view.tracks():
        fact = view.corridor(track.entity_id)
        length = 0.0 if fact is None else structure_length(fact)
        if length > 0.0:
            key = f"{track.entity_id}/corridor/structure"
            found.append(NotMeasured(key, track.entity_id, CORRIDOR, REASON_STRUCTURE, length))
    return tuple(sorted(found, key=lambda item: item.key))


Progress = Callable[[str, int, int], None]
"""(phase, done, total) after each measure family: the phase is the family's name."""
Checkpoint = Callable[[], None]
"""Called between the steps of a run; it raises to stop the run (a cancelled job)."""


def compute(
    view: QuantityView,
    variant_id: str,
    *,
    measures: Iterable[str] = ALL_MEASURES,
    progress: Progress | None = None,
    checkpoint: Checkpoint | None = None,
) -> QuantityResult:
    """The quantity records of `variant_id`, from `view`, for the measure families in `measures` (all by
    default). Raises a keyed `MessageError` for an unknown family or a quantity of a dimension the records
    cannot hold. `checkpoint` is called before each family and each track's corridor, and `progress` after
    each family; a job passes its cancel check and its progress sender (T-211 B)."""
    chosen = _check(measures)
    ctx = Context.of(view, variant_id)
    records: list[Quantity] = []
    hashes: set[str] = set()
    tracks = view.tracks()
    families = [family for family in FAMILIES if family in chosen]

    def step(family: str, done: int) -> None:
        if progress is not None:
            progress(family, done, len(families))

    for done, family in enumerate(families):
        if checkpoint is not None:
            checkpoint()
        if family == TRACK:
            records.extend(track_records(ctx, tracks))
        elif family == CORRIDOR:
            junctions = {track.entity_id: track.junctions for track in tracks}
            for track in tracks:
                if checkpoint is not None:
                    checkpoint()
                fact = view.corridor(track.entity_id)
                if fact is None:
                    continue
                found, used = corridor_records(ctx, track, fact, checkpoint, junctions)
                records.extend(found)
                hashes.update(used)
        elif family == ITEMS:
            records.extend(item_records(ctx, view.objects()))
        elif family == JUNCTIONS:
            placed = view.junctions()
            corridors = {t.entity_id: fact for t in tracks if (fact := view.corridor(t.entity_id))}
            ballast = junction_ballast(placed, tracks, corridors) if placed else {}
            records.extend(junction_records(ctx, placed, ballast))
        elif family == CABLES:
            records.extend(cable_records(ctx, view.cables()))
        else:
            records.extend(structure_records(ctx, view.structures()))
        step(family, done + 1)
    template = view.wbs_template
    return QuantityResult(
        variant_id=variant_id,
        history_position=view.history_position,
        records=tuple(sorted(records, key=_sort_key)),
        not_measured=_not_measured(view),
        wbs_template_hash=None if template is None else template.hash,
        section_hashes=tuple(sorted(hashes)),
        rules=view.measure_rules,
    )
