"""The rule packs and the checks as the server serves them (T-189, ADR 0021).

- The built-in packs are `coypu_design.rules`' package data, read through `importlib.resources`. A project's
  own packs are in its `definition` table, by hash. A loaded pack is kept by hash: the hash names the text.
- `SessionView` is the `DocumentView` the checks read: the designs of the active variant, taken on the event
  loop, and their evaluations from the session's cache, which a worker thread may read too.
- `live` runs the span-local checks after a design command's commit, on the command's spans, and gives the
  reply's `checks`.

This module imports nothing of `commands`, so `commands.run` can call it.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from typing import Any, Final

import msgspec

from coypu_design.alignment.alignment_design import AlignmentDesign, Evaluation, Infeasible
from coypu_design.checks import CheckResult, Issue
from coypu_design.checks import run as run_checks
from coypu_design.rules import CATALOGUE, RulePack, load_pack, pack_hash
from coypu_document import coypub, definitions, migrations
from coypu_document.recorder import ENTITY, RowKey
from coypu_params import DefinitionError
from coypu_protocol import messages as wire
from coypu_server.design_cache import evaluation_of
from coypu_server.session import DesignEntry, ProjectState

LOG = logging.getLogger(__name__)
RULES_PACKAGE: Final = "coypu_design.rules"
DEFINITION_KIND: Final = "rules"
DEFINITION_VERSION: Final = "1"
SUFFIXES: Final = (".yaml", ".yml")
BUILTIN: Final = "builtin"
PROJECT: Final = "project"

_PACKS: dict[str, RulePack] = {}
_PACKS_LOCK = threading.Lock()


# --- the packs --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CataloguePack:
    """One built-in pack file: its text and hash, and the loaded pack or the error."""

    file: str
    text: str
    hash: str
    pack: RulePack | None
    error: str | None


@lru_cache(maxsize=1)
def builtin_packs() -> tuple[CataloguePack, ...]:
    """The example packs shipped in `coypu_design.rules/catalogue`, by file name."""
    folder = resources.files(RULES_PACKAGE) / CATALOGUE
    found: list[CataloguePack] = []
    for item in sorted(folder.iterdir(), key=lambda entry: entry.name):
        if not item.name.endswith(SUFFIXES):
            continue
        text = item.read_bytes().decode("utf-8")
        try:
            pack = load_pack(text, source=item.name)
        except DefinitionError as error:
            found.append(CataloguePack(item.name, text, pack_hash(text), None, str(error)))
            continue
        _remember(pack)
        found.append(CataloguePack(item.name, text, pack.hash, pack, None))
    return tuple(found)


def _remember(pack: RulePack) -> None:
    with _PACKS_LOCK:
        _PACKS[pack.hash] = pack


def builtin_by_hash(digest: str) -> CataloguePack | None:
    return next((item for item in builtin_packs() if item.hash == digest and item.pack is not None), None)


def definition_record(pack: RulePack, text: str) -> definitions.DefinitionRecord:
    return definitions.record_of(DEFINITION_KIND, pack.name, DEFINITION_VERSION, text)


def store_pack(project: ProjectState, pack: RulePack, text: str) -> None:
    """Write a pack's text into the project's `definition` table (ADR 0014 §4), once per hash."""
    if project.working is None:
        raise ValueError("the project has no working copy")
    definitions.write_definition(project.working.open(), definition_record(pack, text))
    _remember(pack)


def pack_by_hash(project: ProjectState, digest: str) -> RulePack | None:
    """The pack with this hash: the one loaded already, a built-in one, or the project's stored text."""
    with _PACKS_LOCK:
        found = _PACKS.get(digest)
    if found is not None:
        return found
    builtin = builtin_by_hash(digest)
    if builtin is not None:
        return builtin.pack
    if project.working is None:
        return None
    for record in definitions.read_definitions(project.working.open(), DEFINITION_KIND):
        if record.sha256 != digest:
            continue
        try:
            pack = load_pack(record.text, source=record.name)
        except DefinitionError:
            return None
        _remember(pack)
        return pack
    return None


def active_packs(project: ProjectState) -> dict[str, RulePack]:
    """The active pack of each mode that has one."""
    found: dict[str, RulePack] = {}
    for mode, digest in project.rules.active:
        pack = pack_by_hash(project, digest)
        if pack is not None and mode in pack.modes:
            found[mode] = pack
    return found


# --- the document view ------------------------------------------------------------------------------------


def active_designs(project: ProjectState) -> dict[str, DesignEntry]:
    """The alignment designs of the active variant, by id (as `design_commands.active_designs`)."""
    variant_id = project.active_variant_id()
    return {
        design_id: entry
        for design_id, entry in sorted(project.alignment_designs().items())
        if entry.variant_id == variant_id
    }


@dataclass
class SessionView:
    """The designs of the active variant as the checks read them. The entries are taken on the event loop;
    the evaluations come from the session's cache, so a worker thread can read them."""

    project: ProjectState
    entries: Mapping[str, DesignEntry]
    references: Mapping[str, str]
    revision: int
    _evaluations: dict[str, Evaluation | None] = field(default_factory=dict)

    def design_ids(self) -> Sequence[str]:
        return list(self.entries)

    def design(self, design_id: str) -> AlignmentDesign:
        return self.entries[design_id].design

    def evaluation(self, design_id: str) -> Evaluation | None:
        if design_id not in self._evaluations:
            entry = self.entries.get(design_id)
            try:
                found = (
                    None
                    if entry is None
                    else evaluation_of(self.project.evaluations, design_id, entry.design)
                )
            except Infeasible:
                found = None
            self._evaluations[design_id] = found
        return self._evaluations[design_id]

    def mode(self, design_id: str) -> str:
        return str(self.entries[design_id].design.mode)

    def reference(self, design_id: str) -> str | None:
        return self.references.get(design_id)

    def line_speed_kmh(self, design_id: str) -> float | None:
        """The design's own line speed (T-190), or None: the speed the pack permits then applies."""
        entry = self.entries.get(design_id)
        return None if entry is None else entry.line_speed_kmh


def session_view(project: ProjectState) -> SessionView:
    """The view of the project as it is now: call it on the event loop."""
    entries = active_designs(project)
    by_lineage = {entry.lineage: design_id for design_id, entry in entries.items()}
    references: dict[str, str] = {}
    for design_id, entry in entries.items():
        if entry.derived is None:
            continue
        reference = by_lineage.get(entry.derived.reference)
        if reference is not None and reference != design_id:
            references[design_id] = reference
    return SessionView(project, entries, references, project.revision)


# --- the wire form ----------------------------------------------------------------------------------------

_MESSAGES: Final[Mapping[str, str]] = {
    "radius.min": "the radius at PI {pi} is {value:.1f} m, below the limit of {limit:g} m",
    "cant.max": "the cant at PI {pi} is {value:g} mm, above the limit of {limit:g} mm",
    "cant_deficiency.max": (
        "the cant deficiency at PI {pi} is {value:.1f} mm at {speed_kmh:g} km/h, "
        "above the limit of {limit:g} mm"
    ),
    "cant_excess.max": (
        "the cant excess at PI {pi} is {value:.1f} mm at {speed_kmh:g} km/h, above the limit of {limit:g} mm"
    ),
    "cant_ramp.max_gradient": (
        "the cant ramp {ramp} of PI {pi} rises {value:.2f} ‰, above the limit of {limit:g} ‰"
    ),
    "gradient.max": (
        "the grade from VPI {vpi} to VPI {vpi_next} is {value:.1f} ‰, above the limit of {limit:g} ‰"
    ),
    "vertical_radius.min": (
        "the vertical radius at VPI {vpi} is {value:.0f} m, below the limit of {limit:g} m"
    ),
    "element_length.min_curve": (
        "the arc of PI {pi} is {value:.2f} m long, shorter than the limit of {limit:g} m"
    ),
    "element_length.min_straight": (
        "the straight from PI {pi} to PI {pi_next} is {value:.2f} m long, "
        "shorter than the limit of {limit:g} m"
    ),
    "track_spacing.min": "the spacing to '{other}' falls to {value:.3f} m, below the limit of {limit:g} m",
}


def message_of(issue: Issue) -> str:
    """The English sentence of an issue."""
    template = _MESSAGES.get(issue.check)
    if template is not None and issue.value is not None and issue.limit is not None:
        try:
            return template.format(value=issue.value, limit=issue.limit, **issue.args)
        except (KeyError, ValueError, TypeError):
            pass
    shown = "unbounded" if issue.value is None else f"{issue.value:g} {issue.unit}"
    return f"{issue.check}: {shown} against the limit of {issue.limit:g} {issue.unit}"


def _args(args: Mapping[str, Any]) -> dict[str, str | int | float]:
    out: dict[str, str | int | float] = {}
    for name, value in args.items():
        if isinstance(value, bool):
            out[name] = int(value)
        elif isinstance(value, (str, int)):
            out[name] = value
        elif isinstance(value, float) and math.isfinite(value):
            out[name] = value
    return out


def issue_dto(issue: Issue, notes: Mapping[str, coypub.IssueNote]) -> wire.CheckIssueDTO:
    note = notes.get(coypub.issue_note_row_id(issue.id))
    return wire.CheckIssueDTO(
        id=issue.id,
        check=issue.check,
        family=issue.family,
        severity=issue.severity,
        key=issue.key,
        objects=issue.objects,
        unit=issue.unit,
        args=_args(issue.args),
        message=message_of(issue),
        s_from=issue.s_from,
        s_to=issue.s_to,
        value=issue.value,
        limit=issue.limit,
        note="" if note is None else note.text,
        accepted=False if note is None else note.accepted,
    )


def not_checked_dtos(result: CheckResult) -> tuple[wire.NotCheckedDTO, ...]:
    return tuple(wire.NotCheckedDTO(check=check, limit=limit) for check, limit in result.not_checked)


# --- the live checks --------------------------------------------------------------------------------------


def live_span(
    project: ProjectState, spans: Iterable[Any], keys: Iterable[RowKey]
) -> tuple[tuple[str, float, float], ...]:
    """The span of a design command: each changed span after the edit, and the whole of each other design of
    the active variant the command touched (one it created, derived or detached)."""
    designs = active_designs(project)
    view = SessionView(project, designs, {}, project.revision)
    ranges: list[tuple[str, float, float]] = []
    covered: set[str] = set()
    for span in spans:
        if span.alignment_id in designs:
            ranges.append((span.alignment_id, float(span.after[0]), float(span.after[1])))
            covered.add(span.alignment_id)
    for group, identity in keys:
        if group != ENTITY or identity in covered or identity not in designs:
            continue
        if designs[identity].row.kind != migrations.ALIGNMENT_DESIGN_KIND:
            continue
        evaluation = view.evaluation(identity)
        if evaluation is not None:
            alignment = evaluation.alignment
            ranges.append((identity, float(alignment.station_start), float(alignment.station_end)))
    return tuple(ranges)


def live_result(project: ProjectState, spans: Iterable[Any], keys: Iterable[RowKey]) -> CheckResult:
    span = live_span(project, spans, keys)
    return run_checks(session_view(project), active_packs(project), span, memo=project.check_memo)


def live(project: ProjectState, spans: Iterable[Any], keys: Iterable[RowKey]) -> dict[str, Any] | None:
    """The reply's `checks` after a design command's commit: the live checks on its span. A failure of the
    checks never fails the command, which is recorded already: it is logged and the reply carries none."""
    try:
        result = live_result(project, spans, keys)
    except Exception:
        LOG.exception("the live checks failed")
        return None
    dto = wire.ChecksDTO(
        issues_in_span=tuple(issue_dto(issue, project.issue_notes) for issue in result.issues),
        not_checked=not_checked_dtos(result),
    )
    return msgspec.to_builtins(dto)
