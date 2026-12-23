"""Starting a design (T-176): a design drawn through clicked points, and the PIs and VPIs of a design read
from and written to CSV. Both changes are commands (ADR 0013); the export is read-only.

The handlers in `handlers` do what needs the event loop or a worker thread first (the ground heights under
the ends, reading and checking the CSV files) and hand the command a request that carries the results, so the
executor itself reads no file.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import msgspec

from coypu_design.alignment import draw_fit
from coypu_design.alignment.alignment_design import (
    VPI,
    AlignmentDesign,
    Infeasible,
    LockedEdit,
    evaluate_full,
)
from coypu_design.alignment.start import CurveDefaults, design_from_points, horizontal_end
from coypu_document import coypub
from coypu_document.coypub import StoredDesign
from coypu_document.design_tables import status_after_edit
from coypu_document.recorder import ENTITY
from coypu_io_landxml import design_csv
from coypu_io_landxml.design_csv import PiRow, VpiRow
from coypu_kernel.ids import new_id
from coypu_kernel.modes import Mode
from coypu_params.template import Template
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import design_commands, placement_scene, templates
from coypu_server.commands import CORRIDOR_SPANS_KEY, SPANS_KEY, CommandOutcome, SpanChange, command
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import refusal
from coypu_server.session import ProjectState, Session

DEFAULT_MODE = Mode.HEAVY_RAIL


def _refusal(message: str) -> ProtocolError:
    return ProtocolError(ErrorCode.BAD_PARAMS, message)


# --- templates --------------------------------------------------------------------------------------------


def template_dto(entry: templates.TemplateEntry) -> wire.TemplateDTO:
    template = entry.template
    return wire.TemplateDTO(
        name=entry.name,
        mode="" if template is None else template.mode,
        source=entry.source,
        file=entry.file,
        error=entry.error,
        crs=None if template is None or template.crs_epsg is None else f"EPSG:{template.crs_epsg}",
        tracks=None if template is None else template.tracks,
        description="" if template is None else template.description,
    )


def named_template(name: str) -> templates.TemplateEntry:
    """The template called `name`, or a refusal that says why there is none."""
    try:
        return templates.find_template(name)
    except KeyError:
        raise _refusal(f"no template is called '{name}'; template.list names them") from None
    except ValueError as exc:
        raise _refusal(str(exc)) from None


def project_template(project: ProjectState) -> Template | None:
    """The template the project was made from: the text its `definition` table holds (ADR 0016 §5), so a
    project keeps its defaults when the file on disk changes. None when it was made without one."""
    return None if project.working is None else templates.recorded_template(project.working.open())


def template_for(project: ProjectState, name: str | None) -> Template | None:
    """The template a design method uses: the one named, else the project's own."""
    if name is not None:
        template = named_template(name).template
        assert template is not None  # named_template refuses one that does not load
        return template
    return project_template(project)


def curve_defaults(template: Template | None) -> CurveDefaults | None:
    if template is None:
        return None
    return CurveDefaults(
        radius_m=template.defaults.radius_m,
        transition=template.defaults.transition,
        transition_length=template.transition_length_m,
        vertical_radius_m=template.defaults.vertical_radius_m,
    )


def _mode(template: Template | None) -> Mode:
    return DEFAULT_MODE if template is None else Mode(template.mode)


def _gauge(template: Template | None) -> dict[str, float]:
    if template is None:
        return {}
    return {"gauge_mm": template.gauge_mm, "base_mm": template.cant_base_mm}


def _store_new(project: ProjectState, design: AlignmentDesign) -> wire.DesignCreateResult:
    """Store a new design in the active variant, as `design.create` does, and return its reply."""
    try:
        evaluation = evaluate_full(design)
    except (Infeasible, LockedEdit, IndexError, ValueError) as exc:
        raise design_commands.refusal_of(exc) from None
    stored = StoredDesign(
        design=design,
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status="new",
    )
    key = design_commands._store(project, coypub.alignment_design_row(design.id, stored), stored)
    project.evaluations.put(design.id, key, evaluation)
    return wire.DesignCreateResult(
        design_id=design.id,
        revision=project.revision,
        status="new",
        warnings=design_commands.warnings_of(evaluation),
    )


# --- design.create_from_points ----------------------------------------------------------------------------


@dataclass(frozen=True)
class DrawRequest:
    """`design.create_from_points` with what its handler looked up: the template and the ground heights
    under the two end points."""

    params: wire.DesignCreateFromPointsParams
    template: Template | None
    end_heights: tuple[float, float]


@command(
    "design.create_from_points",
    wire.DesignCreateFromPointsParams,
    lambda req: f"Draw design {req.params.name}",
)
def _create_from_points(session: Session, project: ProjectState, req: DrawRequest) -> CommandOutcome:
    params = req.params
    if len(params.points) < 2:
        raise _refusal(f"a design needs at least 2 points, got {len(params.points)}")
    name = design_commands.design_name(params.name)
    design_id = str(new_id())
    try:
        design = design_from_points(
            id=design_id,
            name=name,
            mode=_mode(req.template),
            points=params.points,
            defaults=curve_defaults(req.template),
            end_heights=req.end_heights,
            **_gauge(req.template),
        )
    except Infeasible as exc:
        raise _draw_refusal(req, exc) from None
    except ValueError as exc:
        raise design_commands.refusal_of(exc) from None
    reply = _store_new(project, design)
    return msgspec.to_builtins(reply), frozenset({(ENTITY, design_id)})


def _draw_refusal(req: DrawRequest, exc: Infeasible) -> ProtocolError:
    """One short sentence for each PI whose curve does not fit (T-299); the design's own reasons when it fails
    for something else, such as two points at one place."""
    found = draw_fit.problems(draw_fit.fit_points(req.params.points, curve_defaults(req.template)))
    if not found:
        return design_commands.refusal_of(exc)
    if len(found) == 1:
        return refusal(ErrorCode.BAD_PARAMS, found[0])
    refs = [wire.MessageRef(key=item.key, args=item.message_args, message=item.message) for item in found]
    return ProtocolError(ErrorCode.BAD_PARAMS, "; ".join(item.message for item in found), refs=refs)


# --- design.import_csv ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CsvImportRequest:
    """`design.import_csv` with the rows its handler read and checked, the project's template, and the
    ground heights under the ends of a new design that has no VPI file."""

    params: wire.DesignImportCsvParams
    pis: tuple[PiRow, ...] | None
    vpis: tuple[VpiRow, ...] | None
    template: Template | None
    end_heights: tuple[float, float]
    name: str


def _import_label(req: CsvImportRequest) -> str:
    return "Import a design from CSV" if req.params.design_id is None else "Import PIs and VPIs from CSV"


@command("design.import_csv", wire.DesignImportCsvParams, _import_label)
def _import_csv(session: Session, project: ProjectState, req: CsvImportRequest) -> CommandOutcome:
    if req.params.design_id is None:
        return _import_new(project, req)
    return _import_into(project, req)


def _import_new(project: ProjectState, req: CsvImportRequest) -> CommandOutcome:
    if req.pis is None:
        raise _refusal("a new design needs pis_path")
    defaults = curve_defaults(req.template)
    design_id = str(new_id())
    try:
        pis, cant = design_csv.pis_from_rows(req.pis, defaults=defaults)
        plan = AlignmentDesign(
            id=design_id,
            name=req.name,
            mode=_mode(req.template),
            station_start=0.0,
            pis=pis,
            vpis=(),
            cant=cant,
            **_gauge(req.template),
        )
        if req.vpis is not None:
            vpis = design_csv.vpis_from_rows(req.vpis, defaults=defaults)
        else:
            start, end = req.end_heights
            vpis = (VPI(plan.station_start, start), VPI(horizontal_end(plan), end))
    except (Infeasible, ValueError) as exc:
        raise design_commands.refusal_of(exc) from None
    reply = _store_new(project, replace(plan, vpis=vpis))
    result = wire.DesignImportCsvResult(
        design_id=design_id,
        revision=reply.revision,
        status=reply.status,
        created=True,
        pi_count=len(pis),
        vpi_count=len(vpis),
        warnings=reply.warnings,
    )
    return msgspec.to_builtins(result), frozenset({(ENTITY, design_id)})


def _import_into(project: ProjectState, req: CsvImportRequest) -> CommandOutcome:
    design_id = req.params.design_id
    assert design_id is not None
    entry = design_commands.entry_of(project, design_id)
    design_commands.refuse_derived_edit(project, entry)  # a derived track follows its reference (T-178)
    design_commands.junction_follow().refuse_locked(entry)  # a generated leg is its junction's (T-187)
    if req.pis is None and req.vpis is None:
        raise _refusal("give pis_path, vpis_path or both")
    defaults = curve_defaults(req.template)
    design = entry.design
    try:
        if req.pis is not None:
            pis, cant = design_csv.pis_from_rows(req.pis, defaults=defaults, existing=entry.design)
            design = replace(design, pis=pis, cant=cant)
        if req.vpis is not None:
            design = replace(
                design, vpis=design_csv.vpis_from_rows(req.vpis, defaults=defaults, existing=entry.design)
            )
    except ValueError as exc:
        raise _refusal(str(exc)) from None
    keep = (
        design_commands.keep_default(entry.status)
        if req.params.keep_chainage is None
        else req.params.keep_chainage
    )
    if not keep:
        design = replace(design, chainage_breaks=())
    try:
        evaluation = evaluate_full(design)
    except (Infeasible, LockedEdit, IndexError, ValueError) as exc:
        raise design_commands.refusal_of(exc) from None
    if design == entry.design:
        result = wire.DesignImportCsvResult(
            design_id=design_id,
            revision=project.revision,
            status=entry.status,
            created=False,
            pi_count=len(design.pis),
            vpi_count=len(design.vpis),
            warnings=design_commands.warnings_of(evaluation),
        )
        return msgspec.to_builtins(result), frozenset()
    status = status_after_edit(entry.status) or entry.status
    before = placement_scene.alignment_of(project, design_id)
    after = evaluation.alignment
    # The whole design is replaced, so what follows it follows its whole length as one span (T-191), through
    # the hooks of `design.edit` (`design_commands.store_and_follow`).
    span = (
        None
        if before is None
        else SpanChange(
            design_id,
            (before.station_start, before.station_end),
            (after.station_start, after.station_end),
            after.station_end - before.station_end,
        )
    )
    keys, changes, corridor = design_commands.store_and_follow(
        project, entry, design, evaluation, status, span
    )
    result = wire.DesignImportCsvResult(
        design_id=design_id,
        revision=project.revision,
        status=status,
        created=False,
        pi_count=len(design.pis),
        vpi_count=len(design.vpis),
        warnings=design_commands.warnings_of(evaluation),
    )
    return msgspec.to_builtins(result) | {SPANS_KEY: changes, CORRIDOR_SPANS_KEY: corridor}, frozenset(keys)


# --- paths ------------------------------------------------------------------------------------------------


def csv_path(raw: str, field: str) -> Path:
    """A CSV path as a request gives it: absolute and ending in `.csv` (the rules of `project.save`)."""
    path = Path(raw)
    if not path.is_absolute():
        raise _refusal(f"{field} must be absolute, got '{raw}'")
    if path.suffix.lower() != ".csv":
        raise _refusal(f"{field} must end in .csv, got '{raw}'")
    return path


def name_of(path: Path) -> str:
    return path.stem or "Design"
