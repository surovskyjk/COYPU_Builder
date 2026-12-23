"""`catalogue.import_pack` (T-261, ADR 0022 §3): a catalogue pack imported as one undoable command.

The pack is read and every file is loaded as `pack_views` describes, and every conflict must have a choice,
before the project changes. A `rename` rewrites the pack's file to `<name>_<n>` (the first free `n` from 2,
the name clipped to 64 characters) and the pack's references to it: an assembly's `item:` or `assembly:`
parts and a layout rule's `places`; then the pack is loaded again.

Then the definitions go into the project's `definition` table by their hash, sections included, so the
project opens elsewhere. A `replace` makes everything that names the project's definition by its hash name
the pack's instead: the objects' and generators' refs, the regions' sections (as `section.replace_text`
re-points them, checked first), and the project's rule packs and active packs; the old definition is
dropped, and each layout-rule generator that names a replaced definition runs again. Each item and assembly
of the pack is then resolved with its parts, each layout rule's roles, and each re-pointed object with its
parameters; the first that fails refuses the pack with `pack.invalid_file`, naming its file. With
`activate`, the pack's rule packs become the active ones of their modes and the layout rules of those modes
run again.

A refusal after the project began to change restores the definitions, the design rows and the rule-pack
setting as they were, so a refused import leaves the project as it was. A rule pack's text is written to the
working copy's `definition` table as `rules.import` writes it: content-addressed, so a refusal or an undo
leaves an unused row.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Final

import msgspec

from coypu_design.rules import RulePack
from coypu_design.sections.schema import Section
from coypu_design.systems.layout import Layout
from coypu_document import coypub, placement_rows
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.placement_rows import GENERATOR_KIND, OBJECT_KIND
from coypu_document.recorder import DEFINITION, ENTITY, RowKey
from coypu_protocol import messages_packs as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import (
    check_view,
    handlers,
    material_commands,
    material_views,
    rule_generators,
    sections,
)
from coypu_server import placement_catalogue as catalogue
from coypu_server import placement_commands as placement
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.pack_views import (
    Conflict,
    PackFile,
    Parsed,
    choices_of,
    conflicts_of,
    counts_of,
    held_by_name,
    parse_all,
    read_pack,
    refuse,
)
from coypu_server.placement_scene import Library
from coypu_server.session import ProjectState, Session

NAME_LIMIT: Final = 64
YAML_MEDIA_TYPE: Final = "application/yaml"
_NAME_LINE: Final = re.compile(r"(?m)^name:[ \t]*.*$")
_IDENTIFIER: Final = re.compile(r"^[a-z_][a-z0-9_]*$")


# --- renames ------------------------------------------------------------------------------------------------


def _free_name(name: str, taken: set[str]) -> str:
    n = 2
    while True:
        suffix = f"_{n}"
        candidate = name[: NAME_LIMIT - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
        n += 1


def _name_line(name: str) -> str:
    return f"name: {name}" if _IDENTIFIER.match(name) else f"name: {msgspec.json.encode(name).decode()}"


def _part_lines(text: str, key: str, old: str, new: str) -> str:
    pattern = re.compile(rf"(?m)^(\s*(?:-\s+)?{key}:[ \t]*)([\"']?){re.escape(old)}\2([ \t]*(?:#.*)?)$")
    return pattern.sub(lambda m: f"{m.group(1)}{new}{m.group(3)}", text)


def _places_lines(text: str, old: str, new: str) -> str:
    entry = re.compile(rf"^(\s+[A-Za-z_][A-Za-z0-9_]*:[ \t]*)([\"']?){re.escape(old)}\2([ \t]*(?:#.*)?)$")
    out: list[str] = []
    inside = False
    for line in text.split("\n"):
        if line and not line[0].isspace() and not line.startswith("#"):
            inside = line.split("#", 1)[0].rstrip() == "places:"
        elif inside:
            line = entry.sub(lambda m: f"{m.group(1)}{new}{m.group(3)}", line)
        out.append(line)
    return "\n".join(out)


def renamed(
    files: Iterable[PackFile], parsed: Iterable[Parsed], held: Mapping[str, set[str]], wanted: set[str]
) -> tuple[list[PackFile], list[wire.PackRenameDTO]]:
    """The pack's files with each definition of `wanted` (ids) renamed to a free name, and the pack's
    references to it rewritten."""
    listed = list(parsed)
    names: dict[str, set[str]] = {}
    for key in held:
        kind, _sep, name = key.partition("/")
        names.setdefault(kind, set()).add(name)
    for item in listed:
        names.setdefault(item.kind, set()).add(item.name)
    by_file = {item.file: item for item in listed}
    texts = {item.file: item.text for item in files}
    renames: list[wire.PackRenameDTO] = []
    for item in listed:
        if item.id not in wanted:
            continue
        new = _free_name(item.name, names[item.kind])
        names[item.kind].add(new)
        renames.append(wire.PackRenameDTO(item.kind, item.name, new))
        texts[item.file] = _NAME_LINE.sub(_name_line(new), texts[item.file], count=1)
        if item.kind not in ("item", "assembly"):
            continue
        for file, text in texts.items():
            other = by_file.get(file)
            if other is None or other.file == item.file:
                continue
            if other.kind == "assembly":
                texts[file] = _part_lines(text, item.kind, item.name, new)
            elif other.kind == "layout":
                texts[file] = _places_lines(text, item.name, new)
    return [replace(item, text=texts[item.file]) for item in files], renames


# --- the project as it was ----------------------------------------------------------------------------------


@dataclass
class _Saved:
    definitions: dict[str, DefinitionRecord]
    design: dict
    rules: coypub.RulesSetting
    settings: dict[str, str]

    @classmethod
    def of(cls, project: ProjectState) -> _Saved:
        return cls(dict(project.definitions), dict(project.design), project.rules, dict(project.settings))

    def restore(self, project: ProjectState) -> None:
        project.definitions.clear()
        project.definitions.update(self.definitions)
        project.design.clear()
        project.design.update(self.design)
        project.rules = self.rules
        project.settings.clear()
        project.settings.update(self.settings)


# --- the import ---------------------------------------------------------------------------------------------


@dataclass
class _Import:
    project: ProjectState
    keys: set[RowKey]
    added: list[str]
    mapping: dict[str, str]  # a replaced definition's SHA-256 to the pack's
    sections: list[tuple[str, Section]]  # a replaced section's SHA-256 and the pack's section
    rule_packs: list[tuple[str | None, Parsed]]  # the pack's rule packs, with the hash each replaces

    def add(self, record: DefinitionRecord) -> None:
        if record.sha256 not in self.project.definitions:
            self.project.definitions[record.sha256] = record
            self.keys.add((DEFINITION, record.sha256))
            self.added.append(record.sha256)


def _record(item: Parsed) -> DefinitionRecord:
    if item.kind == "section":
        return DefinitionRecord(
            item.sha256, sections.SECTION_KIND, item.name, None, YAML_MEDIA_TYPE, item.text
        )
    if item.kind == "material":
        return record_of("material", item.name, "1", item.text)
    if item.kind == "layout":
        assert isinstance(item.value, Layout)
        return rule_generators.record_of(item.text, item.value)
    return catalogue.entry_of(item.text, item.file).record


def _repoint_rows(work: _Import) -> list[str]:
    """Every object and generator that names a replaced definition by its hash names the pack's; the ids of
    the objects re-pointed."""
    mapping = work.mapping
    project = work.project
    objects: list[str] = []
    for row_id, row in sorted(project.design.items()):
        if row.kind == OBJECT_KIND:
            record = placement_rows.object_of(row.data)
            ref = mapping.get(record.ref, record.ref)
            refs = tuple((name, mapping.get(sha, sha)) for name, sha in record.refs)
            if (ref, refs) != (record.ref, record.refs):
                changed = replace(record, ref=ref, refs=refs)
                work.keys |= placement._put(project, row, placement_rows.object_text(changed), edited=False)
                objects.append(row_id)
        elif row.kind == GENERATOR_KIND:
            record = placement_rows.generator_of(row.data)
            ref = mapping.get(record.ref, record.ref)
            refs = tuple((name, mapping.get(sha, sha)) for name, sha in record.refs)
            if (ref, refs) != (record.ref, record.refs):
                changed = replace(record, ref=ref, refs=refs)
                work.keys |= placement._put(
                    project, row, placement_rows.generator_text(changed), edited=False
                )
    return objects


def _drop(work: _Import, sha: str) -> None:
    if sha in work.project.definitions:
        del work.project.definitions[sha]
        work.keys.add((DEFINITION, sha))


def _check_definitions(work: _Import, parsed: Iterable[Parsed], objects: Iterable[str]) -> None:
    """Each of the pack's items and assemblies resolved with its parts (kept in the project), each layout
    rule's roles, and each re-pointed object with its parameters; `pack.invalid_file` naming the first that
    fails."""
    project = work.project
    library = Library(project)
    for item in parsed:
        try:
            if item.kind in ("item", "assembly"):
                work.keys |= placement.add_definitions(project, library.placeable(item.sha256))
            elif item.kind == "layout":
                assert isinstance(item.value, Layout)
                for ref in item.value.places.values():
                    library.placeable(ref)
        except ProtocolError as exc:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.invalid_file", file=item.file, reason=str(exc)) from None
    for object_id in objects:
        record = placement_rows.object_of(project.design[object_id].data)
        try:
            library.flattened(record.ref, record.refs, record.parameter_map())
        except ProtocolError as exc:
            raise refuse(
                ErrorCode.BAD_PARAMS, "pack.replace_breaks", name=record.name, reason=str(exc)
            ) from None


def _rules(work: _Import) -> None:
    project = work.project
    rules = project.rules
    for old, item in work.rule_packs:
        assert isinstance(item.value, RulePack)
        check_view.store_pack(project, item.value, item.text)
        packs = [digest for digest in rules.packs if digest != old]
        if item.sha256 not in packs:
            packs.append(item.sha256)
        active = tuple((mode, item.sha256 if digest == old else digest) for mode, digest in rules.active)
        rules = replace(rules, packs=tuple(packs), active=active)
    if len(rules.packs) > coypub.MAX_RULE_PACKS:
        raise refuse(ErrorCode.BAD_PARAMS, "pack.too_many_rule_packs", limit=coypub.MAX_RULE_PACKS)
    if rules != project.rules:
        project.rules = rules
        work.keys.add((ENTITY, coypub.RULES_ROW_ID))


def _activate(work: _Import, packs: Iterable[tuple[str, RulePack]]) -> tuple[wire.PackActiveDTO, ...]:
    project = work.project
    chosen: dict[str, str] = {}
    for digest, pack in packs:
        for mode in pack.modes:
            if mode in chosen and chosen[mode] != digest:
                raise refuse(ErrorCode.BAD_PARAMS, "pack.activate_twice", mode=mode)
            chosen[mode] = digest
    active = dict(project.rules.active)
    changed = [mode for mode, digest in sorted(chosen.items()) if active.get(mode) != digest]
    active.update(chosen)
    rules = replace(project.rules, active=tuple(sorted(active.items())))
    if rules != project.rules:
        project.rules = rules
        work.keys.add((ENTITY, coypub.RULES_ROW_ID))
    for mode in changed:
        work.keys |= rule_generators.rerun_mode(project, mode)
    return tuple(wire.PackActiveDTO(mode, digest) for mode, digest in sorted(chosen.items()))


def _rerun_replaced(work: _Import) -> None:
    """Each layout-rule generator that names a pack definition that replaced one runs again."""
    new = set(work.mapping.values())
    if not new:
        return
    for row_id in sorted(work.project.design):
        row = work.project.design.get(row_id)
        if row is None or row.kind != GENERATOR_KIND:
            continue
        record = placement_rows.generator_of(row.data)
        if record.kind != "rule":
            continue
        if record.ref in new or any(sha in new for _name, sha in record.refs):
            work.keys |= rule_generators.rerun(work.project, row, record)
    work.keys |= rule_generators.rerun_furniture(work.project)  # T-286: on the platforms as they are now


def import_pack(project: ProjectState, req: wire.CatalogueImportPackParams) -> CommandOutcome:
    raw = read_pack(req.path)
    parsed = parse_all(raw.files)
    conflicts, _same = conflicts_of(project, parsed)
    choices = choices_of(conflicts, req.conflicts)
    renames: list[wire.PackRenameDTO] = []
    wanted = {key for key, choice in choices.items() if choice == "rename"}
    first = parsed
    for _round in range(len(first) + 1):
        if not wanted:
            break
        files, renames = renamed(raw.files, first, held_by_name(project), wanted)
        parsed = parse_all(files)
        conflicts, _same = conflicts_of(project, parsed)
        cascade = {item.parsed.id for item in conflicts} - set(choices)
        if not cascade:
            break
        wanted |= cascade  # a definition that names a renamed one now differs from the project's: renamed too
        choices = {**choices, **dict.fromkeys(cascade, "rename")}
    if wanted:
        still = {item.parsed.id for item in conflicts}
        choices = choices_of(conflicts, {key: choice for key, choice in choices.items() if key in still})
    by_id: dict[str, Conflict] = {item.parsed.id: item for item in conflicts}
    if raw.images:  # T-278: before the project changes; an import that then fails leaves them to the sweep
        material_views.write_images(handlers._require_working(project), raw.images.values())
    saved = _Saved.of(project)
    try:
        return _apply(project, raw.name, parsed, by_id, choices, renames, req.activate)
    except BaseException:
        saved.restore(project)
        raise


def _apply(
    project: ProjectState,
    name: str,
    parsed: tuple[Parsed, ...],
    conflicts: Mapping[str, Conflict],
    choices: Mapping[str, str],
    renames: list[wire.PackRenameDTO],
    activate: bool,
) -> CommandOutcome:
    work = _Import(project, set(), [], {}, [], [])
    kept: list[str] = []
    replaced: list[str] = []
    imported: list[Parsed] = []
    to_activate: list[tuple[str, RulePack]] = []
    for item in parsed:
        choice = choices.get(item.id)
        conflict = conflicts.get(item.id)
        if choice == "keep":
            kept.append(item.id)
            if item.kind == "rules" and conflict is not None:
                held = check_view.pack_by_hash(project, conflict.held)
                if held is not None:
                    to_activate.append((conflict.held, held))
            continue
        old = conflict.held if choice == "replace" and conflict is not None else None
        if old is not None:
            replaced.append(item.id)
        if item.kind == "rules":
            assert isinstance(item.value, RulePack)
            work.rule_packs.append((old, item))
            to_activate.append((item.sha256, item.value))
            continue
        work.add(_record(item))
        imported.append(item)
        if old is not None:
            if item.kind == "section":
                assert isinstance(item.value, Section)
                work.sections.append((old, item.value))
            elif item.kind == "material":
                work.keys |= material_commands.repoint(project, old, item.sha256)[0]
                _drop(work, old)
            else:
                work.mapping[old] = item.sha256
    for old, section in work.sections:
        _designs, keys = sections._repoint(project, old, section)
        work.keys |= keys
        if not sections._named(project, old):
            _drop(work, old)
    objects = _repoint_rows(work)
    for old in work.mapping:
        _drop(work, old)
    _check_definitions(work, imported, objects)
    _rules(work)
    _rerun_replaced(work)
    active = _activate(work, to_activate) if activate else ()
    reply = wire.CatalogueImportPackResult(
        name=name,
        counts=counts_of(parsed),
        revision=project.revision,
        added=tuple(sorted(work.added)),
        kept=tuple(sorted(kept)),
        replaced=tuple(sorted(replaced)),
        renamed=tuple(renames),
        active=active,
    )
    return msgspec.to_builtins(reply), frozenset(work.keys)


@command("catalogue.import_pack", wire.CatalogueImportPackParams, lambda req: "Import a catalogue pack")
def _catalogue_import_pack(
    session: Session, project: ProjectState, req: wire.CatalogueImportPackParams
) -> CommandOutcome:
    return import_pack(project, req)


def _command_handler(method: str) -> Any:
    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_catalogue_import_pack = _command_handler("catalogue.import_pack")
