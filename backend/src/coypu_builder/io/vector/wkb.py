"""The header walk of a WKB blob, done before shapely reads it (T-150, F1).

GEOS parses nested geometries recursively, so a crafted blob nested thousands of levels deep would take the
process down. `check_wkb` walks the headers of a blob with an explicit stack and builds nothing. It refuses a
nesting deeper than `MAX_WKB_DEPTH`, a count that overruns the blob, a truncated blob, an unknown type, and a
feature whose vertices, summed from the headers, pass `MAX_FEATURE_VERTICES`. Each refusal is a plain
`ValueError`, raised before any shapely call.

Both byte orders are read, and both the ISO type codes (1001 is PointZ) and the EWKB flags (0x80000000 for Z,
0x40000000 for M, 0x20000000 for an SRID) are understood.
"""

from __future__ import annotations

import struct

from coypu_builder.domain.context import check_feature_vertices

MAX_WKB_DEPTH = 8  # the deepest nesting of geometries: a point inside seven collections is depth 8
MAX_WKB_GEOMETRIES = 1_000_000  # per feature: a bound on the walk of a blob of empty geometries
_EWKB_Z = 0x80000000
_EWKB_M = 0x40000000
_EWKB_SRID = 0x20000000
_EWKB_FLAGS = 0xE0000000
_BASE_MASK = 0x0FFFFFFF
_POINT = 1
_LINESTRING = 2
_POLYGON = 3
_CIRCULAR_STRING = 8
_TRIANGLE = 17
_RINGED = frozenset({_POLYGON, _TRIANGLE})
_RUNS = frozenset({_POINT, _LINESTRING, _CIRCULAR_STRING})
# Types whose children are full geometries with their own headers: collections, multi-geometries, and the
# curve and surface types that hold such children.
_COMPOSITE = frozenset({4, 5, 6, 7, 9, 10, 11, 12, 15, 16})
_KNOWN = _RUNS | _RINGED | _COMPOSITE
_HEADER_BYTES = 5  # byte order and type code: the smallest geometry on the wire is a header with no body


def _truncated() -> ValueError:
    return ValueError("a geometry in the file is truncated: its WKB is shorter than its header declares")


def _u32(view: memoryview, offset: int, endian: str, size: int) -> int:
    if offset + 4 > size:
        raise _truncated()
    return int(struct.unpack_from(endian + "I", view, offset)[0])


def _header(view: memoryview, offset: int, size: int) -> tuple[str, int, int, int]:
    """The byte order, base type, coordinate size in bytes and offset after the header of one geometry."""
    if offset + _HEADER_BYTES > size:
        raise _truncated()
    order = view[offset]
    if order == 1:
        endian = "<"
    elif order == 0:
        endian = ">"
    else:
        raise ValueError(f"a geometry in the file has byte order {order}, which is neither 0 nor 1")
    code = _u32(view, offset + 1, endian, size)
    offset += _HEADER_BYTES
    if code & _EWKB_FLAGS:
        has_z = bool(code & _EWKB_Z)
        has_m = bool(code & _EWKB_M)
        if code & _EWKB_SRID:
            offset += 4
            if offset > size:
                raise _truncated()
        base = code & _BASE_MASK
    else:
        dimension, base = divmod(code, 1000)
        if dimension > 3:
            raise ValueError(f"a geometry in the file has WKB type {code}, which the readers do not read")
        has_z = dimension in (1, 3)
        has_m = dimension in (2, 3)
    if base not in _KNOWN:
        raise ValueError(f"a geometry in the file has WKB type {code}, which the readers do not read")
    point_bytes = 8 * (2 + int(has_z) + int(has_m))
    return endian, base, point_bytes, offset


def check_wkb(wkb: bytes | bytearray | memoryview) -> None:
    """Refuse a WKB blob that nests too deep, overruns its counts, or holds too many vertices. Returns nothing
    when the headers are sound; the geometry itself is then read by shapely."""
    view = memoryview(wkb).cast("B")
    size = len(view)
    stack: list[list[int]] = []  # [children not yet started, depth of each child]
    offset = 0
    depth = 1
    vertices = 0
    geometries = 0
    while True:
        geometries += 1
        if depth > MAX_WKB_DEPTH:
            raise ValueError(f"a geometry in the file is nested deeper than {MAX_WKB_DEPTH} levels")
        if geometries > MAX_WKB_GEOMETRIES:
            raise ValueError(f"a feature has more than {MAX_WKB_GEOMETRIES} geometries")
        endian, base, point_bytes, offset = _header(view, offset, size)
        if base == _POINT:
            if point_bytes > size - offset:
                raise _truncated()
            vertices += 1
            check_feature_vertices(vertices)
            offset += point_bytes
        elif base in _RUNS:
            count = _u32(view, offset, endian, size)
            offset += 4
            if count * point_bytes > size - offset:
                raise _truncated()
            vertices += count
            check_feature_vertices(vertices)
            offset += count * point_bytes
        elif base in _RINGED:
            rings = _u32(view, offset, endian, size)
            offset += 4
            if rings * 4 > size - offset:
                raise _truncated()
            for _ in range(rings):
                count = _u32(view, offset, endian, size)
                offset += 4
                if count * point_bytes > size - offset:
                    raise _truncated()
                vertices += count
                check_feature_vertices(vertices)
                offset += count * point_bytes
        else:
            children = _u32(view, offset, endian, size)
            offset += 4
            if children * _HEADER_BYTES > size - offset:
                raise _truncated()
            if children:
                stack.append([children, depth + 1])
        while stack and stack[-1][0] == 0:
            stack.pop()
        if not stack:
            return
        stack[-1][0] -= 1
        depth = stack[-1][1]
