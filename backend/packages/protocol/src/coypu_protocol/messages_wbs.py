"""The work breakdown structure's wire messages (T-210, ADR 0027 §6): the WBS tree, its templates, the
assignment of entities to nodes, the effective WBS, and the project settings (`project.set_setting`).
`WBS_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py` only.
"""

from __future__ import annotations

from typing import Any

import msgspec

from coypu_protocol.spec import ErrorCode, IdResult, MethodSpec, Stability


class WbsNodeDTO(msgspec.Struct, frozen=True):
    """One node of the tree (ADR 0027 §6). `explicit` counts the design rows assigned to it, not to its
    children."""

    id: str
    parent_id: str | None  # null for a top node
    code: str
    name: str
    explicit: int


class WbsListResult(msgspec.Struct, frozen=True):
    nodes: tuple[WbsNodeDTO, ...]  # in the natural order of their codes: `3.2` before `3.10`
    template_name: str | None  # the active template's name; null when none is active
    template_hash: str | None  # its SHA-256; null when none is active


class WbsCreateParams(msgspec.Struct, frozen=True):
    # 1 to 32 characters: a letter or a digit, then letters, digits, `.`, `_` or `-`; unique in the tree
    code: str
    name: str  # 1 to 200 characters after trimming
    parent_id: str | None = (
        None  # the node it goes under; null for a top node. Its code starts with the parent's
    )


class WbsUpdateParams(msgspec.Struct, frozen=True):
    id: str
    code: str | None = None  # renaming a code renames its descendants' prefixes in the same command
    name: str | None = None


class WbsMoveParams(msgspec.Struct, frozen=True):
    id: str
    code: str  # the code under the new parent; its descendants' prefixes follow
    parent_id: str | None = None  # null for a top node


class WbsDeleteParams(msgspec.Struct, frozen=True):
    id: str  # the node and its descendants go
    reassign_to: str | None = None  # the node that takes over the design rows assigned to them


class WbsDeleteResult(msgspec.Struct, frozen=True):
    id: str
    removed: int  # the nodes removed, the node and its descendants
    reassigned: int  # the design rows that moved to `reassign_to`


class WbsApplyTemplateParams(msgspec.Struct, frozen=True):
    """Exactly one of `text` (a `coypu/wbs/1` file), `hash` (a template the project already holds) and
    `builtin` (the name of a template the backend ships: `example`) is given."""

    text: str | None = None
    hash: str | None = None
    builtin: str | None = None


class WbsApplyTemplateResult(msgspec.Struct, frozen=True):
    hash: str
    name: str
    created: int  # the nodes the template named that the project lacked, and that were created


class EntitySetWbsParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]  # design rows of the active variant or of another variant, by id
    wbs_id: str | None  # the node; null clears the explicit assignment


class EntitySetWbsResult(msgspec.Struct, frozen=True):
    changed: int  # the design rows whose assignment changed


class WbsEffectiveParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]


class WbsEffectiveDTO(msgspec.Struct, frozen=True):
    id: str
    code: str | None  # the effective code; null when unassigned
    # "explicit", "rule <index>" (the index of the first matching rule, in file order) or "unassigned"
    why: str


class WbsEffectiveResult(msgspec.Struct, frozen=True):
    items: tuple[WbsEffectiveDTO, ...]  # parallel to `ids`


class ProjectSetSettingParams(msgspec.Struct, frozen=True):
    key: str  # one of the settable keys: `wbs.active` (ADR 0027 §6) or `pricelist.active` (§5)
    value: Any  # the value; null removes the setting, so it takes its default
    also: dict[str, Any] = {}  # other settings set in the same step, each key with its value (T-322)


class ProjectSetSettingResult(msgspec.Struct, frozen=True):
    key: str
    value: Any  # the value now set; null when the setting is removed


_WRITE_ERRORS = (
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.BAD_PARAMS,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
)

WBS_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="wbs.list",
        summary=(
            "List the work breakdown structure: each node's id, parent, code, name and the number of design "
            "rows "
            "assigned to it, in the natural order of their codes. Also the active template's name and hash."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=WbsListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="wbs.create",
        summary=(
            "Add a node. Its code is unique in the tree and starts with its parent's code and a dot. One "
            "history "
            "entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=WbsCreateParams,
        result=IdResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="wbs.update",
        summary=(
            "Rename a node's code or name. A new code renames its descendants' prefixes in the same "
            "command. One "
            "history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=WbsUpdateParams,
        result=WbsNodeDTO,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="wbs.move",
        summary=(
            "Move a node under a new parent, with a new code. Its descendants' prefixes follow. A node "
            "cannot move "
            "under itself or under one of its descendants. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=WbsMoveParams,
        result=WbsNodeDTO,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="wbs.delete",
        summary=(
            "Delete a node and its descendants. Refused with `wbs.in_use` (count) while design rows use "
            "them, unless "
            "`reassign_to` names a node outside them, which takes those rows. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=WbsDeleteParams,
        result=WbsDeleteResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="wbs.apply_template",
        summary=(
            "Apply a `coypu/wbs/1` template, given as `text`, by `hash` of a template the project holds, or "
            "by `builtin`, the name of a template the backend ships (`example`): it is embedded by hash, "
            "made active, and the nodes it names that the project lacks are created; existing nodes are "
            "kept. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=WbsApplyTemplateParams,
        result=WbsApplyTemplateResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="entity.set_wbs",
        summary=(
            "Assign design rows to a node, or clear their explicit assignment with a null `wbs_id`. The "
            "assignment "
            "is copied with the object when a variant is created. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=EntitySetWbsParams,
        result=EntitySetWbsResult,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="wbs.effective",
        summary=(
            "The effective WBS of design rows: each one's code and why it is there: `explicit` (its own "
            "node, or its "
            "generator's or junction's for a generated object), `rule <index>` (the first matching rule of "
            "the "
            "active template whose node exists), or `unassigned`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=WbsEffectiveParams,
        result=WbsEffectiveResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="project.set_setting",
        summary=(
            "Set one project setting. The keys and their values are listed in the data contract for WBS; a "
            "key "
            "that is not settable is refused. A null value removes the setting. `also` sets more settings in "
            "the same step. One history entry; undoable."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ProjectSetSettingParams,
        result=ProjectSetSettingResult,
        errors=_WRITE_ERRORS,
    ),
)
