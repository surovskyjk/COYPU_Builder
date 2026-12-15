"""The variant feature's wire messages (T-167, T-182, T-206): the variants, their comparison and the
`session.variant_changed` event. `VARIANT_METHODS` joins the method table through
`messages.FEATURE_METHODS`. This module imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, IdResult, MethodSpec, SpanDTO, Stability


class VariantDTO(msgspec.Struct, frozen=True):
    """One variant (D17, ADR 0014 §4). Exactly one variant of a project is preferred."""

    id: str
    name: str
    preferred: bool
    parent_id: str | None  # the variant it was copied from; null for the first variant
    created: str  # ISO 8601, UTC
    note: str
    design_rows: int  # the design rows the variant holds


class VariantCreateParams(msgspec.Struct, frozen=True):
    name: str  # 1 to 80 characters after trimming; unique per project, ignoring case
    parent_id: str | None = None  # the variant to copy the design rows of; default: the active variant
    note: str = ""


class VariantIdParams(msgspec.Struct, frozen=True):
    id: str


class VariantRenameParams(msgspec.Struct, frozen=True):
    id: str
    name: str


class VariantSetNoteParams(msgspec.Struct, frozen=True):
    id: str
    note: str


class VariantDeleteResult(msgspec.Struct, frozen=True):
    id: str
    removed_rows: int  # the design rows the variant held, all deleted with it


class VariantListResult(msgspec.Struct, frozen=True):
    active: str  # the variant this session edits in
    variants: tuple[VariantDTO, ...]


class VariantActivateResult(msgspec.Struct, frozen=True):
    id: str


class VariantCompareParams(msgspec.Struct, frozen=True):
    a: str
    b: str


class LineageDiffDTO(msgspec.Struct, frozen=True):
    """How one design object compares between two variants, matched by its lineage (ADR 0014 §6)."""

    lineage: str
    kind: str
    state: str  # "only_a", "only_b", "same" or "changed"
    fields: tuple[str, ...]  # for "changed": the names of the fields that differ


class CompareObjectDTO(msgspec.Struct, frozen=True):
    """Where one compared design object is (T-182): its id in each variant that holds it, and its name where
    its kind has one (an alignment design's), from `b` first. The Compare dialog activates a variant and
    selects the object by these ids."""

    lineage: str
    a_id: str | None  # None when variant `a` does not hold the object
    b_id: str | None  # None when variant `b` does not hold the object
    name: str
    span: SpanDTO | None = None  # T-206: where an alignment design changed; None for any other object


class VariantCompareResult(msgspec.Struct, frozen=True):
    a: str
    b: str
    rows: tuple[LineageDiffDTO, ...]  # sorted by kind, then lineage
    objects: tuple[CompareObjectDTO, ...] = ()  # parallel to `rows` (T-182)
    added: int = 0  # the rows `only_b`: objects the second variant holds and the first does not (T-182)
    removed: int = 0  # the rows `only_a`
    changed: int = 0  # the rows `changed`
    same: int = 0  # the rows `same`


class VariantChangedEvent(msgspec.Struct, frozen=True):
    """Sent to every connection of the session when the active variant changes (T-167). It is not a document
    change: no revision moves."""

    variant_id: str


VARIANT_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="variant.create",
        summary=(
            "Create a variant: a copy of the design rows of its parent (default: the active variant), "
            "with new ids, the same lineage, status, stage, layer, WBS, provenance and props. Context is "
            "never copied. The name is 1 to 80 characters after trimming and unique per project, ignoring "
            "case. Returns the "
            "new id. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=VariantCreateParams,
        result=IdResult,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BAD_PARAMS,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="variant.rename",
        summary="Rename a variant; the new name follows the rules of `variant.create`. One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=VariantRenameParams,
        result=VariantDTO,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BAD_PARAMS,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="variant.set_note",
        summary="Set a variant's note (at most 500 characters). One history entry.",
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=VariantSetNoteParams,
        result=VariantDTO,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="variant.set_preferred",
        summary=(
            "Make a variant the preferred one; the previous preferred variant stops being preferred, "
            "in the same "
            "entry. Exactly one variant is preferred at all times."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=VariantIdParams,
        result=VariantDTO,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="variant.delete",
        summary=(
            "Delete a variant and all its design rows, in one history entry. Refused for the preferred "
            'variant ("make another variant preferred first") and for the last variant. Its child variants '
            "are moved "
            "up to its parent, and a run attached to one of its alignment designs is detached. Undo "
            "restores the rows byte-identical."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=VariantIdParams,
        result=VariantDeleteResult,
        errors=(
            ErrorCode.NO_SESSION,
            ErrorCode.NO_PROJECT,
            ErrorCode.BAD_PARAMS,
            ErrorCode.NOT_FOUND,
            ErrorCode.INTERNAL,
        ),
    ),
    MethodSpec(
        name="variant.list",
        summary=(
            "List the project's variants: id, name, preferred, parent, created, note and the design row "
            "count, "
            "and the variant this session edits in."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=VariantListResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT),
    ),
    MethodSpec(
        name="variant.activate",
        summary=(
            "Set the variant this session edits in. It is session state, not a document change: no history "
            "entry and no revision. An open starts on the preferred variant. Sends "
            "`session.variant_changed` to "
            "every connection of the session."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=VariantIdParams,
        result=VariantActivateResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="variant.compare",
        summary=(
            "Compare two variants' design rows, matched by lineage: each lineage is `only_a`, `only_b`, "
            "`same` or `changed`, and a changed one names the fields that differ. Fields are compared on "
            "the encoded row, "
            "without the id and the variant. `objects`, parallel to `rows`, names each object's id in each "
            "variant that holds it, and its name where its kind has one; `added` (`only_b`), `removed` "
            "(`only_a`), `changed` and `same` count the rows of each state."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=VariantCompareParams,
        result=VariantCompareResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND, ErrorCode.INTERNAL),
    ),
)
