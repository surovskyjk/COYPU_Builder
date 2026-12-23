"""Catalogue packs (T-261, ADR 0022 §3): reading a pack, checking its files, and `catalogue.inspect_pack`.

**Reading.** A pack is a folder or a ZIP at an absolute path, by the read rules of ADR 0010. Its definitions
are the `*.yaml` and `*.yml` files under its kind folders, `sections/`, `items/`, `assemblies/`, `layouts/`,
`rules/` and `materials/`, sub-folders included. A ZIP, or a folder, that holds no kind folder but one top
folder is read from that folder. The pack's own files at that root, a `README.md` (in any case) and any
`*.recipe.yaml`, are passed over; every other file is ignored and listed. A ZIP entry that names an absolute
path, a drive or `..`, and a folder's file that resolves outside the pack, refuse the pack
(`pack.unsafe_name`). The caps: `MAX_FILES` definitions, each at most the definition loader's 1 MiB, and
`MAX_TOTAL_BYTES` in all.

**Checking.** Each file is loaded by its kind's loader, in the order of `PACK_KINDS` and then by its path,
and the first that does not load refuses the pack with `pack.invalid_file`, naming the file and the reason;
an item in `assemblies/` or an assembly in `items/` is refused the same way. Two files of one kind and name
with different texts refuse the pack with `pack.duplicate`.

**Materials (T-278).** The PNG and JPEG files under `materials/` are read with the definitions. A material's
file names each of its images by its path from the file's own folder; the image is checked, and the material's
text becomes the canonical one, which names the image by its content (`texture:<sha256>`), so a material a
project holds is recognised whatever its files are called.

**Conflicts.** A definition of the project with the pack's kind and name and another text is a conflict,
`<kind>/<name>`: an item, an assembly, a layout rule or a section of the project's `definition` table, or one
of the project's rule packs. The built-in definitions never conflict: the project's own come first.
"""

from __future__ import annotations

import hashlib
import posixpath
import zipfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, Final

import msgspec

from coypu_design.materials import ImageInfo, Material, image_ref, inspect_image, load_material, material_text
from coypu_design.materials.definition import text_hash
from coypu_design.materials.images import MAX_BYTES as MAX_IMAGE_BYTES
from coypu_design.materials.images import SUFFIXES as IMAGE_SUFFIXES
from coypu_design.materials.schema import KIND as MATERIAL_KIND
from coypu_design.placement.assembly import Definitions
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item
from coypu_design.rules import RulePack, load_pack
from coypu_design.sections.schema import LOAD_ERRORS, Section
from coypu_design.systems.layout import Layout, load_layout
from coypu_document.coypub import MAX_DEFINITION_BYTES
from coypu_kernel.messages import MessageError, keyed
from coypu_params import DefinitionError
from coypu_protocol import messages_packs as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import check_view, handlers, rule_generators, sections
from coypu_server import placement_catalogue as catalogue
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]

FOLDERS: Final = {
    "sections": "section",
    "items": "item",
    "assemblies": "assembly",
    "layouts": "layout",
    "rules": "rules",
    "materials": "material",
}
SUFFIXES: Final = (".yaml", ".yml")
OWN_SUFFIX: Final = ".recipe.yaml"
MAX_FILES: Final = 1024
MAX_FILE_BYTES: Final = MAX_DEFINITION_BYTES
MAX_TOTAL_BYTES: Final = 64 * 1024 * 1024
MAX_IGNORED: Final = 64
"""The most ignored files a reply lists."""
LOADER_ERRORS: Final = (DefinitionError, MessageError, PlacementError, *LOAD_ERRORS)


def refuse(status: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    """A refusal of the server's keyed sentences (`coypu_server.message_keys`)."""
    return refusal(status, keyed(MESSAGES, key, **args))


@dataclass(frozen=True)
class PackFile:
    kind: str
    file: str  # relative to the pack's root, with `/`
    text: str


@dataclass(frozen=True)
class RawPack:
    name: str
    files: tuple[PackFile, ...]
    ignored: tuple[str, ...]
    images: Mapping[str, tuple[bytes, ImageInfo]] = field(default_factory=dict)
    """The images the pack's materials name, by their SHA-256 (T-278)."""


@dataclass(frozen=True)
class Parsed:
    """One loaded file of a pack: its kind, name and SHA-256, and what its loader made of it."""

    kind: str
    name: str
    sha256: str
    file: str
    text: str
    value: Definitions | Layout | Section | RulePack | Material

    @property
    def id(self) -> str:
        return f"{self.kind}/{self.name}"


@dataclass(frozen=True)
class Conflict:
    parsed: Parsed
    held: str  # the SHA-256 of the project's definition

    def dto(self) -> wire.PackConflictDTO:
        p = self.parsed
        return wire.PackConflictDTO(p.id, p.kind, p.name, self.held, p.sha256, p.file)


# --- reading ------------------------------------------------------------------------------------------------


def _kind_of(parts: tuple[str, ...]) -> str | None:
    if len(parts) < 2 or parts[0] not in FOLDERS:
        return None
    return FOLDERS[parts[0]] if parts[-1].lower().endswith(SUFFIXES) else None


def _is_image(parts: tuple[str, ...]) -> bool:
    return len(parts) > 1 and parts[0] == "materials" and parts[-1].lower().endswith(IMAGE_SUFFIXES)


def _own(parts: tuple[str, ...]) -> bool:
    """A file of the pack itself at its root: its `README.md` (any case) or a `*.recipe.yaml`."""
    if len(parts) != 1:
        return False
    name = parts[0].lower()
    return name == "readme.md" or name.endswith(OWN_SUFFIX)


def _top(names: Iterable[tuple[str, ...]]) -> int:
    """How many leading parts to drop: one when no name starts in a kind folder and all share a top folder."""
    listed = [parts for parts in names if parts]
    if not listed or any(parts[0] in FOLDERS for parts in listed):
        return 0
    tops = {parts[0] for parts in listed}
    return 1 if len(tops) == 1 and all(len(parts) > 1 for parts in listed) else 0


def _text(file: str, data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise refuse(
            ErrorCode.BAD_PARAMS, "pack.invalid_file", file=file, reason="it is not UTF-8 text"
        ) from None


class _Budget:
    def __init__(self) -> None:
        self.files = 0
        self.total = 0

    def take(self, file: str, size: int, limit: int = MAX_FILE_BYTES) -> None:
        self.files += 1
        if self.files > MAX_FILES:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.too_many_files", limit=MAX_FILES)
        if size > limit:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.file_too_large", file=file, limit=limit)
        self.total += size
        if self.total > MAX_TOTAL_BYTES:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.too_large", limit=MAX_TOTAL_BYTES)


def _unsafe(name: str) -> bool:
    if name.startswith(("/", "\\")) or ":" in name or "\\" in name:
        return True
    return any(part == ".." for part in name.split("/"))


def _read_zip(path: Path) -> tuple[list[PackFile], list[str], dict[str, bytes]]:
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise refuse(ErrorCode.BAD_PARAMS, "pack.cannot_read", name=path.name, reason=str(exc)) from None
    files: list[PackFile] = []
    ignored: list[str] = []
    images: dict[str, bytes] = {}
    budget = _Budget()
    with archive:
        entries = [info for info in archive.infolist() if not info.is_dir()]
        for info in entries:
            if _unsafe(info.filename):
                raise refuse(ErrorCode.BAD_PARAMS, "pack.unsafe_name", file=info.filename)
        drop = _top(tuple(PurePosixPath(info.filename).parts) for info in entries)
        for info in sorted(entries, key=lambda item: item.filename):
            parts = tuple(PurePosixPath(info.filename).parts)[drop:]
            file = "/".join(parts)
            kind = _kind_of(parts)
            image = kind is None and _is_image(parts)
            if kind is None and not image:
                if not _own(parts):
                    ignored.append(file)
                continue
            limit = MAX_IMAGE_BYTES if image else MAX_FILE_BYTES
            budget.take(file, info.file_size, limit)
            try:
                with archive.open(info) as handle:
                    data = handle.read(limit + 1)
            except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                raise refuse(ErrorCode.BAD_PARAMS, "pack.cannot_read", name=file, reason=str(exc)) from None
            if len(data) > limit:
                raise refuse(ErrorCode.BAD_PARAMS, "pack.file_too_large", file=file, limit=limit)
            if kind is None:
                images[file] = data
            else:
                files.append(PackFile(kind, file, _text(file, data)))
    return files, ignored, images


def _read_folder(path: Path) -> tuple[list[PackFile], list[str], dict[str, bytes]]:
    root = path.resolve()
    children = [item for item in root.iterdir()]
    if not any(item.is_dir() and item.name in FOLDERS for item in children):
        folders = [item for item in children if item.is_dir()]
        if len(folders) == 1 and not any(item.is_file() for item in children):
            root = folders[0].resolve()
    files: list[PackFile] = []
    ignored: list[str] = []
    images: dict[str, bytes] = {}
    budget = _Budget()
    for item in sorted(root.rglob("*")):
        if not item.is_file():
            continue
        try:
            relative = item.resolve().relative_to(root)
        except ValueError:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.unsafe_name", file=item.name) from None
        parts = tuple(relative.parts)
        file = "/".join(parts)
        kind = _kind_of(parts)
        image = kind is None and _is_image(parts)
        if kind is None and not image:
            if not _own(parts):
                ignored.append(file)
            continue
        limit = MAX_IMAGE_BYTES if image else MAX_FILE_BYTES
        try:
            budget.take(file, item.stat().st_size, limit)
            data = item.read_bytes()
        except OSError as exc:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.cannot_read", name=file, reason=exc.strerror) from None
        if len(data) > limit:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.file_too_large", file=file, limit=limit)
        if kind is None:
            images[file] = data
        else:
            files.append(PackFile(kind, file, _text(file, data)))
    return files, ignored, images


def read_pack(text: str) -> RawPack:
    """The pack at the absolute path `text`: its definition files and the files it ignores."""
    path = Path(text)
    if not path.is_absolute():
        raise refuse(ErrorCode.BAD_PARAMS, "pack.path_not_absolute", path=text)
    if path.is_dir():
        files, ignored, images = _read_folder(path)
    elif path.is_file() and zipfile.is_zipfile(path):
        files, ignored, images = _read_zip(path)
    elif path.exists():
        raise refuse(ErrorCode.BAD_PARAMS, "pack.not_a_pack", name=path.name)
    else:
        raise refuse(ErrorCode.NOT_FOUND, "pack.no_file", name=path.name)
    if not files:
        raise refuse(ErrorCode.BAD_PARAMS, "pack.empty", name=path.name)
    order = {kind: i for i, kind in enumerate(wire.PACK_KINDS)}
    files.sort(key=lambda item: (order[item.kind], item.file))
    files, used, unused = _named_images(files, images)
    return RawPack(path.name, tuple(files), tuple(sorted([*ignored, *unused])), used)


def _named_images(
    files: list[PackFile], images: Mapping[str, bytes]
) -> tuple[list[PackFile], dict[str, tuple[bytes, ImageInfo]], list[str]]:
    """The pack's files with each material's text canonical, its images named by their content; the images the
    materials name, by their SHA-256; and the image files no material names."""
    out: list[PackFile] = []
    found: dict[str, tuple[bytes, ImageInfo]] = {}
    named: set[str] = set()
    for item in files:
        if item.kind != MATERIAL_KIND:
            out.append(item)
            continue
        try:
            material = load_material(item.text, source=item.file, files=True)
        except DefinitionError as exc:
            raise _invalid(item.file, exc) from None
        references: dict[str, str] = {}
        for role, name in material.images.items():
            file = posixpath.normpath(posixpath.join(posixpath.dirname(item.file), name))
            data = images.get(file)
            if data is None:
                raise refuse(
                    ErrorCode.BAD_PARAMS,
                    "pack.invalid_file",
                    file=item.file,
                    reason=f"its image {name} is not among the pack's files",
                )
            try:
                info = inspect_image(data, file)
            except MessageError as exc:
                raise _invalid(item.file, exc) from None
            digest = hashlib.sha256(data).hexdigest()
            named.add(file)
            found[digest] = (data, info)
            references[role] = image_ref(digest)
        out.append(replace(item, text=material_text(replace(material, images=references))))
    return out, found, sorted(set(images) - named)


# --- checking -----------------------------------------------------------------------------------------------


def _invalid(file: str, exc: BaseException) -> ProtocolError:
    return refuse(ErrorCode.BAD_PARAMS, "pack.invalid_file", file=file, reason=str(exc))


def parse(item: PackFile) -> Parsed:
    """A pack's file loaded by its kind's loader, or `pack.invalid_file` with the loader's sentence."""
    try:
        if item.kind == "section":
            section = sections.loader().load(item.text, source=item.file)
            return Parsed(item.kind, section.name, section.sha256, item.file, item.text, section)
        if item.kind in ("item", "assembly"):
            entry = catalogue.entry_of(item.text, item.file)
            if entry.record.kind != item.kind:
                found = "an item" if isinstance(entry.definition, Item) else "an assembly"
                folder = "items/" if item.kind == "item" else "assemblies/"
                raise refuse(
                    ErrorCode.BAD_PARAMS,
                    "pack.invalid_file",
                    file=item.file,
                    reason=f"it is {found}, which does not belong in {folder}",
                )
            return Parsed(
                item.kind, entry.record.name, entry.record.sha256, item.file, item.text, entry.definition
            )
        if item.kind == "layout":
            rule = load_layout(item.text, source=item.file)
            record = rule_generators.record_of(item.text, rule)
            return Parsed(item.kind, rule.name, record.sha256, item.file, item.text, rule)
        if item.kind == MATERIAL_KIND:
            material = load_material(item.text, source=item.file)
            digest = text_hash(item.text)
            return Parsed(item.kind, material.name, digest, item.file, item.text, material)
        pack = load_pack(item.text, source=item.file)
        return Parsed(item.kind, pack.name, pack.hash, item.file, item.text, pack)
    except LOADER_ERRORS as exc:
        raise _invalid(item.file, exc) from None


def parse_all(files: Iterable[PackFile]) -> tuple[Parsed, ...]:
    """Every file loaded, in order; a second file of one kind and name with another text is refused."""
    found: dict[str, Parsed] = {}
    out: list[Parsed] = []
    for item in files:
        parsed = parse(item)
        held = found.get(parsed.id)
        if held is not None:
            if held.sha256 != parsed.sha256:
                raise refuse(
                    ErrorCode.BAD_PARAMS,
                    "pack.duplicate",
                    kind=parsed.kind,
                    name=parsed.name,
                    file=parsed.file,
                    other=held.file,
                )
            continue
        found[parsed.id] = parsed
        out.append(parsed)
    return tuple(out)


def project_rule_packs(project: ProjectState) -> dict[str, str]:
    """The project's rule packs, each name to its hash (the first by hash when two share a name)."""
    found: dict[str, str] = {}
    for digest in sorted(project.rules.packs):
        pack = check_view.pack_by_hash(project, digest)
        if pack is not None:
            found.setdefault(pack.name, digest)
    return found


def held_by_name(project: ProjectState) -> dict[str, set[str]]:
    """Each `<kind>/<name>` the project holds, to the SHA-256 of its definitions."""
    kinds = {"item": "item", "assembly": "assembly", rule_generators.DEFINITION_KIND: "layout"}
    kinds[sections.SECTION_KIND] = "section"
    kinds[MATERIAL_KIND] = "material"
    found: dict[str, set[str]] = {}
    for sha, record in project.definitions.items():
        kind = kinds.get(record.kind)
        if kind is not None:
            found.setdefault(f"{kind}/{record.name}", set()).add(sha)
    for name, digest in project_rule_packs(project).items():
        found.setdefault(f"rules/{name}", set()).add(digest)
    return found


def conflicts_of(project: ProjectState, parsed: Iterable[Parsed]) -> tuple[list[Conflict], list[Parsed]]:
    """The pack's conflicts with the project, by id, and the pack's definitions the project holds as they
    are."""
    held = held_by_name(project)
    conflicts: list[Conflict] = []
    same: list[Parsed] = []
    for item in parsed:
        shas = held.get(item.id, set())
        if item.sha256 in shas:
            same.append(item)
        elif shas:
            conflicts.append(Conflict(item, sorted(shas)[0]))
    return conflicts, same


def counts_of(parsed: Iterable[Parsed]) -> tuple[wire.PackCountDTO, ...]:
    listed = list(parsed)
    return tuple(
        wire.PackCountDTO(kind, sum(1 for item in listed if item.kind == kind)) for kind in wire.PACK_KINDS
    )


def modes_of(parsed: Iterable[Parsed]) -> tuple[str, ...]:
    return tuple(
        sorted({mode for item in parsed if isinstance(item.value, RulePack) for mode in item.value.modes})
    )


def inspect(project: ProjectState, path: str) -> wire.CatalogueInspectPackResult:
    raw = read_pack(path)
    parsed = parse_all(raw.files)
    conflicts, same = conflicts_of(project, parsed)
    return wire.CatalogueInspectPackResult(
        name=raw.name,
        counts=counts_of(parsed),
        conflicts=tuple(sorted((item.dto() for item in conflicts), key=lambda dto: dto.id)),
        held=len(same),
        ignored=raw.ignored[:MAX_IGNORED],
        modes=modes_of(parsed),
    )


def handle_catalogue_inspect_pack(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.CatalogueInspectPackParams)
    return msgspec.to_builtins(inspect(project, req.path)), {}


def choices_of(conflicts: Iterable[Conflict], given: Mapping[str, str]) -> dict[str, str]:
    """Each conflict's choice, as the request gives it: every conflict needs one, and a choice must name a
    conflict and be keep, replace or rename."""
    ids = {item.parsed.id for item in conflicts}
    for key, choice in sorted(given.items()):
        if key not in ids:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.conflict_unknown", id=key)
        if choice not in wire.CHOICES:
            raise refuse(ErrorCode.BAD_PARAMS, "pack.conflict_choice", id=key, choice=choice)
    missing = sorted(ids - set(given))
    if missing:
        raise refuse(ErrorCode.BAD_PARAMS, "pack.conflict_unresolved", id=missing[0], count=len(missing))
    return {key: given[key] for key in ids}
