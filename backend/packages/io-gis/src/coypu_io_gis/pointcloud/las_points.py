"""The points of a LAS or LAZ file, checked before they are read (T-314).

A scan comes from anywhere, so its header is not believed: `check_header` compares every count, offset and
size with the file there is, before `laspy` reads it and before memory is taken. A LAZ file's points are
compressed, so its count can only be checked as the points come: a file that ends early is refused then.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np

from coypu_io_gis.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

READ_POINTS = 1_000_000  # the points read at a time
MAX_POINTS = 20_000_000_000  # more than any display would be built for on one computer
MIN_HEADER = 227  # the header of LAS 1.2 and before
MIN_HEADER_14 = 375
_VLR_HEADER = 54
_EVLR_HEADER = 60
_MAX_VLRS = 100_000
_POINT_SIZES = {0: 20, 1: 28, 2: 26, 3: 34, 4: 57, 5: 63, 6: 30, 7: 36, 8: 38, 9: 59, 10: 67}
_COMPRESSED = 0x80


def _refuse(name: str, key: str, **args: Any) -> MessageError:
    return keyed(MESSAGES, key, name=name, **args)


def _damaged(name: str, detail: str) -> MessageError:
    return _refuse(name, "pointcloud.damaged", detail=detail)


def _check_extended(handle: BinaryIO, name: str, size: int, start: int, count: int) -> None:
    """The extended records after the points: each length is read, and must lie in the file."""
    if not count:
        return
    if count > _MAX_VLRS or start + count * _EVLR_HEADER > size:
        raise _damaged(name, f"{count} extended records at byte {start}")
    at = start
    for _ in range(count):
        handle.seek(at)
        head = handle.read(_EVLR_HEADER)
        if len(head) != _EVLR_HEADER:
            raise _damaged(name, f"an extended record at byte {at}")
        at += _EVLR_HEADER + struct.unpack_from("<Q", head, 20)[0]
        if at > size:
            raise _damaged(name, "an extended record that is longer than the file")


def _check_chunk_table(handle: BinaryIO, name: str, size: int, offset: int, count: int) -> None:
    """A LAZ file's chunk table: where the file says it is, and its number of chunks."""
    handle.seek(offset)
    head = handle.read(8)
    if len(head) != 8:
        raise _refuse(name, "pointcloud.cut")
    at = struct.unpack("<q", head)[0]
    if at == -1:  # written as a stream: the table's place is in the file's last eight bytes
        handle.seek(size - 8)
        at = struct.unpack("<q", handle.read(8))[0]
    if not offset + 8 <= at <= size - 8:
        raise _refuse(name, "pointcloud.cut")
    handle.seek(at)
    _version, chunks = struct.unpack("<II", handle.read(8))
    if chunks > count or chunks > size - offset:
        raise _damaged(name, f"{chunks} chunks for {count} points")


def check_header(path: Path, name: str) -> int:
    """The number of points the file says it holds, once its header agrees with the file. Raises a keyed
    `ValueError` that names what is wrong."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        head = handle.read(MIN_HEADER_14)
        if len(head) < MIN_HEADER or head[:4] != b"LASF":
            raise _refuse(name, "pointcloud.not_las")
        minor = head[25]
        header_size, offset, vlrs = struct.unpack_from("<HII", head, 94)
        point_format, record_length, count = struct.unpack_from("<BHI", head, 104)
        least = MIN_HEADER_14 if minor >= 4 else MIN_HEADER
        if len(head) < least or header_size < least or offset < header_size:
            raise _damaged(name, f"a header of {header_size} bytes with points at byte {offset}")
        if offset > size:
            raise _refuse(name, "pointcloud.bad_offset", offset=offset, size=size)
        if vlrs * _VLR_HEADER > offset - header_size:
            raise _damaged(name, f"{vlrs} records before the points")
        scales = struct.unpack_from("<3d", head, 131)
        offsets = struct.unpack_from("<3d", head, 155)
        if not all(math.isfinite(value) and value > 0.0 for value in scales):
            raise _refuse(name, "pointcloud.bad_scale", scale=", ".join(f"{value:g}" for value in scales))
        numbers = (*offsets, *struct.unpack_from("<6d", head, 179))
        if not all(math.isfinite(value) for value in numbers):
            raise _refuse(name, "pointcloud.bad_numbers")
        compressed = bool(point_format & _COMPRESSED)
        known = _POINT_SIZES.get(point_format & 0x3F)
        if known is None or record_length < known:
            raise _damaged(name, f"points of format {point_format} in records of {record_length} bytes")
        if minor >= 4:
            start, extended = struct.unpack_from("<QI", head, 235)
            count = struct.unpack_from("<Q", head, 247)[0]
            _check_extended(handle, name, size, start, extended)
        if count > MAX_POINTS:
            raise _refuse(name, "pointcloud.too_many", count=count, limit=MAX_POINTS)
        if not count:
            return 0
        if compressed:
            _check_chunk_table(handle, name, size, offset, count)
        elif offset + count * record_length > size:
            there = max(0, (size - offset) // record_length)
            raise _refuse(name, "pointcloud.false_count", count=count, there=there)
    return count


def las_form(path: Path) -> str:
    """ "laz" when the file's points are compressed, else "las", from its header."""
    with path.open("rb") as handle:
        head = handle.read(105)
    return "laz" if len(head) == 105 and head[104] & _COMPRESSED else "las"


@contextmanager
def refused_when_damaged(name: str) -> Iterator[None]:
    """Turns what the LAS library and the decompressor raise for a damaged file into a keyed refusal."""
    import laspy

    try:
        yield
    except MessageError:
        raise
    except (laspy.errors.LaspyException, ValueError, OSError, EOFError, RuntimeError) as exc:
        raise _damaged(name, str(exc)) from exc
    except BaseException as exc:
        # the decompressor reports a damaged file as its own exception, which need not be an `Exception`
        if type(exc).__name__ == "LazrsError" or type(exc).__module__.startswith(("lazrs", "pyo3", "laszip")):
            raise _damaged(name, str(exc)) from None
        raise


def las_blocks(
    path: Path, name: str, check: Callable[[int], None]
) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]]:
    """(xyz f8, class u1, intensity u2, rgb u2 or None) per block, in the file's own coordinates. `check` is
    called with the points of each block. Raises a keyed `ValueError` for a file that cannot be read whole."""
    import laspy

    count = check_header(path, name)
    done = 0
    with refused_when_damaged(name), laspy.open(path, read_evlrs=False) as reader:
        coloured = {"red", "green", "blue"} <= set(reader.header.point_format.dimension_names)
        while done < count:
            wanted = min(READ_POINTS, count - done)
            chunk = reader.read_points(wanted)
            if len(chunk) != wanted:
                raise _refuse(name, "pointcloud.false_count", count=count, there=done + len(chunk))
            xyz = np.column_stack(
                [np.asarray(axis, dtype=np.float64) for axis in (chunk.x, chunk.y, chunk.z)]
            )
            rgb = None
            if coloured:
                rgb = np.column_stack([np.asarray(c) for c in (chunk.red, chunk.green, chunk.blue)])
            yield (
                xyz,
                np.asarray(chunk.classification, dtype=np.uint8),
                np.asarray(chunk.intensity, dtype=np.uint16),
                rgb,
            )
            done += wanted
            check(wanted)
