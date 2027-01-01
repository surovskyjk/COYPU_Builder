"""The types every wire module shares (T-208, Part D): the method and event specs, the error codes and the
DTOs that several features use. A feature module (`messages_<feature>.py`) imports this file and never
`messages.py`, so the feature modules do not import each other or the registry.
"""

from __future__ import annotations

from enum import StrEnum

import msgspec


class ErrorCode(StrEnum):
    """Wire values for `ErrorInfo.code`. Every raise site in `server/` uses these, never a bare string."""

    BAD_FRAME = "E_BAD_FRAME"
    BAD_PARAMS = "E_BAD_PARAMS"
    UNKNOWN_METHOD = "E_UNKNOWN_METHOD"
    UNAUTHORIZED = "E_UNAUTHORIZED"
    NO_SESSION = "E_NO_SESSION"
    NO_PROJECT = "E_NO_PROJECT"
    NOT_FOUND = "E_NOT_FOUND"
    EMPTY = "E_EMPTY"
    CRS_REQUIRED = "E_CRS_REQUIRED"
    INTERNAL = "E_INTERNAL"
    BUSY = "E_BUSY"  # too many long requests in flight on this connection; retry later
    FORBIDDEN = "E_FORBIDDEN"  # the connection's scope is "read" and the method changes state (Part C)
    READ_ONLY = "E_READ_ONLY"  # the project is open read-only: another process holds its lock (ADR 0014 §3)
    CANCELLED = "E_CANCELLED"  # the request's job was cancelled: `job.cancel`, or its connection closed
    DEADLINE = "E_DEADLINE"  # the request's work ran past its deadline (T-163)
    FILE_REPLACED = "E_FILE_REPLACED"  # the project's file was replaced on disk since it was read (T-342)
    HISTORY_BLOCKED = "E_HISTORY_BLOCKED"  # a history jump would cross an entry no command made (T-182)


class BlobSpec(msgspec.Struct, frozen=True):
    name: str
    dtype: str  # numpy dtype string as it appears on the wire, e.g. "<f4", "<i4"
    shape: str  # documentation shape, e.g. "(n,)" or "(n, 3)" or "(n, 4)"
    description: str


class Stability(StrEnum):
    """How much a caller may rely on a method (ADR 0010, decision 1)."""

    INTERNAL = "internal"  # the Godot client only; may change any time
    EXPERIMENTAL = "experimental"  # usable externally; may change with a release note
    STABLE = "stable"  # changes only with a PROTOCOL_VERSION bump and a deprecation period


class MessageRef(msgspec.Struct, frozen=True):
    """A warning as a keyed message (ADR 0019): a stable `key`, raw named `args`, the English `message`."""

    key: str
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    message: str = ""


class ExportObjectDTO(msgspec.Struct, frozen=True):
    """An entity an export issue is about (T-291)."""

    kind: str  # the entity kind: alignment_design, object, junction, structure, cable, sheet and so on
    id: str
    name: str = ""  # "" for one that has none


class ExportIssueDTO(msgspec.Struct, frozen=True):
    """What an export left out or changed, keyed (ADR 0019): `message` is the English of `key` with `args`."""

    key: str
    message: str
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    count: int = 1  # how many entities it holds for
    objects: tuple[ExportObjectDTO, ...] = ()  # the first 100 of them, those the project holds


class ErrorInfo(msgspec.Struct, frozen=True):
    code: str
    message: str  # the English of every error, joined with "; " when there are several (ADR 0019)
    key: str = ""  # the stable message key (ADR 0019); "" while the sentence is not keyed, or several errors
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)
    # one reference per error, in order, when a refusal holds several errors (T-184 Part C); empty otherwise
    refs: list[MessageRef] = msgspec.field(default_factory=list)


class IdResult(msgspec.Struct, frozen=True):
    """The id of the object a command created."""

    id: str


class SpanDTO(msgspec.Struct, frozen=True):
    """The changed span of a design edit (ADR 0015 §6, T-173): the span before and after the edit, and Δ, the
    change in length. Everything beyond `before_end` moves by `delta`."""

    alignment_id: str  # the design's entity id
    before_start: float
    before_end: float
    after_start: float
    after_end: float
    delta: float


class IssueDTO(msgspec.Struct, frozen=True):
    element: str  # "PI", "VPI" or "CANT"
    index: int
    severity: str  # "error" refuses the design; "warning" is built as drawn
    sentence: str
    key: str = ""  # the message key of `sentence` (ADR 0019); "" while it is not keyed
    args: dict[str, str | int | float] = msgspec.field(default_factory=dict)  # the raw named values of `key`


class MethodSpec(msgspec.Struct, frozen=True):
    name: str
    summary: str  # one line, imperative
    stability: Stability
    mutates: bool  # changes session or project state: see the dispatch rules in docs/protocol/ipc.md
    params: type | None
    result: type | None
    blobs: tuple[BlobSpec, ...] = ()
    errors: tuple[ErrorCode, ...] = ()
    # What a call can do outside the session (T-146, Part C): "file_write" writes a file the user named;
    # "network" fetches from the network when its `provider` param is set; "process_run" runs a program on
    # the backend's machine (T-236). A read-scope connection is refused such a call (ADR 0010, decision 3).
    effects: tuple[str, ...] = ()


class EventSpec(msgspec.Struct, frozen=True):
    """A server-pushed `evt` envelope: its `method` names it and its `result` is `payload`."""

    name: str
    summary: str
    stability: Stability
    payload: type
