"""Where the linked files of a project are on this computer, and in what state (T-312, ADR 0032, points 3 to
5). Blocking work only: it runs on worker threads and reads no session.

A look at a file compares its size and time with what this computer saw last, and hashes the file when either
differs. Every look has a time limit, because a network drive that is gone may not answer for a minute: a file
that does not answer stays `unchecked`, and the other files of its folder root are not asked in the same turn.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from coypu_document import link_settings, links, readings
from coypu_document.coypub import StoredReading, StoredSource
from coypu_document.store import StoredFile, file_chunks, hash_chunks
from coypu_io_gis.sources.runner import companions_for
from coypu_kernel.messages import MessageError, keyed
from coypu_server.message_keys import MESSAGES

OK = "ok"
CHANGED = "changed"
MISSING = "missing"
ROOT_UNMAPPED = "root_unmapped"
UNCHECKED = "unchecked"
EMBEDDED = "embedded"
SEVERITY = (OK, EMBEDDED, UNCHECKED, CHANGED, ROOT_UNMAPPED, MISSING)
"""The states from the best to the worst: a source has the worst state of its files."""

STAT_LIMIT_S = 5.0  # how long a file's folder may take to answer
HASH_LIMIT_S = 10.0  # and how long its content may take, beside its size at `HASH_BYTES_PER_S`
HASH_BYTES_PER_S = 20e6
OPEN_LIMIT_S = 2.0  # what an open may spend on the files of the sources this computer has no reading of
STEP_LIMIT_S = 20.0  # what an undo or a redo may spend on one source's files

FileKey = tuple[str, str | None, str | None, str]


@dataclass(frozen=True)
class FileState:
    state: str
    reason: MessageError | None = None
    path: Path | None = None  # of a file that is `ok`; it never leaves this process
    modified: int | None = None
    size: int | None = None


UNCHECKED_STATE = FileState(UNCHECKED, keyed(MESSAGES, "reference.not_checked"))


def file_key(file: StoredFile) -> FileKey:
    """What a file's state is kept under: its content and its place. An undo that brings a row back brings
    its state back too."""
    return file.sha256, file.root, file.link, file.name


@dataclass(frozen=True)
class LinkContext:
    """What makes a link a path: the project, the folder of its file and this computer's settings."""

    project_id: str
    folder: Path | None
    settings: link_settings.LinkSettings = field(default_factory=link_settings.LinkSettings)


def context_of(project_id: str, path: str | Path | None) -> LinkContext:
    folder = None if path is None else Path(path).parent
    return LinkContext(project_id, folder, link_settings.load())


def path_of(ctx: LinkContext, file: StoredFile) -> tuple[Path | None, Path | None, MessageError | None]:
    """The path of a linked file, the folder its link starts from (None for a place of this computer's own)
    and, when it has no path here, why. The disk is not looked at."""
    if file.root is None or file.link is None:
        place = ctx.settings.places.get(link_settings.place_key(file.sha256, file.name))
        if place is None or not Path(place).is_absolute():
            return None, None, keyed(MESSAGES, "reference.place_unknown", name=file.name)
        return Path(place), None, None
    if not links.link_ok(file.root, file.link):
        return None, None, keyed(MESSAGES, "reference.link_unusable", name=file.name)
    if file.root == links.PROJECT_ROOT:
        base = ctx.folder
        if base is None:
            return None, None, keyed(MESSAGES, "reference.place_unknown", name=file.name)
        outside = links.leading_ups(file.link) > 0
        if outside and link_settings.approval_key(ctx.project_id, file.link) not in ctx.settings.approved:
            return None, None, keyed(MESSAGES, "reference.link_outside", name=file.name)
    else:
        base = ctx.settings.roots.get(file.root)
        if base is None:
            place = ctx.settings.places.get(link_settings.place_key(file.sha256, file.name))
            if place is not None and Path(place).is_absolute():  # located here, for this computer only
                return Path(place), None, None
            return None, None, keyed(MESSAGES, "reference.root_unmapped", name=file.name, root=file.root)
    return links.joined(base, file.link), base, None


class Unreachable(Exception):
    """The folder a link starts from, or the drive of the path, is not there."""


def _reachable(path: Path, base: Path | None) -> bool:
    return (Path(path.anchor) if base is None else base).is_dir()


class NoAnswer(Exception):
    """A file system call did not end in its time. Its thread is left behind: it ends when the drive does."""


def bounded[T](limit_s: float, call: Callable[[], T]) -> T:
    """`call()` on a thread of its own, for at most `limit_s` seconds."""
    done = threading.Event()
    outcome: list[tuple[bool, object]] = []

    def run() -> None:
        try:
            outcome.append((True, call()))
        except BaseException as exc:
            outcome.append((False, exc))
        finally:
            done.set()

    threading.Thread(target=run, name="coypu-reference", daemon=True).start()
    if not done.wait(max(0.0, limit_s)):
        raise NoAnswer
    worked, value = outcome[0]
    if not worked:
        raise value  # type: ignore[misc]
    return value  # type: ignore[return-value]


def _hashed(path: Path) -> tuple[int, int, str]:
    """The size, time and SHA-256 of a file that did not change while it was hashed."""
    before = path.stat()
    digest, size = hash_chunks(file_chunks(path))
    after = path.stat()
    if size != before.st_size or (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
        raise keyed(MESSAGES, "reference.being_written", name=path.name)
    return size, before.st_mtime_ns, digest


class _Hash:
    """The hash of one file that runs, or ended after its limit."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.seen: link_settings.Seen | None = None
        self.failure: BaseException | None = None


_HASHES: dict[Path, _Hash] = {}
_HASHES_GUARD = threading.Lock()


def _run_hash(path: Path, running: _Hash) -> None:
    try:
        running.seen = link_settings.Seen(*_hashed(path))
    except BaseException as exc:
        running.failure = exc
    finally:
        running.done.set()


def bounded_hash(path: Path, limit_s: float, *, fresh: bool = False) -> link_settings.Seen:
    """What `path` holds, within `limit_s` seconds. One hash of a file runs at a time: a look that finds one
    running waits for it, and one that ended after its look gave up answers the next look, unless that asks
    for a `fresh` one. The caller compares its size and time with the file's. Raises `NoAnswer`."""
    with _HASHES_GUARD:
        running = _HASHES.get(path)
        if running is not None and running.done.is_set() and (fresh or running.failure is not None):
            running = None
        if running is None:
            running = _HASHES[path] = _Hash()
            work = threading.Thread(
                target=_run_hash, args=(path, running), name="coypu-reference", daemon=True
            )
            work.start()
    if not running.done.wait(max(0.0, limit_s)):
        raise NoAnswer
    with _HASHES_GUARD:
        if _HASHES.get(path) is running:
            del _HASHES[path]
    if running.failure is not None:
        raise running.failure
    assert running.seen is not None
    return running.seen


class Looker:
    """The looks of one turn: they share the settings, the time that is left and the roots that did not
    answer, and `finish` keeps what they saw. With `whole` every file is read, also one whose size and time
    are those of the last look."""

    def __init__(self, ctx: LinkContext, budget_s: float | None = None, *, whole: bool = False) -> None:
        self.ctx = ctx
        self._whole = whole
        self._ends = None if budget_s is None else time.monotonic() + budget_s
        self._silent: set[str] = set()
        self._seen: dict[Path, link_settings.Seen] = {}

    def _limit(self, limit_s: float) -> float:
        return limit_s if self._ends is None else min(limit_s, self._ends - time.monotonic())

    def look(self, file: StoredFile) -> FileState:
        """The state of one linked file. Its content decides; its size and time only spare the hash."""
        path, base, reason = path_of(self.ctx, file)
        if path is None:
            return FileState(ROOT_UNMAPPED, reason)
        return self.look_at(path, file, base)

    def look_at(self, path: Path, file: StoredFile, base: Path | None = None) -> FileState:
        silent = FileState(UNCHECKED, keyed(MESSAGES, "reference.no_answer", name=file.name))
        if path.anchor in self._silent:
            return silent

        def stat() -> tuple[int, int] | None:
            if base is not None and links.is_redirected(base, file.link or ""):
                return None
            try:
                state = path.stat()
            except (FileNotFoundError, NotADirectoryError):
                if not _reachable(path, base):
                    raise Unreachable from None
                raise
            if not path.is_file():
                raise FileNotFoundError(path.name)
            return state.st_size, state.st_mtime_ns

        try:
            found = bounded(self._limit(STAT_LIMIT_S), stat)
            if found is None:
                return FileState(MISSING, keyed(MESSAGES, "reference.link_redirected", name=file.name))
            size, modified = found
            if size != file.size:
                return FileState(CHANGED, keyed(MESSAGES, "reference.file_changed", name=file.name))
            seen = self._seen.get(path)
            if seen is None and not self._whole:
                seen = self.ctx.settings.seen.get(link_settings.seen_key(path))
            if seen is None or (seen.size, seen.modified) != (size, modified):
                limit = self._limit(HASH_LIMIT_S + size / HASH_BYTES_PER_S)
                seen = bounded_hash(path, limit, fresh=self._whole)
                if (seen.size, seen.modified) != (
                    size,
                    modified,
                ):  # of an older look, or it has changed since
                    seen = bounded_hash(path, limit, fresh=True)
                size, modified = seen.size, seen.modified
                self._seen[path] = seen
        except NoAnswer:
            self._silent.add(path.anchor)
            return silent
        except MessageError as exc:
            return FileState(UNCHECKED, exc)
        except Unreachable:
            return FileState(UNCHECKED, keyed(MESSAGES, "reference.root_unreachable", name=file.name))
        except (FileNotFoundError, NotADirectoryError):
            return FileState(MISSING, keyed(MESSAGES, "reference.file_missing", name=file.name))
        except OSError as exc:
            text = exc.strerror or type(exc).__name__
            return FileState(UNCHECKED, keyed(MESSAGES, "reference.unreadable", name=file.name, reason=text))
        if seen.sha256 != file.sha256:
            return FileState(CHANGED, keyed(MESSAGES, "reference.file_changed", name=file.name))
        return FileState(OK, path=path, modified=modified, size=size)

    def look_all(self, format_id: str, files: Iterable[StoredFile]) -> dict[FileKey, FileState]:
        """The states of one source's files. A file that has appeared beside an input and changes how it is
        read (a world file, a mask) makes that input `changed`, though its own bytes are the same."""
        rows = tuple(files)
        states = {file_key(row): self.look(row) for row in rows}
        if any(state.state != OK for state in states.values()):
            return states
        for index, row in enumerate(rows):
            if row.companion_of is not None:
                continue
            path = states[file_key(row)].path
            members = [row, *(other for other in rows if other.companion_of == index)]
            held = {states[file_key(member)].path.name.lower() for member in members}
            try:
                beside = bounded(self._limit(STAT_LIMIT_S), lambda p=path: companions_for(format_id, p))
            except NoAnswer:
                states[file_key(row)] = FileState(
                    UNCHECKED, keyed(MESSAGES, "reference.no_answer", name=row.name)
                )
                continue
            except Exception:  # a reader that is not installed says so when the source is read
                continue
            added = next((p.name for p in beside if p.name.lower() not in held), None)
            if added is not None:
                states[file_key(row)] = FileState(
                    CHANGED, keyed(MESSAGES, "reference.file_beside", name=row.name, beside=added)
                )
        return states

    def finish(self) -> None:
        link_settings.remember(self._seen)


def worst(states: Iterable[FileState]) -> FileState:
    """The state of a source whose files have `states`."""
    return max(states, key=lambda state: SEVERITY.index(state.state), default=FileState(OK))


def with_paths(
    files: Iterable[StoredFile], states: Mapping[FileKey, FileState]
) -> tuple[StoredFile, ...] | None:
    """The files with their paths and guards, for a read in place, or None unless every one is `ok`."""
    placed: list[StoredFile] = []
    for file in files:
        state = states.get(file_key(file), UNCHECKED_STATE)
        if state.state != OK or state.path is None:
            return None
        placed.append(replace(file, path=state.path, modified=state.modified))
    return tuple(placed)


def bare(files: Iterable[StoredFile]) -> tuple[StoredFile, ...]:
    """The files as a session and a project keep them: a linked file's path is found again when it is
    needed, so no folder of the user's stays in memory's rows."""
    return tuple(replace(f, path=None, modified=None) if f.linked else f for f in files)


def with_cached_products(stored: StoredSource) -> StoredSource:
    """`stored` with the products its reading names that only this computer's cache holds."""
    reading = stored.reading
    if reading is None:
        return stored
    absent = [product for product in reading.product_ids() if product not in reading.products]
    if not absent:
        return stored
    found = readings.get(absent)
    return replace(stored, reading=StoredReading(reading.text, {**reading.products, **found}))


@dataclass(frozen=True)
class Placed:
    """Links a command makes: the rows, and what this computer's settings must learn for them."""

    files: tuple[StoredFile, ...]
    places: Mapping[str, str]
    approved: tuple[str, ...]
    seen: Mapping[Path, link_settings.Seen]


def place(ctx: LinkContext, files: Iterable[StoredFile], *, look: bool = True) -> Placed:
    """Gives each file, which has its path, its link (`links.link_for`). With `look` a path that leads through
    a symbolic link is linked where it leads; a save, which waits for no drive, does not look."""
    rows: list[StoredFile] = []
    places: dict[str, str] = {}
    approved: list[str] = []
    seen: dict[Path, link_settings.Seen] = {}
    for file in files:
        assert file.path is not None
        path = links.without_redirects(file.path) if look else links.absolute(file.path)
        root, link = links.link_for(path, ctx.folder, ctx.settings.roots)
        if root is None or link is None:
            places[link_settings.place_key(file.sha256, file.name)] = str(path)
        elif links.leading_ups(link):
            approved.append(link_settings.approval_key(ctx.project_id, link))
        if file.modified is not None:
            seen[path] = link_settings.Seen(file.size, file.modified, file.sha256)
        rows.append(replace(file, linked=True, root=root, link=link, path=None, modified=None, body=None))
    return Placed(tuple(rows), places, tuple(approved), seen)


def keep(placed: Placed) -> None:
    """Writes to this computer's settings what `place` found. Raises `OSError` when a place that only the
    settings know cannot be kept, since the file would then be lost to the project."""

    def change(settings: link_settings.LinkSettings) -> None:
        settings.places.update(placed.places)
        settings.approved.update(dict.fromkeys(placed.approved))
        for path, seen in placed.seen.items():
            settings.seen[link_settings.seen_key(path)] = seen

    if not (placed.places or placed.approved or placed.seen):
        return
    try:
        link_settings.update(change)
    except OSError:
        if placed.places or placed.approved:
            raise


def find_in_folder(
    folder: Path, wanted: Iterable[StoredFile], checked: Callable[[], None], limit: int = 100_000
) -> dict[str, Path]:
    """The files of `folder` and its folders with the content of `wanted`, by SHA-256: one of the size is
    hashed, first those of the recorded name. Links and junctions are not followed."""
    left: dict[int, set[str]] = {}
    names = set()
    for file in wanted:
        left.setdefault(file.size, set()).add(file.sha256)
        names.add(file.name.lower())
    candidates: list[tuple[bool, Path]] = []
    seen = 0
    for parent, folders, files in folder.walk(follow_symlinks=False):
        checked()
        folders[:] = sorted(f for f in folders if not (parent / f).is_junction())
        for name in sorted(files):
            seen += 1
            if seen > limit:
                raise keyed(MESSAGES, "reference.folder_too_large", limit=limit)
            path = parent / name
            try:
                if not path.is_symlink() and path.stat().st_size in left:
                    candidates.append((name.lower() not in names, path))
            except OSError:
                continue
    found: dict[str, Path] = {}
    for _other_name, path in sorted(candidates, key=lambda item: item[0]):
        checked()
        try:
            size = path.stat().st_size
            if not left.get(size):
                continue
            digest, _size = hash_chunks(file_chunks(path))
        except OSError:
            continue
        if digest in left[size]:
            left[size].discard(digest)
            found[digest] = path
    return found
