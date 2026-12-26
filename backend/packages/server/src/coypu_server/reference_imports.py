"""The storage of a file import (T-312, ADR 0032, points 2 and 3): what `auto` chooses, the copy beside the
project, and the links of the files an import read where they are.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from coypu_document import coypub, readings
from coypu_document.store import (
    NAMED_COMPANIONS,
    ProjectStore,
    StoredFile,
    base_name,
    file_chunks,
    hash_chunks,
    write_hashed,
)
from coypu_io_gis.sources.registry import reader_for
from coypu_io_gis.sources.runner import companions_for
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.messages import ErrorCode
from coypu_server import reference_files
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import OK, FileState, LinkContext, file_key

if TYPE_CHECKING:
    from coypu_io_gis.sources.runner import ImportOutcome
    from coypu_server.session import ProjectState, SourceEntry

LINK_ABOVE_BYTES = 10_000_000
"""`auto` embeds a source of at most this many bytes and links a larger one (ADR 0032, point 2)."""
AUTO, STORED, LINKED = "auto", "embedded", "linked"
BESIDE, IN_PLACE = "beside", "in_place"
FILES_SUFFIX = "_files"
MAX_NUMBERED = 1000  # the folders `beside` may number before it gives up


def check_choice(storage: str, place: str) -> None:
    if storage not in (AUTO, STORED, LINKED):
        named = f"{AUTO}, {STORED}, {LINKED}"
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(MESSAGES, "reference.unknown_storage", storage=storage, storages=named),
        )
    if place not in (BESIDE, IN_PLACE):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.unknown_place", place=place))


def _with_companions(paths: Sequence[Path | str], format_id: str | None) -> list[list[Path]]:
    """Each input with the files its reader reads beside it. A path no reader takes has none: the import
    then refuses it with its own reason."""
    groups: list[list[Path]] = []
    for path in map(Path, paths):
        beside: tuple[Path, ...] = ()
        with suppress(Exception):
            beside = companions_for(format_id or reader_for(path).format_id, path)
        groups.append([path, *beside])
    return groups


def size_and_storage(paths: Sequence[Path | str], format_id: str | None) -> tuple[int, str]:
    """Blocking: the bytes of an import, its companions included, and the storage `auto` chooses for it."""
    total = 0
    for path in {path for group in _with_companions(paths, format_id) for path in group}:
        with suppress(OSError):  # the import names the file that cannot be read
            total += path.stat().st_size
    return total, LINKED if total > LINK_ABOVE_BYTES else STORED


@dataclass(frozen=True)
class Linking:
    """How a linked import reads and links its files."""

    ctx: LinkContext
    beside: Path | None = None  # the folder the files are copied to first; None reads them where they are

    @contextmanager
    def prepared(self, paths: Sequence[Path | str], format_id: str | None) -> Iterator[list[Path]]:
        """Blocking: the paths to read. The copies this import made go again when it fails."""
        if self.beside is None:
            yield [Path(path) for path in paths]
            return
        made: list[Path] = []
        try:
            written: list[Path] = []
            for group in _with_companions(paths, format_id):
                members = [(base_name(str(path)), path) for path in group]
                written.append(write_group(self.beside, members, made)[0])
            yield written
        except BaseException:
            remove(made)
            raise

    def linked(self, outcome: ImportOutcome, store: ProjectStore | None) -> ImportOutcome:
        """Blocking: the outcome with its links, after this computer's settings and its reading cache have
        what they need. A reader's warning names a file, never its folder."""
        placed = reference_files.place(self.ctx, outcome.files)
        try:
            reference_files.keep(placed)
        except OSError as exc:
            text = exc.strerror or type(exc).__name__
            raise keyed(MESSAGES, "reference.settings_failed", reason=text) from exc
        reading = outcome.reading
        if reading is not None:
            readings.put(reading.products)
            reading = reading.bare()
        warnings = outcome.warnings if store is None else tuple(store.scrub(w) for w in outcome.warnings)
        return replace(outcome, files=placed.files, reading=reading, warnings=warnings)


def files_folder(project_path: str | None) -> Path:
    """`<stem>_files` beside the project, which must have been saved."""
    if project_path is None:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.project_not_saved"))
    path = Path(project_path)
    return path.with_name(f"{path.stem}{FILES_SUFFIX}")


def linking_of(
    project_id: str,
    project_path: str | None,
    links_from: str | None,
    req: Any,
    paths: Sequence[Path | str],
    previous: SourceEntry | None,
) -> Linking | None:
    """Blocking: how the import links its files, or None when it embeds them. With `auto` a source read again
    keeps its storage, and the size decides for a new one."""
    storage = req.storage
    if storage == AUTO:
        if previous is not None and previous.files:
            storage = LINKED if any(file.linked for file in previous.files) else STORED
        else:
            storage = size_and_storage(paths, req.format_id)[1]
    if storage != LINKED:
        return None
    beside = files_folder(project_path) if req.place == BESIDE else None
    return Linking(reference_files.context_of(project_id, links_from), beside)


def known(project: ProjectState, files: Iterable[StoredFile], state: str = OK) -> None:
    """On the event loop: the state of links whose files a command has just read or written."""
    project.references.update({file_key(file): FileState(state) for file in files if file.linked})


def _free_folder(folder: Path, members: Sequence[tuple[str, Path]], digests: Sequence[str]) -> bool:
    """Whether the files can go into `folder`: each name is free, or taken by the same content, and nothing
    else there has the input's stem, which a reader could take for one of its companions."""
    wanted = {name.lower(): digest for (name, _path), digest in zip(members, digests, strict=True)}
    stem = Path(members[0][0]).stem.lower()
    try:
        held = [
            entry
            for entry in folder.iterdir()
            if entry.name.lower().startswith(stem) or entry.name.lower() in wanted
        ]
    except FileNotFoundError:
        return True
    for entry in held:
        digest = wanted.get(entry.name.lower())
        if digest is None:
            if entry.name.lower().split(".")[0] == stem.split(".")[0]:
                return False
        elif not entry.is_file() or entry.is_symlink() or hash_chunks(file_chunks(entry))[0] != digest:
            return False
    return True


def write_group(
    folder: Path, members: Sequence[tuple[str, Path]], made: list[Path], *, numbered: bool = True
) -> list[Path]:
    """Blocking: writes one input and its companions, by name, into `folder`, or with `numbered` into the
    first folder below it, `2`, `3` and so on, where no other content has their names. A file that is there
    already with the same content is used. Each new file is written whole under another name first; `made`
    gets what this call made. Nothing that exists is changed."""
    if Path(members[0][0]).suffix.lower() in NAMED_COMPANIONS:
        folder = (
            folder / Path(members[0][0]).stem
        )  # a mesh's `metadata.xml` would change another mesh's place
    digests = [hash_chunks(file_chunks(path))[0] for _name, path in members]
    target = folder
    for number in range(2, MAX_NUMBERED):
        if _free_folder(target, members, digests):
            break
        if not numbered:
            raise keyed(MESSAGES, "reference.name_taken", name=members[0][0])
        target = folder / str(number)
    else:
        raise keyed(MESSAGES, "reference.name_taken", name=members[0][0])
    missing = [parent for parent in (target, *target.parents) if not parent.exists()]
    try:
        target.mkdir(parents=True, exist_ok=True)
        made.extend(reversed(missing))
        written = []
        for (name, source), digest in zip(members, digests, strict=True):
            path = target / name
            if not path.exists():
                _write_whole(source, path, digest)
                made.append(path)
            written.append(path)
        return written
    except MessageError:
        raise
    except OSError as exc:
        text = exc.strerror or type(exc).__name__
        raise keyed(MESSAGES, "reference.write_failed", name=members[0][0], reason=text) from exc


def _write_whole(source: Path, path: Path, digest: str) -> None:
    handle, name = tempfile.mkstemp(prefix=".coypu-", dir=path.parent)
    os.close(handle)
    temporary = Path(name)
    temporary.unlink()
    try:
        written, _size = write_hashed(file_chunks(source), temporary)
        if written != digest:
            raise keyed(MESSAGES, "reference.changed_while_copied", name=path.name)
        coypub.sync_file(temporary)  # it may be the only copy soon: a save leaves the bytes to the link
        os.rename(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def remove(made: Iterable[Path]) -> None:
    """Deletes what `write_group` made and nothing else, the newest first: a folder only when it is empty."""
    for path in reversed(list(made)):
        with suppress(OSError):
            path.rmdir() if path.is_dir() else path.unlink()
