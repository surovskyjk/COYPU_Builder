"""Catalogue packs on the wire (T-261, ADR 0022 §3): `catalogue.inspect_pack`, a read, and
`catalogue.import_pack`, a command.

A pack is a folder or a ZIP that holds any of the folders `sections/`, `items/`, `assemblies/`, `layouts/`,
`rules/` and `materials/`, each with its `*.yaml` (or `*.yml`) files; a ZIP may hold them under one top
folder. A material's images lie in `materials/` too, and its file names each by its path from it. The import
schema-checks every file and refuses the whole pack on the first file that does not load, naming the file and
the reason; nothing is half imported. It copies each definition into the project, so the project opens with
no pack installed. A definition of the project with the same kind and name and another text is a conflict,
named `<kind>/<name>`, which the import resolves as the request says: `keep` the project's, `replace` it with
the pack's (everything that names the old one then names the new one) or `rename` the pack's (`<name>_<n>`,
with the pack's references to it).

`PACK_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py`
only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability

PACK_KINDS: tuple[str, ...] = ("section", "item", "assembly", "layout", "rules", "material")
"""The kinds of a pack's definitions, in the order the import reads them; the folder of each is `sections/`,
`items/`, `assemblies/`, `layouts/`, `rules/` and `materials/`."""
CHOICES: tuple[str, ...] = ("keep", "replace", "rename")


class PackCountDTO(msgspec.Struct, frozen=True):
    kind: str  # one of PACK_KINDS
    count: int  # the pack's definitions of the kind


class PackConflictDTO(msgspec.Struct, frozen=True):
    id: str  # `<kind>/<name>`, the key of `CatalogueImportPackParams.conflicts`
    kind: str
    name: str
    held: str  # the SHA-256 of the project's definition
    incoming: str  # the SHA-256 of the pack's
    file: str  # the pack's file, relative to the pack's root, with `/`


class PackRenameDTO(msgspec.Struct, frozen=True):
    kind: str
    name: str  # the pack's name
    to: str  # the name it was imported as


class PackActiveDTO(msgspec.Struct, frozen=True):
    mode: str
    hash: str  # the SHA-256 of the rule pack made active for the mode


class CatalogueInspectPackParams(msgspec.Struct, frozen=True):
    path: str  # an absolute path to the pack's folder or its ZIP


class CatalogueInspectPackResult(msgspec.Struct, frozen=True):
    name: str  # the folder's or the ZIP's name
    counts: tuple[PackCountDTO, ...]  # one per kind of PACK_KINDS, zero included
    conflicts: tuple[PackConflictDTO, ...] = ()  # by id
    held: int = 0  # the pack's definitions the project holds already, with the same text
    # the pack's files outside the kind folders or of another suffix, but for its own at its root: a
    # `README.md` (any case) and any `*.recipe.yaml`
    ignored: tuple[str, ...] = ()
    modes: tuple[str, ...] = ()  # the modes the pack's rule packs cover


class CatalogueImportPackParams(msgspec.Struct, frozen=True):
    path: str  # an absolute path to the pack's folder or its ZIP
    conflicts: dict[str, str] = {}  # a conflict's id to keep, replace or rename; every conflict needs one
    activate: bool = False  # make the pack's rule packs the active ones of their modes


class CatalogueImportPackResult(msgspec.Struct, frozen=True):
    name: str
    counts: tuple[PackCountDTO, ...]
    revision: int
    added: tuple[str, ...] = ()  # the SHA-256 of each definition the project did not hold
    kept: tuple[str, ...] = ()  # the ids of the conflicts kept
    replaced: tuple[str, ...] = ()  # the ids of the conflicts replaced
    renamed: tuple[PackRenameDTO, ...] = ()
    active: tuple[PackActiveDTO, ...] = ()  # the rule packs made active, when `activate` was set


_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

PACK_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="catalogue.inspect_pack",
        summary=(
            "Read a catalogue pack (T-261), a folder or a ZIP at an absolute `path` that holds any of "
            "`sections/`, `items/`, `assemblies/`, `layouts/`, `rules/` and `materials/`, and report its "
            "definitions' counts by kind, the files it ignores (but for the pack's own at its root, a "
            "`README.md` in any case and any `*.recipe.yaml`), the modes its rule packs cover, how many the "
            "project holds already, and each conflict: a project definition of the same kind and name with "
            "another text, by its id `<kind>/<name>`. Every file is schema-checked; the first that does not "
            "load refuses the pack with `pack.invalid_file` and its file and reason. A read: it changes "
            "nothing."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CatalogueInspectPackParams,
        result=CatalogueInspectPackResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="catalogue.import_pack",
        summary=(
            "Import a catalogue pack (T-261) as one undoable command: every file is schema-checked and the "
            "whole pack is refused on the first that does not load (`pack.invalid_file`, with its file and "
            "reason), or on an assembly part or a rule's role that names no definition; nothing is half "
            "imported. Each definition is copied into the project, sections and rule packs included, so the "
            "project opens elsewhere. Each conflict `catalogue.inspect_pack` names must have a choice in "
            "`conflicts`: `keep` the project's, `replace` it (every object, generator, region and active "
            "pack that names it names the pack's, and the old one is dropped) or `rename` the pack's to "
            "`<name>_<n>`, with the pack's references to it. With `activate`, each of the pack's rule packs "
            "becomes the active one of its modes, and the layout rules of those modes run again; two of the "
            "pack's rule packs for one mode refuse it."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=CatalogueImportPackParams,
        result=CatalogueImportPackResult,
        errors=_ERRORS,
    ),
)
