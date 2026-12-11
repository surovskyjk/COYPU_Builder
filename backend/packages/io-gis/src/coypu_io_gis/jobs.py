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

The child receives only its arguments: no token, no session state, and no network connection. It is always
joined: a finished child exits at once, and a child that outlives its deadline is terminated, then killed. A
child also ends when its parent does, so a backend that is killed leaves no job behind it.
"""

from __future__ import annotations

import json
import math
import multiprocessing
import os
import struct
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any

import numpy as np

PROCESS_PARSE_BYTES = 8 * 1024 * 1024
PARSE_DEADLINE_S = 120.0
MAX_RESULT_BYTES = 1 << 30
MAX_HEADER_BYTES = 16 * 1024 * 1024
JOB_PACKAGES = frozenset({"coypu_io_gis"})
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
        "messages": [str(message) for message in parsed.messages],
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
    messages = header["messages"]
    if type(messages) is not list or any(type(message) is not str for message in messages):
        raise _Malformed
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


def too_slow(name: str, deadline_s: float) -> ValueError:
    """The refusal of a parse that ran past its deadline. The process path and the thread path give the same
    one."""
    return ValueError(f"'{name}' took longer than {deadline_s:g} s to read")


def check_deadline(deadline: float, name: str, label: str | None = None) -> None:
    """Refuses a parse in this process once `time.monotonic()` has passed `deadline`, with the same refusal
    the child gives (T-151 B, S1): a parse on the thread path checks it between buildings, so it cannot hold
    the import slot for long. The refusal names `label` when one is given, else `name` (the file's name)."""
    if time.monotonic() > deadline:
        raise too_slow(name if label is None else label, PARSE_DEADLINE_S)


def _child(target: str, args: tuple, sender: Any) -> None:
    threading.Thread(target=_watch_parent, daemon=True).start()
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


def run_job(target: str, args: tuple, deadline_s: float, label: str | None = None) -> object:
    """The result of `target(*args)`, computed in a child process that is joined before this returns.

    A `ValueError` raised by the child is raised here with its text. Any other failure of the child, a child
    that ends without a result, a result over `MAX_RESULT_BYTES`, or a reply that fails its checks raises
    `ReaderFailure`. A child still running after `deadline_s` seconds is terminated, and the call raises
    `ValueError` naming the limit. The messages name `label` when one is given, else the file's name."""
    # imported here, not at module level: the child only needs this module, and the registry pulls in SciPy
    from coypu_io_gis.sources.registry import ReaderFailure

    shown = _name_of(args) if label is None else label
    _resolve(target)  # refuses a bad target before a process starts
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_child, args=(target, args, sender), daemon=True)
    timed_out = False
    try:
        process.start()
        sender.close()
        if not receiver.poll(deadline_s):
            timed_out = True
            raise too_slow(shown, deadline_s)
        try:
            payload = receiver.recv_bytes(MAX_RESULT_BYTES)
        except OSError as exc:
            # recv_bytes raises this text, and only this, for a message over MAX_RESULT_BYTES
            if str(exc) == _TOO_LONG:
                raise ReaderFailure(
                    f"the job for '{shown}' returned a result over {MAX_RESULT_BYTES} bytes"
                ) from None
            raise ReaderFailure(f"the job for '{shown}' failed on its pipe: {exc}") from None
    except EOFError:
        raise ReaderFailure(f"the job for '{shown}' ended without a result") from None
    finally:
        receiver.close()
        _reap(process, force=timed_out)
    return decode_reply(payload, shown)


def run_parse(target: str, path: Path, limit_bytes: int | None = None, label: str | None = None) -> object:
    """`target(path)` (or `target(path, label)` when a label is given): in a child process when the file is
    over `PROCESS_PARSE_BYTES`, else in this thread.

    A file over `limit_bytes`, the reader's byte cap, is refused before any child starts (T-151 B, S4). The
    refusals name `label` when one is given, else the file's name, so a caller can keep a cache file's name
    out of a message the user reads."""
    path = Path(path)
    size = path.stat().st_size
    shown = path.name if label is None else label
    if limit_bytes is not None and size > limit_bytes:
        raise ValueError(f"'{shown}' is {size} bytes, more than the limit of {limit_bytes} bytes")
    args = (path,) if label is None else (path, label)
    if size > PROCESS_PARSE_BYTES:
        return run_job(target, args, PARSE_DEADLINE_S, label)
    return _resolve(target)(*args)
