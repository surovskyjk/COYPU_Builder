"""The work breakdown structure's read methods (T-210, ADR 0027 §6): `wbs.list` and `wbs.effective`. A read
changes
nothing: no history entry and no revision.

The facts a rule matches are read from each design row: its kind, its status, its object's item name and the
IFC
class of that item, its structure's kind, and its alignment design's mode. An object or a junction's leg takes
the
explicit node of its generator or junction when it has none of its own (ADR 0027 §6).
"""

from __future__ import annotations

import json
from typing import Any

import msgspec

from coypu_design.wbs.schema import STRUCTURE_KINDS
from coypu_design.wbs.template import Resolver, Subject, WbsTemplate, load_template, natural_key
from coypu_document import coypub, design_codec
from coypu_document import settings as project_settings
from coypu_document.design_tables import DesignRow
from coypu_document.migrations import ALIGNMENT_DESIGN_KIND
from coypu_document.placement_rows import GENERATOR_KIND, OBJECT_KIND
from coypu_document.structure_rows import STRUCTURE_KIND
from coypu_kernel.messages import keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import load
from coypu_protocol.messages import ErrorCode
from coypu_protocol.messages_wbs import WbsEffectiveDTO, WbsEffectiveParams, WbsEffectiveResult, WbsListResult
from coypu_server import handlers
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session
from coypu_server.wbs_commands import explicit_counts, node_dto

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _active_hash(project: ProjectState) -> str | None:
    text = project.settings.get(project_settings.ACTIVE_WBS)
    return None if text is None else json.loads(text)


def _active(project: ProjectState) -> WbsTemplate | None:
    """The active template, read from the text the project holds for its hash; None when none is active."""
    digest = _active_hash(project)
    held = None if digest is None else project.definitions.get(digest)
    return None if held is None else load_template(held.text)


def handle_wbs_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    nodes = sorted(project.wbs, key=lambda node: natural_key(node.code))
    counts = explicit_counts(project)
    digest = _active_hash(project)
    held = None if digest is None else project.definitions.get(digest)
    result = WbsListResult(
        nodes=tuple(node_dto(node, counts) for node in nodes),
        template_name=None if held is None else held.name,
        template_hash=digest,
    )
    return msgspec.to_builtins(result), {}


class _Definitions:
    """The parsed definitions a request reads, each parsed once: an item's IFC class, a structure family's
    kind."""

    def __init__(self, project: ProjectState) -> None:
        self._project = project
        self._parsed: dict[str, dict[str, Any]] = {}

    def value(self, digest: object, *path: str) -> str | None:
        """The text at `path` in the YAML of a definition the project holds, or None."""
        if not isinstance(digest, str) or digest not in self._project.definitions:
            return None
        if digest not in self._parsed:
            try:
                self._parsed[digest] = load(self._project.definitions[digest].text, source="definition").data
            except DefinitionError:
                self._parsed[digest] = {}
        node: Any = self._parsed[digest]
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        return node if isinstance(node, str) else None


def _data(row: DesignRow) -> dict[str, Any]:
    value = json.loads(row.data) if row.data else {}
    return value if isinstance(value, dict) else {}


def _stored(row: DesignRow) -> coypub.StoredDesign | None:
    """The alignment design a row holds, or None when the row holds none the codec reads (its facts are then
    absent, and the rule that needs them does not match)."""
    try:
        return coypub.stored_design(row)
    except design_codec.DesignCodecError:
        return None


def _owner(project: ProjectState, row: DesignRow) -> DesignRow | None:
    """The row whose explicit node a generated row takes when it has none: the generator of an object it made,
    or
    the junction of a leg (ADR 0027 §6)."""
    if row.kind == OBJECT_KIND and row.parent is not None:
        return project.design.get(row.parent)
    if row.kind == ALIGNMENT_DESIGN_KIND:
        stored = _stored(row)
        if stored is not None and stored.generated is not None:
            return project.design.get(stored.generated.junction)
    return None


def _subject(
    project: ProjectState, row: DesignRow, nodes: dict[str, str], definitions: _Definitions
) -> Subject:
    data = _data(row)
    values: dict[str, object] = {"kind": row.kind}
    if row.status is not None:
        values["status"] = row.status
    if row.kind in (OBJECT_KIND, GENERATOR_KIND) and isinstance(data.get("name"), str):
        values["item"] = data["name"]
    if row.kind == OBJECT_KIND:
        ifc_class = definitions.value(data.get("ref"), "ifc", "class")
        if ifc_class is not None:
            values["ifc_class"] = ifc_class
    if row.kind == STRUCTURE_KIND:
        structure_kind = definitions.value(data.get("family"), "kind")
        if structure_kind in STRUCTURE_KINDS:
            values["structure_kind"] = structure_kind
    if row.kind == ALIGNMENT_DESIGN_KIND:
        stored = _stored(row)
        if stored is not None:
            values["mode"] = str(stored.design.mode)
    explicit = row.wbs_id if row.wbs_id in nodes else None
    if explicit is None:
        owner = _owner(project, row)
        if owner is not None and owner.wbs_id in nodes:
            explicit = owner.wbs_id
    return Subject(row.id, explicit, values)


def handle_wbs_effective(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    try:
        req = msgspec.convert(params or {}, type=WbsEffectiveParams)
    except msgspec.ValidationError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, str(exc)) from exc
    nodes = {node.id: node.code for node in project.wbs}
    resolver = Resolver(nodes, _active(project))
    definitions = _Definitions(project)
    items: list[WbsEffectiveDTO] = []
    for row_id in req.ids:
        row = project.design.get(row_id)
        if row is None:
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "wbs.unknown_entity", id=row_id))
        assigned = resolver.assign(_subject(project, row, nodes, definitions))
        items.append(WbsEffectiveDTO(id=row_id, code=assigned.code, why=assigned.why))
    return msgspec.to_builtins(WbsEffectiveResult(items=tuple(items))), {}
