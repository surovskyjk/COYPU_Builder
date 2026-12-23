"""The export table (ADR 0028 §2, the T-231 contract A4): each export kind, its option type and its
function over the
in-process session.

An export reads the project the build made and writes a file the recipe names. Every export that a later task
adds is one row here (`EXPORTS`), so the recipe runner and the CLI's `export` pick it up without code of their
own. The functions call the export's own method on the session, which runs the same code the app runs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

import msgspec

from coypu_kernel.messages import render
from coypu_server.message_keys import MESSAGES


class LandxmlOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`landxml`: the designs written as LandXML 1.2 (`design.export_landxml`)."""

    path: str
    design_ids: tuple[str, ...]
    krovak_tokens: str = "positive"


def _landxml(session: Any, options: LandxmlOptions) -> dict[str, Any]:
    return session.call(
        "design.export_landxml",
        {
            "design_ids": list(options.design_ids),
            "path": options.path,
            "krovak_tokens": options.krovak_tokens,
        },
    )


class ReportOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`report`: the quantity and cost report (`report.export`, T-213), of the active variant's quantities,
    computed first. `format` defaults to `xlsx` for a `.xlsx` path and to `csv` otherwise."""

    path: str
    format: str | None = None
    sections: tuple[str, ...] = ("quantities", "estimate")
    group_by: tuple[str, ...] = ()
    compare_with: str | None = None
    language: str = "en"


def _report(session: Any, options: ReportOptions) -> dict[str, Any]:
    session.call("quantities.compute", {})
    chosen = options.format or ("xlsx" if options.path.lower().endswith(".xlsx") else "csv")
    params: dict[str, Any] = {
        "path": options.path,
        "format": chosen,
        "sections": list(options.sections),
        "group_by": list(options.group_by),
        "language": options.language,
        "overwrite": True,
    }
    if options.compare_with is not None:
        params["compare_with"] = options.compare_with
    return session.call("report.export", params)


class DrawingsOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`drawings`: sheets written as one PDF, one DXF or one SVG per sheet (`drawing.export`, T-220, which
    runs `drawing_export.export_sheets`): the sheets of `sheet_set_id`, or every sheet of the active
    variant's sets when it is null. `format` defaults to the path's suffix, and `time` fixes every date in
    the files that are written."""

    path: str
    format: str | None = None
    sheet_set_id: str | None = None
    time: str | None = None


def _drawings(session: Any, options: DrawingsOptions) -> dict[str, Any]:
    chosen = options.format or options.path.rsplit(".", 1)[-1].lower()
    params: dict[str, Any] = {"path": options.path, "format": chosen, "overwrite": True}
    if options.time is not None:
        params["time"] = options.time
    if options.sheet_set_id is not None:
        params["sheet_set_id"] = options.sheet_set_id
    else:
        sets = session.call("sheet_set.list", {})["sets"]
        params["sheet_ids"] = [sheet["id"] for item in sets for sheet in item["sheets"]]
    return session.call("drawing.export", params)


class ExportValidationError(Exception):
    """An export wrote its file, and the file's validation found faults (exit 3): the kind, the count of the
    findings and the first one's sentence."""

    def __init__(self, kind: str, count: int, first: str) -> None:
        self.kind = kind
        self.count = count
        self.message = render(
            MESSAGES, "build.validation_failed", {"kind": kind, "count": count, "first": first}
        )
        super().__init__(self.message)


# T-231 B (F181): the IFC model, the glTF scene and the BCF archive


class IfcOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`ifc`: the IFC 4.3 file of a variant (`ifc.export`), validated after it is written (`ifc.validate`)."""

    path: str
    variant: str | None = None
    terrain: bool = False
    terrain_buffer_m: float = 50.0
    sleepers: str = "none"
    time: str | None = None
    validate: bool = True


def ifc_verdict(reply: Mapping[str, Any]) -> tuple[int, str]:
    """The verdict of `ifc.validate`'s reply: the count of its findings, and the first one's sentence."""
    findings = list(reply.get("findings") or ())
    first = "" if not findings else str(findings[0].get("message", findings[0].get("key", "")))
    return len(findings), first


def _ifc(session: Any, options: IfcOptions) -> dict[str, Any]:
    params: dict[str, Any] = {
        "path": options.path,
        "options": {
            "terrain": options.terrain,
            "terrain_buffer_m": options.terrain_buffer_m,
            "sleepers": options.sleepers,
            "time": options.time,
        },
        "overwrite": True,
    }
    if options.variant is not None:
        params["variant"] = options.variant
    reply = session.call("ifc.export", params)
    if options.validate:
        count, first = ifc_verdict(session.call("ifc.validate", {"path": options.path}))
        if count:
            raise ExportValidationError("ifc", count, first)
    return reply


class GltfOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`gltf`: the binary glTF scene of a variant (`gltf.export`). `box` is the extent (min E, min N, max E,
    max N); none takes the variant's alignments and 200 m around them."""

    path: str
    variant: str | None = None
    box: tuple[float, float, float, float] | None = None
    layers: tuple[str, ...] | None = None
    terrain: bool = False


def _gltf(session: Any, options: GltfOptions) -> dict[str, Any]:
    params: dict[str, Any] = {"path": options.path, "terrain": options.terrain, "overwrite": True}
    if options.variant is not None:
        params["variant"] = options.variant
    if options.box is not None:
        params["extent"] = {"box": list(options.box)}
    if options.layers is not None:
        params["layers"] = list(options.layers)
    return session.call("gltf.export", params)


class BcfOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`bcf`: the review topics as a BCF 3.0 archive (`review.export_bcf`). `topics` none writes every topic;
    `issues` and `include_open_issues` add the newest check run's issues as topics."""

    path: str
    topics: tuple[str, ...] | None = None
    issues: tuple[str, ...] | None = None
    include_open_issues: bool = False


def _bcf(session: Any, options: BcfOptions) -> dict[str, Any]:
    params: dict[str, Any] = {
        "path": options.path,
        "include_open_issues": options.include_open_issues,
        "overwrite": True,
    }
    if options.topics is not None:
        params["topics"] = list(options.topics)
    if options.issues is not None:
        params["issues"] = list(options.issues)
    return session.call("review.export_bcf", params)


@dataclass(frozen=True)
class ExportSpec:
    """One row of the export table: the option type a recipe's export is checked against, and the function
    that writes the file over the in-process session."""

    kind: str
    options: type[msgspec.Struct]
    run: Callable[[Any, Any], dict[str, Any]]


class ModelDxfOptions(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    """`model_dxf`: the active variant as one DXF in true coordinates (`export.model_dxf`, T-283). `time`
    fixes the file's dates."""

    path: str
    dimension: str = "2d"
    alignment_id: str | None = None
    language: str = "en"
    time: str | None = None


def _model_dxf(session: Any, options: ModelDxfOptions) -> dict[str, Any]:
    params = {name: getattr(options, name) for name in options.__struct_fields__}
    return session.call("export.model_dxf", {**params, "overwrite": True})


EXPORTS: Final[dict[str, ExportSpec]] = {
    "landxml": ExportSpec("landxml", LandxmlOptions, _landxml),
    "report": ExportSpec("report", ReportOptions, _report),  # T-213
    "drawings": ExportSpec("drawings", DrawingsOptions, _drawings),  # T-220
    # T-231 B (F181): the IFC model, the glTF scene and the BCF archive
    "ifc": ExportSpec("ifc", IfcOptions, _ifc),
    "gltf": ExportSpec("gltf", GltfOptions, _gltf),
    "bcf": ExportSpec("bcf", BcfOptions, _bcf),
    "model_dxf": ExportSpec("model_dxf", ModelDxfOptions, _model_dxf),  # T-283
}
"""The export kinds a recipe may name and the CLI's `export` may run. A row per export task (T-231 A)."""


class ExportOptionsError(ValueError):
    """The options of an export do not check against its type; the message says how."""


def options_of(kind: str, raw: Mapping[str, Any]) -> msgspec.Struct:
    """The options of export `kind` as its type checks them."""
    try:
        return msgspec.convert(dict(raw), EXPORTS[kind].options)
    except msgspec.ValidationError as error:
        raise ExportOptionsError(str(error)) from None
