"""The quantity engine's wire messages (T-211 B, ADR 0027 §1 and §4): `quantities.compute`, a job that
computes a variant's records; `quantities.get`, which answers the grouping of the newest result; the
`quantities.updated` event; and `quantities.compare` (T-212 B, ADR 0027 §7), which sets two variants' results
side by side. `QUANTITY_METHODS` joins the method table through `messages.FEATURE_METHODS`, and
`QUANTITY_EVENTS` through the event table. This module imports `spec.py` only.

The keys of `group_by` and `filters` are the engine's keys (`wbs`, `track`, `range`, `variant`, `status`,
`stage`, `mode`, `code`). The WBS key takes its depth as `wbs:<n>`. A breakpoint splits the records of one
track before they are grouped (ADR 0027 §4).
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, EventSpec, MethodSpec, Stability

_READ_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)


class QuantitiesComputeParams(msgspec.Struct, frozen=True):
    variant: str | None = None  # the variant to compute; null is the active one, which it must be (T-167)
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class QuantitiesComputeResult(msgspec.Struct, frozen=True):
    variant_id: str
    history_position: int  # the position the records were computed at; an undo finds them again
    record_count: int
    not_measured_count: int  # the entries of `not_measured`: the entities and parts not measured
    cached: bool  # true when a result of this variant and position was already held
    section_hashes: tuple[str, ...]  # the SHA-256 of each section a corridor read, sorted


class QuantityFilterDTO(msgspec.Struct, frozen=True):
    # a grouping key: `wbs`, `wbs:<n>`, `track`, `range`, `variant`, `status`, `stage`, `mode`, `code`
    key: str
    values: tuple[str, ...] = ()  # the values the key takes (a code may end with `*`)
    station_range: tuple[float, float] | None = None  # for `range`: the records lying within [from, to]


class QuantityBreakpointsDTO(msgspec.Struct, frozen=True):
    track: str  # the design id of the track the stations lie on
    stations: tuple[float, ...]  # absolute stations, in metres


class QuantitiesGetParams(msgspec.Struct, frozen=True):
    variant: str | None = None  # null is the active variant, as `quantities.compute`
    group_by: tuple[str, ...] = ()  # the keys in order; empty gives the total alone
    filters: tuple[QuantityFilterDTO, ...] = ()
    breakpoints: QuantityBreakpointsDTO | None = None  # applied before grouping (ADR 0027 §4)
    include_records: bool = False  # True adds the records (after the split, when there is one)


class MeasureRulesDTO(msgspec.Struct, frozen=True):
    """The project's measuring rules (T-322), as the settings of these names hold them."""

    fill_from: str = "original_ground"  # `measure.fill_from`: or `stripped_ground`
    ballast_sleepers: str = "included"  # `measure.ballast_sleepers`: or `deducted`


class OtherValueDTO(msgspec.Struct, frozen=True):
    """The same quantity by another value of the measuring rule it depends on (T-322)."""

    basis: str
    value: float


class QuantityGroupSumDTO(msgspec.Struct, frozen=True):
    code: str
    dimension: str  # length, area, volume, mass or count
    value: float  # SI units
    count: int  # how many records were summed
    # the measuring rule's value the records follow, empty where none depends on a rule, and the same sum by
    # the rule's other values (T-322)
    basis: str = ""
    other: tuple[OtherValueDTO, ...] = ()


class QuantityGroupDTO(msgspec.Struct, frozen=True):
    labels: tuple[str, ...]  # one per key, `unassigned` or `no station` where a value is missing
    sums: tuple[QuantityGroupSumDTO, ...]
    count: int


class QuantityRecordDTO(msgspec.Struct, frozen=True):
    entity_id: str
    lineage: str
    code: str
    dimension: str
    value: float
    track_id: str | None
    s_from: float | None
    s_to: float | None
    status: str | None
    stage_id: str | None
    wbs_code: str | None
    mode: str | None
    source: str
    basis: str = (
        ""  # the measuring rule's value `value` follows; empty for a quantity no rule changes (T-322)
    )
    other: tuple[OtherValueDTO, ...] = ()
    # of a ballast bed: whose volume its sleepers have, `section` (its `sleeper_volume`), `mass` (its
    # `sleeper_mass` at the density of concrete or steel) or `drawn`
    sleepers: str = ""


class QuantityNotMeasuredDTO(msgspec.Struct, frozen=True):
    key: str  # the entity's id, or the part's key (a pier: `<structure id>/pier/<index>`)
    entity_id: str
    kind: str  # the entity's kind, or `corridor` for a part of a design's corridor
    # `no_measure` (the kind declares no measure), `no_ground` (a pier with no ground under it) or why a
    # design with sections has no current corridor, so its layers and earthworks are not measured (T-317):
    # `no_terrain` (a terrain of the project is not available, T-302), `corridor_not_built` or
    # `corridor_stale` (built from an earlier design, section or terrain). `structure`: the corridor's layers
    # over the length a structure clears (T-322)
    reason: str
    length_m: float | None = None  # how much of it, where that is a length


class QuantityNoteDTO(msgspec.Struct, frozen=True):
    """What to know of a design's corridor before using its quantities (T-317): its second track is missing
    or lies elsewhere than its section declares. `message` is the English of `key`."""

    entity_id: str  # the design
    key: str
    message: str
    args: dict[str, str | float] = {}


class QuantitiesGetResult(msgspec.Struct, frozen=True):
    variant_id: str
    history_position: int | None  # the position of the result answered; null when no run has finished
    stale: bool  # true unless the result is of the current history position (a run must finish to clear it)
    keys: tuple[str, ...]
    groups: tuple[QuantityGroupDTO, ...]
    total: tuple[QuantityGroupSumDTO, ...]
    count: int
    not_measured: tuple[QuantityNotMeasuredDTO, ...] = ()
    records: tuple[QuantityRecordDTO, ...] = ()
    notes: tuple[QuantityNoteDTO, ...] = ()  # of the active variant's current corridors (T-317)
    rules: MeasureRulesDTO = MeasureRulesDTO()  # the measuring rules the values follow (T-322)
    # the volume of the whole result by each value of each rule, whatever the grouping and the filters: the
    # fill from either ground, then the ballast beds with and without the space of the sleepers
    rule_totals: tuple[OtherValueDTO, ...] = ()
    # the volume of the junctions' own ballast beds, which `rule_totals` holds by either value: they keep the
    # space of their bearers
    junction_beds: float = 0.0
    # whose volume the deducted sleepers have, over all records: each value of a record's `sleepers` found
    sleepers: tuple[str, ...] = ()
    # the project's rules now, which a stale result may not follow yet
    project_rules: MeasureRulesDTO = MeasureRulesDTO()


class QuantitiesCompareParams(msgspec.Struct, frozen=True):
    variant_a: str  # the variant compared from
    variant_b: str  # the variant compared to: a difference is `b − a`
    group_by: tuple[str, ...] = ()  # the keys of `quantities.get`; empty gives one group
    filters: tuple[QuantityFilterDTO, ...] = ()
    with_amounts: bool = False  # true prices both sides with the active price list


class QuantityCompareSumDTO(msgspec.Struct, frozen=True):
    code: str
    dimension: str  # length, area, volume, mass or count
    a: float  # SI units: the sum of `a`'s records
    b: float
    difference: float  # b − a


class QuantityCompareRowDTO(msgspec.Struct, frozen=True):
    lineage: str  # the pair's lineage: an object copied into a variant keeps its original's
    code: str
    dimension: str
    a: float  # 0 when the pair is in `b` only
    b: float  # 0 when the pair is in `a` only
    difference: float


class QuantityCompareGroupDTO(msgspec.Struct, frozen=True):
    labels: tuple[str, ...]  # one per key, as `quantities.get` labels a group
    sums: tuple[QuantityCompareSumDTO, ...]
    rows: tuple[QuantityCompareRowDTO, ...]  # the pairs `(lineage, code)` of the group


class QuantityCompareAmountDTO(msgspec.Struct, frozen=True):
    labels: tuple[str, ...]
    code: str  # the price item's code
    name: str
    unit: str
    quantity_a: str  # decimal texts, as `estimate.get` gives them; zero on a side without the line
    quantity_b: str
    amount_a: str
    amount_b: str
    difference: str  # amount_b − amount_a, exact


class QuantitiesCompareResult(msgspec.Struct, frozen=True):
    variant_a: str
    variant_b: str
    history_position_a: int  # the position of each side's result
    history_position_b: int
    stale: bool  # true when either side's result is not of the current history position
    keys: tuple[str, ...]
    groups: tuple[QuantityCompareGroupDTO, ...]
    total: tuple[QuantityCompareSumDTO, ...]
    amounts: tuple[QuantityCompareAmountDTO, ...] = ()  # with `with_amounts` only
    pricelist_hash: str | None = None  # the active list the amounts come from
    currency: str | None = None
    amount_total_a: str | None = None  # each side's estimate total, adjustments included
    amount_total_b: str | None = None
    amount_total_difference: str | None = None
    rules: MeasureRulesDTO = MeasureRulesDTO()  # the measuring rules both sides follow (T-322)


class QuantitiesUpdatedEvent(msgspec.Struct, frozen=True):
    """Sent to every connection of the session when a `quantities.compute` run finishes."""

    variant_id: str
    history_position: int


QUANTITY_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="quantities.compute",
        summary=(
            "Compute the quantity records of the active variant (ADR 0027 §1): the track lengths, the "
            "corridor earthworks, layers and surfaces, the sections' quantities, the junctions and "
            "structures, and the items with their counts and quantities. The computation runs as a job, "
            "with progress per measure family. Its result is cached by the variant, the history position "
            "and the WBS template, so a run for a cached key answers from the cache. Derived data: it "
            "leaves the project clean."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=QuantitiesComputeParams,
        result=QuantitiesComputeResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY),
    ),
    MethodSpec(
        name="quantities.get",
        summary=(
            "The grouping of the newest quantity result of `variant` (null: the active variant), by the "
            "keys in `group_by`, filtered by `filters`, with a `breakpoints` split applied first. `stale` is "
            "true unless the result is of the current history position; a result of an earlier position "
            "(after an undo, or after an edit) is answered with `stale` set. A variant that is not the "
            "active one answers the result it held when it was computed; a variant that holds no result is "
            "refused with the key "
            "`quantities.no_result`. The active variant with no result is answered empty. Records are sent "
            "only with `include_records`. `not_measured` lists the entities whose kind declares no measure, "
            "and the piers with no ground under them, each with its key and reason."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=QuantitiesGetParams,
        result=QuantitiesGetResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="quantities.compare",
        summary=(
            "Two variants' quantities side by side (ADR 0027 §7): each side's newest held result, grouped "
            "by `group_by` and filtered by `filters`, its records paired by `(lineage, code)` within a "
            "group, so that an object copied into a variant compares with its original. Per group, the sum "
            "of each code in `a` and in `b` and the difference `b − a`, and the pairs; a pair or a group on "
            "one side only shows zero for the other. With `with_amounts`, the lines of each side's estimate "
            "with the active price list and their exact differences. A variant that holds no result is "
            "refused with `E_NOT_FOUND` and the key `quantities.compare_missing`; a stale result sets "
            "`stale`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=QuantitiesCompareParams,
        result=QuantitiesCompareResult,
        errors=_READ_ERRORS,
    ),
)

QUANTITY_EVENTS: tuple[EventSpec, ...] = (
    EventSpec(
        name="quantities.updated",
        summary=(
            "Sent to every connection of the session when a `quantities.compute` run finishes: the variant "
            "and the history position it computed. `quantities.get` then answers it without `stale`."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=QuantitiesUpdatedEvent,
    ),
)
