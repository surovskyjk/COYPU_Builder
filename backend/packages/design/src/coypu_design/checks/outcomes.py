"""What each rule of the active packs gave in a full run (T-293, ADR 0030 §6): the rows of the check report.

An issue list says what is wrong; it does not say which rules passed and which could not be checked. While a
full run goes, `Context.record` (a `Recorder`) takes what the checks themselves say: the value a check
measured against a pack entry (`Context.measured`), that it held something against an entry without one value
to show (`Context.applied`), and what it left out (`Context.not_checked`). `outcomes` then gives one
`RuleOutcome` per check, mode and pack entry. No value is computed here, and no limit is compared: a row has
an issue when the run gave one.

**The rows.** Every entry of a mode's pack that a check compares against is one row: a common limit, each
speed band's, each track category's, or the dated one in force in place of the common one. A limit that a
check only needs beside another (`RULES_OF`) has no row of its own. A check that compares against no pack
entry has one row per mode, and the check of the imported alignments one row. A limit of the cables has rows
of the mode whose pack governs it, and a check of the cables without a limit one row (T-317). A mode without
an active pack has no rule and so no row: the report names it beside the rows. An `optional` check has rows
only for the entries its pack gives; any other check without its limit has one row, not checked.

**The result** is `issue` when the run gave an issue of the entry, `passed` when the check held something
against it, and else `not_checked` with its reason:
- `no_limit`: the pack lacks the limit, or the one `missing` names;
- `corridor_not_built`, `corridor_stale`, `no_terrain`, `no_parameters`, `junction_geometry`: as in
  `NotChecked`;
- `other_speed`: a band's, a category's or a replaced common entry that no design of the mode falls under;
- `nothing`: the project holds nothing the rule applies to.

A row that passed may still have objects the check left out: `left_out` names them, with the reason. The value
shown is the worst one: of the issues, the one furthest beyond its limit; without an issue, the one nearest.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

from coypu_design.checks.issues import (
    CORRIDOR_MISSING,
    CORRIDOR_STALE,
    JUNCTION_GEOMETRY,
    NO_LIMIT,
    NO_PARAMETERS,
    NO_TERRAIN,
    SEVERITIES,
    Issue,
)
from coypu_design.rules.pack import (
    DATED_PREFIX,
    GAUGES_PREFIX,
    RulePack,
    band_key,
    category_key,
)
from coypu_design.rules.schema import LIMITS, MODES

if TYPE_CHECKING:
    from coypu_design.checks.registry import Check

PASSED: Final = "passed"
ISSUE: Final = "issue"
NOT_CHECKED: Final = "not_checked"
RESULTS: Final = (ISSUE, PASSED, NOT_CHECKED)
OTHER_SPEED: Final = "other_speed"
NOTHING: Final = "nothing"
REASONS: Final = (
    NO_LIMIT,
    CORRIDOR_MISSING,
    CORRIDOR_STALE,
    NO_TERRAIN,
    NO_PARAMETERS,
    JUNCTION_GEOMETRY,
    OTHER_SPEED,
    NOTHING,
)
GAUGE_CHECK: Final = "clearance.gauge"
GAUGE_LIMIT: Final = "clearance.min"
RULES_OF: Final[Mapping[str, tuple[str, ...]]] = {
    "cant_excess.max": ("cant_excess.max",),
    "drainage.gradient": ("drainage.flat_length.max",),
    "free_space.obstacle": ("free_space.half_width", "free_space.station_half_width"),
    "radius.at_platform.min": ("radius.at_platform.min", "radius.at_short_platform.min"),
    "crossing.road_gradient": ("crossing.road_gradient.max",),
}
"""The entries an issue of a check may name, where they are not the check's `limits`: a limit the check reads
beside them (a slowest speed, a reach, a height) is no rule of its own."""
UNITS: Final[Mapping[str, str]] = {"deg": "°"}
"""The unit an issue gives a value in, where it is not the pack's own symbol."""


@dataclass(frozen=True)
class RuleOutcome:
    """One row of the report. `name` is the limit's name and `rule` the pack entry's key (both empty for a
    check of no pack limit); `v_max_kmh`, `category` and `valid_from` say which entry of the limit it is.
    `value` and `limit` are in `unit`, and `value` is None where the check has no one value to show.
    `s_from` and `s_to` are the stations of the worst value on `design`."""

    check: str
    family: str
    mode: str
    result: str
    name: str = ""
    rule: str = ""
    v_max_kmh: float | None = None
    category: str = ""
    valid_from: str = ""
    limit: float | None = None
    unit: str = ""
    source: str = ""
    typical: bool = False
    source_note: str = ""
    reason: str = ""
    missing: str = ""
    issues: int = 0
    severity: str = ""
    issue: str = ""
    value: float | None = None
    design: str = ""
    s_from: float | None = None
    s_to: float | None = None
    left_out: tuple[str, ...] = ()
    left_out_reason: str = ""


@dataclass
class _Tally:
    """What a run says of one check, mode and entry."""

    value: float | None = None
    limit: float | None = None
    unit: str = ""
    design: str = ""
    s_from: float | None = None
    s_to: float | None = None
    issues: list[Issue] = field(default_factory=list)


def _beyond(issue: Issue) -> float:
    """How far an issue's value is from its limit; infinity for an unbounded value."""
    if issue.value is None:
        return math.inf
    return abs(issue.value - (issue.limit or 0.0))


class Recorder:
    """What the checks of one full run say, by (check, mode, entry). `skipped` holds, by (check, mode), what
    a check left out: (the limit, the reason) with the objects."""

    def __init__(self) -> None:
        self.tallies: dict[tuple[str, str, str], _Tally] = {}
        self.skipped: dict[tuple[str, str], dict[tuple[str, str], set[str]]] = {}

    def _tally(self, check: str, mode: str, rule: str) -> _Tally:
        return self.tallies.setdefault((check, mode, rule), _Tally())

    def measured(
        self,
        check: str,
        mode: str,
        rule: str,
        value: float | None,
        limit: float | None,
        *,
        least: bool,
        unit: str,
        design: str,
        s_from: float | None,
        s_to: float | None,
    ) -> None:
        """Keep `value` when it is the worst so far: the lowest against a least limit, else the highest."""
        tally = self._tally(check, mode, rule)
        tally.unit, tally.limit = unit, limit
        if value is None or not math.isfinite(value):
            return
        if tally.value is not None and not (value < tally.value if least else value > tally.value):
            return
        tally.value, tally.design = float(value), design
        tally.s_from = None if s_from is None else float(s_from)
        tally.s_to = tally.s_from if s_to is None else float(s_to)

    def issue(self, mode: str, issue: Issue) -> None:
        self._tally(issue.check, mode, issue.rule).issues.append(issue)

    def skip(self, check: str, mode: str, limit: str, reason: str, objects: Iterable[str]) -> None:
        self.skipped.setdefault((check, mode), {}).setdefault((limit, reason), set()).update(objects)


@dataclass(frozen=True)
class _Entry:
    """One pack entry a check compares against."""

    name: str
    rule: str
    limit: float | None
    unit: str
    v_max_kmh: float | None = None
    category: str = ""

    @property
    def valid_from(self) -> str:
        if not self.rule.startswith(DATED_PREFIX):
            return ""
        return self.rule.removeprefix(DATED_PREFIX).partition(".")[0]


def rules_of(check: Check) -> tuple[str, ...]:
    """The names of the limits a check compares against."""
    return RULES_OF.get(check.id, check.limits)


def _gauges(pack: RulePack) -> list[_Entry]:
    """The outlines the pack's `gauge.default` entries name, each once: what an object infringes is the
    outline, kept clear by `clearance.min` (ADR 0030 §4)."""
    found: list[_Entry] = []
    bands = [(band.gauge_default, band.v_max_kmh) for band in pack.bands]
    for name, v_max in ((pack.gauge_default, None), *bands):
        if name is None or any(entry.name == name for entry in found):
            continue
        clearance = pack.common.get(GAUGE_LIMIT)
        found.append(_Entry(name, f"{GAUGES_PREFIX}{name}", clearance, "m", v_max))
    return [_Entry(GAUGE_LIMIT, item.rule, item.limit, "m", item.v_max_kmh) for item in found]


def entries_of(pack: RulePack, name: str) -> tuple[_Entry, ...]:
    """The pack's entries of the limit `name`: the common one (or the dated one in force in its place), then
    each band's and each category's."""
    symbol = LIMITS[name][1] if name in LIMITS else ""
    unit = UNITS.get(symbol, symbol)
    found: list[_Entry] = []
    if name in pack.common:
        found.append(_Entry(name, pack.replaced.get(name, name), pack.common[name], unit))
    for band in pack.bands:
        if name in band.limits:
            v_max = band.v_max_kmh
            found.append(_Entry(name, band_key(v_max, name), band.limits[name], unit, v_max))
    for item in pack.categories:
        if name in item.limits:
            key = category_key(item.name, name)
            found.append(_Entry(name, key, item.limits[name], unit, category=item.name))
    return tuple(found)


def _worst(issues: Sequence[Issue]) -> Issue:
    return max(issues, key=_beyond)


def _severity(issues: Sequence[Issue]) -> str:
    return min((issue.severity for issue in issues), key=SEVERITIES.index)


class _Rows:
    """The rows of one check in one mode."""

    def __init__(
        self, recorder: Recorder, check: Check, mode: str, pack: RulePack | None, names: tuple[str, ...]
    ) -> None:
        self.check, self.mode, self.pack, self.names = check, mode, pack, names
        self.held = {
            rule: tally
            for (own, where, rule), tally in recorder.tallies.items()
            if (own, where) == (check.id, mode)
        }
        self.skipped = recorder.skipped.get((check.id, mode), {})

    def row(self, entry: _Entry, result: str, **fields: object) -> RuleOutcome:
        source = None if self.pack is None else self.pack.source_of(entry.rule)
        values: dict[str, object] = {
            "check": self.check.id,
            "family": self.check.family,
            "mode": self.mode,
            "result": result,
            "name": entry.name,
            "rule": entry.rule,
            "v_max_kmh": entry.v_max_kmh,
            "category": entry.category,
            "valid_from": entry.valid_from,
            "limit": entry.limit,
            "unit": entry.unit,
            **fields,
        }
        if source is not None:
            values.update(source=source.ref, typical=source.typical, source_note=source.note)
        return RuleOutcome(**values)  # type: ignore[arg-type]

    def _left_out(self) -> dict[str, object]:
        """What the check left out of what it did check: objects without a corridor, or a junction's legs."""
        for (_limit, reason), objects in sorted(self.skipped.items()):
            if reason != NO_LIMIT and objects:
                return {"left_out": tuple(sorted(objects)), "left_out_reason": reason}
        return {}

    def _why(self, entry: _Entry) -> dict[str, object]:
        """Why nothing was held against the entry."""
        for (limit, reason), objects in sorted(self.skipped.items()):
            if reason != NO_LIMIT:
                return {"reason": reason, "left_out": tuple(sorted(objects)), "left_out_reason": reason}
            if limit != entry.name:
                return {"reason": NO_LIMIT, "missing": limit}
        return {"reason": OTHER_SPEED if any(self._same(entry, rule) for rule in self.held) else NOTHING}

    def _same(self, entry: _Entry, rule: str) -> bool:
        """Whether `rule` is another entry of the entry's limit: then only its speed or category differs."""
        return self.check.id == GAUGE_CHECK or rule == entry.name or rule.endswith(f".{entry.name}")

    def of(self, entry: _Entry) -> RuleOutcome:
        tally = self.held.get(entry.rule)
        if tally is None:
            return self.row(entry, NOT_CHECKED, **self._why(entry))
        unit = entry.unit or tally.unit
        limit = entry.limit if entry.name else (tally.limit or None)
        if not tally.issues:
            place = {"design": tally.design, "s_from": tally.s_from, "s_to": tally.s_to}
            own = {"limit": limit, "unit": unit, "value": tally.value, **place}
            return self.row(entry, PASSED, **own, **self._left_out())
        worst = _worst(tally.issues)
        if not entry.name:
            limit, unit = worst.limit or None, worst.unit
        return self.row(
            entry,
            ISSUE,
            limit=limit,
            unit=unit,
            value=worst.value if worst.unit == unit else None,
            issues=len(tally.issues),
            severity=_severity(tally.issues),
            issue=worst.id,
            design=str(worst.args.get("design", "")),
            s_from=worst.s_from,
            s_to=worst.s_to,
            **self._left_out(),
        )

    def rows(self) -> list[RuleOutcome]:
        names = self.names
        found: list[RuleOutcome] = []
        entries = [_Entry("", "", None, "")] if not names else []
        if self.pack is not None and self.check.id == GAUGE_CHECK:
            entries = _gauges(self.pack)
            if not entries:
                found.append(self._without(names[0]))
            names = ()
        for name in names:
            given = () if self.pack is None else entries_of(self.pack, name)
            entries.extend(given)
            if (not given and not self.check.optional) or (name, NO_LIMIT) in self.skipped:
                found.append(self._without(name))
        found = [self.of(entry) for entry in entries] + found
        shown = {row.rule for row in found}
        for rule in sorted(set(self.held) - shown):  # an issue is never left out of the report
            found.append(self.of(_Entry(rule, rule, None, "")))
        return found

    def _without(self, name: str) -> RuleOutcome:
        """The row of a limit the pack does not give: not at all, or not at the speed of the designs named."""
        objects = tuple(sorted(self.skipped.get((name, NO_LIMIT), ())))
        return self.row(
            _Entry(name, "", None, ""), NOT_CHECKED, reason=NO_LIMIT, missing=name, left_out=objects
        )


def _parts(
    check: Check, modes: Sequence[str], packs: Mapping[str, RulePack]
) -> list[tuple[str, tuple[str, ...]]]:
    """The modes a check has rows of, each with the limits its rows are of: every limit in every mode, but a
    limit of the cables only in the mode whose pack governs it (T-317)."""
    names = rules_of(check)
    if check.subject == "design":
        return [(mode, names) for mode in modes]
    if check.subject != "cables" or not names:
        return [("", names)]
    from coypu_design.checks.cables import modes_of

    of = {name: modes_of(packs, modes, name)[0] for name in names} if modes else {}
    return [(mode, tuple(name for name in names if of[name] == mode)) for mode in dict.fromkeys(of.values())]


def outcomes(
    recorder: Recorder, registered: Sequence[Check], packs: Mapping[str, RulePack], modes: Iterable[str]
) -> tuple[RuleOutcome, ...]:
    """The rows of a full run: by check in registration order within its family, then by mode in the schema's
    order, then by entry in the pack's. `modes` are those of the designs checked."""
    present = set(modes) & set(packs)
    ordered = [mode for mode in MODES if mode in present] + sorted(present - set(MODES))
    families = list(dict.fromkeys(check.family for check in registered))
    found: list[RuleOutcome] = []
    for family in families:
        for check in registered:
            if check.family != family:
                continue
            for mode, names in _parts(check, ordered, packs):
                found.extend(_Rows(recorder, check, mode, packs.get(mode), names).rows())
    return tuple(found)
