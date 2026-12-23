"""`rules.import_gauge` (T-264 contract 3): a gauge outline read from a DXF or a CSV and written into a rule
pack, one undoable command.

The outline is read by `coypu_io_gis.vector.gauge_outline` and written into the pack's text by
`coypu_design.rules.gauges`, so the rest of the pack is kept as it was written. A built-in pack is copied into
the project under `<name> (project copy)`. The new pack's text is stored by its hash, as `rules.import` stores
one; it takes the old pack's place among the project's packs and as the active pack of each mode the old one
served, and the layout rules of those modes run again (they read the pack). An undo puts the rule-pack
setting back; the stored text stays, unused, as `rules.import` leaves it.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import msgspec

from coypu_design.rules.gauges import copy_name, with_gauge
from coypu_document import coypub, definitions
from coypu_document.recorder import ENTITY, RowKey
from coypu_io_gis.envelope import GisExtraMissing
from coypu_io_gis.vector.gauge_outline import read_outline
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_gauges as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import check_view, handlers, rule_generators
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session


def _refused(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(MESSAGES, key, **args))


def pack_text(project: ProjectState, digest: str) -> tuple[str, bool] | None:
    """The text of the pack with this hash and whether the application ships it (a built-in or a bundled
    one); None when no pack has it."""
    shipped = check_view.shipped_by_hash(digest)
    if shipped is not None:
        return shipped.text, True
    if project.working is None or digest not in project.rules.packs:
        return None
    for record in definitions.read_definitions(project.working.open(), check_view.DEFINITION_KIND):
        if record.sha256 == digest:
            return record.text, False
    return None


def _outline(req: wire.RulesImportGaugeParams) -> tuple[tuple[float, float], ...]:
    path = Path(req.path)
    if not path.is_absolute():
        raise _refused(ErrorCode.BAD_PARAMS, "gauge.path_not_absolute", path=req.path)
    if not path.is_file():
        raise _refused(ErrorCode.NOT_FOUND, "gauge.no_file", name=path.name)
    try:
        return read_outline(path, req.layer or None)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    except GisExtraMissing as exc:
        raise ProtocolError(ErrorCode.INTERNAL, str(exc)) from None
    except (OSError, ValueError) as exc:
        raise _refused(ErrorCode.BAD_PARAMS, "gauge.cannot_read", name=path.name, reason=str(exc)) from None


def import_gauge(project: ProjectState, req: wire.RulesImportGaugeParams) -> CommandOutcome:
    """The pack with the gauge added, in the old pack's place; the outline is read before anything changes."""
    found = check_view.pack_by_hash(project, req.pack)
    held = pack_text(project, req.pack)
    if found is None or held is None:
        raise _refused(ErrorCode.NOT_FOUND, "gauge.unknown_pack", hash=req.pack)
    text, builtin = held
    points = _outline(req)
    try:
        written, pack = with_gauge(
            text,
            found,
            req.name,
            points,
            default=req.default,
            rename=copy_name(found.name) if builtin else None,
        )
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    rules = project.rules
    packs = [digest for digest in rules.packs if digest != req.pack]
    if pack.hash not in packs:
        packs.append(pack.hash)
    if len(packs) > coypub.MAX_RULE_PACKS:
        raise _refused(ErrorCode.BAD_PARAMS, "pack.too_many_rule_packs", limit=coypub.MAX_RULE_PACKS)
    active = tuple((mode, pack.hash if digest == req.pack else digest) for mode, digest in rules.active)
    moved = sorted(mode for mode, digest in rules.active if digest == req.pack)
    check_view.store_pack(project, pack, written)
    project.rules = replace(rules, packs=tuple(packs), active=active)
    keys: set[RowKey] = {(ENTITY, coypub.RULES_ROW_ID)}
    for mode in moved:
        keys |= rule_generators.rerun_mode(project, mode)
    reply = wire.RulesImportGaugeResult(
        name=req.name,
        hash=pack.hash,
        pack_name=pack.name,
        replaced=req.pack,
        points=len(points),
        revision=project.revision,
        active_for=tuple(mode for mode, digest in project.rules.active if digest == pack.hash),
        default=pack.gauge_default == req.name,
    )
    return msgspec.to_builtins(reply), frozenset(keys)


@command("rules.import_gauge", wire.RulesImportGaugeParams, lambda req: "Import a gauge")
def _rules_import_gauge(
    session: Session, project: ProjectState, req: wire.RulesImportGaugeParams
) -> CommandOutcome:
    return import_gauge(project, req)


def handle_rules_import_gauge(session: Session, params: dict[str, Any] | None) -> Any:
    return handlers.command_handler("rules.import_gauge")(session, params)
