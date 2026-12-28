"""The per-project working store of imported files (T-145, A2 decisions 1, 2, 4 and 5, and review decisions).

A project that imports a file keeps a copy of it, and of the companion files its reader reads beside it, in a
store folder under the cache root, beside the providers' folder:

    <cache root>/projects/<store id>/files/<group>/data<ext>
    <cache root>/projects/<store id>/read/<uuid>/<index>/<name>

The store id is a random id the backend generates, so two backends that open one project never share a store.
The group is the SHA-256 over each member's hash and its stored extension, in order.
A file imported twice is stored once, while the same bytes under two extensions are two groups.
Inside a group the input and its companions share the stem `data`.
So GDAL finds the world file and the overview beside the image they belong to.
The `read` folder holds the links or copies a reader reads from, under the names the source records.

No name read from a project file is ever part of a path.
Copies are streamed in chunks, never read whole.
A store holds a `marker` file that the backend touches when it works on the store.
A store whose marker is more than seven days old is deleted at start-up.
A store that a running program still holds open cannot be deleted on Windows, and it is then left for a later
clean-up.
A folder that is no longer used is first renamed to a `.trash-<uuid>` name on the calling thread, so no later
step can reuse it, and only then deleted on a worker thread that nothing waits for.
A store that cannot be renamed gets a `closed` marker, and start-up deletes it whatever its age.
Deletions never raise.
"""

from __future__ import annotations

import errno
import hashlib
import os
import queue
import re
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import uuid4

from coypu_document import locations
from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import keyed

STORE_FOLDER = "projects"
FILES_FOLDER = "files"
READ_FOLDER = "read"
MARKER = "marker"
LOCK_FILE = "lock"
CLOSED_MARKER = "closed"
NOTE_FILE = "session.json"  # the app's note about the project in the store (T-326, recovery.py)
TRASH_PREFIX = ".trash-"
LONG_PATH_LIMIT = (
    259  # Windows: the longest path a program may use, without the terminator (re-review item 4)
)
DATA_STEM = "data"
STALE_AFTER_S = 7 * 24 * 60 * 60
WORK_KEPT_S = 30 * 24 * 60 * 60  # unsaved work that could not be moved waits as long as a copy is kept
FRESH_AFTER_S = 60  # a younger store may not be locked yet, so no clean-up touches it (fourth review, V3)
KEEP_FRESH_EVERY_S = 60 * 60
CHUNK = 1 << 20
RENAME_RETRY_DELAYS_S: tuple[float, ...] = (0.25, 0.25, 0.5)
"""Waits before each retry of a rename that another program holds: about one second in all."""
MAX_FILES_PER_SOURCE = 1000  # counts the companion files too (A2 decision 1)
MAX_SOURCE_BYTES = 4 << 30  # the embedded bytes of one source (review decision 3)
MAX_EMBEDDED_BYTES = 1_000_000_000  # SQLite's default limit on one blob (review decision 3)
COMPANION_SUFFIXES: dict[str, frozenset[str]] = {
    ".jpg": frozenset(
        {".jgw", ".jpgw", ".wld", ".tab", ".aux", ".jpg.aux", ".jpg.aux.xml", ".jpg.ovr", ".jpg.msk"}
    ),
    ".jpeg": frozenset(
        {
            ".jgw",
            ".jpgw",
            ".wld",
            ".jpegw",
            ".tab",
            ".aux",
            ".jpeg.aux",
            ".jpeg.aux.xml",
            ".jpeg.ovr",
            ".jpeg.msk",
        }
    ),
    ".png": frozenset(
        {".pgw", ".pngw", ".wld", ".tab", ".aux", ".png.aux", ".png.aux.xml", ".png.ovr", ".png.msk"}
    ),
    ".tif": frozenset(
        {".tfw", ".tifw", ".wld", ".tab", ".aux", ".tif.aux", ".tif.aux.xml", ".tif.ovr", ".tif.msk"}
    ),
    ".tiff": frozenset(
        {".tfw", ".tiffw", ".wld", ".tab", ".aux", ".tiff.aux", ".tiff.aux.xml", ".tiff.ovr", ".tiff.msk"}
    ),
    ".shp": frozenset({".dbf", ".shx", ".prj", ".cpg"}),
}
"""The files a reader may read beside an input, by the input's extension (review decisions 6 and 8).

The world files, `<name>.aux.xml`, `<name>.ovr` and `<name>.msk` are the ones GDAL reads for these formats.
GDAL writes a GeoTIFF's or a PNG's mask as `<name>.msk`, the input's whole name with `.msk` added (re-review
item 1), and the mask changes `read(masked=True)`.
A JPEG's mask wrote no sibling file in the probe, so its entries only admit one that is present.
A Shapefile's `.dbf`, `.shx`, `.prj` and `.cpg` are the companions its format reads beside the `.shp`
(T-150 B)."""
NAMED_COMPANIONS: dict[str, frozenset[str]] = {
    ".obj": frozenset({".mtl", ".jpg", ".jpeg", ".png", ".txt", ".xyz", ".xml"}),
    ".glb": frozenset({".txt", ".xyz", ".xml"}),
}
"""The files a photogrammetric mesh names or needs beside it, by the mesh's extension (T-319): its materials,
its pictures and the file with its offset. They have names of their own, so each is stored under a digest of
its name (`member_suffix`), and read under the name itself in a folder of its own, as every input is."""
ALLOWED_SUFFIXES = frozenset(
    {
        ".las",
        ".laz",
        ".tif",
        ".tiff",
        ".xml",
        ".gml",
        ".zip",
        ".landxml",
        ".wmts",
        ".wms",  # T-259: the WMS overlay's descriptor
        ".parcels",  # T-259: the INSPIRE cadastral parcels a fetch keeps
        *(".xyz", ".txt", ".pts", ".asc", ".csv"),  # T-314: point clouds as text
        *(".obj", ".glb"),  # T-319: photogrammetric meshes
        ".json",
        ".geojson",
        ".gpkg",
        ".shp",
        ".dxf",
        ".ifc",
        ".osm",
        ".png",
        ".jpg",
        ".jpeg",
        ".prj",
        *(suffix for suffixes in COMPANION_SUFFIXES.values() for suffix in suffixes),
    }
)
_IN_USE: set[Path] = set()  # the stores this process has created and not yet discarded
_PLAIN_SUFFIX = re.compile(r"\.[a-z0-9]{1,10}")  # what an input may end in: no separator, no traversal
_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
)  # Windows device names, which name a device with or without an extension
_KEEPER: list[threading.Thread] = []
_STOP_KEEPER = threading.Event()  # set to end the keeper's loop
_WORK: queue.Queue[tuple[Callable[..., None], tuple[object, ...]]] = queue.Queue()  # the deletions, in order
_WORKER: list[threading.Thread] = []  # the one deletion worker
_WORKER_START = threading.Lock()
FREE, HELD, UNAVAILABLE = "free", "held", "unavailable"  # the outcomes of `take_lock`


@dataclass(frozen=True)
class StoredFile:
    """One file of a source: an input file, or a companion read beside one.

    `companion_of` is the ordinal of the input it sits beside.
    `path` is the working copy.
    It is None for a file read from a project file, until it is extracted into a store.
    `body` is the SHA-256 of the bytes the project keeps when they are not `sha256`: a snapshot body read back
    as it was stored, whose bytes no longer match its recorded digest (T-166 B2). None when they match.

    A `linked` file (T-312, ADR 0032) has no bytes in the project: `root` and `link` say where to look for
    it (`links.py`), and `path` is the user's own file, or None while its place is not known here. It is
    never written to, moved or deleted."""

    name: str  # the file's own name, never a folder
    sha256: str
    size: int
    companion_of: int | None = None
    path: Path | None = None
    body: str | None = None
    linked: bool = False
    root: str | None = None  # "project", a root's name, or None: only a computer's settings know the place
    link: str | None = None  # relative to the root, "/" between its parts
    # a linked file's modification time (ns) when its content was last checked, for the guard of a read
    modified: int | None = field(default=None, compare=False)

    @property
    def body_key(self) -> str:
        """The key of the file's bytes in the project's `file_body` table: the SHA-256 of those bytes."""
        return self.sha256 if self.body is None else self.body


@dataclass(frozen=True)
class StagedImport:
    """What a reader reads: the working copies of the inputs, and the rows the source records.

    `created` lists the group folders this staging made, which a failed import removes.
    A group that was already there is kept.
    `guards` are the linked files read in place, each with its size and modification time when its content
    was checked: a read during which one of them changed is refused (T-312)."""

    read_paths: tuple[Path, ...]
    names: tuple[str, ...]
    digests: tuple[str, ...]
    files: tuple[StoredFile, ...]
    created: tuple[Path, ...] = ()
    guards: tuple[tuple[Path, int, int], ...] = ()

    def check_guards(self) -> None:
        for path, size, modified in self.guards:
            try:
                now = path.stat()
            except OSError:
                now = None
            if now is None or (now.st_size, now.st_mtime_ns) != (size, modified):
                raise keyed(MESSAGES, "reference.changed_while_read", name=path.name)

    def discard_created(self) -> None:
        for group in self.created:
            drop_folder(group)


def stores_root() -> Path:
    """The folder that holds the working stores.

    It is `projects`, beside the providers' folder in the cache root."""
    return locations.providers_cache_root().parent / STORE_FOLDER


def base_name(path: str) -> str:
    """A file's own name, whichever separator the path was written with."""
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _suffix_of(name: str) -> str:
    return name[name.rfind(".") :].lower() if "." in name else ""


def _stem_and_extension(name: str) -> tuple[str, str]:
    dot = name.rfind(".")
    return (name[:dot], name[dot:].lower()) if dot > 0 else (name, "")


def member_suffix(
    input_name: str, name: str, *, is_input: bool, reader_suffixes: Iterable[str] = ()
) -> str | None:
    """The stored extension of a file of an input's group, or None when the project cannot hold that file.

    An input's extension must be on `ALLOWED_SUFFIXES`, or among the suffixes its reader declares.
    It is review decision 4.
    A companion's stored extension is what follows its input's stem.
    It must come from `COMPANION_SUFFIXES` for the input's extension (review decision 6).
    The comparison ignores case.
    A mesh's companion has a name of its own (`NAMED_COMPANIONS`): its stored extension holds the name's
    digest, so no name read from a project file is part of a path."""
    if is_input:
        suffix = _suffix_of(name)
        declared = {s.lower() for s in reader_suffixes}
        accepted = suffix in ALLOWED_SUFFIXES or suffix in declared
        return suffix if accepted and _PLAIN_SUFFIX.fullmatch(suffix) else None
    stem, input_extension = _stem_and_extension(input_name)
    if input_extension in NAMED_COMPANIONS:
        suffix = _suffix_of(name)
        if suffix not in NAMED_COMPANIONS[input_extension]:
            return None
        return f".{hashlib.sha256(name.lower().encode('utf-8')).hexdigest()[:16]}{suffix}"
    if not name.lower().startswith(stem.lower()):
        return None  # a companion's stem matches its input's in any case (re-review item 5)
    suffix = name[len(stem) :].lower()
    return suffix if suffix in COMPANION_SUFFIXES.get(input_extension, frozenset()) else None


def _same_folder(first: Path, second: Path) -> bool:
    """True when two paths name the same folder, ignoring case on Windows."""
    return os.path.normcase(os.path.abspath(first.parent)) == os.path.normcase(os.path.abspath(second.parent))


def clashing(suffixes: Sequence[str]) -> bool:
    """True when two of a group's files would share a stored name, ignoring case (review decision 6)."""
    lowered = [suffix.lower() for suffix in suffixes]
    return len(set(lowered)) != len(lowered)


def group_key(members: Sequence[tuple[str, str]]) -> str:
    """The folder of a group: the SHA-256 over each member's hash and its stored extension, in order.

    The same bytes stored as `.tif` and as `.tiff` are two groups.
    So are a companion stored as `.jgw` and as `.wld` (review decision 2)."""
    return hashlib.sha256(
        "".join(f"{digest}{suffix}" for digest, suffix in members).encode("ascii")
    ).hexdigest()


def file_chunks(path: Path) -> Iterator[bytes]:
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            yield chunk


def hash_chunks(chunks: Iterable[bytes]) -> tuple[str, int]:
    """The SHA-256 and the size of `chunks`."""
    digest = hashlib.sha256()
    size = 0
    for chunk in chunks:
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def write_hashed(chunks: Iterable[bytes], target: Path) -> tuple[str, int]:
    """Write `chunks` to the new file `target`, and return its SHA-256 and its size."""
    digest = hashlib.sha256()
    size = 0
    with target.open("xb") as sink:
        for chunk in chunks:
            digest.update(chunk)
            size += len(chunk)
            sink.write(chunk)
    return digest.hexdigest(), size


def _has_size(path: Path, size: int) -> bool:
    """True when `path` is a file of exactly `size` bytes."""
    try:
        return path.is_file() and path.stat().st_size == size
    except OSError:
        return False


def _remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def drop_folder(path: Path) -> None:
    """Delete a folder and what is in it. Never raises: a file still held open is left for `remove_stale`."""
    try:
        _remove_tree(path)
    except OSError:
        pass


def _worker() -> None:
    while True:
        function, args = _WORK.get()
        try:
            function(*args)
        except Exception:  # a deletion never raises, and the worker keeps going
            pass
        finally:
            _WORK.task_done()


def _start_worker() -> None:
    thread = threading.Thread(target=_worker, name="coypub-store", daemon=True)
    thread.start()
    _WORKER.append(thread)


def run_in_background(function: Callable[..., None], *args: object) -> None:
    """Queue `function` for the one deletion worker, which nothing waits for (re-review item 4).

    Never raises: a worker that cannot start runs nothing, and the folder it would have removed is left for
    `remove_stale`."""
    try:
        with _WORKER_START:
            if not _WORKER or not _WORKER[0].is_alive():
                _WORKER.clear()
                _start_worker()
        _WORK.put((function, args))
    except RuntimeError:
        pass


def drain_deletions(timeout_s: float) -> bool:
    """Wait at most `timeout_s` seconds for the queued deletions. True when none is left."""
    waiter = threading.Thread(target=_WORK.join, name="coypub-store-drain", daemon=True)
    waiter.start()
    waiter.join(timeout_s)
    return not waiter.is_alive()


def _lock_one_byte(fd: int) -> None:
    """Take an exclusive lock on byte 0 of `fd` without waiting.

    Raises `BlockingIOError` when another holder has the lock. Windows uses `msvcrt.locking`, elsewhere
    `fcntl.flock` (re-review item 3)."""
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EDEADLOCK):
                raise BlockingIOError(exc.errno, "held by another process") from exc
            raise
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_one_byte(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


def take_lock(root: Path) -> tuple[str, int | None]:
    """Try the lock of the store at `root` without waiting. Returns the outcome and the descriptor to release.

    `FREE` means no live backend holds the store, and this call holds it now. `HELD` means another process
    does. `UNAVAILABLE` means the lock could not be tried, for example on a file system without locks, so the
    marker decides instead (re-review item 3)."""
    try:
        fd = os.open(root / LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return UNAVAILABLE, None
    try:
        _lock_one_byte(fd)
    except BlockingIOError:
        os.close(fd)
        return HELD, None
    except OSError:
        os.close(fd)
        return UNAVAILABLE, None
    return FREE, fd


def release_lock(fd: int) -> None:
    """Release a lock `take_lock` returned, and close its descriptor. Never raises."""
    try:
        _unlock_one_byte(fd)
    except OSError:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def _trash(path: Path, into: Path) -> bool:
    """Rename `path` to a new `.trash-<uuid>` folder in `into` on this thread, then delete it in the
    background.

    The rename takes the old name away at once, so nothing that follows can reuse or read the folder.
    Returns False, and deletes nothing, when the rename fails: a folder another program holds stays for
    `remove_stale`. Never raises."""
    target = into / f"{TRASH_PREFIX}{uuid4().hex}"
    try:
        os.rename(path, target)
    except OSError:
        return False
    run_in_background(drop_folder, target)
    return True


def unsafe_reason(name: str) -> str | None:
    """Why `name` cannot be held in a project file, as the words that follow "cannot be held ... : ", or None.

    A name is refused when it is hidden, names a Windows device with or without an extension, ends in a dot or
    a space, or is not one printable component without a separator or a drive (re-review item 5)."""
    if name.startswith("."):
        return "a hidden name"
    if name.split(".", 1)[0].upper() in _DEVICE_NAMES:
        return "a device name"
    if name.endswith((".", " ")):
        return "a name ending in a dot or a space"
    if not (0 < len(name) <= 255 and name.isprintable()) or any(c in name for c in '/\\:*?"<>|'):
        return "a name a file cannot have"
    return None


def safe_name(name: str) -> bool:
    """A stored file name that may name a file in a temporary folder (see `unsafe_reason`)."""
    return unsafe_reason(name) is None


def refuse_unsafe_name(name: str) -> None:
    """Raise the refusal of an import whose file name cannot be held, naming the file and the reason."""
    reason = unsafe_reason(name)
    if reason is not None:
        raise ValueError(f"'{name}' cannot be held in a project file: {reason}")


def quoted(value: str) -> str:
    """A value read from a project file, as a message shows it: printable characters only, at most 80 of them.

    Re-review item 5."""
    return "".join(character for character in value if character.isprintable())[:80]


def oversize(source_name: str, files: Sequence[StoredFile]) -> str | None:
    """The first limit the files of a source pass, as the sentence that names it, or None.

    A saved file holds at most `MAX_FILES_PER_SOURCE` files of a source and `MAX_SOURCE_BYTES` in all.
    No file may be over `MAX_EMBEDDED_BYTES` (review decision 3).
    The sentence reads "'<name>' is larger than a project file can hold (<limit>)".
    A linked file's bytes are not in the project, so only its row counts (T-312)."""
    embedded = [file for file in files if not file.linked]
    for file in embedded:
        if file.size > MAX_EMBEDDED_BYTES:
            limit = f"{MAX_EMBEDDED_BYTES / 1e9:g} GB per file"
            return f"'{file.name}' is larger than a project file can hold ({limit})"
    if len(files) > MAX_FILES_PER_SOURCE:
        return f"'{source_name}' is larger than a project file can hold ({MAX_FILES_PER_SOURCE} files)"
    if sum(file.size for file in embedded) > MAX_SOURCE_BYTES:
        return f"'{source_name}' is larger than a project file can hold ({MAX_SOURCE_BYTES / 2**30:g} GiB)"
    return None


def _link_or_copy(source: Path, target: Path) -> None:
    """A hard link where the system allows one, else an exclusive copy.

    An existing target is never replaced, so a `FileExistsError` is raised as it is (review decision 7)."""
    try:
        os.link(source, target)
    except FileExistsError:
        raise
    except OSError:
        with source.open("rb") as reader, target.open("xb") as sink:
            shutil.copyfileobj(reader, sink, CHUNK)


def _readable_in_place(members: Sequence[StoredFile]) -> bool:
    """Whether a linked input and its companions lie in one folder under their recorded names, so a reader
    keys its objects by the recorded name and finds the companions without an alias (T-312)."""
    folders = {member.path.parent for member in members if member.path is not None}
    return len(folders) == 1 and all(
        member.linked and member.path is not None and member.path.name == member.name for member in members
    )


@contextmanager
def aliased_inputs(staged: StagedImport | None, store: ProjectStore) -> Iterator[list[Path] | None]:
    """The working copies of a staged import, each in a folder of its own under the store's `read` folder.

    Each copy carries the name the file was imported with, and its companions sit beside it under theirs, so a
    reader keys each object by the recorded name.
    Links are made where the system allows, copies otherwise.
    A linked input that has its recorded name, with its companions beside it, is read in place (T-312).
    The folder is deleted when the read ends, and a linked file that changed during the read refuses it.
    Yields None for an import without a store."""
    if staged is None:
        yield None
        return
    root = store.read_root()
    try:
        inputs = [row for row in staged.files if row.companion_of is None]
        aliases: list[Path] = []
        for index, input_row in enumerate(inputs):
            members = [input_row, *(row for row in staged.files if row.companion_of == index)]
            if _readable_in_place(members):
                for member in members:
                    store.record(member.path, member.name)
                aliases.append(input_row.path)
                continue
            folder = root / str(index)
            folder.mkdir()
            for member in members:
                if member.path is None or not safe_name(member.name):
                    raise ValueError("a stored file has no working copy or an unusable name")
                target = folder / member.name
                if sys.platform == "win32" and len(str(target)) > LONG_PATH_LIMIT:
                    raise ValueError(f"'{member.name}' has too long a name for the project's working store")
                try:
                    _link_or_copy(member.path, target)
                except FileExistsError:
                    raise
                except OSError as exc:
                    raise OSError(f"'{member.name}' cannot be read from the project's working store") from exc
                store.record(target, member.name)
            aliases.append(folder / input_row.name)
        yield aliases
        staged.check_guards()
    finally:
        drop_folder(root)


def staged_from_files(files: Sequence[StoredFile]) -> StagedImport:
    """The staging of a source whose working copies are already in a store, for a re-read on open."""
    inputs = [f for f in files if f.companion_of is None]
    paths = tuple(f.path for f in inputs if f.path is not None)
    if len(paths) != len(inputs):
        raise ValueError("a stored file has no working copy")
    return StagedImport(
        read_paths=paths,
        names=tuple(f.name for f in inputs),
        digests=tuple(f.sha256 for f in inputs),
        files=tuple(files),
        guards=tuple(
            (f.path, f.size, f.modified)
            for f in files
            if f.linked and f.path is not None and f.modified is not None
        ),
    )


def _rename(source: Path, target: Path) -> None:
    """Rename a staging folder to its group, retrying while another program holds it (review decision 12)."""
    delays = list(RENAME_RETRY_DELAYS_S)
    while True:
        try:
            os.rename(source, target)
            return
        except PermissionError:
            if not delays:
                raise OSError(
                    "could not copy into the project's working store: the folder is in use by another program"
                ) from None
            time.sleep(delays.pop(0))


def _spellings(path: str) -> set[str]:
    """The forms a path can take in a message: as given, resolved, with doubled backslashes, and with forward
    slashes (review decision 4, re-review item 4)."""
    forms = {path}
    try:
        forms.add(str(Path(path).resolve()))
    except (OSError, RuntimeError):
        pass
    spellings: set[str] = set()
    for form in forms:
        spellings.update((form, form.replace("\\", "\\\\"), form.replace("\\", "/")))
    return {spelling for spelling in spellings if spelling}


def _plans(
    sources: Sequence[Path], companions: Callable[[Path], Sequence[Path]], reader_suffixes: Iterable[str]
) -> list[list[tuple[Path, str, str, bool]]]:
    """The files of an import, input by input: each input first, then its companions, with their names,
    their stored extensions and whether each is the input. A file a project cannot hold is refused by name."""
    declared = tuple(reader_suffixes)
    plans: list[list[tuple[Path, str, str, bool]]] = []
    for source in sources:
        name = base_name(str(source))
        refuse_unsafe_name(name)
        suffix = member_suffix(name, name, is_input=True, reader_suffixes=declared)
        if suffix is None:
            raise ValueError(f"'{name}' is a type of file the project cannot hold, so it cannot be imported")
        members = [(source, name, suffix, True)]
        for companion in companions(source):
            companion_name = base_name(str(companion))
            refuse_unsafe_name(companion_name)
            companion_suffix = member_suffix(name, companion_name, is_input=False)
            if companion_suffix is None or not _same_folder(companion, source):
                raise ValueError(
                    f"'{companion_name}' beside '{name}' changes how it is read, "
                    "and a project file cannot hold it"
                )
            members.append((companion, companion_name, companion_suffix, False))
        if clashing([member[2] for member in members]):
            raise ValueError(f"two files beside '{name}' have the same type, so they cannot be imported")
        plans.append(members)
    return plans


@dataclass(eq=False)
class ProjectStore:
    """One project's working store.

    `names` maps each working copy's path to the name its file was imported with.
    A reason given on open can then name the file rather than its copy (review decision 9).
    `pending` counts the imports of the project that run now: a group is pruned only when none does."""

    root: Path
    names: dict[str, str] = field(default_factory=dict, repr=False)
    pending: int = 0
    lock_fd: int | None = field(default=None, repr=False)  # held while this process owns the store

    @property
    def files(self) -> Path:
        return self.root / FILES_FOLDER

    @classmethod
    def create(cls) -> ProjectStore:
        """A new, empty store under a random id, marked as in use and locked by this process."""
        root = stores_root() / uuid4().hex
        (root / FILES_FOLDER).mkdir(parents=True)
        _state, fd = take_lock(root)
        _IN_USE.add(root)
        store = cls(root, lock_fd=fd)
        store.touch()
        return store

    def touch(self) -> None:
        """Touch the marker. A store folder that is gone is not recreated (re-review item 4)."""
        try:
            (self.root / MARKER).touch()
        except OSError:
            pass

    def discard(self) -> None:
        """Take the store out of use: release its lock, rename it to a `.trash-<uuid>` folder beside it,
        and delete
        that on the deletion worker.

        The lock is released first, so the rename is not blocked by this process (re-review item 3).
        A store that cannot be renamed, because a program holds a file open, gets a `closed` marker, and
        `remove_stale` or the hourly sweep deletes it once it can (re-review item 2).
        Nothing waits for the deletion, and this never raises."""
        _IN_USE.discard(self.root)
        self._release_lock()
        if not _trash(self.root, self.root.parent):
            self._mark_closed()

    def leave(self) -> None:
        """Let go of the store and leave it where it is: its unsaved work could not be moved to the recovery
        folder now, and the next start tries again (T-326)."""
        _IN_USE.discard(self.root)
        self._release_lock()

    def _release_lock(self) -> None:
        if self.lock_fd is not None:
            release_lock(self.lock_fd)
            self.lock_fd = None

    def _mark_closed(self) -> None:
        try:
            (self.root / CLOSED_MARKER).touch()
        except OSError:
            pass

    def read_root(self) -> Path:
        """A new folder under the store's `read` folder, on the store's volume.

        The reader reads its copies from there."""
        folder = self.root / READ_FOLDER / uuid4().hex
        folder.mkdir(parents=True)
        return folder

    def record(self, path: Path, name: str) -> None:
        self.names[str(path)] = name

    def scrub(self, text: str) -> str:
        """`text` with each working copy's path replaced by its file's name, and the store's folder by a
        phrase.

        Every spelling of a path is replaced: as written, with doubled backslashes (the form `OSError.__str__`
        gives), with forward slashes, in any letter case, and as its resolved form.
        The longest spelling goes first, so a file's path is replaced before the store's folder.

        A reason given on open never names a folder on the user's machine (review decisions 9 and 4)."""
        replacements: dict[str, str] = {}
        for path, name in list(self.names.items()):  # a copy: the names may change while a reason is built
            for spelling in _spellings(path):
                replacements.setdefault(spelling, name)
        for spelling in _spellings(str(self.root)):
            replacements.setdefault(spelling, "the project's working store")
        for spelling in sorted(replacements, key=len, reverse=True):
            replacement = replacements[spelling]
            text = re.sub(
                re.escape(spelling), lambda _match, value=replacement: value, text, flags=re.IGNORECASE
            )
        return text

    def new_staging(self) -> Path:
        folder = self.files / f".staging-{uuid4().hex}"
        folder.mkdir(parents=True)
        return folder

    def commit(self, staging: Path, members: Sequence[tuple[str, str, int]]) -> tuple[Path, bool]:
        """Move a staging folder with one group's files to `files/<group>`, and return that folder.

        `members` are each file's SHA-256, stored extension and size.
        It also returns whether this call made the group.
        A group in which every file is there at its size holds the same bytes, so the staging copy is dropped.
        A group with a file missing or the wrong size is an incomplete copy, so it is replaced (re-review
        item 2, after review decision 2).
        An old group is taken out of the way by a rename, as `prune` does, so its deletion cannot reach the
        new one."""
        target = self.files / group_key([(digest, suffix) for digest, suffix, _size in members])
        if target.is_dir() and all(
            _has_size(target / f"{DATA_STEM}{suffix}", size) for _digest, suffix, size in members
        ):
            drop_folder(staging)
            return target, False
        if target.exists():
            _trash(target, self.root)
        try:
            _rename(staging, target)
        except BaseException:
            drop_folder(staging)
            raise
        return target, True

    def stage_in_place(
        self,
        sources: Sequence[Path],
        companions: Callable[[Path], Sequence[Path]],
        reader_suffixes: Iterable[str] = (),
    ) -> StagedImport:
        """The staging of inputs that stay where they are (T-312): the checks of `stage` and the hashes, with
        no copy. Each file is guarded by its size and time from before its hash, so a read that ends with
        another file refuses the import."""
        self.touch()
        inputs: list[StoredFile] = []
        beside: list[StoredFile] = []
        for index, members in enumerate(_plans(sources, companions, reader_suffixes)):
            for path, name, _suffix, is_input in members:
                self.record(path, name)
                state = path.stat()
                digest, size = hash_chunks(file_chunks(path))
                if size != state.st_size:
                    raise keyed(MESSAGES, "reference.changed_while_read", name=name)
                row = StoredFile(
                    name,
                    digest,
                    size,
                    None if is_input else index,
                    path,
                    linked=True,
                    modified=state.st_mtime_ns,
                )
                (inputs if is_input else beside).append(row)
        return staged_from_files([*inputs, *beside])

    def stage(
        self,
        sources: Sequence[Path],
        companions: Callable[[Path], Sequence[Path]],
        reader_suffixes: Iterable[str] = (),
    ) -> StagedImport:
        """Copy each input and its companions into the store, hashing as they are copied.

        This runs before any reader does, so the bytes a reader reads are the bytes stored.
        A failed copy removes the groups this call made and raises `OSError`, naming the file."""
        self.touch()
        plans = _plans(sources, companions, reader_suffixes)
        created: list[Path] = []
        try:
            groups = [self._stage_group(members, created) for members in plans]
        except BaseException:
            for group in created:
                drop_folder(group)
            raise
        inputs: list[StoredFile] = []
        companion_rows: list[StoredFile] = []
        for index, (_group, rows) in enumerate(groups):
            inputs.append(rows[0])
            companion_rows.extend(StoredFile(f.name, f.sha256, f.size, index, f.path) for f in rows[1:])
        return StagedImport(
            read_paths=tuple(row.path for row in inputs if row.path is not None),
            names=tuple(row.name for row in inputs),
            digests=tuple(row.sha256 for row in inputs),
            files=tuple([*inputs, *companion_rows]),
            created=tuple(created),
        )

    def embed(self, files: Sequence[StoredFile], reader_suffixes: Iterable[str] = ()) -> StagedImport:
        """Copies linked files, each at its `path`, into the store under their recorded names (T-312): the
        same rows as embedded files. A file whose bytes are not the recorded ones is refused."""
        self.touch()
        declared = tuple(reader_suffixes)
        placed: list[StoredFile | None] = [None] * len(files)
        created: list[Path] = []
        try:
            for index, input_row in enumerate(files):
                if input_row.companion_of is not None:
                    continue
                at = [index, *(i for i, row in enumerate(files) if row.companion_of == index)]
                members = []
                for i in at:
                    path, name = files[i].path, files[i].name
                    suffix = member_suffix(
                        input_row.name, name, is_input=i == index, reader_suffixes=declared
                    )
                    if path is None or suffix is None:
                        raise keyed(MESSAGES, "reference.cannot_hold", name=name)
                    members.append((path, name, suffix, i == index))
                _group, rows = self._stage_group(members, created)
                for i, row in zip(at, rows, strict=True):
                    if row.sha256 != files[i].sha256:
                        raise keyed(MESSAGES, "reference.changed_while_read", name=row.name)
                    placed[i] = replace(row, companion_of=files[i].companion_of)
        except BaseException:
            for group in created:
                drop_folder(group)
            raise
        return replace(staged_from_files([row for row in placed if row is not None]), created=tuple(created))

    def _stage_group(
        self, members: list[tuple[Path, str, str, bool]], created: list[Path]
    ) -> tuple[Path, list[StoredFile]]:
        staging = self.new_staging()
        try:
            written: list[tuple[str, str, str, int]] = []
            for path, name, suffix, _is_input in members:
                try:
                    digest, size = write_hashed(file_chunks(path), staging / f"{DATA_STEM}{suffix}")
                except OSError as exc:
                    raise OSError(
                        f"could not copy '{name}' into the project's working store: {exc.strerror or exc}"
                    ) from exc
                written.append((name, suffix, digest, size))
            group, made = self.commit(
                staging, [(digest, suffix, size) for _n, suffix, digest, size in written]
            )
        except BaseException:
            drop_folder(staging)
            raise
        if made:
            created.append(group)
        rows = []
        for name, suffix, digest, size in written:
            path = group / f"{DATA_STEM}{suffix}"
            self.record(path, name)
            rows.append(StoredFile(name, digest, size, None, path))
        return group, rows

    def prune(self, used: Iterable[Path]) -> None:
        """Delete each group folder that no source uses, so a re-import leaves no earlier copy behind.

        Nothing is pruned while an import of this project runs, since that import's group is not yet used by a
        source. Each unused group is renamed into `<store>/.trash-<uuid>` before this returns, so a re-import
        of the same content makes a new group and never reuses one being deleted. Only the deletion runs on a
        worker thread (re-review item 2)."""
        if self.pending or not self.files.is_dir():
            return
        keep = {folder.name for folder in used}
        for folder in list(self.files.iterdir()):
            if folder.name not in keep and not folder.name.startswith("."):
                _trash(folder, self.root)


def in_use(root: Path) -> bool:
    """Whether this process holds the store at `root`."""
    return root in _IN_USE


def _is_fresh(root: Path) -> bool:
    """True when a store folder was made less than `FRESH_AFTER_S` seconds ago, so its backend may not have
    taken its lock yet (fourth review, V3).
    The folder's own time is the creation time, since its entries change only when the store is made."""
    try:
        return time.time() - root.stat().st_mtime < FRESH_AFTER_S
    except OSError:
        return False


def remove_stale(now: float | None = None) -> None:
    """Start-up clean-up. Every `.trash-*` folder goes. A store is deleted when its lock can be taken,
    whatever its marker says, since no live backend owns it (re-review item 3).
    A store made less than a minute ago is kept whatever its lock says (fourth review, V3).

    A store another live backend holds is kept, as is a store this process holds.
    Only when the lock cannot be tried (a file system without locks) does the marker decide: a `closed` store
    goes, and so does a store whose marker is more than seven days old.
    The `.trash-*` folders of a kept store are deleted when the store is kept without a lock.
    A store that still has the app's note holds unsaved work that could not be moved (T-326): it is kept until
    its marker is more than seven days old.
    Never raises."""
    try:
        children = list(stores_root().iterdir())
    except OSError:
        return
    cutoff = (time.time() if now is None else now) - STALE_AFTER_S
    for child in children:
        if child.name.startswith(TRASH_PREFIX):
            drop_folder(child)
            continue
        if child in _IN_USE or not child.is_dir() or _is_fresh(child):
            continue
        state, fd = take_lock(child)
        if state == FREE:
            release_lock(fd)  # released before the deletion, so Windows can delete the folder
            if not _holds_work(child):
                drop_folder(child)
            continue
        if state == HELD:
            continue
        if (child / CLOSED_MARKER).exists():
            drop_folder(child)
            continue
        marker = child / MARKER
        try:
            stamp = (marker if marker.exists() else child).stat().st_mtime
        except OSError:
            continue
        if stamp < cutoff:
            drop_folder(child)
            continue
        _drop_trash_in(child)


def _holds_work(root: Path) -> bool:
    try:
        return (
            (root / NOTE_FILE).is_file()
            and not (root / CLOSED_MARKER).exists()
            and (root / MARKER).stat().st_mtime >= time.time() - WORK_KEPT_S
        )
    except OSError:
        return False


def _drop_trash_in(store: Path) -> None:
    """Delete the `.trash-*` folders inside `store`, the groups a prune renamed out of the way (re-review
    item 2)."""
    try:
        leftovers = [child for child in store.iterdir() if child.name.startswith(TRASH_PREFIX)]
    except OSError:
        return
    for leftover in leftovers:
        drop_folder(leftover)


def sweep() -> None:
    """The hourly sweep (re-review item 3): delete the `.trash-*` folders at the stores root, and the
    `closed` stores
    whose lock can now be taken, and the `.trash-*` folders inside the stores this process holds. Never
    raises."""
    try:
        children = list(stores_root().iterdir())
    except OSError:
        return
    for child in children:
        if child.name.startswith(TRASH_PREFIX):
            drop_folder(child)
            continue
        if child in _IN_USE or not child.is_dir() or _is_fresh(child) or not (child / CLOSED_MARKER).exists():
            continue
        state, fd = take_lock(child)
        if state == FREE:
            release_lock(fd)
            drop_folder(child)
    for root in list(_IN_USE):
        _drop_trash_in(root)


def touch_held() -> None:
    """Touch the marker of each store this process holds. A store folder that is gone is skipped.

    An idle session's store is then never taken as stale."""
    for root in list(_IN_USE):
        ProjectStore(root).touch()


def _keep_fresh_forever(stop: threading.Event) -> None:
    while not stop.wait(KEEP_FRESH_EVERY_S):
        touch_held()
        sweep()


def keep_stores_fresh() -> None:
    """Start the thread that touches the markers of the stores this process holds and sweeps the stores it can
    delete, every hour, until `stop_keeper` is called (re-review items 3 and 5).

    A keeper that is already running is kept. After `stop_keeper`, a call starts a new one, so a second
    `serve()` in one process has its keeper (fourth review, V4).
    Review decision 11 asks for this, so an idle session's store is never taken as stale."""
    if any(thread.is_alive() and not _STOP_KEEPER.is_set() for thread in _KEEPER):
        return
    _STOP_KEEPER.clear()
    _KEEPER[:] = [thread for thread in _KEEPER if thread.is_alive()]
    thread = threading.Thread(
        target=_keep_fresh_forever, args=(_STOP_KEEPER,), name="coypub-store-keeper", daemon=True
    )
    _KEEPER.append(thread)
    thread.start()


def stop_keeper() -> None:
    """Ask the keeper thread to end. `keep_stores_fresh` starts a new one after this."""
    _STOP_KEEPER.set()
