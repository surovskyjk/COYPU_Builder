"""Corridor surfaces by link code (T-179, contract 4): triangles between consecutive sections.

Between two consecutive sections of one region, each link that both hold under the same key becomes a quad of
two triangles. The `top` surface (finished ground, I6) takes the `top` links and every daylight link (`ditch`,
`slope`, `berm`); any other code takes its own links. A link that only one of the two sections holds (a ditch
that appears where the cut starts, a berm that appears with height) leaves a gap there. No surface joins a
section inside a structure's cleared range (flag 32, T-195): the surfaces stop at a bridge or a tunnel, as
the earthworks do (T-180).

A build that reused sections of the one before (`sweep.Rebuild`) names the chunks whose meshes changed
(`changed_chunks`), so a client refetches only those.

The chunks are cut by station like `alignment.track_mesh`: every `chunk_length_m` from the first section. Each
chunk's vertices are relative to its tile origin, the rounded point of its middle section's axis, in domain
(E, N, H) and float64; the server maps them to Godot axes and float32 for the wire. Triangles are
counter-clockwise seen from the side their normal points to, and each quad's normal points up where it is not
vertical. Pure numpy.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_STRUCTURE
from coypu_design.sections.evaluate import DAYLIGHT_CODES, TOP_CODE, CrossSection

DEFAULT_CHUNK_LENGTH_M: Final = 250.0


@dataclass(frozen=True, eq=False)
class SurfaceChunk:
    code: str
    chunk_index: int
    station_start: float
    station_end: float
    tile_origin: np.ndarray  # (3,) E, N, H
    vertices: np.ndarray  # (n, 3) float64, relative to tile_origin, domain axes
    normals: np.ndarray  # (n, 3) float64, unit
    uvs: np.ndarray  # (n, 2) float64: (offset, station - station_start)
    indices: np.ndarray  # (m,) int32 triangles, counter-clockwise seen from the normal's side


def _codes_of(code: str) -> frozenset[str]:
    return frozenset({TOP_CODE, *DAYLIGHT_CODES}) if code == TOP_CODE else frozenset({code})


def surface_codes(sections: Sequence[CrossSection]) -> tuple[str, ...]:
    """The surfaces a corridor has: `top` when it has finished ground, and every other link code."""
    codes: set[str] = set()
    for section in sections:
        codes.update(section.link_code)
    if codes & set(DAYLIGHT_CODES):
        codes.add(TOP_CODE)
    return tuple(sorted(codes))


def _world(section: CrossSection, index: np.ndarray) -> np.ndarray:
    offset = section.offset[index]
    e = section.centre[0] + offset * section.across[0]
    n = section.centre[1] + offset * section.across[1]
    return np.column_stack([e, n, section.height[index]])


def _quads(a: CrossSection, b: CrossSection, codes: frozenset[str]) -> tuple[np.ndarray, np.ndarray]:
    """The quads between two sections, one per link both hold under the same key: (q, 4, 3) world corners in
    the order a0, a1, b1, b0, and (q, 4) their offsets. Quads with a corner that is not finite are dropped."""
    keys_b = {key: j for j, key in enumerate(b.link_key) if b.link_code[j] in codes}
    pairs = [
        (i, keys_b[key]) for i, key in enumerate(a.link_key) if a.link_code[i] in codes and key in keys_b
    ]
    if not pairs:
        return np.empty((0, 4, 3)), np.empty((0, 4))
    ia = np.array([i for i, _ in pairs])
    ib = np.array([j for _, j in pairs])
    ends = (a.links[ia, 0], a.links[ia, 1], b.links[ib, 1], b.links[ib, 0])
    quads = np.stack([_world(a, ends[0]), _world(a, ends[1]), _world(b, ends[2]), _world(b, ends[3])], axis=1)
    offsets = np.column_stack([a.offset[ends[0]], a.offset[ends[1]], b.offset[ends[2]], b.offset[ends[3]]])
    keep = np.all(np.isfinite(quads), axis=(1, 2))
    return quads[keep], offsets[keep]


def chunk_count(sections: Sequence[CrossSection], chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M) -> int:
    """How many chunks a corridor's surfaces have: one per `chunk_length_m` from the first section."""
    if not chunk_length_m > 0.0:
        raise ValueError(f"chunk_length_m must be above 0, got {chunk_length_m}")
    if len(sections) < 2:
        return 0
    return max(1, int(np.ceil((sections[-1].station - sections[0].station) / chunk_length_m)))


def _bounds(sections: Sequence[CrossSection], count: int, chunk_length_m: float) -> np.ndarray:
    bounds = sections[0].station + np.arange(count + 1) * chunk_length_m
    bounds[-1] = sections[-1].station
    return bounds


def _pairs(
    sections: Sequence[CrossSection], bounds: np.ndarray
) -> list[tuple[int, CrossSection, CrossSection]]:
    """The consecutive sections a surface joins, each with its chunk: two sections of one region at two
    stations, neither inside a structure's cleared range (flag 32, T-195), so the surfaces stop at a bridge or
    a tunnel as the earthworks do."""
    count = len(bounds) - 1
    found = []
    for a, b in zip(sections[:-1], sections[1:], strict=True):
        if a.region != b.region or not b.station > a.station:
            continue
        if (a.flags | b.flags) & FLAG_STRUCTURE:
            continue
        middle = (a.station + b.station) / 2.0
        index = min(count - 1, max(0, int(np.searchsorted(bounds, middle, side="right")) - 1))
        found.append((index, a, b))
    return found


def _middle(sections: Sequence[CrossSection], at: np.ndarray, lo: float, hi: float) -> CrossSection:
    return sections[min(len(sections) - 1, int(np.searchsorted(at, (lo + hi) / 2.0)))]


def chunk_members(
    sections: Sequence[CrossSection], chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M
) -> tuple[tuple[float, float, tuple[CrossSection, ...]], ...]:
    """What each chunk of every surface is made of: its station range and the sections its triangles and its
    tile origin come from, in order. Two builds whose chunk holds the same section objects over the same range
    have the same mesh there, whatever the surface."""
    count = chunk_count(sections, chunk_length_m)
    if count == 0:
        return ()
    bounds = _bounds(sections, count, chunk_length_m)
    members: list[list[CrossSection]] = [[] for _ in range(count)]
    for index, a, b in _pairs(sections, bounds):
        members[index].extend((a, b))
    at = np.array([s.station for s in sections])
    out = []
    for index in range(count):
        lo, hi = float(bounds[index]), float(bounds[index + 1])
        out.append((lo, hi, (*members[index], _middle(sections, at, lo, hi))))
    return tuple(out)


def changed_chunks(
    previous: Sequence[CrossSection],
    sections: Sequence[CrossSection],
    chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M,
) -> tuple[int, ...]:
    """The chunks of `sections` whose meshes differ from those of `previous`, a build this one reused sections
    of (`sweep.Rebuild`): a chunk is unchanged only when it spans the same stations from the same section
    objects. A chunk `previous` does not have is changed."""
    old = chunk_members(previous, chunk_length_m)
    new = chunk_members(sections, chunk_length_m)
    changed = []
    for index, (lo, hi, members) in enumerate(new):
        if index >= len(old):
            changed.append(index)
            continue
        old_lo, old_hi, old_members = old[index]
        same = (
            lo == old_lo
            and hi == old_hi
            and len(members) == len(old_members)
            and all(a is b for a, b in zip(members, old_members, strict=True))
        )
        if not same:
            changed.append(index)
    return tuple(changed)


def surface_chunks(
    sections: Sequence[CrossSection],
    code: str,
    chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M,
    chunk_index: int | None = None,
) -> tuple[SurfaceChunk, ...]:
    """The mesh chunks of one surface, or only the chunk `chunk_index`. A chunk is listed even with no
    triangle, so its index is stable along the corridor."""
    count = chunk_count(sections, chunk_length_m)
    if count == 0:
        return ()
    if chunk_index is not None and not 0 <= chunk_index < count:
        raise ValueError(f"chunk_index {chunk_index} is not a chunk of this corridor, which has {count}")
    codes = _codes_of(code)
    bounds = _bounds(sections, count, chunk_length_m)
    at = np.array([s.station for s in sections])
    joined: Sequence[CrossSection] = sections
    if chunk_index is not None:
        # One chunk's pairs lie between the sections around its bounds: only those are paired.
        first = max(0, int(np.searchsorted(at, bounds[chunk_index], side="left")) - 1)
        last = min(len(sections), int(np.searchsorted(at, bounds[chunk_index + 1], side="right")) + 1)
        joined = sections[first:last]
    pairs: list[list[tuple[CrossSection, CrossSection]]] = [[] for _ in range(count)]
    for index, a, b in _pairs(joined, bounds):
        pairs[index].append((a, b))
    chunks = []
    for index in range(count) if chunk_index is None else (chunk_index,):
        quads, offsets, stations = [], [], []
        for a, b in pairs[index]:
            q, o = _quads(a, b, codes)
            if len(q):
                quads.append(q)
                offsets.append(o)
                stations.append(np.tile([a.station, a.station, b.station, b.station], (len(q), 1)))
        lo, hi = float(bounds[index]), float(bounds[index + 1])
        mid = _middle(sections, at, lo, hi)
        level = float(np.nanmean(mid.height)) if np.isfinite(mid.height).any() else 0.0
        origin = np.round(np.array([mid.centre[0], mid.centre[1], level]))
        if not quads:
            chunks.append(_empty(code, index, lo, hi, origin))
            continue
        corners = np.concatenate(quads)
        normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 3] - corners[:, 0])
        down = normal[:, 2] < 0.0
        corners[down] = corners[down][:, [1, 0, 3, 2]]
        uv_off = np.concatenate(offsets)
        uv_off[down] = uv_off[down][:, [1, 0, 3, 2]]
        uv_st = np.concatenate(stations)
        normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 3] - corners[:, 0])
        length = np.linalg.norm(normal, axis=1, keepdims=True)
        normal = np.divide(normal, length, out=np.zeros_like(normal), where=length > 0.0)
        vertices = (corners - origin).reshape(-1, 3)
        normals = np.repeat(normal, 4, axis=0)
        uvs = np.column_stack([uv_off.reshape(-1), uv_st.reshape(-1) - lo])
        base = np.arange(len(corners))[:, None] * 4
        triangles = np.concatenate([base + [0, 1, 2], base + [0, 2, 3]], axis=1).reshape(-1)
        chunks.append(
            SurfaceChunk(
                code=code,
                chunk_index=index,
                station_start=lo,
                station_end=hi,
                tile_origin=origin,
                vertices=vertices,
                normals=normals,
                uvs=uvs,
                indices=triangles.astype(np.int32),
            )
        )
    return tuple(chunks)


def _empty(code: str, index: int, lo: float, hi: float, origin: np.ndarray) -> SurfaceChunk:
    return SurfaceChunk(
        code=code,
        chunk_index=index,
        station_start=lo,
        station_end=hi,
        tile_origin=origin,
        vertices=np.empty((0, 3)),
        normals=np.empty((0, 3)),
        uvs=np.empty((0, 2)),
        indices=np.empty(0, dtype=np.int32),
    )
