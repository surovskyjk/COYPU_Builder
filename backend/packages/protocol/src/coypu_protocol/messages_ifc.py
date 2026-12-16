"""The IFC feature's wire messages (ADR 0024, T-222): the export and the validation jobs, the override command
and the reads of the mapping and of the classes. `IFC_METHODS` joins the method table through
`messages.FEATURE_METHODS`. This module imports `spec.py` only."""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MessageRef, MethodSpec, Stability


class IfcOptionsDTO(msgspec.Struct, frozen=True):
    terrain: bool = False  # the terrain inside the corridor, as IfcGeographicElement (T-225)
    terrain_buffer_m: float = (
        50.0  # the corridor's buffer for the terrain, metres, above 0 and at most 5000 (T-225)
    )
    sleepers: str = "none"  # "instances" writes each sleeper as an element (T-224); "none" writes none
    time: str | None = None  # an ISO 8601 date-time for the header; null is the export time


class IfcExportParams(msgspec.Struct, frozen=True):
    path: str  # absolute output file outside the repository, ending in .ifc (ADR 0010)
    variant: str | None = None  # the variant to export; null is the preferred one
    options: IfcOptionsDTO = IfcOptionsDTO()
    overwrite: bool = False  # True replaces an existing file
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class IfcKindCountDTO(msgspec.Struct, frozen=True):
    kind: str
    count: int


class IfcExportResult(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    products: int
    unmapped: tuple[IfcKindCountDTO, ...] = ()  # entities whose kind has no mapping, and no declared class
    deferred: tuple[IfcKindCountDTO, ...] = ()  # entities whose class is known, whose products come later
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings` (ADR 0019)


class IfcValidateParams(msgspec.Struct, frozen=True):
    path: str  # an IFC file, absolute
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress` (T-163)


class IfcFindingDTO(msgspec.Struct, frozen=True):
    layer: int  # 1: the schema's rules; 2: the structural rules (ADR 0024 §10)
    key: str
    message: str
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    global_id: str | None = None


class IfcValidateResult(msgspec.Struct, frozen=True):
    findings: tuple[IfcFindingDTO, ...] = ()
    counts: dict[str, int] = msgspec.field(default_factory=dict)  # the findings of each key


class IfcSetParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]  # the entities; each id is parsed as a UUID
    ifc_class: str | None = (
        None  # an IFC 4.3 product class; null with null `predefined_type` clears the override
    )
    predefined_type: str | None = None  # an item of the class's enumeration, or any text with USERDEFINED


class IfcSetResult(msgspec.Struct, frozen=True):
    changed: int  # the overrides set or cleared


class IfcMappingParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]


class IfcMappingEntryDTO(msgspec.Struct, frozen=True):
    id: str
    ifc_class: str | None  # None: the entity is unmapped
    predefined_type: str | None
    source: str | None  # "override", "item" or "table"; None when unmapped
    global_id: str  # the GlobalId the export writes for the entity


class IfcMappingResult(msgspec.Struct, frozen=True):
    entries: tuple[IfcMappingEntryDTO, ...]


class IfcClassDTO(msgspec.Struct, frozen=True):
    ifc_class: str
    predefined_types: tuple[str, ...] | None  # the enumeration; null when the class has none


class IfcClassesResult(msgspec.Struct, frozen=True):
    classes: tuple[IfcClassDTO, ...]


_READ_ERRORS = (ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND)
_EXPORT_ERRORS = (
    *_READ_ERRORS,
    ErrorCode.BUSY,
    ErrorCode.CRS_REQUIRED,
    ErrorCode.INTERNAL,
    ErrorCode.READ_ONLY,
)

IFC_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="ifc.export",
        summary=(
            "Write the IFC 4.3 file of a variant (default: the preferred one): its georeferencing, its "
            "spatial structure, one part per design and the common property sets. `path` must be absolute, "
            "outside the repository, end in .ifc, and an existing file is replaced only when `overwrite` is "
            "true. The file is written beside its target and renamed on success. It writes nothing to the "
            "document. Requires the backend's `ifc` extra; without it the call fails with `ifc.unavailable`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=IfcExportParams,
        result=IfcExportResult,
        effects=("file_write",),
        errors=_EXPORT_ERRORS,
    ),
    MethodSpec(
        name="ifc.validate",
        summary=(
            "Validate an IFC file offline: the schema's rules, then the structural rules (every product "
            "contained "
            "once, unique GlobalIds, the property value types, the reserved prefixes). Returns the "
            "findings, each "
            "with its key and English sentence. Requires the backend's `ifc` extra."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=IfcValidateParams,
        result=IfcValidateResult,
        errors=(*_READ_ERRORS, ErrorCode.BUSY, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="entity.set_ifc",
        summary=(
            "Set or clear the IFC class and predefined type of entities, as one undoable history entry. "
            "Both null "
            "clears the override. The class must be a product class of IFC 4.3; the type one of its "
            "enumeration, or "
            "any text, which is then written as USERDEFINED. A refused value changes nothing."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=IfcSetParams,
        result=IfcSetResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="ifc.mapping",
        summary=(
            "The IFC class, predefined type and source of each entity, and the GlobalId the export writes "
            "for it, "
            "for the client's override picker. `source` is `override`, `item` or `table`, in that order of "
            "precedence."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=IfcMappingParams,
        result=IfcMappingResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="ifc.classes",
        summary=(
            "The IFC 4.3 product classes and their predefined types, for the client's override picker. A "
            "class "
            "with no PredefinedType attribute has null types."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=IfcClassesResult,
        errors=(ErrorCode.INTERNAL,),
    ),
)
"""The IFC methods (T-222).

The export and the validation are jobs, and their handlers live in `ifc_views.py`. The override command is
`ifc_commands.py`.
"""
