"""Work that holds the GIL, run in a child process (ADR 0003 addendum, T-151 B, F75).

One `msgspec` or `json` call holds the GIL for its whole run, so parsing a large JSON file in the worker
thread stalls the event loop for as long as the call takes. `run_job` runs a module-level function of the
package in a fresh `spawn` child process and returns its result. Only what the function returns crosses the
pipe, and the readers return a few large arrays and one bytes blob, so the parent's work stays a few copies.

`run_parse` is the one entry point the readers use: a file over `PROCESS_PARSE_BYTES` goes through `run_job`,
and a smaller one is parsed in the calling thread, so small imports and most tests start no process.

The child's reply is never unpickled (T-151 B, fix round 3). It is written in a fixed binary form: the magic
`CBJ1`, a 4-byte little-endian header length, a UTF-8 JSON header, then the raw array sections the header
describes. `decode_reply` checks every length, type, dtype, shape and offset before it builds a value from the
reply, so a child that has been taken over can send only bytes that are refused or read as plain numbers. The
arguments travel the other way through multiprocessing's own pickling, which is the trusted direction: the
parent writes them.

The child receives only its arguments and its deadline: no token, no session state, and no network
connection. It is always joined: a finished child exits at once, and a child that outlives its deadline is
terminated, then killed. A child also ends when its parent does, so a backend that is killed leaves no job
behind it. A parse's deadline follows its file's size (`deadline_of`, T-251).
"""

from __future__ import annotations

import json
import math
import multiprocessing
import os
import struct
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any

import numpy as np

from coypu_kernel.cancel import PARSE_DEADLINE_S, CancelToken, DeadlineExceeded, parse_deadline_s
from coypu_kernel.messages import KEY_PATTERN
from coypu_protocol.messages import MessageRef

PROCESS_PARSE_BYTES = 8 * 1024 * 1024
MAX_RESULT_BYTES = 1 << 30
MAX_HEADER_BYTES = 16 * 1024 * 1024
# coypu_io_coypu: the shared engines' job (`engine_job:compute_packed`, T-170 B2), which a cancel must kill;
# coypu_io_model: the model import's job (T-192); coypu_io_ifc: the IFC export's job (T-224 A, ADR 0003)
JOB_PACKAGES = frozenset({"coypu_io_gis", "coypu_io_coypu", "coypu_io_model", "coypu_io_ifc"})
_POLL_S = 0.05  # how often a parent waiting for its child looks at the token (T-163: a cancel within 1 s)
_EXIT_GRACE_S = 5.0
_PARENT_GONE_EXIT = 3
_OK, _VALUE, _ERROR = "ok", "value", "error"
_MAGIC = b"CBJ1"
_LENGTH = struct.Struct("<I")
_PRELUDE = len(_MAGIC) + _LENGTH.size
_SCALARS = {"bool": bool, "int": int, "float": float, "str": str}
_PARSED_KEYS = frozenset(
    {"state", "type", "declared_crs", "messages", "counts", "axis_order", "arrays", "records_nbytes"}
)
_TOO_LONG = "bad message length"  # the text multiprocessing gives a message over maxlength
_MALFORMED = "the job for '{name}' returned a malformed result"


@dataclass(frozen=True)
class RawReply:
    """A reply that crosses the pipe as given, without encoding. Only `job_probes.raw_reply` returns one, so a
    test can send a crafted reply through a real child."""

    payload: bytes


class _Malformed(Exception):
    """A reply that fails one of its checks. It never leaves this module: `decode_reply` turns it into a
    `ReaderFailure` that does not carry the reply's bytes."""


def _resolve(target: str) -> Callable[..., Any]:
    """The function a `"module:function"` target names. Only modules of the JOB_PACKAGES are imported."""
    module_name, separator, attribute = target.partition(":")
    if not separator or not attribute.isidentifier():
        raise ValueError(f"'{target}' is not a 'module:function' target")
    parts = module_name.split(".")
    if not all(part.isidentifier() for part in parts) or parts[0] not in JOB_PACKAGES:
        raise ValueError(f"'{target}' is outside the job packages")
    return getattr(import_module(module_name), attribute)


def _watch_parent() -> None:
    """Ends the child when its parent process ends, so that a killed backend leaves no child running (T-151 B,
    S3)."""
    parent = multiprocessing.parent_process()
    if parent is not None:
        parent.join()
    os._exit(_PARENT_GONE_EXIT)


def _frame(header: dict[str, Any], sections: Sequence[Any] = ()) -> bytes:
    text = json.dumps(header, separators=(",", ":"), allow_nan=False).encode("ascii")
    return b"".join((_MAGIC, _LENGTH.pack(len(text)), text, *sections))


def _text_reply(state: str, text: str) -> bytes:
    return _frame({"state": state, "text": text})


def encode_reply(value: object) -> bytes:
    """The child's reply for `value`, in the fixed form that `decode_reply` reads. A value of any other type
    is a `TypeError`, and the child sends that as its error reply."""
    from coypu_io_gis.vector.packed import ParsedFile

    if isinstance(value, RawReply):
        return value.payload
    if value is None:
        return _frame({"state": _OK, "type": "none", "value": None})
    kind = type(value)
    if kind in (bool, int, str):
        return _frame({"state": _OK, "type": kind.__name__, "value": value})
    if kind is float:
        if not math.isfinite(value):
            raise TypeError("the job returned a float that is not finite, which cannot cross the pipe")
        return _frame({"state": _OK, "type": "float", "value": value})
    if kind is bytes:
        return _frame({"state": _OK, "type": "bytes", "nbytes": len(value)}, (value,))
    if isinstance(value, ParsedFile):
        return _encode_parsed(value)
    raise TypeError(f"the job returned a {kind.__name__}, which cannot cross the pipe")


def _encode_parsed(parsed: Any) -> bytes:
    from coypu_io_gis.vector.packed import ARRAY_FIELDS

    packed = parsed.packed
    arrays: list[dict[str, Any]] = []
    sections: list[Any] = []
    for name, dtype, _ in ARRAY_FIELDS:
        array = np.ascontiguousarray(getattr(packed, name), dtype=np.dtype(dtype))
        arrays.append({"name": name, "dtype": dtype, "shape": list(array.shape), "nbytes": array.nbytes})
        sections.append(memoryview(array.reshape(-1).view(np.uint8)))
    records = packed.records
    if type(records) is not bytes:
        raise TypeError("the job returned records that are not bytes, which cannot cross the pipe")
    header = {
        "state": _OK,
        "type": "parsed",
        "declared_crs": parsed.declared_crs,
        "messages": [_message_json(message) for message in parsed.messages],
        "counts": {str(key): int(value) for key, value in parsed.counts.items()},
        "axis_order": parsed.axis_order,
        "arrays": arrays,
        "records_nbytes": len(records),
    }
    return _frame(header, [*sections, records])


def _refuse_constant(text: str) -> None:
    raise ValueError(f"{text} is not a JSON number")


def _expect_keys(obj: dict[str, Any], keys: frozenset[str] | set[str]) -> None:
    if set(obj) != keys:
        raise _Malformed


_MESSAGE_KEYS = frozenset({"key", "args", "message"})


def _message_json(message: MessageRef) -> dict[str, Any]:
    """A parse's keyed warning as it crosses the pipe (T-250): its key, its named values and its English."""
    return {"key": message.key, "args": dict(message.args), "message": message.message}


def _message_of(raw: Any) -> MessageRef:
    """A keyed warning read back from the pipe, refused unless it has exactly that form."""
    if type(raw) is not dict:
        raise _Malformed
    _expect_keys(raw, _MESSAGE_KEYS)
    key, args, message = raw["key"], raw["args"], raw["message"]
    if type(key) is not str or (key and KEY_PATTERN.match(key) is None) or type(message) is not str:
        raise _Malformed
    if type(args) is not dict or any(
        type(name) is not str or type(value) not in (str, int, float) for name, value in args.items()
    ):
        raise _Malformed
    return MessageRef(key=key, args=args, message=message)


def _read_header(text: bytes) -> dict[str, Any]:
    try:
        header = json.loads(text.decode("utf-8"), parse_constant=_refuse_constant)
    except (ValueError, RecursionError):  # a bad encoding, bad JSON, NaN or Infinity, or nesting too deep
        raise _Malformed from None
    if type(header) is not dict:
        raise _Malformed
    return header


def _decode_parsed(header: dict[str, Any], view: memoryview, start: int) -> object:
    from coypu_io_gis.vector.packed import ARRAY_FIELDS, PackedRaws, ParsedFile, check_packed

    _expect_keys(header, _PARSED_KEYS)
    declared = header["declared_crs"]
    if declared is not None and type(declared) is not str:
        raise _Malformed
    raw_messages = header["messages"]
    if type(raw_messages) is not list:
        raise _Malformed
    messages = [_message_of(message) for message in raw_messages]
    counts = header["counts"]
    if type(counts) is not dict or any(
        type(key) is not str or type(value) is not int or value < 0 for key, value in counts.items()
    ):
        raise _Malformed
    axis_order = header["axis_order"]
    if type(axis_order) is not str or axis_order not in ("EN", "NE"):
        raise _Malformed
    entries = header["arrays"]
    if type(entries) is not list or len(entries) != len(ARRAY_FIELDS):
        raise _Malformed
    arrays: dict[str, np.ndarray] = {}
    offset = start
    for entry, (name, dtype, ndim) in zip(entries, ARRAY_FIELDS, strict=True):
        if type(entry) is not dict:
            raise _Malformed
        _expect_keys(entry, {"name", "dtype", "shape", "nbytes"})
        if entry["name"] != name or entry["dtype"] != dtype:
            raise _Malformed
        shape = entry["shape"]
        if type(shape) is not list or len(shape) != ndim:
            raise _Malformed
        if any(type(extent) is not int or extent < 0 for extent in shape):
            raise _Malformed
        nbytes = entry["nbytes"]
        if type(nbytes) is not int or nbytes != math.prod(shape) * np.dtype(dtype).itemsize:
            raise _Malformed
        if offset + nbytes > len(view):
            raise _Malformed
        arrays[name] = (
            np.frombuffer(view[offset : offset + nbytes], dtype=np.dtype(dtype)).reshape(shape).copy()
        )
        offset += nbytes
    records_nbytes = header["records_nbytes"]
    if type(records_nbytes) is not int or records_nbytes < 0 or offset + records_nbytes > len(view):
        raise _Malformed
    records = bytes(view[offset : offset + records_nbytes])
    offset += records_nbytes
    if offset != len(view):
        raise _Malformed
    packed = PackedRaws(
        geometry=arrays["geometry"],
        feature_pieces=arrays["feature_pieces"],
        feature_polygons=arrays["feature_polygons"],
        polygon_start=arrays["polygon_start"],
        polygon_rings=arrays["polygon_rings"],
        piece_offsets=arrays["piece_offsets"],
        coords=arrays["coords"],
        records=records,
        record_offsets=arrays["record_offsets"],
    )
    try:
        check_packed(packed)
    except ValueError:
        raise _Malformed from None
    return ParsedFile(
        declared_crs=declared,
        packed=packed,
        messages=tuple(messages),
        counts=dict(counts),
        axis_order=axis_order,
    )


def _decode(payload: bytes) -> tuple[str, object]:
    if len(payload) < _PRELUDE or payload[: len(_MAGIC)] != _MAGIC:
        raise _Malformed
    (length,) = _LENGTH.unpack_from(payload, len(_MAGIC))
    if length > MAX_HEADER_BYTES or _PRELUDE + length > len(payload):
        raise _Malformed
    header = _read_header(payload[_PRELUDE : _PRELUDE + length])
    start = _PRELUDE + length
    state = header.get("state")
    if type(state) is not str:
        raise _Malformed
    if state in (_VALUE, _ERROR):
        _expect_keys(header, {"state", "text"})
        if type(header["text"]) is not str:
            raise _Malformed
        return state, header["text"]
    if state != _OK:
        raise _Malformed
    kind = header.get("type")
    if type(kind) is not str:
        raise _Malformed
    if kind == "parsed":
        return _OK, _decode_parsed(header, memoryview(payload), start)
    if kind == "bytes":
        _expect_keys(header, {"state", "type", "nbytes"})
        nbytes = header["nbytes"]
        if type(nbytes) is not int or len(payload) - start != nbytes:
            raise _Malformed
        return _OK, bytes(payload[start:])
    if kind == "none":
        _expect_keys(header, {"state", "type", "value"})
        if header["value"] is not None or start != len(payload):
            raise _Malformed
        return _OK, None
    if kind in _SCALARS:
        _expect_keys(header, {"state", "type", "value"})
        value = header["value"]
        if type(value) is not _SCALARS[kind] or start != len(payload):
            raise _Malformed
        return _OK, value
    raise _Malformed


def decode_reply(payload: bytes, name: str) -> object:
    """The result that a child's reply carries, for the job on file or target `name`.

    Nothing in the reply is unpickled. Every magic, length, key, type, dtype, shape and offset is checked
    before a value is built from it (T-151 B, fix round 3). A reply that fails a check raises `ReaderFailure`,
    and the message never carries the reply's bytes. A child's `ValueError` is raised here with its text, as
    before."""
    from coypu_io_gis.sources.registry import ReaderFailure

    try:
        state, value = _decode(payload)
    except _Malformed:
        raise ReaderFailure(_MALFORMED.format(name=name)) from None
    if state == _OK:
        return value
    if state == _VALUE:
        raise ValueError(value)
    raise ReaderFailure(f"the job for '{name}' failed: {value}")


def _name_of(args: tuple) -> str:
    for arg in args:
        if isinstance(arg, (str, Path)):
            return Path(arg).name
    return "the file"


_JOB_TOKEN: ContextVar[CancelToken | None] = ContextVar("coypu_job_token", default=None)
_CHILD_DEADLINE_S: ContextVar[float | None] = ContextVar("coypu_child_deadline_s", default=None)


def deadline_of(size_bytes: int) -> float:
    """The deadline of a parse of a file of `size_bytes` (T-251 contract 4): `cancel.parse_deadline_s` with
    this module's `PARSE_DEADLINE_S` as its floor, read at the call, so a test may shorten it."""
    return parse_deadline_s(size_bytes, PARSE_DEADLINE_S)


def current_token() -> CancelToken | None:
    """The token of the job this call runs under, or None outside a job (T-163 Part B). The server sets it for
    a request's lifetime (`job_scope`); a worker thread started with `asyncio.to_thread` inherits it."""
    return _JOB_TOKEN.get()


@contextmanager
def job_scope(token: CancelToken | None) -> Iterator[None]:
    """Runs the block under `token`: every parse and fetch inside it that is given no token of its own takes
    a child of it, so a cancel of the job reaches them (T-163 Part B)."""
    reset = _JOB_TOKEN.set(token)
    try:
        yield
    finally:
        _JOB_TOKEN.reset(reset)


def default_token(name: str, size_bytes: int | None = None) -> CancelToken:
    """The token a parse takes when its caller gives none: `PARSE_DEADLINE_S` from now, named for the file
    (T-163 contract 2), or `deadline_of(size_bytes)` when the caller gives the file's size (T-251). In a
    child process of `run_job` the limit is at least the parent's deadline for the child, so a large file's
    parse is not cut short inside the child. Under a job it is a child of the job's token, so the job's cancel
    reaches it. The limit is read when the token is made, so a test may shorten it."""
    limit = PARSE_DEADLINE_S if size_bytes is None else deadline_of(size_bytes)
    inherited = _CHILD_DEADLINE_S.get()
    if inherited is not None:
        limit = max(limit, inherited)
    job = current_token()
    if job is None:
        return CancelToken(limit, name)
    return job.child(limit, name)


def check_deadline(token: CancelToken) -> None:
    """Refuses a parse in this process once its token has passed its deadline, with the same refusal the child
    gives (T-151 B, S1): a parse on the thread path checks it between buildings, so it cannot hold the import
    slot for long. A cancel is not a refusal: it raises `Cancelled`, which the caller maps to its own code."""
    try:
        token.check()
    except DeadlineExceeded as exc:
        raise ValueError(str(exc)) from None


def _child(target: str, args: tuple, sender: Any, deadline_s: float | None = None) -> None:
    threading.Thread(target=_watch_parent, daemon=True).start()
    if deadline_s is not None:
        _CHILD_DEADLINE_S.set(float(deadline_s))  # the parent's limit for this child (`default_token`)
    try:
        result = _resolve(target)(*args)
    except ValueError as exc:
        reply = _text_reply(_VALUE, str(exc))
    except BaseException as exc:  # a child's failure becomes a refusal, never a traceback
        reply = _text_reply(_ERROR, f"{type(exc).__name__}: {exc}")
    else:
        try:
            reply = encode_reply(result)
        except BaseException as exc:
            reply = _text_reply(_ERROR, f"{type(exc).__name__}: {exc}")
    try:
        sender.send_bytes(reply)
    except (OSError, EOFError):
        pass  # the parent has gone, so there is nobody to report to, and no traceback on the shared stderr
    finally:
        sender.close()


def _reap(process: Any, *, force: bool) -> None:
    """Join the child. With `force` it is terminated first. A child still alive after the grace period is
    killed, and joined again. No child outlives the call. A child that never started has nothing to join."""
    if process.pid is None:
        return
    if force and process.is_alive():
        process.terminate()
    process.join(_EXIT_GRACE_S)
    if process.is_alive():
        process.kill()
        process.join()


def _await_reply(receiver: Any, token: CancelToken) -> None:
    """Waits until the child has a reply or has ended. The token is checked before each wait, so an expired
    deadline or a cancel is seen within `_POLL_S`, whether or not the child has answered yet.
    On Windows a poll can meet the pipe just as the ended child closes it, and raises `BrokenPipeError`. That
    too means the child has ended: the read that follows tells a reply from none."""
    while True:
        check_deadline(token)
        try:
            if receiver.poll(_POLL_S):
                return
        except BrokenPipeError:
            return


def run_job(
    target: str,
    args: tuple,
    deadline_s: float,
    label: str | None = None,
    token: CancelToken | None = None,
) -> object:
    """The result of `target(*args)`, computed in a child process that is joined before this returns.

    A `ValueError` raised by the child is raised here with its text. Any other failure of the child, a child
    that ends without a result, a result over `MAX_RESULT_BYTES`, or a reply that fails its checks raises
    `ReaderFailure`. A child still running after `deadline_s` seconds is terminated, and the call raises
    `ValueError` naming the limit. With `token` (the caller's, T-163), a cancel terminates the child within
    `_POLL_S` and raises `Cancelled`. The messages name `label` when one is given, else the file's name."""
    # imported here, not at module level: the child only needs this module, and the registry pulls in SciPy
    from coypu_io_gis.sources.registry import ReaderFailure

    shown = _name_of(args) if label is None else label
    _resolve(target)  # refuses a bad target before a process starts
    token = current_token() if token is None else token  # under a job, its cancel ends the child (T-163 B)
    token = CancelToken(deadline_s, shown) if token is None else token.child(deadline_s, shown)
    check_deadline(token)  # a cancelled or expired parse never starts a process (T-163)
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    # not a daemon: a daemonic process may not start children, and the readers of a large file start the
    # repair worker (T-163). The child ends with its parent through its own watch (`_watch_parent`).
    process = context.Process(target=_child, args=(target, args, sender, deadline_s), daemon=False)
    answered = False
    try:
        process.start()
        sender.close()
        _await_reply(receiver, token)
        try:
            payload = receiver.recv_bytes(MAX_RESULT_BYTES)
        except OSError as exc:
            # recv_bytes raises this text, and only this, for a message over MAX_RESULT_BYTES
            if str(exc) == _TOO_LONG:
                raise ReaderFailure(
                    f"the job for '{shown}' returned a result over {MAX_RESULT_BYTES} bytes"
                ) from None
            raise ReaderFailure(f"the job for '{shown}' failed on its pipe: {exc}") from None
        answered = True
    except EOFError:
        raise ReaderFailure(f"the job for '{shown}' ended without a result") from None
    finally:
        receiver.close()
        _reap(process, force=not answered)
    return decode_reply(payload, shown)


def run_parse(
    target: str,
    path: Path,
    limit_bytes: int | None = None,
    label: str | None = None,
    token: CancelToken | None = None,
) -> object:
    """`target(*args, token=...)` for `args` = `(path)` or `(path, label)`: in a child process when the file
    is over `PROCESS_PARSE_BYTES`, else in this thread.
    The parse takes a token (T-163 contract 2): the caller's, or `default_token`, and in both cases its
    deadline is at most `deadline_of` the file's size from now (T-251). The thread path hands the token to
    the target, which checks it as it reads. The child path ends the child on the token instead, and the
    child makes its own default token, with at least the same limit.
    A file over `limit_bytes`, the reader's byte cap, is refused before any child starts (T-151 B, S4). The
    refusals name `label` when one is given, else the file's name, so a caller can keep a cache file's name
    out of a message the user reads."""
    path = Path(path)
    size = path.stat().st_size
    shown = path.name if label is None else label
    token = current_token() if token is None else token  # a job's token, when the caller gives none
    if limit_bytes is not None and size > limit_bytes:
        raise ValueError(f"'{shown}' is {size} bytes, more than the limit of {limit_bytes} bytes")
    args = (path,) if label is None else (path, label)
    limit = deadline_of(size)
    if size > PROCESS_PARSE_BYTES:
        if token is None:
            return run_job(target, args, limit, label)
        return run_job(target, args, limit, label, token)
    if token is None:
        token = default_token(shown, size)
    else:
        token = token.child(limit, shown)
    return _resolve(target)(*args, token=token)
