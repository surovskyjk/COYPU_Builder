"""Corridor surfaces by link code (T-179, contract 4): triangles between consecutive sections.

Between two consecutive sections of one region, each link that both hold under the same key becomes a quad of
two triangles. The `top` surface (finished ground, I6) takes the `top` links and every daylight link (`ditch`,
`slope`, `berm`); any other code takes its own links. A link that only one of the two sections holds (a ditch
that appears where the cut starts, a berm that appears with height) leaves a gap there, but where the other
section holds its two end points in one place, as where two ballast beds part (T-320): the surface closes to
that point. No surface joins a
section inside a structure's cleared range (flag 32, T-195): the surfaces stop at a bridge or a tunnel, as
the earthworks do (T-180).

**Chunks (ADR 0018 §6, T-205 B).** A surface is cut into chunks by station. A `ChunkPlan` holds the chunks'
station bounds and a key per chunk. A fresh plan cuts every `chunk_length_m` from the first section, with keys
0, 1, 2 and so on. A plan carried through an edit (`mapped_plan`) keeps every chunk the edit's span does not
touch: it keeps its key and its bounds, moved by the span's change in length beyond the span (ADR 0015 §6).
The span's own chunks, and the chunks it leaves short or long, are cut again with new keys, and the rule of
`MIN_CHUNK_FRACTION` and `MAX_CHUNK_FRACTION` then applies to every chunk but the last. The client names
chunks by key, so an unchanged chunk keeps its key and its mesh across an edit.

A build that reused sections of the one before (`sweep.Rebuild`) names the chunks whose meshes changed
(`changed_chunks`), so a client refetches only those. Each chunk's vertices are relative to its tile origin,
the rounded point of its middle section's axis, in domain (E, N, H) and float64; the server maps them to Godot
axes and float32 for the wire. Triangles are counter-clockwise seen from the side their normal points to, and
each quad's normal points up where it is not vertical. Pure numpy.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_STRUCTURE
from coypu_design.sections.evaluate import (
    CLOSED_LINK_M,
    DAYLIGHT_CODES,
    STATION_TOL_M,
    TOP_CODE,
    CrossSection,
)

DEFAULT_CHUNK_LENGTH_M: Final = 250.0
MIN_CHUNK_FRACTION: Final = 0.5
"""A chunk shorter than this share of its plan's length is merged into a neighbour; the last one is exempt."""
MAX_CHUNK_FRACTION: Final = 2.0
"""A chunk longer than this share of its plan's length is split into equal parts."""

CHECKPOINT_JOINS: Final = 256
"""Joins, or sections whose world points are computed, between two calls of a `region_surface_areas`
checkpoint (a job's cancel is seen within that many)."""


@dataclass(frozen=True, eq=False)
class SurfaceChunk:
    code: str
    chunk_index: int  # the chunk's key
    station_start: float
    station_end: float
    tile_origin: np.ndarray  # (3,) E, N, H
    vertices: np.ndarray  # (n, 3) float64, relative to tile_origin, domain axes
    normals: np.ndarray  # (n, 3) float64, unit
    uvs: np.ndarray  # (n, 2) float64: (offset, station - station_start)
    indices: np.ndarray  # (m,) int32 triangles, counter-clockwise seen from the normal's side


@dataclass(frozen=True)
class ChunkPlan:
    """The chunks of a corridor's surfaces: `len(keys) + 1` station bounds and one key per chunk, in station
    order. Keys are never reused along an edit lineage (`next_key` is the next unused one)."""

    length_m: float
    bounds: tuple[float, ...]
    keys: tuple[int, ...]
    next_key: int

    def position(self, key: int) -> int:
        try:
            return self.keys.index(key)
        except ValueError:
            raise ValueError(
                f"chunk_index {key} is not a chunk of this corridor, which has {len(self.keys)} chunks"
            ) from None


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
    corners = [(*a.links[i], *b.links[j][::-1]) for i, j in pairs]
    corners += [points for code, points in _closings(a, b) if code in codes]
    if not corners:
        return np.empty((0, 4, 3)), np.empty((0, 4))
    ends = tuple(np.array(corners).T)
    quads = np.stack([_world(a, ends[0]), _world(a, ends[1]), _world(b, ends[2]), _world(b, ends[3])], axis=1)
    offsets = np.column_stack([a.offset[ends[0]], a.offset[ends[1]], b.offset[ends[2]], b.offset[ends[3]]])
    keep = np.all(np.isfinite(quads), axis=(1, 2))
    return quads[keep], offsets[keep]


def _closings(a: CrossSection, b: CrossSection) -> list[tuple[str, tuple[int, int, int, int]]]:
    """The links that only one of two sections lays, where the other holds both their points in one place: the
    link's code and the quad's points, `(a0, a1, b1, b0)`, two of which are one (T-320)."""
    if a.link_key is b.link_key or a.link_key == b.link_key:
        return []
    found = []
    for near, far, turned in ((a, b, False), (b, a, True)):
        held = set(far.link_key)
        at = None
        for j, (key, code) in enumerate(zip(near.link_key, near.link_code, strict=True)):
            if key in held or code in DAYLIGHT_CODES:
                continue
            at = {name: k for k, name in enumerate(far.key)} if at is None else at
            own = near.links[j].tolist()
            other = [at.get(near.key[k], -1) for k in own]
            if min(other) < 0 or not _one_place(far, *other):
                continue
            quad = (*other, *own[::-1]) if turned else (*own, *other[::-1])
            found.append((code, quad))
    return found


def _one_place(section: CrossSection, i: int, j: int) -> bool:
    return (
        abs(section.offset[i] - section.offset[j]) <= CLOSED_LINK_M
        and abs(section.height[i] - section.height[j]) <= CLOSED_LINK_M
    )


def chunk_count(sections: Sequence[CrossSection], chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M) -> int:
    """How many chunks a corridor's surfaces have when cut fresh: one per `chunk_length_m` from the first
    section. A remainder past the last full chunk that holds the middle of no pair of sections is folded into
    that chunk (T-262, as F279 was fixed for the track): a corridor a hair longer than a chunk would otherwise
    end in a chunk with no triangle."""
    if not chunk_length_m > 0.0:
        raise ValueError(f"chunk_length_m must be above 0, got {chunk_length_m}")
    if len(sections) < 2:
        return 0
    first = sections[0].station
    count = max(1, int(np.ceil((sections[-1].station - first) / chunk_length_m)))
    last_middle = 0.5 * (sections[-2].station + sections[-1].station)
    if count > 1 and last_middle < first + (count - 1) * chunk_length_m:
        count -= 1
    return count


def _fresh_bounds(sections: Sequence[CrossSection], count: int, chunk_length_m: float) -> np.ndarray:
    bounds = sections[0].station + np.arange(count + 1) * chunk_length_m
    bounds[-1] = sections[-1].station
    return bounds


def fresh_plan(sections: Sequence[CrossSection], chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M) -> ChunkPlan:
    """The plan a build with no previous one has: every `chunk_length_m` from the first section, keyed by
    position. Two builds of the same sections give the same plan."""
    count = chunk_count(sections, chunk_length_m)
    if count == 0:
        return ChunkPlan(float(chunk_length_m), (), (), 0)
    bounds = _fresh_bounds(sections, count, chunk_length_m)
    return ChunkPlan(float(chunk_length_m), tuple(float(b) for b in bounds), tuple(range(count)), count)


def _pieces(lo: float, hi: float, length: float) -> list[tuple[float, float]]:
    """`[lo, hi]` cut into the fewest equal pieces of at most `length`."""
    if not hi - lo > STATION_TOL_M:
        return []
    count = max(1, math.ceil((hi - lo) / length - 1e-9))
    edges = lo + (hi - lo) * np.arange(count + 1) / count
    edges[-1] = hi
    return [(float(a), float(b)) for a, b in zip(edges[:-1], edges[1:], strict=True)]


def _normalised(items: list[list], length: float, next_key: int) -> tuple[list[list], int]:
    """Splits every chunk longer than `MAX_CHUNK_FRACTION` × length into equal parts, and merges every chunk
    shorter than `MIN_CHUNK_FRACTION` × length into a neighbour (the previous one, or the next for the first),
    keeping the neighbour's key. The last chunk may be short. Each merge removes one short chunk and a split
    makes only valid ones, so this ends."""
    low, high = MIN_CHUNK_FRACTION * length, MAX_CHUNK_FRACTION * length
    while len(items) > 1 or (items and items[0][1] - items[0][0] > high + STATION_TOL_M):
        found = None
        for i, (lo, hi, _key) in enumerate(items):
            size = hi - lo
            if size > high + STATION_TOL_M:
                found = ("split", i)
                break
            if size < low - STATION_TOL_M and i < len(items) - 1 and len(items) > 1:
                found = ("merge", i)
                break
        if found is None:
            break
        action, i = found
        if action == "merge":
            if i > 0:
                items[i - 1][1] = items[i][1]
                del items[i]
            else:
                items[1][0] = items[0][0]
                del items[0]
        else:
            lo, hi, key = items[i]
            count = math.ceil((hi - lo) / high - 1e-9)
            edges = lo + (hi - lo) * np.arange(count + 1) / count
            edges[-1] = hi
            parts = [[float(a), float(b), 0] for a, b in zip(edges[:-1], edges[1:], strict=True)]
            parts[0][2] = key
            for part in parts[1:]:
                part[2] = next_key
                next_key += 1
            items[i : i + 1] = parts
    return items, next_key


def mapped_plan(
    previous: ChunkPlan,
    sections: Sequence[CrossSection],
    span: tuple[float, float],
    delta: float,
) -> ChunkPlan:
    """The plan of `sections` carried from `previous` through an edit (ADR 0015 §6): the chunks wholly before
    `span` keep their keys and bounds, the chunks wholly after it keep their keys and move by `delta`, and the
    stretch between them is cut afresh with new keys. `span` and `delta` are as `sweep.Rebuild` gives them, in
    the new stations. A plan with no chunks or sections falls back to `fresh_plan`."""
    length = previous.length_m
    if len(sections) < 2 or not previous.keys:
        return fresh_plan(sections, length)
    a0, a1 = span[0], span[1] - delta
    before: list[list] = []
    after: list[list] = []
    for pos, key in enumerate(previous.keys):
        lo, hi = previous.bounds[pos], previous.bounds[pos + 1]
        if hi <= a0 + STATION_TOL_M:
            before.append([lo, hi, key])
        elif lo >= a1 - STATION_TOL_M:
            after.append([lo + delta, hi + delta, key])
    first, last = float(sections[0].station), float(sections[-1].station)
    r_lo = before[-1][1] if before else first
    r_hi = max(after[0][0] if after else last, r_lo)
    next_key = previous.next_key
    items = before
    for lo, hi in _pieces(r_lo, r_hi, length):
        items.append([lo, hi, next_key])
        next_key += 1
    items = items + after
    if not items:
        return fresh_plan(sections, length)
    items, next_key = _normalised(items, length, next_key)
    bounds = (float(items[0][0]), *(float(hi) for _lo, hi, _key in items))
    keys = tuple(int(key) for _lo, _hi, key in items)
    return ChunkPlan(length, bounds, keys, next_key)


def _joins(sections: Sequence[CrossSection], bounds: np.ndarray) -> list[tuple[int, int, int]]:
    """The consecutive pairs of sections a surface joins, as (chunk position, index, index + 1). Two sections
    of one region at two stations, neither inside a structure's cleared range (flag 32, T-195), so the
    surfaces stop at a bridge or a tunnel as the earthworks do. A pair belongs to the chunk its middle lies
    in."""
    count = len(bounds) - 1
    found = []
    for i in range(len(sections) - 1):
        a, b = sections[i], sections[i + 1]
        if a.region != b.region or not b.station > a.station:
            continue
        if (a.flags | b.flags) & FLAG_STRUCTURE:
            continue
        middle = (a.station + b.station) / 2.0
        pos = min(count - 1, max(0, int(np.searchsorted(bounds, middle, side="right")) - 1))
        found.append((pos, i, i + 1))
    return found


def _is_join(a: CrossSection, b: CrossSection) -> bool:
    """Whether two consecutive sections bound a surface piece: one region, increasing stations, and no
    structure's cleared range between them (the joins of `_joins`)."""
    return a.region == b.region and b.station > a.station and not (a.flags | b.flags) & FLAG_STRUCTURE


def _join_pairs(
    a: CrossSection, b: CrossSection, surfaces_of: dict[str, list[int]]
) -> list[tuple[int, int, int]]:
    """The link pairs of one join, as (surface index, link of `a`, link of `b`). For each surface, a link
    of `a`
    pairs with the last link of `b` that has its key under the surface's codes, as `_quads` pairs them."""
    last: dict[tuple[str, int], int] = {}
    for j, (key, code) in enumerate(zip(b.link_key, b.link_code, strict=True)):
        for surface in surfaces_of.get(code, ()):
            last[(key, surface)] = j
    found: list[tuple[int, int, int]] = []
    for i, (key, code) in enumerate(zip(a.link_key, a.link_code, strict=True)):
        for surface in surfaces_of.get(code, ()):
            j = last.get((key, surface))
            if j is not None:
                found.append((surface, i, j))
    return found


def region_surface_areas(
    sections: Sequence[CrossSection], checkpoint: Callable[[], None] | None = None
) -> dict[tuple[int, str], float]:
    """The area of each surface of each region (T-211 A, ADR 0027 §2): the triangles `surface_chunks` cuts
    between consecutive sections of one region, outside a structure's cleared range (the same joins). The
    key is (region, surface code), with the surface codes of `surface_codes`; a surface with no triangle in a
    region has no key. Each join's area is summed exactly with `math.fsum`.

    Vectorised over every quad of the corridor at once (T-211 Part B, F163): the link pairs are found per join
    in one pass, the corners are read from the sections' world points, which are computed once per section,
    and the areas are one numpy expression over all the pairs. A join's area per surface is a weighted count
    over its pairs, so the per-join sums carry float64 rounding only; `tests/test_section_areas.py` holds them
    to the per-quad reference within 1e-9 relative. `checkpoint`, when given, is called every
    `CHECKPOINT_JOINS` sections while their world points are computed and every `CHECKPOINT_JOINS` joins
    after that, so that a job can stop within a fraction of a second."""
    codes = surface_codes(sections)
    joins = [i for i in range(len(sections) - 1) if _is_join(sections[i], sections[i + 1])]
    if not codes or not joins:
        return {}
    surfaces_of: dict[str, list[int]] = {}
    for index, code in enumerate(codes):
        for link_code in _codes_of(code):
            surfaces_of.setdefault(link_code, []).append(index)
    used = sorted({k for i in joins for k in (i, i + 1)})
    first_point: dict[int, int] = {}
    links: dict[int, list[list[int]]] = {}
    worlds: list[np.ndarray] = []
    cursor = 0
    for n, k in enumerate(used):
        if checkpoint is not None and n % CHECKPOINT_JOINS == 0:
            checkpoint()  # the world points of every section: the longest stretch of a quantity run (T-267)
        section = sections[k]
        first_point[k] = cursor
        worlds.append(_world(section, np.arange(len(section.offset))))
        links[k] = section.links.tolist()
        cursor += len(section.offset)
    world = np.concatenate(worlds)
    rows: list[tuple[int, int, int, int, int, int]] = []
    known: dict[tuple, list[tuple[int, int, int]]] = {}  # a line has few distinct pairs of outlines
    for q, i in enumerate(joins):
        if checkpoint is not None and q % CHECKPOINT_JOINS == 0:
            checkpoint()
        base_a, base_b = first_point[i], first_point[i + 1]
        la, lb = links[i], links[i + 1]
        a, b = sections[i], sections[i + 1]
        outline = (a.link_key, a.link_code, b.link_key, b.link_code)
        matched = known.get(outline)
        if matched is None:
            matched = known[outline] = _join_pairs(a, b, surfaces_of)
        for surface, ia, jb in matched:
            rows.append(
                (q, surface, base_a + la[ia][0], base_a + la[ia][1], base_b + lb[jb][1], base_b + lb[jb][0])
            )
        for code, (a0, a1, b1, b0) in _closings(sections[i], sections[i + 1]):
            for surface in surfaces_of.get(code, ()):
                rows.append((q, surface, base_a + a0, base_a + a1, base_b + b1, base_b + b0))
    if not rows:
        return {}
    pairs = np.array(rows, dtype=np.int64)
    corners = world[pairs[:, 2:6]]
    keep = np.all(np.isfinite(corners), axis=(1, 2))
    pairs, corners = pairs[keep], corners[keep]
    if len(pairs) == 0:
        return {}
    first = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    second = np.linalg.norm(np.cross(corners[:, 2] - corners[:, 0], corners[:, 3] - corners[:, 0]), axis=1)
    area = 0.5 * (first + second)
    cells = pairs[:, 0] * len(codes) + pairs[:, 1]
    size = len(joins) * len(codes)
    sums = np.bincount(cells, weights=area, minlength=size)
    counts = np.bincount(cells, minlength=size)
    parts: dict[tuple[int, str], list[float]] = {}
    for cell in np.flatnonzero(counts):
        q, surface = divmod(int(cell), len(codes))
        parts.setdefault((sections[joins[q]].region, codes[surface]), []).append(float(sums[cell]))
    return {key: math.fsum(values) for key, values in parts.items()}


def _middle_index(stations: np.ndarray, bounds: np.ndarray, pos: int) -> int:
    return min(len(stations) - 1, int(np.searchsorted(stations, (bounds[pos] + bounds[pos + 1]) / 2.0)))


def _plan_or_fresh(
    sections: Sequence[CrossSection], chunk_length_m: float, plan: ChunkPlan | None
) -> ChunkPlan:
    return fresh_plan(sections, chunk_length_m) if plan is None else plan


def chunk_members(
    sections: Sequence[CrossSection],
    chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M,
    plan: ChunkPlan | None = None,
) -> tuple[tuple[float, float, tuple[CrossSection, ...]], ...]:
    """What each chunk of every surface is made of: its station range and the sections its triangles and its
    tile origin come from, in order."""
    plan = _plan_or_fresh(sections, chunk_length_m, plan)
    if not plan.keys:
        return ()
    bounds = np.array(plan.bounds)
    at = np.array([s.station for s in sections])
    members: list[list[CrossSection]] = [[] for _ in plan.keys]
    for pos, i, j in _joins(sections, bounds):
        members[pos].extend((sections[i], sections[j]))
    out = []
    for pos in range(len(plan.keys)):
        middle = sections[_middle_index(at, bounds, pos)]
        out.append((float(bounds[pos]), float(bounds[pos + 1]), (*members[pos], middle)))
    return tuple(out)


def changed_chunks(
    previous: Sequence[CrossSection],
    sections: Sequence[CrossSection],
    chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M,
    *,
    previous_plan: ChunkPlan | None = None,
    plan: ChunkPlan | None = None,
    fresh: Sequence[bool] | None = None,
) -> tuple[int, ...]:
    """The keys of the chunks of `plan` (of `sections`) whose meshes differ from those of `previous_plan` (of
    `previous`), a build this one reused sections of (`sweep.Rebuild`). A chunk is unchanged when its key is
    in the previous plan with the same length and none of its sections was evaluated afresh. `fresh` marks the
    fresh sections by index (the sweep's own mask). Without it, a section is fresh unless `previous` holds the
    same object."""
    old = _plan_or_fresh(previous, chunk_length_m, previous_plan)
    new = _plan_or_fresh(sections, chunk_length_m, plan)
    if fresh is None:
        held = {id(section) for section in previous}
        fresh = [id(section) not in held for section in sections]
    old_size = {key: old.bounds[pos + 1] - old.bounds[pos] for pos, key in enumerate(old.keys)}
    if not new.keys:
        return ()
    bounds = np.array(new.bounds)
    at = np.array([s.station for s in sections])
    members: list[list[int]] = [[] for _ in new.keys]
    for pos, i, j in _joins(sections, bounds):
        members[pos].extend((i, j))
    changed = []
    for pos, key in enumerate(new.keys):
        size = new.bounds[pos + 1] - new.bounds[pos]
        if key not in old_size or abs(old_size[key] - size) > STATION_TOL_M:
            changed.append(key)
            continue
        members[pos].append(_middle_index(at, bounds, pos))
        if any(fresh[k] for k in members[pos]):
            changed.append(key)
    return tuple(changed)


def surface_chunks(
    sections: Sequence[CrossSection],
    code: str,
    chunk_length_m: float = DEFAULT_CHUNK_LENGTH_M,
    chunk_index: int | None = None,
    plan: ChunkPlan | None = None,
) -> tuple[SurfaceChunk, ...]:
    """The mesh chunks of one surface, or only the chunk with key `chunk_index`. A chunk is listed even with
    no triangle, so its key is stable along the corridor. Without `plan` the chunks are cut fresh."""
    plan = _plan_or_fresh(sections, chunk_length_m, plan)
    if not plan.keys:
        return ()
    bounds = np.array(plan.bounds)
    if chunk_index is not None:
        positions: Sequence[int] = (plan.position(chunk_index),)
    else:
        positions = range(len(plan.keys))
    codes = _codes_of(code)
    at = np.array([s.station for s in sections])
    chunks = []
    for pos in positions:
        lo, hi = float(bounds[pos]), float(bounds[pos + 1])
        # One chunk's pairs lie between the sections around its bounds: only those are paired.
        first = max(0, int(np.searchsorted(at, bounds[pos], side="left")) - 1)
        last = min(len(sections), int(np.searchsorted(at, bounds[pos + 1], side="right")) + 1)
        joined = sections[first:last]
        quads, offsets, stations = [], [], []
        for p, i, j in _joins(joined, bounds):
            if p != pos:
                continue
            q, o = _quads(joined[i], joined[j], codes)
            if len(q):
                quads.append(q)
                offsets.append(o)
                start = joined[i].station
                stop = joined[j].station
                stations.append(np.tile([start, start, stop, stop], (len(q), 1)))
        mid = sections[_middle_index(at, bounds, pos)]
        level = float(np.nanmean(mid.height)) if np.isfinite(mid.height).any() else 0.0
        origin = np.round(np.array([mid.centre[0], mid.centre[1], level]))
        key = plan.keys[pos]
        if not quads:
            chunks.append(_empty(code, key, lo, hi, origin))
            continue
        corners = np.concatenate(quads)
        normal = _normals(corners)
        down = normal[:, 2] < 0.0
        corners[down] = corners[down][:, [1, 0, 3, 2]]
        uv_off = np.concatenate(offsets)
        uv_off[down] = uv_off[down][:, [1, 0, 3, 2]]
        uv_st = np.concatenate(stations)
        normal = _normals(corners)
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
                chunk_index=key,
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


def _normals(corners: np.ndarray) -> np.ndarray:
    """The normal of each quad at its first corner, or, of one that closes to a point there, at its last."""
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 3] - corners[:, 0])
    closed = np.all(corners[:, 1] == corners[:, 0], axis=1)
    normal[closed] = np.cross(
        corners[closed, 2] - corners[closed, 0], corners[closed, 3] - corners[closed, 0]
    )
    return normal


def _empty(code: str, key: int, lo: float, hi: float, origin: np.ndarray) -> SurfaceChunk:
    return SurfaceChunk(
        code=code,
        chunk_index=key,
        station_start=lo,
        station_end=hi,
        tile_origin=origin,
        vertices=np.empty((0, 3)),
        normals=np.empty((0, 3)),
        uvs=np.empty((0, 2)),
        indices=np.empty(0, dtype=np.int32),
    )
