"""The rule-pack and check methods (T-189, ADR 0021): `rules.list`, `rules.import`, `rules.set_active`,
`checks.run`, `checks.issues` and `checks.note`.

`rules.import`, `rules.set_active` and `checks.note` are commands (ADR 0013): each changes a context row (the
rule-pack setting, or one issue note) and is undone as one history entry. A pack's text goes into the
project's `definition` table by its hash when it is imported, or when a built-in pack is made active; the row
is content-addressed, so an undo leaves it, unused.

`checks.run` is a job (T-163 Part B): the full run reads a view taken on the event loop, runs in a worker
thread with progress per design, and stops at the next design or sample chunk when cancelled. Its result is
cached in the session by revision, and `checks.issues` serves the newest one, `stale` until the run of the
current revision finishes.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Final

import msgspec

from coypu_design.checks import CheckResult
from coypu_design.checks import run as run_checks
from coypu_design.rules import load_pack
from coypu_document import coypub
from coypu_document import settings as project_settings
from coypu_document.recorder import ENTITY
from coypu_kernel.modes import Mode
from coypu_params import DefinitionError
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import check_view, rule_generators
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import no_project
from coypu_server.session import ProjectState, Session, check_job, report_progress

if TYPE_CHECKING:
    from coypu_server.cable_scene import CableNetwork
    from coypu_server.drainage_scene import DrainageNetwork

REFUSED_KEY: Final = "rules.refused"
PROGRESS_PHASE: Final = "designs"
ISSUE_ID: Final = re.compile(r"[0-9a-f]{16}")
MODES: Final = frozenset(mode.value for mode in Mode)

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


@dataclass(frozen=True)
class CachedRun:
    """A full run with what its filters read: the mode of each design it checked, and each mode's pack.
    `corridors` is each design's corridor build when the run was made (`check_view.corridor_signature`): the
    earthworks checks read them, and a run is kept only while they are the same builds. `rules_date` is the
    ISO date the packs were read at (T-293)."""

    result: CheckResult
    modes: dict[str, str]
    packs: tuple[wire.ActivePackDTO, ...]
    corridors: tuple[tuple[str, object], ...] = ()
    rules_date: str = ""


def same_builds(held: tuple[tuple[str, object], ...], now: tuple[tuple[str, object], ...]) -> bool:
    return len(held) == len(now) and all(
        a[0] == b[0] and a[1] is b[1] for a, b in zip(held, now, strict=True)
    )


def _require_project(session: Session) -> ProjectState:
    if not session.hello_received:
        raise ProtocolError(ErrorCode.NO_SESSION, "session.hello must be sent first")
    if session.project is None:
        raise no_project()
    return session.project


def _convert(params: dict[str, Any] | None, kind: type) -> Any:
    try:
        return msgspec.convert(params or {}, type=kind)
    except msgspec.ValidationError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc


def _active_dtos(project: ProjectState) -> tuple[wire.ActivePackDTO, ...]:
    found = []
    for mode, digest in project.rules.active:
        pack = check_view.pack_by_hash(project, digest)
        found.append(wire.ActivePackDTO(mode=mode, hash=digest, name="" if pack is None else pack.name))
    return tuple(found)


# --- rules.list -------------------------------------------------------------------------------------------


def handle_rules_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The built-in packs, the bundled ones (T-285), then the project's own, each with the modes it is active
    for."""
    project = _require_project(session)
    active_for: dict[str, list[str]] = {}
    for mode, digest in project.rules.active:
        active_for.setdefault(digest, []).append(mode)
    listed: list[wire.RulePackDTO] = []
    shown: set[str] = set()
    shipped = [(item, check_view.BUILTIN) for item in check_view.builtin_packs()]
    shipped += [(item, check_view.BUNDLED) for item in check_view.bundled_packs()]
    for item, source in shipped:
        pack = item.pack
        listed.append(
            wire.RulePackDTO(
                name=item.file.rsplit(".", 1)[0] if pack is None else pack.name,
                modes=() if pack is None else pack.modes,
                hash=item.hash,
                source=source,
                description="" if pack is None else pack.description,
                active_for=tuple(active_for.get(item.hash, ())),
                error=item.error,
            )
        )
        shown.add(item.hash)
    for digest in project.rules.packs:
        if digest in shown:
            continue
        pack = check_view.pack_by_hash(project, digest)
        if pack is None:
            continue
        listed.append(
            wire.RulePackDTO(
                name=pack.name,
                modes=pack.modes,
                hash=digest,
                source=check_view.PROJECT,
                description=pack.description,
                active_for=tuple(active_for.get(digest, ())),
            )
        )
    day = project.settings.get(project_settings.RULES_DATE)
    result = wire.RulesListResult(
        packs=tuple(listed),
        active=_active_dtos(project),
        rules_date=None if day is None else project_settings.value_of(day),
    )
    return msgspec.to_builtins(result), {}


# --- rules.import and rules.set_active ---------------------------------------------------------------------


def _refused_pack(error: DefinitionError) -> ProtocolError:
    return ProtocolError(
        ErrorCode.BAD_PARAMS,
        str(error),
        key=REFUSED_KEY,
        args={"line": error.line, "column": error.column, "reason": error.message},
    )


def _with_pack(project: ProjectState, digest: str) -> coypub.RulesSetting:
    rules = project.rules
    if digest in rules.packs:
        return rules
    return replace(rules, packs=(*rules.packs, digest))


@command("rules.import", wire.RulesImportParams, lambda req: "Import a rule pack")
def _rules_import(session: Session, project: ProjectState, req: wire.RulesImportParams) -> CommandOutcome:
    """Store a pack's text by its hash and name it among the project's packs. A pack that does not load is
    refused with its `file:line:column: message`, and nothing changes."""
    try:
        pack = load_pack(req.text, source="rules")
    except DefinitionError as error:
        raise _refused_pack(error) from None
    check_view.store_pack(project, pack, req.text)
    added = pack.hash not in project.rules.packs
    keys = frozenset()
    if added:
        if len(project.rules.packs) >= coypub.MAX_RULE_PACKS:
            raise ProtocolError(
                ErrorCode.BAD_PARAMS, f"a project holds at most {coypub.MAX_RULE_PACKS} rule packs"
            )
        project.rules = _with_pack(project, pack.hash)
        keys = frozenset({(ENTITY, coypub.RULES_ROW_ID)})
    reply = wire.RulesImportResult(
        name=pack.name, modes=pack.modes, hash=pack.hash, revision=project.revision, added=added
    )
    return msgspec.to_builtins(reply), keys


@command("rules.set_active", wire.RulesSetActiveParams, lambda req: "Set the active rule pack")
def _rules_set_active(
    session: Session, project: ProjectState, req: wire.RulesSetActiveParams
) -> CommandOutcome:
    """Make a pack the active one of a mode, or leave the mode with none. A built-in or bundled pack is stored
    in the project as it becomes active, so the project keeps the text it was checked against."""
    if req.mode not in MODES:
        raise ProtocolError(ErrorCode.BAD_PARAMS, f"unknown mode '{req.mode}'; one of {sorted(MODES)}")
    rules = project.rules
    active = {mode: digest for mode, digest in rules.active if mode != req.mode}
    if req.hash is not None:
        pack = check_view.pack_by_hash(project, req.hash)
        if pack is None:
            raise ProtocolError(
                ErrorCode.NOT_FOUND, f"no rule pack has the hash '{req.hash}'; rules.list names them"
            )
        if req.mode not in pack.modes:
            raise ProtocolError(
                ErrorCode.BAD_PARAMS, f"the pack '{pack.name}' covers {list(pack.modes)}, not '{req.mode}'"
            )
        if req.hash not in rules.packs:
            shipped = check_view.shipped_by_hash(req.hash)
            if shipped is not None:
                check_view.store_pack(project, pack, shipped.text)
            rules = _with_pack(project, req.hash)
        active[req.mode] = req.hash
    changed = replace(rules, active=tuple(sorted(active.items())))
    keys = frozenset() if changed == project.rules else frozenset({(ENTITY, coypub.RULES_ROW_ID)})
    project.rules = changed
    if keys:
        keys = keys | rule_generators.rerun_mode(project, req.mode)  # T-197: the layout rules read the pack
    reply = wire.RulesSetActiveResult(mode=req.mode, hash=req.hash, revision=project.revision)
    return msgspec.to_builtins(reply), keys


# --- checks.note ------------------------------------------------------------------------------------------


def _note_text(text: str) -> str:
    if len(text) > coypub.MAX_ISSUE_NOTE_CHARS:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"a note holds at most {coypub.MAX_ISSUE_NOTE_CHARS} characters, got {len(text)}",
        )
    if any(unicodedata.category(character) == "Cs" for character in text):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "a note must not hold a lone surrogate")
    return text


@command("checks.note", wire.ChecksNoteParams, lambda req: "Note an issue")
def _checks_note(session: Session, project: ProjectState, req: wire.ChecksNoteParams) -> CommandOutcome:
    """Write or remove the user's note on an issue, keyed by the issue's stable id (ADR 0021 §3)."""
    if not ISSUE_ID.fullmatch(req.issue_id):
        raise ProtocolError(ErrorCode.BAD_PARAMS, "issue_id must be an issue's 16 hex digits")
    text = _note_text(req.text)
    row_id = coypub.issue_note_row_id(req.issue_id)
    removed = not text and not req.accepted
    before = project.issue_notes.get(row_id)
    if removed:
        project.issue_notes.pop(row_id, None)
    else:
        project.issue_notes[row_id] = coypub.IssueNote(req.issue_id, text, req.accepted)
    keys = frozenset() if project.issue_notes.get(row_id) == before else frozenset({(ENTITY, row_id)})
    reply = wire.ChecksNoteResult(issue_id=req.issue_id, revision=project.revision, removed=removed)
    return msgspec.to_builtins(reply), keys


# --- checks.run and checks.issues -------------------------------------------------------------------------


def _run_reply(cached: CachedRun, *, from_cache: bool) -> dict[str, Any]:
    result = cached.result
    reply = wire.ChecksRunResult(
        revision=int(result.revision or 0),
        counts_by_severity=result.counts_by_severity(),
        issue_count=len(result.issues),
        not_checked=check_view.not_checked_dtos(result),
        cached=from_cache,
    )
    return msgspec.to_builtins(reply)


async def _cable_network(session: Session, project: ProjectState) -> CableNetwork | None:
    """The cables of the variant for the full run (T-317), with the ground their routes are laid on; None in a
    project without a route, which reads no terrain for it."""
    from coypu_server import cable_scene, handlers  # noqa: PLC0415  (they import this module)

    if not cable_scene.routes_of(project):
        return None
    heights = await handlers._structure_heights(session, project)
    return cable_scene.network_of(project, heights, limits={})


async def _drainage_network(session: Session, project: ProjectState) -> DrainageNetwork | None:
    """The drainage of the variant for the full run (T-330); None in a project without any."""
    from coypu_server import drainage_scene, handlers  # noqa: PLC0415  (they import this module)

    if not drainage_scene.has_drainage(project):
        return None
    heights = await handlers._structure_heights(session, project)
    return drainage_scene.network_of(project, heights, checked=True)


async def handle_checks_run(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The full run as a job: a cached result of the current revision is the answer; else every check runs in
    a worker thread on a view taken now, and its result is cached once it finishes. A cancel ends it at the
    next design or chunk of samples, and nothing is cached."""
    project = _require_project(session)
    _convert(params, wire.ChecksRunParams)
    cached = project.check_result
    builds = check_view.corridor_signature(project)
    if (
        isinstance(cached, CachedRun)
        and cached.result.revision == project.revision
        and same_builds(cached.corridors, builds)
    ):
        return _run_reply(cached, from_cache=True), {}
    network = await _cable_network(session, project)
    drainage = await _drainage_network(session, project)
    view = check_view.session_view(project, detached=True)
    view.cable_network = network
    view.drainage_network = drainage
    packs = check_view.active_packs(project)
    active = _active_dtos(project)
    rules_date = check_view.rules_day(project).isoformat()
    modes = {design_id: view.mode(design_id) for design_id in view.design_ids()}
    report_progress(PROGRESS_PHASE, 0, len(modes))
    # the imported alignments' modes, so a filter by mode keeps their heading kinks (T-256)
    modes.update({alignment_id: str(item.mode) for alignment_id, item in view.imports.items()})

    def progress(done: int, total: int) -> None:
        report_progress(PROGRESS_PHASE, done, total)

    async with session.gate:
        result = await asyncio.to_thread(
            run_checks, view, packs, None, progress=progress, checkpoint=check_job, memo=project.check_memo
        )
    check_job()
    fresh = CachedRun(result, modes, active, builds, rules_date)
    newest = project.check_result
    if session.project is project and (
        not isinstance(newest, CachedRun) or (newest.result.revision or 0) <= (result.revision or 0)
    ):
        project.check_result = fresh
        session.pending_checks = wire.ChecksUpdatedEvent(
            revision=int(result.revision or 0),
            counts_by_severity=result.counts_by_severity(),
        )
    return _run_reply(fresh, from_cache=False), {}


def handle_checks_issues(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The newest full run's issues, filtered, with each issue's note and whether the run is stale."""
    project = _require_project(session)
    req = _convert(params, wire.ChecksIssuesParams)
    cached = project.check_result
    parcels = _parcel_dtos(project)
    if not isinstance(cached, CachedRun):
        reply = wire.ChecksIssuesResult(stale=True, packs=_active_dtos(project), parcels=parcels)
        return msgspec.to_builtins(reply), {}
    result = cached.result
    issues = [
        issue
        for issue in result.issues
        if (req.family is None or issue.family == req.family)
        and (req.severity is None or issue.severity == req.severity)
        and (req.object is None or req.object in issue.objects)
        and (req.mode is None or cached.modes.get(str(issue.args.get("design", ""))) == req.mode)
    ]
    reply = wire.ChecksIssuesResult(
        issues=tuple(check_view.issue_dto(issue, project.issue_notes) for issue in issues),
        not_checked=check_view.not_checked_dtos(result),
        revision=result.revision,
        stale=result.revision != project.revision
        or not same_builds(cached.corridors, check_view.corridor_signature(project)),
        packs=cached.packs,
        parcels=parcels,
    )
    return msgspec.to_builtins(reply), {}


def _parcel_dtos(project: ProjectState) -> tuple[wire.ParcelCrossingDTO, ...]:
    """The "Parcels" table of the checks report (T-259): the parcels the active variant crosses."""
    from coypu_server.parcel_checks import project_crossings

    return tuple(
        wire.ParcelCrossingDTO(reference=row.reference, number=row.number, zone=row.zone, area_m2=row.area_m2)
        for row in project_crossings(project, project.active_variant_id())
    )
