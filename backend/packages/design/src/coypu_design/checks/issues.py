"""Issues and check results (ADR 0021 §3). An issue is derived data: it is never edited and never stored. Only
a user's note on it is (`issue_note`, keyed by the issue's id), so its id must survive a re-run.

The id is the first 16 hex digits of a SHA-256 over the check id, the sorted object ids and the station
bucket, `floor(s_from / 10 m)`. A re-run that finds the same issue on the same objects within the same
10 m gives the same id; an issue without stations has the bucket `none`.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple

if TYPE_CHECKING:
    from coypu_design.checks.outcomes import RuleOutcome

BUCKET_M: Final = 10.0
ID_HEX: Final = 16
NO_LIMIT: Final = "no_limit"
NO_PACK: Final = "no_pack"
JUNCTION_GEOMETRY: Final = "junction_geometry"
CORRIDOR_MISSING: Final = "corridor_not_built"
CORRIDOR_STALE: Final = "corridor_stale"
NO_TERRAIN: Final = "no_terrain"
NO_PARAMETERS: Final = "no_parameters"
EXISTING_ARG: Final = "existing"

Severity = Literal["error", "warning", "info"]
SEVERITIES: Final = ("error", "warning", "info")


class NotChecked(NamedTuple):
    """A check that did not run, never a pass: its id, the limit it needed, why (`no_limit`: the active pack
    lacks the limit, or the build it reads, which the limit then names; `junction_geometry`: the objects are a
    junction's generated legs, whose geometry is the family's, ADR 0021 §2; `corridor_not_built`: no corridor
    of the design is built yet, T-254; `corridor_stale`: the one built is of an earlier design or terrain, and
    `no_terrain`: a terrain of the project is not available, so no build is current, T-317; `no_parameters`: a
    section of the design has none of the parameters the check reads, T-320; `no_pack`: there
    are active packs, but none for the mode, which `mode` names, T-297) and the objects it left out (none for
    a missing limit)."""

    check: str
    limit: str
    reason: str = NO_LIMIT
    objects: tuple[str, ...] = ()
    mode: str = ""


SpanRange = tuple[str, float, float]
"""A station range of one design: (design id, s_from, s_to), absolute metres."""


def bucket(s_from: float | None) -> str:
    """The station bucket of an issue's start: `floor(s_from / 10 m)`, or `none`."""
    return "none" if s_from is None else str(math.floor(s_from / BUCKET_M))


def issue_id(check: str, objects: Sequence[str], s_from: float | None, *, sequence: int = 0) -> str:
    """The stable id of an issue: the first 16 hex digits of the SHA-256 of its check, its sorted objects and
    its station bucket. A second issue of the same check and objects in the same bucket (`sequence` 1, 2, ...)
    hashes its bucket as `<bucket>#<sequence>`, so ids stay unique."""
    where = bucket(s_from) if sequence == 0 else f"{bucket(s_from)}#{sequence}"
    text = json.dumps([check, sorted(objects), where], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:ID_HEX]


@dataclass(frozen=True)
class Issue:
    """One finding of a check. `args` holds what its message key needs, and always `design`: the design whose
    stations `s_from` and `s_to` are measured on. `value` and `limit` are in `unit`.

    `rule` (T-266, ADR 0030) is the key of the pack entry the issue compares against, as a pack's `sources`
    names it (`cant.max`, `bands.160.radius.min`, `gauges.<name>` for the gauge check); empty for an issue of
    no pack limit. `source`, `typical` and `source_note` are that entry's source in the pack, which the run
    fills in."""

    id: str
    check: str
    family: str
    severity: Severity
    key: str
    args: Mapping[str, Any]
    objects: tuple[str, ...]
    s_from: float | None
    s_to: float | None
    value: float | None
    limit: float | None
    unit: str
    rule: str = ""
    source: str = ""
    typical: bool = False
    source_note: str = ""

    @classmethod
    def make(
        cls,
        check: str,
        family: str,
        *,
        objects: Sequence[str],
        s_from: float | None,
        s_to: float | None,
        value: float | None,
        limit: float | None,
        unit: str,
        args: Mapping[str, Any],
        severity: Severity = "error",
        key: str | None = None,
        rule: str = "",
    ) -> Issue:
        """An issue with its stable id. The key defaults to `check.<check id>`."""
        return cls(
            id=issue_id(check, objects, s_from),
            check=check,
            family=family,
            severity=severity,
            key=key or f"check.{check}",
            args=dict(args),
            objects=tuple(objects),
            s_from=None if s_from is None else float(s_from),
            s_to=None if s_to is None else float(s_to),
            value=None if value is None else float(value),
            limit=None if limit is None else float(limit),
            unit=unit,
            rule=rule,
        )


@dataclass(frozen=True)
class CheckResult:
    """What one run found. `not_checked` names each check that did not run, with the limit it needed and why
    (`NotChecked`, never a pass); `pack_hash` names the pack each mode was checked against; `span` is the
    ranges of a live run, None for a full run."""

    issues: tuple[Issue, ...]
    not_checked: tuple[NotChecked, ...] = ()
    revision: int | None = None
    pack_hash: Mapping[str, str] = field(default_factory=dict)
    span: tuple[SpanRange, ...] | None = None
    rules: tuple[RuleOutcome, ...] = ()
    """What each rule of the active packs gave (T-293); empty for a live run."""

    def counts_by_severity(self) -> dict[str, int]:
        """How many issues of each severity, every severity named."""
        counts = dict.fromkeys(SEVERITIES, 0)
        for issue in self.issues:
            counts[issue.severity] += 1
        return counts
