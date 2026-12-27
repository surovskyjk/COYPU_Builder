"""The external references on the wire (T-312, ADR 0032): where each source's files are kept, their state on
this computer, the commands that embed, link, locate and reload them, this computer's named roots, and the
pack to send.

`REFERENCE_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py`
only. No reply but those of `reference.roots`, `reference.set_root` and `project.pack` (its own target) names
a folder of this computer.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, EventSpec, MessageRef, MethodSpec, Stability

STORAGES = ("embedded", "linked", "online")
FILE_STATES = ("embedded", "ok", "changed", "missing", "root_unmapped", "unchecked")
"""A file's state, and a source's: `embedded` in the project, or, for a linked file, as the last check on this
computer found it. `root_unmapped` means its root has no folder here, or that only another computer knows its
place."""
INFO_STATUSES = ("", "wip", "shared", "published", "archived")


class ReferenceFileDTO(msgspec.Struct, frozen=True):
    name: str
    size: int
    sha256: str  # of the content the project holds a reading of
    root: str  # "project", a root's name, or "" when only this computer knows the place
    path: str  # relative to the root, "/" between its parts; "" when `root` is ""
    state: str  # one of FILE_STATES
    reason_key: str | None = None  # the message key that explains the state; null for `embedded` and `ok`


class ReferenceInfoDTO(msgspec.Struct, frozen=True):
    """The fields a common data environment asks for (ADR 0032, point 6), all optional."""

    code: str = ""  # the container's code
    revision: str = ""
    status: str = ""  # one of INFO_STATUSES
    suitability: str = ""
    discipline: str = ""
    author: str = ""
    note: str = ""


class ReferenceDTO(msgspec.Struct, frozen=True):
    source_id: str
    name: str
    kind: str  # the source's kind, as in `source.list`
    format_id: str
    storage: str  # one of STORAGES
    state: str  # the worst of its files' states; "ok" for an online source
    files: tuple[ReferenceFileDTO, ...] = ()  # companions included; empty for an online source
    info: ReferenceInfoDTO = ReferenceInfoDTO()
    bytes: int = 0  # the size of its files
    stored_bytes: int = 0  # what the project file holds of it: the files and the stored reading


class ReferenceRootDTO(msgspec.Struct, frozen=True):
    name: str
    mapped: bool  # this computer has a folder for it


class ReferenceListResult(msgspec.Struct, frozen=True):
    revision: int  # the document revision
    references: tuple[ReferenceDTO, ...] = ()
    project_bytes: int = 0  # the size of the project file on disk; 0 while it was never saved
    embedded_bytes: int = 0  # the sum of `stored_bytes`
    roots: tuple[ReferenceRootDTO, ...] = ()  # those the project's links name and those of this computer
    started_revision: int = 0  # `reference.check` only: the revision the job started from


class ReferenceCheckParams(msgspec.Struct, frozen=True):
    source_ids: tuple[str, ...] | None = None  # null checks every linked source
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress`


class ReferenceSetStorageParams(msgspec.Struct, frozen=True):
    source_id: str
    storage: str  # "embedded" or "linked"
    # An absolute folder the files are written to when an embedded source becomes a link; null is
    # `<project stem>_files` beside the project, which must have been saved.
    folder: str | None = None


class ReferenceLocateParams(msgspec.Struct, frozen=True):
    source_id: str
    folder: str | None = None  # an absolute folder: each missing file is looked for in it, by its content
    files: dict[str, str] | None = None  # a file's name -> its absolute path; exactly one of the two


class ReferenceReloadParams(msgspec.Struct, frozen=True):
    source_id: str
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress`


class ReferenceReloadResult(msgspec.Struct, frozen=True):
    """The counts of the change report; `source.changes` answers the whole report."""

    reference: ReferenceDTO
    added: int
    changed: int
    unchanged: int
    removed: int
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()  # parallel to `warnings`
    started_revision: int = 0


class ReferenceSetInfoParams(msgspec.Struct, frozen=True):
    source_id: str
    info: ReferenceInfoDTO  # replaces the whole of it


class ReferenceRootFolderDTO(msgspec.Struct, frozen=True):
    name: str
    folder: str | None = None  # this computer's absolute folder; null for a root the project names only


class ReferenceRootsResult(msgspec.Struct, frozen=True):
    roots: tuple[ReferenceRootFolderDTO, ...] = ()


class ReferenceSetRootParams(msgspec.Struct, frozen=True):
    name: str  # 1 to 40 lower-case letters, digits, "-" and "_", beginning with a letter; not "project"
    folder: str | None = None  # an absolute folder; null forgets the root on this computer


class ProjectPackParams(msgspec.Struct, frozen=True):
    # Absolute, outside the repository. "folder": a new or empty folder; "zip": a file ending in .zip;
    # "single": a file ending in .coypub, with every linked file embedded.
    path: str
    form: str = "zip"  # "folder", "zip" or "single"
    # A file that exists is replaced only with this, and is refused with `reference.pack_exists` without it.
    # The project itself and a project that is open elsewhere are never replaced.
    overwrite: bool = False
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress`


class PackedFileDTO(msgspec.Struct, frozen=True):
    source_id: str  # "" for the project file and `references.json`
    path: str  # in the pack, "/" between its parts
    size: int


class PackLeftOutDTO(msgspec.Struct, frozen=True):
    source_id: str
    name: str  # the file's name
    reason_key: str
    message: str  # the English of `reason_key`


class ProjectPackResult(msgspec.Struct, frozen=True):
    path: str  # the pack's own target, as asked
    form: str
    bytes: int  # the size of what was written
    files: tuple[PackedFileDTO, ...] = ()
    left_out: tuple[PackLeftOutDTO, ...] = ()  # a source left out keeps its records, and its link
    started_revision: int = 0


class ReferenceChangedEvent(msgspec.Struct, frozen=True):
    source_ids: tuple[str, ...]  # the sources whose state changed; `reference.list` answers the new states


_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT)
_WRITE_ERRORS = (
    ErrorCode.BAD_PARAMS,
    ErrorCode.NO_SESSION,
    ErrorCode.NO_PROJECT,
    ErrorCode.NOT_FOUND,
    ErrorCode.INTERNAL,
    ErrorCode.BUSY,
    ErrorCode.FORBIDDEN,
)

REFERENCE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="reference.list",
        summary=(
            "Every source of the project as a reference (T-312, ADR 0032): its storage, its files with their "
            "state on this computer, its container fields and its sizes, in the order of `source.list`. The "
            "states are those of the last check; no file is looked at. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=ReferenceListResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="reference.check",
        summary=(
            "Look at the linked files of the named sources, or of all: the size and the time first, the "
            "SHA-256 when either differs from what this computer saw last. A file that does not answer in "
            "time stays `unchecked`. Answers as `reference.list`, and sends `reference.changed` when a state "
            "changed. The project is not changed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReferenceCheckParams,
        result=ReferenceListResult,
        errors=(ErrorCode.BAD_PARAMS, *_READ_ERRORS, ErrorCode.NOT_FOUND, ErrorCode.BUSY, ErrorCode.INTERNAL),
    ),
    MethodSpec(
        name="reference.set_storage",
        summary=(
            "Embed a linked source, or write an embedded one's files to `folder` and link them there. The "
            "source keeps its records, its reading and its place. An embedded source is refused a folder "
            "whose files have another content under the same names. Its undo needs the linked files with "
            "their recorded content, or the bytes still in the project. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReferenceSetStorageParams,
        result=ReferenceDTO,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="reference.locate",
        summary=(
            "Tell where a linked source's files are: in `folder`, or one path each in `files`. A file is "
            "accepted by its content only: another content is refused with `reference.other_content`, "
            "naming the file. The links are written anew, relative to the project or to a root where they "
            "can be. One history entry, or none when only this computer's settings changed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReferenceLocateParams,
        result=ReferenceDTO,
        errors=_WRITE_ERRORS,
    ),
    MethodSpec(
        name="reference.reload",
        summary=(
            "Take the changed files of a linked source: a re-import with the recorded settings, which keeps "
            "the ids of the objects it matches and makes a change report (`source.changes`). One history "
            "entry; its undo shows the earlier reading again while this computer's cache holds it."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReferenceReloadParams,
        result=ReferenceReloadResult,
        errors=(*_WRITE_ERRORS, ErrorCode.EMPTY, ErrorCode.CRS_REQUIRED),
    ),
    MethodSpec(
        name="reference.set_info",
        summary=(
            "Set a source's container fields: code, revision, status, suitability, discipline, author and "
            "note. One history entry."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ReferenceSetInfoParams,
        result=ReferenceDTO,
        errors=tuple(code for code in _WRITE_ERRORS if code != ErrorCode.BUSY),  # it writes no file
    ),
    MethodSpec(
        name="reference.roots",
        summary=(
            "This computer's folders for the named roots, and the roots the project's links name that have "
            "none here. Folders are this computer's settings, never stored in a project. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=ReferenceRootsResult,
        errors=(ErrorCode.NO_SESSION,),
    ),
    MethodSpec(
        name="reference.set_root",
        summary=(
            "Give a named root its folder on this computer, or forget it (`folder` null). Writes this "
            "computer's settings, not the project; `reference.check` then finds the new states. Answers as "
            "`reference.roots`."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ReferenceSetRootParams,
        result=ReferenceRootsResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.FORBIDDEN, ErrorCode.INTERNAL),
        effects=("file_write",),
    ),
    MethodSpec(
        name="project.pack",
        summary=(
            "Write the project as it is now, with its linked files, to send: a folder or a ZIP with the "
            "project, the files under `references/` and the list `references.json`, or one project file with "
            "everything embedded. A file that cannot be read is left out and named. The session's project "
            "and its file are not changed."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ProjectPackParams,
        result=ProjectPackResult,
        errors=(
            ErrorCode.BAD_PARAMS,
            *_READ_ERRORS,
            ErrorCode.FORBIDDEN,
            ErrorCode.BUSY,
            ErrorCode.INTERNAL,
        ),
        effects=("file_write",),
    ),
)

REFERENCE_EVENTS: tuple[EventSpec, ...] = (
    EventSpec(
        name="reference.changed",
        summary=(
            "Sent to every connection of the session when a check found another state of a linked source, "
            "after an open or `reference.check`. The project is not changed; `reference.list` answers the "
            "states."
        ),
        stability=Stability.EXPERIMENTAL,
        payload=ReferenceChangedEvent,
    ),
)
