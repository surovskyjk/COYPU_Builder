"""The work breakdown structure's commands (T-210, ADR 0027 §6): `wbs.create`, `wbs.update`, `wbs.move`,
`wbs.delete`, `wbs.apply_template`, `entity.set_wbs` and `project.set_setting`.

Each changes the project's `wbs` rows, the design rows' `wbs_id`, the `definition` and `project_setting` rows,
and names the row groups it touched, so `commands.run` records it as one history entry and an undo restores
every row byte for byte. Every refusal is checked before the project changes, since a refused executor leaves
memory as it is. A node's code is unique in the tree and starts with its parent's code and a dot; a renamed or
moved node takes its descendants' prefixes with it, in the same command.

The handlers are the feature map's (`features.FEATURE_HANDLERS`); each wraps `handlers.command_handler`, made
after its `@commands.command` has run.
"""

from __future__ import annotations

import re
from collections import Counter, deque
from collections.abc import Iterable, Mapping
from dataclasses import replace
from importlib import resources
from typing import Any, Final

import msgspec

from coypu_design.cost.schema import KIND as PRICELIST_KIND
from coypu_design.materials.schema import KIND as MATERIAL_KIND
from coypu_design.message_keys import MESSAGES as DESIGN_MESSAGES
from coypu_design.wbs.schema import CODE_PATTERN, KIND, MAX_NAME_CHARS
from coypu_design.wbs.template import WbsDefinitionError, WbsTemplate, load_template
from coypu_document import definitions as document_definitions
from coypu_document import settings as project_settings
from coypu_document.coypub import WbsRecord
from coypu_document.recorder import DEFINITION, ENTITY, SETTING, WBS, RowKey
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_protocol.messages import ErrorCode
from coypu_protocol.messages_wbs import (
    EntitySetWbsParams,
    EntitySetWbsResult,
    ProjectSetSettingParams,
    ProjectSetSettingResult,
    WbsApplyTemplateParams,
    WbsApplyTemplateResult,
    WbsCreateParams,
    WbsDeleteParams,
    WbsDeleteResult,
    WbsMoveParams,
    WbsNodeDTO,
    WbsUpdateParams,
)
from coypu_protocol.spec import IdResult
from coypu_server import handlers
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

CODE = re.compile(CODE_PATTERN)
"""A node code (ADR 0027 §6, contract 1)."""
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _refuse(status: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    """A refusal of the server's keyed sentences (`coypu_server.message_keys`)."""
    return refusal(status, keyed(MESSAGES, key, **args))


def _new_wbs_id() -> str:
    """A node's id, minted by `coypu_kernel.ids.new_id` alone (docs/tasks/README.md, "Entity ids"), as the
    server's dashed text."""
    return str(new_id())


def _code(text: str) -> str:
    if not CODE.fullmatch(text):
        raise _refuse(ErrorCode.BAD_PARAMS, "wbs.bad_code")
    return text


def _name(text: str) -> str:
    name = text.strip()
    if not 1 <= len(name) <= MAX_NAME_CHARS or _CONTROL.search(name):
        raise _refuse(ErrorCode.BAD_PARAMS, "wbs.bad_name")
    return name


def _node(project: ProjectState, node_id: str) -> WbsRecord:
    for node in project.wbs:
        if node.id == node_id:
            return node
    raise _refuse(ErrorCode.NOT_FOUND, "wbs.unknown_node", id=node_id)


def _parent_check(project: ProjectState, code: str, parent_id: str | None) -> WbsRecord | None:
    """The parent a code may sit under: its code starts with the parent's code and a dot. None for a top
    node."""
    if parent_id is None:
        return None
    parent = _node(project, parent_id)
    if not code.startswith(parent.code + "."):
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(DESIGN_MESSAGES, "wbs.code_outside_parent", code=code, parent=parent.code),
        )
    return parent


def _children(nodes: Iterable[WbsRecord]) -> dict[str | None, list[WbsRecord]]:
    by_parent: dict[str | None, list[WbsRecord]] = {}
    for node in nodes:
        by_parent.setdefault(node.parent_id, []).append(node)
    return by_parent


def _subtree(project: ProjectState, root_id: str) -> list[WbsRecord]:
    """The node `root_id` and its descendants, the node first, then breadth first."""
    by_parent = _children(project.wbs)
    root = _node(project, root_id)
    found = [root]
    queue: deque[WbsRecord] = deque([root])
    while queue:
        for child in by_parent.get(queue.popleft().id, []):
            found.append(child)
            queue.append(child)
    return found


def _taken(project: ProjectState, code: str, excluded: frozenset[str]) -> bool:
    return any(node.code == code and node.id not in excluded for node in project.wbs)


def _recode(
    project: ProjectState, root: WbsRecord, code: str, parent_id: str | None, name: str
) -> frozenset[RowKey]:
    """Gives `root` a new code, parent and name, and its descendants the new prefix. Every new code is checked
    for a clash before anything changes. Returns the groups of the rows that changed."""
    subtree = _subtree(project, root.id)
    inside = frozenset(node.id for node in subtree)
    updated: dict[str, WbsRecord] = {}
    for node in subtree:
        if node.id == root.id:
            updated[node.id] = replace(node, code=code, parent_id=parent_id, name=name)
        else:
            updated[node.id] = replace(node, code=code + node.code[len(root.code) :])
    for node in updated.values():
        if _taken(project, node.code, inside):
            raise _refuse(ErrorCode.BAD_PARAMS, "wbs.code_taken", code=node.code)
    changed = frozenset((WBS, node.id) for node in subtree if updated[node.id] != node)
    project.wbs = tuple(updated.get(node.id, node) for node in project.wbs)
    return changed


def explicit_counts(project: ProjectState) -> Counter[str]:
    """The design rows of the active variant that each node holds. `project.design` holds the rows of every
    variant, and the session edits in one of them, so a node's count is that variant's."""
    active = project.active_variant_id()
    return Counter(row.wbs_id for row in project.design.values() if row.variant_id == active and row.wbs_id)


def node_dto(node: WbsRecord, counts: Mapping[str, int]) -> WbsNodeDTO:
    return WbsNodeDTO(
        id=node.id, parent_id=node.parent_id, code=node.code, name=node.name, explicit=counts.get(node.id, 0)
    )


WBS_PACKAGE: Final = "coypu_design.wbs"
CATALOGUE: Final = "catalogue"
BUILTIN_TEMPLATES: Final = {"example": "example_wbs.yaml"}
"""The templates the backend ships, by the name `wbs.apply_template`'s `builtin` gives (T-251 contract 3)."""


def builtin_template_text(name: str) -> str:
    """The text of the built-in template `name`, read from `coypu_design.wbs`'s package data; an unknown name
    is refused with `wbs.builtin_unknown`."""
    file = BUILTIN_TEMPLATES.get(name)
    if file is None:
        raise _refuse(ErrorCode.NOT_FOUND, "wbs.builtin_unknown", name=name)
    return (resources.files(WBS_PACKAGE) / CATALOGUE / file).read_bytes().decode("utf-8")


def _load(text: str) -> WbsTemplate:
    try:
        return load_template(text)
    except WbsDefinitionError as exc:
        raise ProtocolError(ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=exc.message_args) from exc
    except DefinitionError as exc:
        raise _refuse(
            ErrorCode.BAD_PARAMS, "wbs.definition", line=exc.line, column=exc.column, message=exc.message
        ) from exc


@command("wbs.create", WbsCreateParams, lambda req: "Add a WBS node")
def _wbs_create(session: Session, project: ProjectState, req: WbsCreateParams) -> CommandOutcome:
    code = _code(req.code)
    name = _name(req.name)
    parent = _parent_check(project, code, req.parent_id)
    if _taken(project, code, frozenset()):
        raise _refuse(ErrorCode.BAD_PARAMS, "wbs.code_taken", code=code)
    node = WbsRecord(_new_wbs_id(), None if parent is None else parent.id, code, name)
    project.wbs = (*project.wbs, node)
    return msgspec.to_builtins(IdResult(id=node.id)), frozenset({(WBS, node.id)})


@command("wbs.update", WbsUpdateParams, lambda req: "Rename a WBS node")
def _wbs_update(session: Session, project: ProjectState, req: WbsUpdateParams) -> CommandOutcome:
    node = _node(project, req.id)
    code = node.code if req.code is None else _code(req.code)
    name = node.name if req.name is None else _name(req.name)
    if code != node.code:
        _parent_check(project, code, node.parent_id)
    changed = _recode(project, node, code, node.parent_id, name)
    return msgspec.to_builtins(node_dto(_node(project, node.id), explicit_counts(project))), changed


@command("wbs.move", WbsMoveParams, lambda req: "Move a WBS node")
def _wbs_move(session: Session, project: ProjectState, req: WbsMoveParams) -> CommandOutcome:
    node = _node(project, req.id)
    code = _code(req.code)
    if req.parent_id is not None and req.parent_id in {item.id for item in _subtree(project, node.id)}:
        raise _refuse(ErrorCode.BAD_PARAMS, "wbs.move_into_self")
    _parent_check(project, code, req.parent_id)
    changed = _recode(project, node, code, req.parent_id, node.name)
    return msgspec.to_builtins(node_dto(_node(project, node.id), explicit_counts(project))), changed


@command("wbs.delete", WbsDeleteParams, lambda req: "Delete a WBS node")
def _wbs_delete(session: Session, project: ProjectState, req: WbsDeleteParams) -> CommandOutcome:
    subtree = _subtree(project, req.id)
    inside = frozenset(node.id for node in subtree)
    users = [row for row in project.design.values() if row.wbs_id in inside]  # every variant shares the tree
    target: WbsRecord | None = None
    if req.reassign_to is not None:
        target = _node(project, req.reassign_to)
        if target.id in inside:
            raise _refuse(ErrorCode.BAD_PARAMS, "wbs.reassign_into_subtree")
    elif users:
        raise _refuse(ErrorCode.BAD_PARAMS, "wbs.in_use", count=len(users))
    keys: set[RowKey] = {(WBS, node_id) for node_id in inside}
    new_owner = None if target is None else target.id  # `users` is empty unless a target was given
    for row in users:
        project.design[row.id] = replace(row, wbs_id=new_owner)
        keys.add((ENTITY, row.id))
    project.wbs = tuple(node for node in project.wbs if node.id not in inside)
    result = WbsDeleteResult(id=req.id, removed=len(inside), reassigned=len(users))
    return msgspec.to_builtins(result), frozenset(keys)


@command("wbs.apply_template", WbsApplyTemplateParams, lambda req: "Apply a WBS template")
def _wbs_apply_template(
    session: Session, project: ProjectState, req: WbsApplyTemplateParams
) -> CommandOutcome:
    if sum(field is not None for field in (req.text, req.hash, req.builtin)) != 1:
        raise _refuse(ErrorCode.BAD_PARAMS, "wbs.apply_one_of")
    if req.text is not None:
        text = req.text
    elif req.builtin is not None:
        text = builtin_template_text(req.builtin)
    else:
        held = project.definitions.get(req.hash or "")
        if held is None or held.kind != KIND:
            raise _refuse(ErrorCode.NOT_FOUND, "wbs.template_unknown", hash=req.hash or "")
        text = held.text
    template = _load(text)
    keys: set[RowKey] = set()
    if template.hash not in project.definitions:
        project.definitions[template.hash] = document_definitions.record_of(KIND, template.name, "1", text)
        keys.add((DEFINITION, template.hash))
    by_code = {node.code: node for node in project.wbs}
    created: list[WbsRecord] = []
    for template_node in template.nodes:
        if template_node.code in by_code:
            continue
        parent = None if template_node.parent is None else by_code[template_node.parent]
        node = WbsRecord(
            _new_wbs_id(), None if parent is None else parent.id, template_node.code, template_node.name
        )
        by_code[template_node.code] = node
        created.append(node)
    project.wbs = (*project.wbs, *created)
    keys.update((WBS, node.id) for node in created)
    active = project_settings.canonical_text(template.hash)
    if project.settings.get(project_settings.ACTIVE_WBS) != active:
        project.settings[project_settings.ACTIVE_WBS] = active
        keys.add((SETTING, project_settings.ACTIVE_WBS))
    result = WbsApplyTemplateResult(hash=template.hash, name=template.name, created=len(created))
    return msgspec.to_builtins(result), frozenset(keys)


@command("entity.set_wbs", EntitySetWbsParams, lambda req: "Assign design objects to a WBS node")
def _entity_set_wbs(session: Session, project: ProjectState, req: EntitySetWbsParams) -> CommandOutcome:
    if req.wbs_id is not None:
        _node(project, req.wbs_id)
    ids = tuple(dict.fromkeys(req.ids))
    for row_id in ids:
        if row_id not in project.design:
            raise _refuse(ErrorCode.NOT_FOUND, "wbs.unknown_entity", id=row_id)
    keys: set[RowKey] = set()
    for row_id in ids:
        row = project.design[row_id]
        if row.wbs_id != req.wbs_id:
            project.design[row_id] = replace(row, wbs_id=req.wbs_id)
            keys.add((ENTITY, row_id))
    return msgspec.to_builtins(EntitySetWbsResult(changed=len(keys))), frozenset(keys)


@command("project.set_setting", ProjectSetSettingParams, lambda req: "Change a project setting")
def _project_set_setting(
    session: Session, project: ProjectState, req: ProjectSetSettingParams
) -> CommandOutcome:
    wanted = {**req.also, req.key: req.value}  # the reply names `key`, so its value wins
    texts = {key: _setting_text(project, key, value) for key, value in wanted.items()}
    changed = {key: text for key, text in texts.items() if project.settings.get(key) != text}
    for key, text in changed.items():
        if text is None:
            project.settings.pop(key)
        else:
            project.settings[key] = text
    result = ProjectSetSettingResult(key=req.key, value=req.value)
    return msgspec.to_builtins(result), frozenset((SETTING, key) for key in changed)


def _setting_text(project: ProjectState, key: str, value: Any) -> str | None:
    """The text a setting is stored as; refused when its value is of the wrong kind or names a definition the
    project does not hold."""
    try:
        text = project_settings.stored_text(key, value)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    if key == project_settings.ACTIVE_WBS and text is not None:
        held = project.definitions.get(value)
        if held is None or held.kind != KIND:
            raise _refuse(ErrorCode.NOT_FOUND, "wbs.template_unknown", hash=value)
    if key == project_settings.ACTIVE_PRICELIST and text is not None:  # T-212: a list the project holds
        held = project.definitions.get(value)
        if held is None or held.kind != PRICELIST_KIND:
            raise _refuse(ErrorCode.NOT_FOUND, "pricelist.unknown", hash=value)
    if key == project_settings.MATERIALS and text is not None:  # T-278: materials the project holds
        for sha in value.values():
            held = project.definitions.get(sha)
            if held is None or held.kind != MATERIAL_KIND:
                raise _refuse(ErrorCode.NOT_FOUND, "material.unknown", sha256=sha)
    return text


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_wbs_create = _command_handler("wbs.create")
handle_wbs_update = _command_handler("wbs.update")
handle_wbs_move = _command_handler("wbs.move")
handle_wbs_delete = _command_handler("wbs.delete")
handle_wbs_apply_template = _command_handler("wbs.apply_template")
handle_entity_set_wbs = _command_handler("entity.set_wbs")
handle_project_set_setting = _command_handler("project.set_setting")
