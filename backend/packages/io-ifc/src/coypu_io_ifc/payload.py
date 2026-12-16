"""The snapshot an IFC export child reads (T-224 A round 3, ADR 0003 addendum).

A snapshot holds thousands of small objects. Pickling it in one call holds the GIL for about a second,
which stalls the event loop. `write` pickles the head of the value in one call, with the objects `is_chunk`
names left out as references, then pickles each of those objects on its own, checking the token between
them, so the GIL is given back between objects. `read` rebuilds the value in the child. The parent writes
the file into a directory of its own, and the child it starts reads it, so only the file's path crosses
the pipe.

The file is a pickle, so it is read only from the directory the parent created for it. The parent removes
that directory when the job ends, whether it succeeds, fails or is cancelled.
"""

from __future__ import annotations

import io
import pickle
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

from coypu_io_ifc.errors import refuse
from coypu_kernel.cancel import CancelToken

_MAGIC = b"CIP1"
_SIZE = struct.Struct("<Q")
_COUNT = struct.Struct("<Q")


def write(value: object, path: Path, is_chunk: Callable[[object], bool], token: CancelToken) -> int:
    """Writes `value` to `path` and returns its size. The objects `is_chunk` names are pickled one by one."""
    chunks: list[object] = []
    index: dict[int, int] = {}

    class _Pickler(pickle.Pickler):
        def persistent_id(self, obj: Any) -> int | None:
            if not is_chunk(obj):
                return None
            key = id(obj)
            if key not in index:
                index[key] = len(chunks)
                chunks.append(obj)
            return index[key]

    head = io.BytesIO()
    _Pickler(head, protocol=pickle.HIGHEST_PROTOCOL).dump(value)
    pieces: list[bytes] = []
    for obj in chunks:
        token.check()
        pieces.append(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL))
    token.check()
    total = 0
    with path.open("wb") as out:
        for block in (_MAGIC, _SIZE.pack(len(head.getvalue())), head.getvalue(), _COUNT.pack(len(pieces))):
            out.write(block)
            total += len(block)
        for piece in pieces:
            out.write(_SIZE.pack(len(piece)))
            out.write(piece)
            total += _SIZE.size + len(piece)
    return total


def read(path: Path) -> object:
    """The value `write` put at `path`. Every length is checked against the file before it is used."""
    data = memoryview(path.read_bytes())
    if bytes(data[:4]) != _MAGIC:
        raise refuse("ifc.snapshot_not_a_snapshot")
    position = len(_MAGIC)

    def take(size: int) -> memoryview:
        nonlocal position
        if size < 0 or position + size > len(data):
            raise refuse("ifc.snapshot_truncated")
        block = data[position : position + size]
        position += size
        return block

    (head_size,) = _SIZE.unpack(take(_SIZE.size))
    head = take(head_size)
    (count,) = _COUNT.unpack(take(_COUNT.size))
    objects = []
    for _ in range(count):
        (size,) = _SIZE.unpack(take(_SIZE.size))
        objects.append(pickle.loads(take(size)))

    class _Unpickler(pickle.Unpickler):
        def persistent_load(self, pid: int) -> object:
            if not 0 <= pid < len(objects):
                raise refuse("ifc.snapshot_missing_object")
            return objects[pid]

    return _Unpickler(io.BytesIO(bytes(head))).load()
