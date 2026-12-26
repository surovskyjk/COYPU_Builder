"""The check registry and the run (ADR 0021 §2 and §4).

A check is a pure function of a document view, the active packs and an optional span. Each declares its
family, the entity kinds it reads, the limit names it needs and whether it can run on a station span. A
check whose limit the active pack lacks is skipped, and the result reports it in `not_checked`: it never
passes.

`run(view, pack, span=None)` runs every registered check on every design of the view. With a span (a live run
after a commit), only the span-local checks run, and the result holds only the issues whose station range
meets the span. A check computes each issue from the whole design, never from the span alone, so a live run
gives exactly the issues of a full run that meet its span.

**Existing conditions (T-252).** An issue of a check that reads only alignment designs (`Check.reads` is
`{"alignment_design"}`), all of whose objects are `existing` designs, is a `warning` with `existing: true` in
its args: the project finds that geometry and did not make it. Any other check, and an issue that names a
design of any other status, keeps its severity. The rule is applied here, where `run` collects a check's
issues, so the live checks and the full run agree.

**Building rules (T-285).** A check marked `optional` measures a limit that few packs give: a pack without it
runs no check and names none, where any other check reports `not_checked`. An issue whose pack entry is marked
`typical` is a `warning`, since no cited rule stands behind the value; `SETTINGS` names the entries that are
settings of the application, whose issues keep their severity.

**Track categories (T-285).** A design may have a category (`main`, `siding`, ...). The pack of its mode is
then read as `RulePack.in_category` gives it, for every check of that design.

`DocumentView` is what a check reads: the designs by id, their evaluations, their mode, the reference of a
derived track, and a design's line speed when it has one, and the objects (T-203): placed and generated
objects, structures and platforms as `objects.CheckObject`, numbers only. The server implements it over the
project.

**Imported alignments (T-256).** A check whose `subject` is `import` runs once per imported alignment of the
view (`imports`), not per design, and only in a full run: an import does not change on a design command. It
reads the alignment as it was imported, and the view's kink threshold (`kink_deg`, None for the default).

**Networks (T-317, T-330).** A check whose `subject` is `cables` or `drainage` runs once in a full run, on the
cables of the view (`cables()`), under the mode whose pack gives its limit (`checks.cables`).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Iterator, Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final, Protocol

import numpy as np

from coypu_design.alignment.alignment_design import AlignmentDesign, Evaluation
from coypu_design.alignment.parallel import cross_stations
from coypu_design.checks.issues import (
    CORRIDOR_MISSING,
    EXISTING_ARG,
    NO_LIMIT,
    NO_PACK,
    CheckResult,
    Issue,
    NotChecked,
    SpanRange,
    issue_id,
)
from coypu_design.checks.objects import CheckObject, CrossingRecord, JunctionExtent, WidthSpan
from coypu_design.checks.outcomes import Recorder, outcomes
from coypu_design.checks.speed import DEFICIENCY
from coypu_design.rules.pack import RulePack

if TYPE_CHECKING:
    from coypu_design.sections.sweep import Corridor
    from coypu_kernel.geometry.alignment import Alignment

OVERLAP_EPS_M: Final = 1e-6
DESIGN_ARG: Final = "design"
EXISTING: Final = "existing"
NEW: Final = "new"
ALIGNMENT_ONLY: Final = frozenset({"alignment_design"})
DESIGN_SUBJECT: Final = "design"
IMPORT_SUBJECT: Final = "import"
CABLE_SUBJECT: Final = "cables"
DRAINAGE_SUBJECT: Final = "drainage"
NETWORK_SUBJECTS: Final = (CABLE_SUBJECT, DRAINAGE_SUBJECT)
"""The subjects a full run checks once, on the variant's network, and not design by design."""
SETTINGS: Final = frozenset({"clash.tolerance", "clearance.min"})
"""The pack entries that are settings of the application, not rules: `typical` does not soften
their issues."""


class DocumentView(Protocol):
    """The document as the checks read it."""

    @property
    def revision(self) -> int | None: ...

    def design_ids(self) -> Sequence[str]:
        """The ids of the designs to check, in a fixed order."""
        ...

    def design(self, design_id: str) -> AlignmentDesign: ...

    def evaluation(self, design_id: str) -> Evaluation | None:
        """The design's evaluation; None for a design that cannot be built (it is not checked)."""
        ...

    def mode(self, design_id: str) -> str: ...

    def reference(self, design_id: str) -> str | None:
        """The design a derived track follows, by id; None for a design that is not a derived track."""
        ...

    def line_speed_kmh(self, design_id: str) -> float | None:
        """The design's line speed; None when it has none, so the permitted speed applies."""
        ...

    def objects(self) -> Sequence[CheckObject]:
        """The objects the gauge and clash checks read, in a fixed order (T-203)."""
        ...

    def corridor(self, design_id: str) -> Corridor | None:
        """The design's corridor, from its current build (T-179 Part B); None when it has no current build, so
        the earthworks checks report it not checked."""
        ...

    def junctions(self) -> Sequence[JunctionExtent]:
        """The junctions' stations on their tracks, in a fixed order (T-203 Part B)."""
        ...

    def status(self, design_id: str) -> str:
        """The design's status at the revision checked: `existing`, `new`, `modified` or `to_be_removed`
        (T-252)."""
        ...

    def junction_leg(self, design_id: str) -> str | None:
        """The junction whose generated leg the design is, by id; None for a design that is not a leg
        (T-252)."""
        ...

    def continues_from(self, design_id: str) -> str | None:
        """The generated leg the design continues from (T-187), by design id; None when it continues from none
        (T-252)."""
        ...

    def bound_by(self, design_id: str) -> str | None:
        """The design whose regions bind this one as a target, such as a double track's other track, when it
        has no regions of its own; None otherwise (T-261)."""
        ...

    def category(self, design_id: str) -> str:
        """The design's track category (T-285); empty for a design without one."""
        ...

    def station_ranges(self, design_id: str) -> Sequence[tuple[float, float]]:
        """The design's ranges that lie in a railway station, in station order (T-285)."""
        ...

    def crossings(self) -> Sequence[CrossingRecord]:
        """The level crossings placed by rule, in a fixed order (T-285)."""
        ...

    def road_widths(self, design_id: str) -> Sequence[WidthSpan]:
        """A road design's carriageway width along it, where a section gives it (T-285)."""
        ...


@dataclass(frozen=True)
class StaticView:
    """A `DocumentView` over evaluations held in memory, and the objects as a field (T-203; empty by default,
    so a view of designs alone checks no object). A design without a status is `new` (T-252)."""

    evaluations: Mapping[str, Evaluation]
    references: Mapping[str, str] = field(default_factory=dict)
    line_speeds: Mapping[str, float] = field(default_factory=dict)
    revision: int | None = None
    objects: Sequence[CheckObject] = ()
    corridors: Mapping[str, Corridor] = field(default_factory=dict)
    junction_extents: Sequence[JunctionExtent] = ()
    statuses: Mapping[str, str] = field(default_factory=dict)
    legs: Mapping[str, str] = field(default_factory=dict)  # a generated leg's design id -> its junction's id
    continuations: Mapping[str, str] = field(default_factory=dict)  # a design id -> the leg it continues
    imports: Mapping[str, Alignment] = field(default_factory=dict)  # the imported alignments by id (T-256)
    kink_deg: float | None = None  # the kink threshold of the imports; None for the default (T-256)
    owners: Mapping[str, str] = field(default_factory=dict)  # a bound design's id -> the design binding it
    categories: Mapping[str, str] = field(default_factory=dict)  # a design's track category (T-285)
    stations: Mapping[str, Sequence[tuple[float, float]]] = field(default_factory=dict)  # station ranges
    crossing_records: Sequence[CrossingRecord] = ()
    widths: Mapping[str, Sequence[WidthSpan]] = field(default_factory=dict)  # a road's carriageway

    def design_ids(self) -> Sequence[str]:
        return sorted(self.evaluations)

    def status(self, design_id: str) -> str:
        return self.statuses.get(design_id, NEW)

    def junction_leg(self, design_id: str) -> str | None:
        return self.legs.get(design_id)

    def continues_from(self, design_id: str) -> str | None:
        return self.continuations.get(design_id)

    def bound_by(self, design_id: str) -> str | None:
        return self.owners.get(design_id)

    def category(self, design_id: str) -> str:
        return self.categories.get(design_id, "")

    def station_ranges(self, design_id: str) -> Sequence[tuple[float, float]]:
        return self.stations.get(design_id, ())

    def crossings(self) -> Sequence[CrossingRecord]:
        return tuple(self.crossing_records)

    def road_widths(self, design_id: str) -> Sequence[WidthSpan]:
        return self.widths.get(design_id, ())

    def corridor(self, design_id: str) -> Corridor | None:
        return self.corridors.get(design_id)

    def junctions(self) -> Sequence[JunctionExtent]:
        return tuple(self.junction_extents)

    def design(self, design_id: str) -> AlignmentDesign:
        return self.evaluations[design_id].design

    def evaluation(self, design_id: str) -> Evaluation | None:
        return self.evaluations.get(design_id)

    def mode(self, design_id: str) -> str:
        return str(self.evaluations[design_id].design.mode)

    def reference(self, design_id: str) -> str | None:
        return self.references.get(design_id)

    def line_speed_kmh(self, design_id: str) -> float | None:
        return self.line_speeds.get(design_id)


def view_objects(view: DocumentView) -> tuple[CheckObject, ...]:
    """The objects of a view: its `objects()`, or a `StaticView`'s `objects` field; none for a view that has
    neither."""
    found = getattr(view, "objects", ())
    if callable(found):
        found = found()
    return tuple(found)


def view_corridor(view: DocumentView, design_id: str) -> Corridor | None:
    """The corridor of a design in a view, or None; a view without corridors has none (T-203 Part B)."""
    found = getattr(view, "corridor", None)
    return None if found is None else found(design_id)


def view_corridor_reason(view: DocumentView, design_id: str) -> str:
    """Why a design of the view has no current corridor (T-317): the view's own reason, or that none is
    built."""
    found = getattr(view, "corridor_reason", None)
    return (None if found is None else found(design_id)) or CORRIDOR_MISSING


def view_junctions(view: DocumentView) -> tuple[JunctionExtent, ...]:
    """The junction extents of a view; none for a view that holds none."""
    found = getattr(view, "junctions", ())
    if callable(found):
        found = found()
    return tuple(found)


def view_status(view: DocumentView, design_id: str) -> str:
    """A design's status in a view; `new` for a view that holds no status."""
    found = getattr(view, "status", None)
    return NEW if found is None else str(found(design_id))


def view_leg(view: DocumentView, design_id: str) -> str | None:
    """The junction whose generated leg a design is, or None; none for a view that holds no legs."""
    found = getattr(view, "junction_leg", None)
    return None if found is None else found(design_id)


def view_continues(view: DocumentView, design_id: str) -> str | None:
    """The leg a design continues from, or None; none for a view that holds no continuations."""
    found = getattr(view, "continues_from", None)
    return None if found is None else found(design_id)


def view_imports(view: DocumentView) -> Mapping[str, Alignment]:
    """The imported alignments of a view by id, in id order; none for a view that holds none (T-256)."""
    found = getattr(view, "imports", None)
    if callable(found):
        found = found()
    return {} if found is None else dict(sorted(found.items()))


def view_kink_deg(view: DocumentView) -> float | None:
    """The kink threshold of a view's imports; None for the default (T-256)."""
    found = getattr(view, "kink_deg", None)
    if callable(found):
        found = found()
    return None if found is None else float(found)


def view_bound_by(view: DocumentView, design_id: str) -> str | None:
    """The design whose regions bind this one, or None; none for a view that holds no bindings (T-261)."""
    found = getattr(view, "bound_by", None)
    return None if found is None else found(design_id)


def view_category(view: DocumentView, design_id: str) -> str:
    """A design's track category, or empty; empty for a view that holds none (T-285)."""
    found = getattr(view, "category", None)
    return "" if found is None else str(found(design_id) or "")


def view_station_ranges(view: DocumentView, design_id: str) -> tuple[tuple[float, float], ...]:
    """A design's station ranges, in order; none for a view that holds none (T-285)."""
    found = getattr(view, "station_ranges", None)
    return () if found is None else tuple((float(a), float(b)) for a, b in found(design_id))


def view_crossings(view: DocumentView) -> tuple[CrossingRecord, ...]:
    """The level crossings placed by rule; none for a view that holds none (T-285)."""
    found = getattr(view, "crossings", None)
    return () if found is None else tuple(found())


def view_road_widths(view: DocumentView, design_id: str) -> tuple[WidthSpan, ...]:
    """A road's carriageway widths; none for a view that holds none (T-285)."""
    found = getattr(view, "road_widths", None)
    return () if found is None else tuple(found(design_id))


class Context:
    """What a check reads while it runs: the view, the pack of each mode, the span, and where it reports the
    limits it lacked. `checkpoint` raises when the run is cancelled."""

    def __init__(
        self,
        view: DocumentView,
        packs: Mapping[str, RulePack],
        span: tuple[SpanRange, ...] | None,
        checkpoint: Callable[[], None] | None = None,
        memo: MutableMapping[object, object] | None = None,
    ) -> None:
        self.view = view
        self.packs = packs
        self.span = span
        self.missing: set[NotChecked] = set()
        self.cache: dict[object, object] = {}
        # What a check keeps from one run to the next (T-196): the caller holds it, the checks read and
        # refresh it. A check must give the same issues with it as without it.
        self.memo = memo
        self.category = ""  # of the design whose checks run
        # What the checks of a full run say of each rule (T-293), under the mode and the design they run on.
        self.record = Recorder() if span is None else None
        self.running: tuple[str, str] = ("", "")
        self._checkpoint = checkpoint

    def checkpoint(self) -> None:
        if self._checkpoint is not None:
            self._checkpoint()

    def pack(self, mode: str) -> RulePack | None:
        """The pack of a mode, as the category of the design whose checks run reads it (T-285)."""
        found = self.packs.get(mode)
        if found is None or not self.category or not found.categories:
            return found
        key = ("category", mode, self.category)
        if key not in self.cache:
            self.cache[key] = found.in_category(self.category)
        return self.cache[key]  # type: ignore[return-value]

    def given(self, name: str, mode: str, speed_kmh: float | None = None) -> float | None:
        """The limit `name` where the pack gives it, else None, reporting nothing: what an `optional` check
        reads (T-285)."""
        pack = self.pack(mode)
        return None if pack is None else pack.limit(name, mode, speed_kmh)

    def objects(self) -> tuple[CheckObject, ...]:
        """The view's objects, read once per run."""
        key = ("objects",)
        if key not in self.cache:
            self.cache[key] = view_objects(self.view)
        return self.cache[key]  # type: ignore[return-value]

    def corridor(self, design_id: str) -> Corridor | None:
        """The design's corridor, read once per run."""
        key = ("corridor", design_id)
        if key not in self.cache:
            self.cache[key] = view_corridor(self.view, design_id)
        return self.cache[key]  # type: ignore[return-value]

    def junctions(self) -> tuple[JunctionExtent, ...]:
        """The view's junction extents, read once per run."""
        key = ("junctions",)
        if key not in self.cache:
            self.cache[key] = view_junctions(self.view)
        return self.cache[key]  # type: ignore[return-value]

    def not_checked(
        self, check: str, name: str, reason: str = NO_LIMIT, objects: tuple[str, ...] = ()
    ) -> None:
        """Report `check` as not run: for want of the limit `name` (`no_limit`), or for `reason` on
        `objects`."""
        self.missing.add(NotChecked(check, name, reason, tuple(objects)))
        if self.record is not None:
            mode, design_id = self.running
            self.record.skip(check, mode, name, reason, objects or ((design_id,) if design_id else ()))

    def measured(
        self,
        check: str,
        rule: str,
        value: float | None,
        limit: float | None,
        *,
        least: bool,
        unit: str,
        design: str,
        s_from: float | None = None,
        s_to: float | None = None,
    ) -> None:
        """Say what `check` measured against the pack entry `rule`, whether or not it is an issue (T-293): the
        report shows the worst. A check calls it for each value, or for the worst of an array."""
        if self.record is not None:
            place = {"design": design, "s_from": s_from, "s_to": s_to}
            self.record.measured(check, self.running[0], rule, value, limit, least=least, unit=unit, **place)

    def applied(self, check: str, rule: str = "") -> None:
        """Say that `check` held something against `rule` without one value to show (T-293)."""
        self.measured(check, rule, None, None, least=True, unit="", design="")

    def no_limit(self, check: str, name: str, mode: str) -> None:
        """Report `check` as not run for want of the limit `name`: with active packs but none for `mode`, it
        is the pack that is missing, and the entry names the mode (T-297)."""
        if self.packs and mode not in self.packs:
            self.missing.add(NotChecked(check, name, NO_PACK, (), mode))
        else:
            self.not_checked(check, name)

    def rule(self, name: str, mode: str, speed_kmh: float | None) -> str:
        """The key of the pack entry `limit` reads for `name` (T-266): `bands.<v_max_kmh>.<name>` or `name`;
        empty without a pack for the mode."""
        pack = self.pack(mode)
        return "" if pack is None else pack.limit_key(name, mode, speed_kmh)

    def gauge_rule(self, mode: str, speed_kmh: float | None) -> str:
        """The key of the outline the gauge check measures against (T-266): `gauges.<name>`, else empty."""
        pack = self.pack(mode)
        name = None if pack is None else pack.gauge_name(mode, speed_kmh)
        return "" if name is None else f"gauges.{name}"

    def limit(self, check: str, name: str, mode: str, speed_kmh: float | None) -> float | None:
        """The limit `name` at `speed_kmh`, or None after reporting the check as not checked: for the limit
        itself, or for `cant_deficiency.max` when the speed that chooses the band is unknown."""
        pack = self.pack(mode)
        value = None if pack is None else pack.limit(name, mode, speed_kmh)
        if value is None:
            unknown_speed = speed_kmh is None or math.isnan(speed_kmh)
            reason = DEFICIENCY if pack is not None and unknown_speed and pack.defines(name) else name
            self.no_limit(check, reason, mode)
        return value

    # --- the span ---------------------------------------------------------------------------------------

    def intervals(self, design_id: str, objects: Iterable[str] = ()) -> list[tuple[float, float]] | None:
        """The span on `design_id`'s stations: its own ranges, and those of the other `objects` mapped onto it
        across. None for a full run (no restriction)."""
        if self.span is None:
            return None
        return list(self._ranges(design_id, objects))

    def _ranges(self, design_id: str, objects: Iterable[str]) -> Iterator[tuple[float, float]]:
        """The span on `design_id`'s stations, its own ranges first: the others are mapped across only when
        they are asked for (T-196)."""
        assert self.span is not None
        others = set(objects) - {design_id}
        for span_id, a, b in self.span:
            if span_id == design_id:
                yield (a, b)
        for span_id, a, b in self.span:
            if span_id in others:
                mapped = self._mapped(span_id, design_id, a, b)
                if mapped is not None:
                    yield mapped

    def names(self, design_id: str, objects: Iterable[str] = ()) -> bool:
        """Whether the span has a range on `design_id`'s stations (always, for a full run): its own, or one of
        the other `objects` that can be mapped across."""
        if self.span is None:
            return True
        others = set(objects) - {design_id}
        for span_id, _a, _b in self.span:
            if span_id == design_id:
                return True
            if span_id in others and self.view.evaluation(span_id) is not None:
                if self.view.evaluation(design_id) is not None:
                    return True
        return False

    def _mapped(self, source_id: str, target_id: str, a: float, b: float) -> tuple[float, float] | None:
        key = ("mapped", source_id, target_id, a, b)
        if key not in self.cache:
            self.cache[key] = self._map(source_id, target_id, a, b)
        return self.cache[key]  # type: ignore[return-value]

    def _map(self, source_id: str, target_id: str, a: float, b: float) -> tuple[float, float] | None:
        source = self.view.evaluation(source_id)
        target = self.view.evaluation(target_id)
        if source is None or target is None:
            return None
        ends, _offsets = cross_stations(
            source.alignment.horizontal, target.alignment.horizontal, np.array([a, b], dtype=np.float64)
        )
        return float(ends.min()), float(ends.max())

    def touches(self, design_id: str) -> bool:
        """Whether the span names `design_id` itself (always, for a full run)."""
        return self.span is None or any(span_id == design_id for span_id, _a, _b in self.span)

    def meets_span(self, issue: Issue) -> bool:
        """Whether an issue's station range meets the span (always, for a full run)."""
        design_id = str(issue.args.get(DESIGN_ARG, issue.objects[0] if issue.objects else ""))
        if self.span is None:
            return True
        if issue.s_from is None or issue.s_to is None:
            return self.names(design_id, issue.objects)
        return any(
            issue.s_from <= b + OVERLAP_EPS_M and issue.s_to >= a - OVERLAP_EPS_M
            for a, b in self._ranges(design_id, issue.objects)
        )


CheckFn = Callable[[Context, str], Iterable[Issue]]


@dataclass(frozen=True)
class Check:
    """A registered check: its id, its family, the entity kinds it reads, the limits it needs, whether it can
    run on a span, and its function, called once per design, or once per imported alignment when its
    `subject` is `import` (T-256), or once per mode that governs one of its limits when it is `cables`
    (T-317). An `optional` check reports nothing for a limit the pack lacks (T-285)."""

    id: str
    family: str
    reads: frozenset[str]
    limits: tuple[str, ...]
    span_local: bool
    fn: CheckFn
    subject: str = DESIGN_SUBJECT
    optional: bool = False


_CHECKS: dict[str, Check] = {}


def register(check: Check) -> Check:
    """Add `check` to the registry; a second check with the same id is refused."""
    if check.id in _CHECKS and _CHECKS[check.id] is not check:
        raise ValueError(f"a check '{check.id}' is registered already")
    _CHECKS[check.id] = check
    return check


def checks() -> tuple[Check, ...]:
    """The registered checks, in registration order."""
    _load()
    return tuple(_CHECKS.values())


def _load() -> None:
    from coypu_design.checks import (  # noqa: F401  (registration on import)
        alignment,
        cables,
        clash,
        clearance,
        crossings,
        drainage,
        earthworks,
        free_space,
        junctions,
        platform_strip,
        platforms,
        spacing,
        stations,
        trackbed,
        welded,
    )


def packs_by_mode(pack: RulePack | Mapping[str, RulePack] | None) -> dict[str, RulePack]:
    """The pack of each mode: one pack serves the modes it names; a mapping is taken as it is."""
    if pack is None:
        return {}
    if isinstance(pack, RulePack):
        return dict.fromkeys(pack.modes, pack)
    return {mode: item for mode, item in pack.items() if mode in item.modes}


def _unique(issues: list[Issue]) -> list[Issue]:
    """Two issues of one check on the same objects that start in the same 10 m bucket would share an id. The
    later one in station order takes its bucket with a sequence number (`issues.issue_id`)."""
    seen: dict[str, int] = {}
    out: list[Issue] = []
    for issue in issues:
        count = seen.get(issue.id, 0)
        seen[issue.id] = count + 1
        if count:
            issue = replace(issue, id=issue_id(issue.check, issue.objects, issue.s_from, sequence=count))
        out.append(issue)
    return out


def _order(issue: Issue) -> tuple:
    """The list's order. Issues that start at one station may share even their id until `_unique`, so the last
    keys are their own values: the order never depends on how a check found them (T-305)."""
    s = -math.inf if issue.s_from is None else issue.s_from
    design = str(issue.args.get(DESIGN_ARG, ""))
    return (design, s, issue.check, issue.s_to or 0.0, issue.id, *_last_keys(issue))


def _last_keys(issue: Issue) -> tuple:
    value = -math.inf if issue.value is None else issue.value
    limit = -math.inf if issue.limit is None else issue.limit
    return (issue.key, issue.rule, value, limit, repr(sorted(issue.args.items())))


def _merged_missing(missing: set[NotChecked]) -> tuple[NotChecked, ...]:
    """One entry per check, limit, reason and mode, with the objects of every report of it, sorted."""
    objects: dict[tuple[str, str, str, str], set[str]] = {}
    for item in missing:
        objects.setdefault((item.check, item.limit, item.reason, item.mode), set()).update(item.objects)
    return tuple(
        NotChecked(check, limit, reason, tuple(sorted(ids)), mode)
        for (check, limit, reason, mode), ids in sorted(objects.items())
    )


def sourced(issue: Issue, pack: RulePack | None) -> Issue:
    """An issue with the source of its `rule` in `pack` (T-266, ADR 0030); unchanged without a rule, a pack or
    an entry. An error against a `typical` value is a warning (T-285), but for the entries of `SETTINGS`."""
    entry = None if pack is None or not issue.rule else pack.source_of(issue.rule)
    if entry is None:
        return issue
    soft = entry.typical and issue.severity == "error" and issue.rule not in SETTINGS
    return replace(
        issue,
        severity="warning" if soft else issue.severity,
        source=entry.ref,
        typical=entry.typical,
        source_note=entry.note,
    )


def _as_found(view: DocumentView, issue: Issue) -> Issue:
    """An issue of a check that reads only alignment designs, all of whose objects are `existing` designs, as
    the existing condition it is (ADR 0021 §2, T-252): a `warning` with `existing` in its args. Its id, key,
    value and limit are unchanged; any other issue is returned as it is."""
    if not issue.objects or any(view_status(view, item) != EXISTING for item in issue.objects):
        return issue
    return replace(issue, severity="warning", args={**issue.args, EXISTING_ARG: True})


def run(
    view: DocumentView,
    pack: RulePack | Mapping[str, RulePack] | None,
    span: Sequence[SpanRange] | None = None,
    *,
    progress: Callable[[int, int], None] | None = None,
    checkpoint: Callable[[], None] | None = None,
    memo: MutableMapping[object, object] | None = None,
) -> CheckResult:
    """Run the checks. `pack` is one pack (it serves the modes it names) or a pack per mode. With `span`, only
    the span-local checks run and only the issues meeting the span are kept. `progress(done, total)` is called
    after each design; `checkpoint()` is called between steps and raises to cancel the run. `memo` is what the
    checks keep across runs (`Context.memo`); the issues are the same with it as without it."""
    registered = checks()
    packs = packs_by_mode(pack)
    ranges = None if span is None else tuple((str(d), float(a), float(b)) for d, a, b in span)
    ctx = Context(view, packs, ranges, checkpoint, memo)
    ids = list(view.design_ids())
    found: list[Issue] = []
    mode_of: dict[int, str] = {}  # an issue object -> the mode its check ran in
    for done, design_id in enumerate(ids, start=1):
        ctx.checkpoint()
        if view.evaluation(design_id) is not None:
            mode = view.mode(design_id)
            ctx.category = view_category(view, design_id)
            ctx.running = (mode, design_id)
            for check in registered:
                if check.subject != DESIGN_SUBJECT or (ranges is not None and not check.span_local):
                    continue
                if ctx.pack(mode) is None:
                    if ctx.touches(design_id) and not check.optional:
                        for name in check.limits:
                            ctx.no_limit(check.id, name, mode)
                    continue
                own = _unique(sorted(check.fn(ctx, design_id), key=_order))
                own = [sourced(issue, ctx.pack(mode)) for issue in own]
                if check.reads == ALIGNMENT_ONLY:
                    own = [_as_found(view, issue) for issue in own]
                found.extend(issue for issue in own if ctx.meets_span(issue))
                mode_of.update((id(issue), mode) for issue in own)
        if progress is not None:
            progress(done, len(ids))
    ctx.running = ("", "")
    if ranges is None:
        found.extend(_import_issues(ctx, registered))
        for mode, own in _network_issues(ctx, registered, ids):
            found.extend(own)
            mode_of.update((id(issue), mode) for issue in own)
    found.sort(key=_order)
    issues = _unique(found)
    rules = ()
    if ctx.record is not None:
        for kept, issue in zip(found, issues, strict=True):
            ctx.record.issue(mode_of.get(id(kept), ""), issue)
        modes = [view.mode(design_id) for design_id in ids if view.evaluation(design_id) is not None]
        rules = outcomes(ctx.record, _with_rows(ctx, registered), packs, modes)
    return CheckResult(
        issues=tuple(issues),
        not_checked=_merged_missing(ctx.missing),
        revision=view.revision,
        pack_hash={mode: item.hash for mode, item in sorted(packs.items())},
        span=ranges,
        rules=rules,
    )


def _import_issues(ctx: Context, registered: Sequence[Check]) -> list[Issue]:
    """The issues of the checks of imported alignments, each run once per import of the view (T-256). They
    need no pack: what they find is in the file as it was imported."""
    found: list[Issue] = []
    for import_id in view_imports(ctx.view):
        ctx.checkpoint()
        for check in registered:
            if check.subject == IMPORT_SUBJECT:
                found.extend(_unique(sorted(check.fn(ctx, import_id), key=_order)))
    return found


def _with_rows(ctx: Context, registered: Sequence[Check]) -> list[Check]:
    """The checks the report has rows of: those of the cables and of the drainage without
    a limit only where there are any."""
    from coypu_design.checks.cables import has_cables
    from coypu_design.checks.drainage import has_drainage

    there = {CABLE_SUBJECT: has_cables(ctx), DRAINAGE_SUBJECT: has_drainage(ctx)}
    return [check for check in registered if there.get(check.subject, True) or check.limits]


def _network_issues(
    ctx: Context, registered: Sequence[Check], ids: Sequence[str]
) -> list[tuple[str, list[Issue]]]:
    """The issues of the checks of the cables (T-317) and of the drainage (T-330), with the mode whose pack
    governs each one's limit."""
    from coypu_design.checks.cables import modes_of

    ctx.category = ""
    present = sorted({ctx.view.mode(design_id) for design_id in ids})
    found: list[tuple[str, list[Issue]]] = []
    for check in registered:
        if check.subject not in NETWORK_SUBJECTS:
            continue
        ctx.checkpoint()
        for mode in sorted(
            {mode for name in check.limits or ("",) for mode in modes_of(ctx.packs, present, name)}
        ):
            ctx.running = (mode, "")
            own = _unique(sorted(check.fn(ctx, mode), key=_order))
            found.append((mode, [sourced(issue, ctx.packs.get(mode)) for issue in own]))
    ctx.running = ("", "")
    return found


def restrict(result: CheckResult, view: DocumentView, span: Sequence[SpanRange]) -> tuple[Issue, ...]:
    """The issues of `result` that meet `span`, as a live run on that span keeps them."""
    ranges = tuple((str(d), float(a), float(b)) for d, a, b in span)
    ctx = Context(view, {}, ranges)
    return tuple(issue for issue in result.issues if ctx.meets_span(issue))
