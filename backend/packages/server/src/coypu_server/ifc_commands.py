"""The IFC override command (ADR 0024 §3, T-222): `entity.set_ifc`, one undoable history entry.

An override is an `ifc_map` row: the class and predefined type the user chose for one entity, with the
entity's GlobalId computed from its id (`coypu_io_ifc.guid.global_id`). Both fields null clears the override.
The class must be a product class of IFC 4.3, and the predefined type one of the class's enumeration. A
refused call changes nothing: every id and value is checked before the first override is set."""

from __future__ import annotations

import uuid
from typing import Any

from coypu_document import recorder
from coypu_document.coypub import IfcMapRecord
from coypu_io_ifc import schema_table
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.mapping import Pair
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_ifc as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.ifc_view import canonical_id
from coypu_server.session import ProjectState, Session


def _label(req: wire.IfcSetParams) -> str:
    return "Clear the IFC class" if req.ifc_class is None else "Set the IFC class"


def _keyed(exc: MessageError, code: ErrorCode = ErrorCode.BAD_PARAMS) -> ProtocolError:
    return ProtocolError(code, exc.message, key=exc.key, args=dict(exc.message_args))


def _row_id(project: ProjectState, entity_id: str) -> str:
    """The design row an id names.

    A text that is not a UUID is refused as bad; a UUID no row has is not found.
    """
    try:
        uuid.UUID(entity_id)
    except ValueError:
        raise _keyed(refuse("ifc.bad_id", id=entity_id)) from None
    row_id = canonical_id(project, entity_id)
    if row_id is None:
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            str(refuse("ifc.unknown_entity", id=entity_id)),
            key="ifc.unknown_entity",
            args={"id": entity_id},
        )
    return row_id


def _checked_class(ifc_class: str, predefined_type: str | None) -> Pair:
    """The class and type to store. Raises the keyed refusal of the first value that is wrong."""
    if not schema_table.is_product_class(ifc_class):
        raise refuse("ifc.not_product", ifc_class=ifc_class)
    if predefined_type is None:
        return ifc_class, None
    enumeration = schema_table.predefined_types(ifc_class)
    if enumeration is None or predefined_type not in enumeration:
        raise refuse("ifc.unknown_type", predefined_type=predefined_type, ifc_class=ifc_class)
    return ifc_class, predefined_type


@command("entity.set_ifc", wire.IfcSetParams, _label)
def _set_ifc(session: Session, project: ProjectState, req: wire.IfcSetParams) -> CommandOutcome:
    if req.ifc_class is None and req.predefined_type is not None:
        raise _keyed(refuse("ifc.type_without_class"))
    row_ids = [_row_id(project, entity_id) for entity_id in req.ids]
    stored: Pair | None = None
    if req.ifc_class is not None:
        try:
            stored = _checked_class(req.ifc_class, req.predefined_type)
        except MessageError as exc:
            raise _keyed(exc) from None
    changed: set[recorder.RowKey] = set()
    for row_id in dict.fromkeys(row_ids):
        current = project.ifc_map.get(row_id)
        if stored is None:
            if current is None:
                continue
            del project.ifc_map[row_id]
        else:
            record = IfcMapRecord(row_id, stored[0], stored[1], global_id(row_id))
            if current == record:
                continue
            project.ifc_map[row_id] = record
        changed.add((recorder.IFC_MAP, row_id))
    return {"changed": len(changed)}, frozenset(changed)


handle_entity_set_ifc: Any = handlers.command_handler("entity.set_ifc")
"""The handler of `entity.set_ifc`, made after the decorator above has registered the command."""
