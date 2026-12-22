"""A gauge outline imported into a rule pack (T-264, ADR 0021 §1): `rules.import_gauge`, a command.

The outline is read from a DXF (one closed LWPOLYLINE or POLYLINE, on a chosen layer) or a CSV of offset and
height pairs, in metres from the track centre and the top of rail. It is written into the pack's `gauges`
under its name; a built-in pack is first copied into the project under the name `<name> (project copy)`. The
new pack takes the old one's place among the project's packs and as the active pack of each mode it served,
and the layout rules of those modes run again.

`GAUGE_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py`
only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class RulesImportGaugeParams(msgspec.Struct, frozen=True):
    pack: str  # the SHA-256 of a built-in rule pack or one of the project's (`rules.list`)
    name: str  # the gauge's name: lower-case letters, digits and `_`, starting with a letter, at most 40
    path: str  # an absolute path to a `.dxf` or a `.csv`
    layer: str | None = None  # the DXF layer of the outline; null: the drawing's only closed polyline
    default: bool = False  # make the gauge the pack's common `gauge.default`, which the clearance check uses


class RulesImportGaugeResult(msgspec.Struct, frozen=True):
    name: str  # the gauge's name
    hash: str  # the SHA-256 of the pack that holds it now
    pack_name: str  # its name: a built-in pack's copy is `<name> (project copy)`
    replaced: str  # the SHA-256 of the pack it took the place of
    points: int  # the outline's points
    revision: int
    active_for: tuple[str, ...] = ()  # the modes the new pack is the active pack of
    default: bool = False  # true when the gauge is the pack's `gauge.default`


_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

GAUGE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="rules.import_gauge",
        summary=(
            "Import a gauge outline (T-264) into a rule pack as one undoable command: a closed LWPOLYLINE "
            "or POLYLINE of a DXF (on `layer`, or the drawing's only closed polyline) or a CSV of offset "
            "and height pairs, in metres from the track centre and the top of rail. It is written into the "
            "pack's `gauges` under `name`, and with `default` named as the pack's `gauge.default`. A "
            "built-in pack is copied into the project first. The new pack takes the old one's place among "
            "the project's packs and as the active pack of its modes, whose layout rules run again. "
            "Refused with its key: an open polyline (`gauge.open`), fewer than three points "
            "(`gauge.too_few`), an outline that crosses itself (`gauge.self_crossing`), a drawing not in "
            "metres (`gauge.units`, naming its `$INSUNITS`) and a name the pack holds (`gauge.name_taken`)."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=RulesImportGaugeParams,
        result=RulesImportGaugeResult,
        errors=_ERRORS,
    ),
)
