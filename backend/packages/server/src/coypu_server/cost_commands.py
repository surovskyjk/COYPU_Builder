"""The price lists' commands (T-212, ADR 0027 §5): `pricelist.import` and `pricelist.set_active`.

Each changes the project's `definition` rows and its `pricelist.active` setting, and names the row groups it
touched, so `commands.run` records it as one history entry and an undo restores every row. Every refusal is
checked before the project changes, since a refused executor leaves memory as it is.

`pricelist.import` reads its list from `text`, or from an absolute `path` by the read rules of ADR 0010: the
path is absolute and names a file of at most 1 MiB of UTF-8 text, the definition loader's own cap. A list is
validated before it is embedded by its hash. `pricelist.set_active` takes a list the project embeds or a
built-in example, which it embeds in the same command, so the project keeps the text it is priced with.

The handlers are the feature map's (`features.FEATURE_HANDLERS`); each wraps `handlers.command_handler`, made
after its `@commands.command` has run.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import msgspec

from coypu_design.cost.pricelist import PriceList, PriceListDefinitionError
from coypu_design.cost.schema import KIND, MAJOR
from coypu_document import definitions as document_definitions
from coypu_document import settings as project_settings
from coypu_document.recorder import DEFINITION, SETTING, RowKey
from coypu_kernel.messages import keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import MAX_BYTES
from coypu_protocol import messages_cost as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import cost_views, handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session


def _refuse(status: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    """A refusal of the server's keyed sentences (`coypu_server.message_keys`)."""
    return refusal(status, keyed(MESSAGES, key, **args))


def _read(text: str) -> str:
    """The text of the file an absolute path names, by ADR 0010's read rules (see the module)."""
    path = Path(text)
    if not path.is_absolute():
        raise _refuse(ErrorCode.BAD_PARAMS, "pricelist.path_not_absolute", path=text)
    if not path.is_file():
        raise _refuse(ErrorCode.NOT_FOUND, "pricelist.no_file", name=path.name)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise _refuse(ErrorCode.BAD_PARAMS, "pricelist.too_large", name=path.name, limit=MAX_BYTES)
        data = path.read_bytes()
    except OSError as exc:
        raise _refuse(
            ErrorCode.BAD_PARAMS, "pricelist.cannot_read", name=path.name, reason=exc.strerror
        ) from exc
    if len(data) > MAX_BYTES:
        raise _refuse(ErrorCode.BAD_PARAMS, "pricelist.too_large", name=path.name, limit=MAX_BYTES)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _refuse(ErrorCode.BAD_PARAMS, "pricelist.not_text", name=path.name) from exc


def load(text: str) -> PriceList:
    """The list `text` holds. A refusal of a value carries its key, with its `line` and `column` among the
    args; any other refusal of the file is `pricelist.definition`."""
    try:
        return cost_views.loaded(text)
    except PriceListDefinitionError as exc:
        args = {**exc.message_args, "line": exc.line, "column": exc.column}
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc), key=exc.key, args=args) from exc
    except DefinitionError as exc:
        raise _refuse(
            ErrorCode.BAD_PARAMS,
            "pricelist.definition",
            line=exc.line,
            column=exc.column,
            message=exc.message,
        ) from exc


def _embed(project: ProjectState, pricelist: PriceList, text: str) -> frozenset[RowKey]:
    """Store a list's text in the `definition` table by its hash; the group it touched, or none when the
    project holds it already."""
    if pricelist.hash in project.definitions:
        return frozenset()
    record = document_definitions.record_of(KIND, pricelist.name, str(MAJOR), text)
    project.definitions[record.sha256] = record
    return frozenset({(DEFINITION, record.sha256)})


@command("pricelist.import", wire.PriceListImportParams, lambda req: "Import a price list")
def _pricelist_import(
    session: Session, project: ProjectState, req: wire.PriceListImportParams
) -> CommandOutcome:
    if (req.path is None) == (req.text is None):
        raise _refuse(ErrorCode.BAD_PARAMS, "pricelist.import_one_of")
    text = _read(req.path) if req.path is not None else req.text
    assert text is not None
    pricelist = load(text)
    keys = _embed(project, pricelist, text)
    result = wire.PriceListImportResult(
        hash=pricelist.hash,
        name=pricelist.name,
        currency=pricelist.currency,
        items=len(pricelist.items),
        added=bool(keys),
    )
    return msgspec.to_builtins(result), keys


@command("pricelist.set_active", wire.PriceListSetActiveParams, lambda req: "Set the active price list")
def _pricelist_set_active(
    session: Session, project: ProjectState, req: wire.PriceListSetActiveParams
) -> CommandOutcome:
    keys: set[RowKey] = set()
    name: str | None = None
    if req.hash is not None:
        held = project.definitions.get(req.hash)
        if held is not None and held.kind == KIND:
            name = load(held.text).name
        else:
            example = cost_views.builtin_by_hash(req.hash)
            if example is None or example.pricelist is None:
                raise _refuse(ErrorCode.NOT_FOUND, "pricelist.unknown", hash=req.hash)
            name = example.pricelist.name
            keys |= _embed(project, example.pricelist, example.text)
    text = project_settings.stored_text(project_settings.ACTIVE_PRICELIST, req.hash)
    if project.settings.get(project_settings.ACTIVE_PRICELIST) != text:
        if text is None:
            project.settings.pop(project_settings.ACTIVE_PRICELIST, None)
        else:
            project.settings[project_settings.ACTIVE_PRICELIST] = text
        keys.add((SETTING, project_settings.ACTIVE_PRICELIST))
    result = wire.PriceListSetActiveResult(hash=req.hash, name=name)
    return msgspec.to_builtins(result), frozenset(keys)


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_pricelist_import = _command_handler("pricelist.import")
handle_pricelist_set_active = _command_handler("pricelist.set_active")
