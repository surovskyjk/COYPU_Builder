"""The quantity engine (T-211 contract 1, ADR 0027 §1): a variant's quantity records from a `QuantityView`.

`compute` is pure and reads the model only through the view. It produces one record per measure of each
track design, corridor and placed object (see `measures_track` and `measures_items`), sorted by entity,
code and station, and lists the entities that declare no measure in this run. The result is keyed by the
history position the view reports, so that the caller can cache it (ADR 0013 §4)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.context import Context
from coypu_design.quantities.measures_items import item_records
from coypu_design.quantities.measures_track import corridor_records, track_records
from coypu_design.quantities.records import NotMeasured, Quantity, QuantityResult
from coypu_design.quantities.view import KIND_DESIGN, KIND_GENERATOR, KIND_OBJECT, QuantityView
from coypu_kernel.messages import keyed

TRACK: Final = "track"
CORRIDOR: Final = "corridor"
ITEMS: Final = "items"
ALL_MEASURES: Final = frozenset({TRACK, CORRIDOR, ITEMS})
"""The measure families of Part A. Part B adds junctions and structures (ADR 0027 §2)."""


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
        if entity.kind in (KIND_OBJECT, KIND_GENERATOR):
            continue
        if entity.kind == KIND_DESIGN and not entity.generated:
            continue
        found.append(NotMeasured(entity.entity_id, entity.kind))
    return tuple(sorted(found, key=lambda item: item.entity_id))


def compute(
    view: QuantityView,
    variant_id: str,
    *,
    measures: Iterable[str] = ALL_MEASURES,
) -> QuantityResult:
    """The quantity records of `variant_id`, from `view`, for the measure families in `measures` (all by
    default). Raises a keyed `MessageError` for an unknown family or a quantity of a dimension the
    records cannot hold."""
    chosen = _check(measures)
    ctx = Context.of(view, variant_id)
    records: list[Quantity] = []
    hashes: set[str] = set()
    tracks = view.tracks()
    if TRACK in chosen:
        records.extend(track_records(ctx, tracks))
    if CORRIDOR in chosen:
        for track in tracks:
            fact = view.corridor(track.entity_id)
            if fact is None:
                continue
            found, used = corridor_records(ctx, track, fact)
            records.extend(found)
            hashes.update(used)
    if ITEMS in chosen:
        records.extend(item_records(ctx, view.objects()))
    template = view.wbs_template
    return QuantityResult(
        variant_id=variant_id,
        history_position=view.history_position,
        records=tuple(sorted(records, key=_sort_key)),
        not_measured=_not_measured(view),
        wbs_template_hash=None if template is None else template.hash,
        section_hashes=tuple(sorted(hashes)),
    )
