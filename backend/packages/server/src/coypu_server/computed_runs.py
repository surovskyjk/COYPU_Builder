"""`kinematics.compute` and `speeds.get` (T-170 B2): the shared COYPU engines as a service of the session.

A compute reads its inputs on the event loop, at one document revision, then runs the engines in a child
process through `coypu_io_gis.jobs.run_job` under the request's job token, so a cancel kills the child within
the job poll (contract 6). Its result is derived data (ADR 0013 §4): it is never journalled and leaves the
project clean. The session keeps it by the hash of its inputs, so the same inputs, after an undo for example,
are served again without running the engines, and publishes it stamped with the revision and the history
position it read.

A computed run is identified by its alignment, trainset, direction, tier and stopping pattern (T-255). A
compute replaces the runs that earlier computes at the same history position made with the same five;
imported runs are never replaced (T-200). An undo or a redo serves the runs computed at the position it
reaches. Runs computed at another position than the document's are stale (§8) until a new compute finishes.

The inputs follow contract 2 and 3:
- the text is the source file the import of the alignment read, while the alignment is the one that import
  made, else `write_landxml` of the alignment as the session evaluates it, with the writer's defaults. An
  imported alignment whose text the project does not keep is computed from the writer's text, with the
  `kinematics.source_text_fallback` warning that says why;
- a COYPU vehicle runs on the raw rows its import kept, a Builder catalogue vehicle on `rows_from_spec`, and
  its runs carry the "not COYPU-comparable" warning;
- the stops are the project's stops of the compute's stopping pattern (a stop that lists no pattern is in
  every one), in km as the archive stored them while they are the imported ones, else `s_m / 1000`;
- the settings are the last imported archive's, else COYPU v0.4.0's defaults.

The texts, the vehicle rows, the settings and the stop rows are the project's (T-170 B2c): the import that
keeps them records the `engine_sources` row (`coypu_document.engine_sources`), so a save and a reopen compute
from the same bytes, and an undo of the import drops them. A text is kept up to `KEPT_TEXT_MAX_BYTES`, and the
project's texts up to `KEPT_TEXTS_MAX_BYTES` in all, the caps of a source's stored products (T-181).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from coypu_document import engine_sources as kept_sources
from coypu_document import recorder
from coypu_io_coypu.archive import DEFAULT_ACTIVE_PATTERN, PATTERN_KEYS, pattern_stop_rows
from coypu_io_coypu.catalogue.vehicles import Catalogue, load_catalogue, resolve
from coypu_io_coypu.engine_adapter import (
    NOT_COYPU_COMPARABLE_WARNING,
    OWN_PROFILE_WARNING_PREFIX,
    PUBLISHED_TIER,
    has_published_speed,
    stops_from_builder,
    tier_of_plot,
)
from coypu_io_coypu.engine_job import (
    ENGINE_JOB_TARGET,
    EngineReplyError,
    EngineRequest,
    EngineResult,
    decode_result,
    request_tiers,
)
from coypu_io_coypu.vehicles import rows_from_spec
from coypu_io_gis.sources import runner as source_runner
from coypu_io_gis.sources.registry import ReaderFailure
from coypu_io_landxml.writer import write_landxml
from coypu_kernel.messages import keyed
from coypu_kinematics.run import KinematicsRun, RunDirection, Stop
from coypu_kinematics.speeds import CANT_DESIGN_MODES, TierSpeeds
from coypu_kinematics.vehicle import CoypuVehicleRows
from coypu_protocol.messages import (
    ErrorCode,
    KinematicsComputeParams,
    KinematicsComputeResult,
    MessageRef,
    RunSummary,
    SpeedsGetParams,
    SpeedsGetResult,
    SpeedTierSummary,
)
from coypu_server import design_commands
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import (
    ComputedSet,
    EngineSources,
    KeptSourceText,
    ProjectState,
    Session,
    check_job,
    report_progress,
)

COMPUTE_DEADLINE_S = 600.0
"""The engines' child is ended after this. Each descent of the cant design stops on its own budget of 20 s, so
a compute that runs this long is a fault, not a large alignment."""

COMPUTE_LABEL = "the kinematics compute"
COMPUTED_ORIGIN = "computed"
IMPORTED_ORIGIN = "imported"
SETTINGS_DEFAULTS = "defaults"
SETTINGS_ARCHIVE = "archive"
DIRECTIONS = (int(RunDirection.FORWARD), int(RunDirection.REVERSE))

KEY_NOT_COMPARABLE = "run.not_coypu_comparable"
KEY_UNCONVERGED = "speeds.unconverged"
KEY_REFUSED = "kinematics.vehicle_refused"
KEY_UNUSABLE = "kinematics.vehicle_unusable"
KEY_WARNING = "kinematics.warning"
KEY_NO_VEHICLES = "kinematics.no_vehicles"
KEY_NO_RESULT = "speeds.not_computed"
KEY_SOURCE_FALLBACK = "kinematics.source_text_fallback"
KEY_NOT_CERTIFIED = "kinematics.not_certified"
KEY_OWN_PROFILE = "kinematics.own_profile"

ENGINE_SOURCES_KEY = (recorder.ENTITY, kept_sources.ROW_ID)
"""The row group of the project's engine sources, which each import that keeps them records (T-170 B2c)."""
KEPT_TEXT_MAX_BYTES = source_runner.PRODUCT_MAX_BYTES
"""A source text over this is not kept: the cap of one stored product (T-181)."""
KEPT_TEXTS_MAX_BYTES = source_runner.PRODUCTS_MAX_BYTES
"""The project's kept texts hold at most this in all: a text that would pass it is not kept."""

FALLBACK_WHY = {
    kept_sources.SAVED_BEFORE: "the project was saved by a version that did not keep source texts",
    kept_sources.SEVERAL_ALIGNMENTS: "its file holds several alignments",
    kept_sources.OPTIMISED: "it is the optimised geometry of a COYPU archive, not its file",
    kept_sources.TOO_LARGE: "its file is over the {limit} MiB a kept text may hold",
    kept_sources.OTHER_UNIT: "its file is not in metres, and COYPU reads every file as metres",
    kept_sources.OVER_BUDGET: "the project's kept texts would pass the {budget} MiB they may hold in all",
    kept_sources.DAMAGED: "the project file's record of it could not be read",
}
"""Why an imported alignment's text is not kept, by the reason key of `coypu_document.engine_sources`."""

_catalogue_singleton: Catalogue | None = None


def _catalogue() -> Catalogue:
    global _catalogue_singleton
    if _catalogue_singleton is None:
        _catalogue_singleton = load_catalogue()
    return _catalogue_singleton


@dataclass(frozen=True)
class ComputeInputs:
    """The inputs of one compute, read at one revision. `request` goes to the child; `trainset_ids` names the
    trainset of each of its vehicles; `refs` are the warnings of the vehicles left out."""

    alignment_id: str
    request: EngineRequest
    trainset_ids: tuple[str, ...]
    settings_origin: str
    refs: tuple[MessageRef, ...]
    pattern: str = DEFAULT_ACTIVE_PATTERN

    def key(self) -> str:
        """The SHA-256 of every input: the alignment, the text and its index, each vehicle's rows, the stops,
        the settings, the mode, the tiers, the directions and the stopping pattern, so another choice is
        another entry and its runs have other ids (T-255)."""
        request = self.request
        digest = hashlib.sha256()
        for part in (
            self.alignment_id.encode("utf-8"),
            request.landxml_text,
            repr(request.alignment_index).encode("ascii"),
            repr(request.vehicles).encode("utf-8"),
            repr(request.stops).encode("utf-8"),
            json.dumps(request.settings, sort_keys=True, default=repr).encode("utf-8"),
            request.mode.encode("ascii"),
            repr(request.tiers).encode("ascii"),
            repr(request.directions).encode("ascii"),
            self.pattern.encode("ascii"),
        ):
            digest.update(len(part).to_bytes(8, "little"))
            digest.update(part)
        return digest.hexdigest()


def _ref(key: str, message: str, **args: str | int | float) -> MessageRef:
    return MessageRef(key=key, args=args, message=message)


def _kept_bytes(kept: EngineSources) -> int:
    return sum(len(text.text) for text in kept.texts.values())


def keep_source_text(
    project: ProjectState, alignment_ids: Sequence[str], data: bytes | None, reason: str | None = None
) -> None:
    """Keeps the text the imported alignments were read from, for `kinematics.compute` (contract 2), or why it
    is not kept. Only a file of one alignment is kept: COYPU picks an alignment by its position among every
    element named `...Alignment`, which may differ from Builder's count, so a file of several is written again
    instead. `reason` says why `data` is None. A text over `KEPT_TEXT_MAX_BYTES`, or one that would take the
    project's texts over `KEPT_TEXTS_MAX_BYTES`, is not kept (T-170 B2c, contract 4). The caller records
    `ENGINE_SOURCES_KEY` with the import."""
    kept = project.engine_sources
    why = reason
    if data is not None and len(alignment_ids) != 1:
        why = kept_sources.SEVERAL_ALIGNMENTS
    elif data is not None and len(data) > KEPT_TEXT_MAX_BYTES:
        why = kept_sources.TOO_LARGE
    elif data is not None and _kept_bytes(kept) + len(data) > KEPT_TEXTS_MAX_BYTES:
        why = kept_sources.OVER_BUDGET
    if data is None or why is not None:
        for alignment_id in alignment_ids:
            kept.unkept[alignment_id] = why or kept_sources.SEVERAL_ALIGNMENTS
        return
    alignment_id = alignment_ids[0]
    key = kept_sources.alignment_key(project.alignments[alignment_id].alignment)
    kept.texts[alignment_id] = KeptSourceText(data, 0, key)


def fallback_ref(project: ProjectState, alignment_id: str) -> MessageRef:
    """The warning of an imported alignment computed from the writer's text because its own is not kept."""
    sources = project.engine_sources
    reason = sources.unkept.get(alignment_id)
    if reason is None:
        reason = kept_sources.DAMAGED if sources.damage is not None else kept_sources.SAVED_BEFORE
    why = FALLBACK_WHY[reason].format(
        limit=KEPT_TEXT_MAX_BYTES // (1024 * 1024), budget=KEPT_TEXTS_MAX_BYTES // (1024 * 1024)
    )
    return _ref(
        KEY_SOURCE_FALLBACK,
        f"the engines read Builder's own LandXML of this alignment, not its source file, because {why}; the "
        "results may not match COYPU's bit for bit",
        reason=reason,
    )


def _alignment_text(project: ProjectState, alignment_id: str) -> tuple[bytes, int, tuple[MessageRef, ...]]:
    """The LandXML text the adapter reads for the alignment (contract 2), the alignment's index in it, and
    the fallback warning of an imported alignment whose own text is not kept. The kept text is read while the
    alignment is the one its import made (`alignment_key`): an edit of its geometry switches to the
    writer's text, and an undo back to the imported state reads the kept text again (T-170 B2c, contract
    3)."""
    entry = project.alignments.get(alignment_id)
    refs: tuple[MessageRef, ...] = ()
    if entry is not None:
        kept = project.engine_sources.texts.get(alignment_id)
        if kept is None:
            refs = (fallback_ref(project, alignment_id),)
        elif kept.alignment_key == kept_sources.alignment_key(entry.alignment):
            return kept.text, kept.index, ()
        alignment = entry.alignment
    else:
        design = design_commands.active_entry(project, alignment_id)
        if design is None:
            raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown alignment_id '{alignment_id}'")
        alignment = evaluation_of(project.evaluations, alignment_id, design.design).alignment
    if project.crs is None:
        raise ProtocolError(
            ErrorCode.CRS_REQUIRED, "the project has no CRS, so its alignment cannot be written"
        )
    return write_landxml([alignment], project.crs), 0, refs


def _vehicles(
    project: ProjectState, vehicle_ids: Sequence[str] | None
) -> tuple[list[CoypuVehicleRows], list[str], list[MessageRef]]:
    """Each asked trainset's rows: its COYPU vehicle's kept rows, else its catalogue vehicle's (contract 3). A
    trainset whose rows cannot be made is left out with a warning."""
    ids = list(project.trainsets) if vehicle_ids is None else list(dict.fromkeys(vehicle_ids))
    rows: list[CoypuVehicleRows] = []
    kept_ids: list[str] = []
    refs: list[MessageRef] = []
    for trainset_id in ids:
        trainset = project.trainsets.get(trainset_id)
        if trainset is None:
            raise ProtocolError(ErrorCode.NOT_FOUND, f"unknown vehicle_id '{trainset_id}'")
        kept = project.engine_sources.vehicle_rows.get(trainset_id)
        if kept is None:
            spec = resolve(_catalogue(), trainset.spec_key)
            try:
                if spec is None:
                    raise ValueError(f"the catalogue has no vehicle '{trainset.spec_key}'")
                kept = rows_from_spec(spec)
            except ValueError as exc:
                name = trainset.name or trainset.spec_key
                refs.append(
                    _ref(
                        KEY_UNUSABLE,
                        f"{name} has no COYPU vehicle data in this session, and its catalogue vehicle cannot "
                        f"run: {exc}",
                        vehicle=name,
                    )
                )
                continue
        rows.append(kept)
        kept_ids.append(trainset_id)
    return rows, kept_ids, refs


def active_pattern(project: ProjectState) -> str:
    """The stopping pattern a compute takes by default: the last imported archive's active one, else Os."""
    pattern = (project.engine_sources.settings or {}).get("activeStopPattern")
    return pattern if pattern in PATTERN_KEYS else DEFAULT_ACTIVE_PATTERN


def in_pattern(stop: Stop, pattern: str) -> bool:
    """Whether a stop is one of the pattern's: it lists the pattern, or it lists none (a stop no archive
    classified is in every pattern)."""
    return not stop.patterns or pattern in stop.patterns


def _stops(project: ProjectState, stops: Sequence[Stop] | None, pattern: str) -> tuple[tuple[Any, ...], ...]:
    """COYPU's stop rows: those `stops` names, else the project's stops of `pattern`. They are the archive's
    own km while the stops are the ones it became: its `trainStops` for its active pattern, its stop records
    of the pattern for another (`stops_model.patternTrainStops`). Otherwise they are `s_m / 1000`."""
    sources = project.engine_sources
    imported = sources.stop_rows is not None and sources.stops is not None
    if stops is not None:
        chosen = tuple(stops)
        if imported and chosen == sources.stops:
            return sources.stop_rows
        return tuple(tuple(row) for row in stops_from_builder(chosen))
    if imported and project.stops == sources.stops:
        if pattern == active_pattern(project):
            return sources.stop_rows
        records = (sources.settings or {}).get("stopRecords")
        if records:
            return pattern_stop_rows(records, pattern)
    chosen = tuple(stop for stop in project.stops if in_pattern(stop, pattern))
    return tuple(tuple(row) for row in stops_from_builder(chosen))


def design_tier(settings: Mapping[str, Any] | None) -> str:
    """The archive's design tier: the settings' `profileDefault`, else I150 (`request_tiers`' default)."""
    try:
        return request_tiers(None, settings)[0]
    except ValueError:
        return "I150"


def imported_identity(
    rows: CoypuVehicleRows | None, settings: Mapping[str, Any] | None
) -> tuple[str | None, str | None]:
    """The tier and the pattern of a run imported from a COYPU archive (contract 4): the tier its vehicle's
    `speedLimitPlot` names, else the archive's design tier, and the archive's active pattern."""
    tier = tier_of_plot(rows.speed_limit_plot if rows is not None else None) or design_tier(settings)
    pattern = (settings or {}).get("activeStopPattern")
    return tier, pattern if pattern in PATTERN_KEYS else DEFAULT_ACTIVE_PATTERN


def _directions(directions: Sequence[int] | None) -> tuple[int, ...]:
    if directions is None:
        return DIRECTIONS
    chosen = tuple(directions)
    if not chosen or len(set(chosen)) != len(chosen) or not set(chosen) <= set(DIRECTIONS):
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(MESSAGES, "kinematics.bad_directions", directions=", ".join(str(d) for d in chosen)),
        )
    return tuple(direction for direction in DIRECTIONS if direction in chosen)


def _pattern(project: ProjectState, pattern: str | None) -> str:
    if pattern is None:
        return active_pattern(project)
    if pattern not in PATTERN_KEYS:
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(MESSAGES, "kinematics.bad_pattern", pattern=pattern, patterns=", ".join(PATTERN_KEYS)),
        )
    return pattern


def compute_inputs(project: ProjectState, req: KinematicsComputeParams) -> ComputeInputs:
    """The inputs of `req`, read from the project as it is now. Refusals are `ProtocolError`s."""
    if req.mode not in CANT_DESIGN_MODES:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, f"mode must be one of {', '.join(CANT_DESIGN_MODES)}, not '{req.mode}'"
        )
    settings = project.engine_sources.settings
    if req.tiers is not None and PUBLISHED_TIER in req.tiers and not has_published_speed(settings):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "kinematics.no_published_speed"))
    try:
        tiers = request_tiers(req.tiers, settings)
    except ValueError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    directions = _directions(req.directions)
    pattern = _pattern(project, req.pattern)
    text, index, text_refs = _alignment_text(project, req.alignment_id)
    rows, trainset_ids, refs = _vehicles(project, req.vehicle_ids)
    if not rows:
        raise ProtocolError(
            ErrorCode.EMPTY,
            "no vehicle of the project can run: add a trainset, or import a COYPU archive with its vehicles",
            key=KEY_NO_VEHICLES,
        )
    stops = None
    if req.stops is not None:
        stops = tuple(
            Stop(dto.station_m, dto.dwell_s, dto.name, dto.stop_id, tuple(dto.patterns)) for dto in req.stops
        )
    request = EngineRequest(
        landxml_text=text,
        vehicles=tuple(rows),
        stops=_stops(project, stops, pattern),
        settings=settings,
        mode=req.mode,
        tiers=tiers,
        directions=directions,
        alignment_index=index,
    )
    return ComputeInputs(
        alignment_id=req.alignment_id,
        request=request,
        trainset_ids=tuple(trainset_ids),
        settings_origin=SETTINGS_DEFAULTS if settings is None else SETTINGS_ARCHIVE,
        refs=(*text_refs, *refs),
        pattern=pattern,
    )


def run_engines(request: EngineRequest) -> tuple[EngineResult, float]:
    """Blocking: the engines in a child process, under the job token of the calling request, so a cancel kills
    the child (contract 6). Returns the decoded result and the seconds from the start of the child to it."""
    started = time.perf_counter()
    from coypu_io_gis import jobs as parse_jobs  # deferred: numpy costs about a second at start-up (ADR 0012)

    payload = parse_jobs.run_job(ENGINE_JOB_TARGET, (request,), COMPUTE_DEADLINE_S, COMPUTE_LABEL)
    if type(payload) is not bytes:
        raise EngineReplyError("the engine job's reply is not bytes")
    result = decode_result(payload)
    return result, time.perf_counter() - started


def _run_id(alignment_id: str, key: str, index: int) -> str:
    digest = hashlib.sha256(f"{alignment_id}\0{key}".encode()).hexdigest()[:16]
    return f"computed-{digest}-{index}"


def run_refs(run: KinematicsRun, tier: str = "") -> tuple[MessageRef, ...]:
    """A computed run's warnings as keyed messages (ADR 0019), parallel to its `warnings`. `tier` is the run's
    tier, which the own-profile warning names."""
    refs = []
    for text in run.warnings:
        if text == NOT_COYPU_COMPARABLE_WARNING:
            refs.append(_ref(KEY_NOT_COMPARABLE, text))
        elif text.startswith(OWN_PROFILE_WARNING_PREFIX):
            profile = text.split("'")[1] if text.count("'") >= 2 else ""
            refs.append(_ref(KEY_OWN_PROFILE, text, profile=profile, tier=tier))
        else:
            refs.append(_ref(KEY_WARNING, text))
    return tuple(refs)


def not_certified_refs(result: EngineResult, names: Sequence[str]) -> tuple[MessageRef, ...]:
    """One `kinematics.not_certified` warning per vehicle and tier the gate gave no run (contract 3), as
    COYPU's matrix marks the cell "not certified". `names` are the vehicles' names by their index."""
    refs = []
    for index, tier in result.not_certified:
        vehicle = names[index] if index < len(names) else ""
        refs.append(
            MessageRef(
                key=KEY_NOT_CERTIFIED,
                args={"vehicle": vehicle, "tier": tier},
                message=keyed(MESSAGES, KEY_NOT_CERTIFIED, vehicle=vehicle, tier=tier).message,
            )
        )
    return tuple(refs)


def tier_summaries(result: EngineResult) -> tuple[SpeedTierSummary, ...]:
    summaries = []
    offset = 0
    for tier in result.speeds.tiers:
        count = len(tier.station_m)
        summaries.append(
            SpeedTierSummary(
                tier=tier.tier,
                converged=tier.converged,
                iteration_count=tier.iteration_count,
                offset=offset,
                count=count,
            )
        )
        offset += count
    return tuple(summaries)


def speed_refs(result: EngineResult) -> tuple[MessageRef, ...]:
    """One `speeds.unconverged` warning per tier that did not converge, naming the tier and its iterations
    (contract 5), made from the tier itself."""
    return tuple(
        _ref(
            KEY_UNCONVERGED,
            f"the cant design of tier {tier.tier} did not converge after {tier.iteration_count} iterations "
            "within the engine's time budget, so its speeds are provisional",
            tier=tier.tier,
            iterations=int(tier.iteration_count),
        )
        for tier in result.speeds.tiers
        if not tier.converged
    )


def position_of(project: ProjectState) -> tuple[int, int]:
    """The history position of the document: its cursor and the revision of the entry there (T-166 B1)."""
    return project.history_cursor, project.cursor_revision


def is_stale(project: ProjectState, computed: ComputedSet) -> bool:
    """A computed set is stale while the document is at another history position than its compute read: an
    edit moves it, and an undo back to that position makes the set current again (T-200)."""
    return computed.position != position_of(project)


def computed_summary(project: ProjectState, computed: ComputedSet, index: int) -> RunSummary:
    run = computed.result.runs[index]
    tier = computed.tier(index)
    return RunSummary(
        run_id=computed.run_ids[index],
        name=run.name,
        alignment_id=computed.alignment_id,
        trainset_id=computed.trainset_ids[index],
        direction=int(run.direction),
        station_start=float(run.station_m[0]),
        station_end=float(run.station_m[-1]),
        duration_s=float(run.time_s[-1]),
        sample_count=len(run.station_m),
        stop_count=len(run.stops),
        warnings=run.warnings,
        warning_refs=run_refs(run, tier),
        stale=is_stale(project, computed),
        origin=COMPUTED_ORIGIN,
        revision=computed.revision,
        tier=tier or None,
        pattern=computed.pattern or None,
    )


def computed_summaries(project: ProjectState) -> tuple[RunSummary, ...]:
    """The computed runs the document's history position serves, in compute order."""
    return tuple(
        computed_summary(project, computed, index)
        for computed, index in project.computed.runs_at(position_of(project))
    )


def computed_run(project: ProjectState, run_id: str) -> tuple[KinematicsRun, ComputedSet] | None:
    found = project.computed.run(run_id, position_of(project))
    if found is None:
        return None
    computed, index = found
    return computed.result.runs[index], computed


def _publish(
    project: ProjectState,
    inputs: ComputeInputs,
    key: str,
    read: tuple[int, tuple[int, int]],
    result: EngineResult,
) -> ComputedSet:
    """Publishes the result of a compute that read the revision and history position `read`."""
    revision, position = read
    run_ids = tuple(_run_id(inputs.alignment_id, key, index) for index in range(len(result.runs)))
    trainset_ids = tuple(
        inputs.trainset_ids[run.vehicle_index] if run.vehicle_index < len(inputs.trainset_ids) else None
        for run in result.runs
    )
    computed = ComputedSet(
        alignment_id=inputs.alignment_id,
        key=key,
        revision=revision,
        result=result,
        run_ids=run_ids,
        trainset_ids=trainset_ids,
        settings_origin=inputs.settings_origin,
        position=position,
        combos=frozenset(
            (trainset_id, int(direction), tier, inputs.pattern)
            for trainset_id in inputs.trainset_ids
            for direction in inputs.request.directions
            for tier in inputs.request.tiers
        ),
        pattern=inputs.pattern,
    )
    project.computed.publish(computed)
    return computed


Offload = Callable[..., Awaitable[Any]]


async def compute(
    session: Session, project: ProjectState, req: KinematicsComputeParams, offload: Offload
) -> KinematicsComputeResult:
    """`kinematics.compute`, run as a job (T-163 B). The inputs are read at once, with no await between the
    revision and them. `offload` runs a blocking call off the event loop (`handlers._offload`). The first
    progress is "computing" 0 of 1, as the engines start: a job sends at most one progress per interval, so a
    report just before it would hold it back, and the client would not learn that the engines run."""
    revision = project.revision
    position = position_of(project)
    inputs = compute_inputs(project, req)
    key = inputs.key()
    result = project.computed.cached(key)
    cached = result is not None
    child_s = 0.0
    if result is None:
        check_job()
        report_progress("computing", 0, 1)
        try:
            result, child_s = await offload(session, run_engines, inputs.request)
        except ValueError as exc:
            check_job()  # a child ended by a cancel may fail on its pipe before the cancel is seen
            raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
        except (EngineReplyError, ReaderFailure) as exc:
            check_job()
            raise ProtocolError(ErrorCode.INTERNAL, str(exc)) from exc
        check_job()  # a cancel discards the result: nothing is kept or published
        project.computed.keep(key, result)
    report_progress("computing", 1, 1)
    computed = _publish(project, inputs, key, (revision, position), result)
    runs = tuple(computed_summary(project, computed, index) for index in range(len(computed.run_ids)))
    refs = (
        *inputs.refs,
        *speed_refs(result),
        *(_ref(KEY_REFUSED, text) for text in result.warnings),
        *not_certified_refs(result, [rows.name for rows in inputs.request.vehicles]),
    )
    return KinematicsComputeResult(
        alignment_id=inputs.alignment_id,
        revision=revision,
        mode=result.speeds.mode,
        settings=inputs.settings_origin,
        tiers=tier_summaries(result),
        runs=runs,
        cached=cached,
        engine_s=0.0 if cached else float(result.engine_s),
        child_s=float(child_s),
        warnings=tuple(ref.message for ref in refs),
        warning_refs=tuple(refs),
    )


def designed_cant(
    project: ProjectState, alignment_id: str, tier: str | None, own: ComputedSet | None = None
) -> TierSpeeds | None:
    """The cant design of `tier` for the alignment while it is not out of date (T-328): that of the compute
    `own`, which made the run, else the one `speeds.get` serves. None when there is no such design, or when it
    puts no cant anywhere."""
    computed = own or project.computed.current_at(alignment_id, position_of(project))
    if computed is None or tier is None or is_stale(project, computed):
        return None
    speeds = computed.result.speeds
    if speeds.mode != "design" or tier not in {entry.tier for entry in speeds.tiers}:
        return None
    found = speeds.tier(tier)
    return found if np.any(found.cant_mm) else None


def speeds(project: ProjectState, req: SpeedsGetParams) -> tuple[SpeedsGetResult, dict[str, np.ndarray]]:
    """`speeds.get`: the cant design of the alignment's compute that the history position serves, every tier,
    as float32 blobs."""
    computed = project.computed.current_at(req.alignment_id, position_of(project))
    if computed is None:
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            f"no speeds have been computed for alignment '{req.alignment_id}'; compute them first",
            key=KEY_NO_RESULT,
            args={"alignment_id": req.alignment_id},
        )
    tiers = computed.result.speeds.tiers

    def joined(name: str) -> np.ndarray:
        return np.concatenate([np.asarray(getattr(tier, name), dtype=np.float64) for tier in tiers]).astype(
            np.float32
        )

    blobs = {
        "station": joined("station_m"),
        "speed": joined("speed_ms"),
        "cant": joined("cant_mm"),
        "cant_deficiency": joined("cant_deficiency_mm"),
    }
    refs = speed_refs(computed.result)
    reply = SpeedsGetResult(
        alignment_id=req.alignment_id,
        revision=computed.revision,
        stale=is_stale(project, computed),
        mode=computed.result.speeds.mode,
        tiers=tier_summaries(computed.result),
        warnings=tuple(ref.message for ref in refs),
        warning_refs=refs,
    )
    return reply, blobs
