"""Objects as the gauge and clash checks read them (T-203, ADR 0021 and ADR 0022), and their geometry.

A `CheckObject` is one placed or generated object, one structure, or one platform, as numbers: the server
builds it from the document, and this package never reads a mesh or a blob. Its geometry is one of:

- `boxes`: oriented boxes in project coordinates (E, N, H), float64: a centre, three orthonormal axes and
  three half extents. An object has one box per primitive of each item its assembly flattens to, so a
  cantilever over the track is not the box of the whole mast. A box holds the convex outline of its primitive
  (`solids.Hull`, T-292), which the gauge check cuts; the box is its first test, and the clash check's solid;
- `profile`: a closed polygon `(y, z)` in a design's track frame, swept between two stations of that design. A
  platform and a structure are profiles, so they follow the track's curve and cant.

`stations` holds, for each design whose axis the object comes within `NEAR_M` (10 m) of in plan, the station
range it occupies there. The checks use it to find what lies near a design and which pairs may meet, and an
issue on an object takes its station range from it.

The geometry here is what the checks need:
- `Projector`: points projected onto a design's axis in plan, seeded every 5 m and refined by Newton's method
  (`lrs.project_xy`'s method, on samples kept per alignment);
- `object_stations`: an object's station range on a design and its plan distance from the axis;
- `cut`: an object's cross-section in the plane normal to the track at a station, as `(y, z)` polygons in that
  station's track frame (`lrs.frames`, so the cant's roll is in it);
- `signed_distance`: the distance between two polygons, negative by the depth of their overlap;
- `box_penetration`: the separating-axis test of two oriented boxes over all 15 axes, giving the depth of
their
  overlap.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Final, Protocol

import numpy as np

from coypu_design.checks.solids import ON_PLANE_M, Hull, cut_corners, hull_in, primitive_corners
from coypu_design.placement.glyphs import text_faces
from coypu_design.placement.item import Primitive, ResolvedItem
from coypu_design.placement.pose import IDENTITY, Transform, as_matrix, as_tuple
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import TrackFrames, frames

PLACED: Final = "placed"
GENERATED: Final = "generated"
STRUCTURE: Final = "structure"
PLATFORM: Final = "platform"
KINDS: Final = (PLACED, GENERATED, STRUCTURE, PLATFORM)

NEAR_M: Final = 10.0
"""An object within this plan distance of a design's axis has a station range on it."""
CUT_STEP_M: Final = 1.0
"""The largest step between two cross-sections of an object along a track."""
PROFILE_SAMPLE_M: Final = 10.0
"""The step a profile is sampled at to find the other designs it comes near."""
SEED_STEP_M: Final = 5.0
CELL_M: Final = 25.0
"""The plan grid the samples of an axis are hashed in: a point's nearest sample is in its cell or one beside
it when the point is within `CELL_M` of the axis."""
CURVED_EPS: Final = 1e-12
EDGE_SAMPLES: Final = 8
"""Points along each polygon edge whose depth inside the other polygon is measured, besides its corners."""
PARALLEL_EPS: Final = 1e-9
"""Two box edges whose cross product is shorter than this are parallel: their cross axis is skipped."""
MIN_SCALE: Final = 0.5
MAX_SCALE: Final = 2.0
_CHUNK: Final = 512
_CELL_OFFSET: Final = 1 << 30
_CELL_SPAN: Final = 1 << 31
_NEIGHBOURS: Final = np.array([(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)], dtype=np.int64)

Vec3 = tuple[float, float, float]
Point2 = tuple[float, float]

_EDGES: Final = np.array(
    [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]]
)
_SIGNS: Final = np.array([[(i >> k & 1) * 2 - 1 for k in range(3)] for i in range(8)], dtype=np.float64)
"""The sign of each half extent at each of a box's 8 corners: corner i takes axis k at `+half` when bit k of i
is set. `_EDGES` joins the corners that differ in one bit."""


@dataclass(frozen=True)
class Box:
    """An oriented box in project coordinates: its centre, three orthonormal axes and the half extent along
    each, in metres. `hull` is the convex outline of what fills it (T-292), None when that is the box."""

    centre: Vec3
    axes: tuple[Vec3, Vec3, Vec3]
    half: Vec3
    hull: Hull | None = field(default=None, compare=False)


@dataclass(frozen=True)
class SweptProfile:
    """A closed polygon `(y, z)` in the track frame of `design_id`, swept from `s_from` to `s_to`."""

    design_id: str
    s_from: float
    s_to: float
    polygon: tuple[Point2, ...]


@dataclass(frozen=True)
class LocalBox:
    """The bounds of one primitive in its item's frame: the box `[lo, hi]` in the frame `transform` places in
    the item's frame, and the primitive's convex `hull` in it, None when that is the box."""

    transform: Transform
    lo: Vec3
    hi: Vec3
    hull: Hull | None = None


@dataclass(frozen=True, eq=False)
class CheckObject:
    """One object as the gauge and clash checks read it.

    `kind` is `placed`, `generated`, `structure` or `platform`; `category` its item's catalogue kind (a
    structure's family kind); `group` the assembly instance or generator it belongs to, or None; `contacts`
    the ids it is meant to touch. Its geometry is its `boxes` or its `profile`. `stations` maps each design it
    comes within `NEAR_M` of to the `(s_from, s_to)` it occupies there. `role` is what a layout rule placed
    it as. `on_track` is the design it is meant to stand on (a buffer stop, a crossing's deck), or None: the
    gauge check does not hold it against that track, nor the clash check against the bridge that carries
    it."""

    id: str
    guid: str
    kind: str
    category: str
    group: str | None = None
    contacts: frozenset[str] = frozenset()
    boxes: tuple[Box, ...] = ()
    profile: SweptProfile | None = None
    stations: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    role: str = ""
    on_track: str | None = None

    @cached_property
    def arrays(self) -> BoxArrays:
        return box_arrays(self.boxes)

    @cached_property
    def aabb(self) -> np.ndarray | None:
        """The axis-aligned bounds `[[min E, N, H], [max E, N, H]]` of its boxes; None for a profile."""
        if not self.boxes:
            return None
        arrays = self.arrays
        reach = np.abs(arrays.axes * arrays.half[:, :, None]).sum(axis=1)
        return np.stack([(arrays.centres - reach).min(axis=0), (arrays.centres + reach).max(axis=0)])


@dataclass(frozen=True, eq=False)
class BoxArrays:
    """Boxes as arrays: centres (n, 3), axes (n, 3, 3) with `axes[i, k]` the k-th axis of box i, half extents
    (n, 3), and each box's hull (n objects, None for a box that is its own), None when no box has one."""

    centres: np.ndarray
    axes: np.ndarray
    half: np.ndarray
    hulls: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self.centres)

    def take(self, index: np.ndarray) -> BoxArrays:
        hulls = None if self.hulls is None else self.hulls[index]
        return BoxArrays(self.centres[index], self.axes[index], self.half[index], hulls)

    def solid(self, index: int) -> np.ndarray:
        """The corners (m, 3) in project coordinates of the convex solid in box `index`: its hull's, else the
        box's own."""
        hull = None if self.hulls is None else self.hulls[index]
        points = _SIGNS * self.half[index] if hull is None else hull.points
        return self.centres[index] + points @ self.axes[index]

    def solids(self) -> np.ndarray:
        """The corners (m, 3) of every solid."""
        return np.concatenate([self.solid(i) for i in range(len(self))]) if len(self) else np.zeros((0, 3))

    def corners(self) -> np.ndarray:
        """The 8 corners (n, 8, 3) of each box."""
        offsets = np.einsum("ck,nk,nkj->ncj", _SIGNS, self.half, self.axes)
        return self.centres[:, None, :] + offsets


_WORKED_OUT: Final = ("arrays", "aabb")


def derived(obj: CheckObject, **changes: object) -> CheckObject:
    """`dataclasses.replace` for a change that keeps the geometry: the copy keeps the arrays and bounds `obj`
    has worked out."""
    out = replace(obj, **changes)  # type: ignore[arg-type]
    if "boxes" not in changes and "profile" not in changes:
        for name in _WORKED_OUT:
            if name in obj.__dict__:
                out.__dict__[name] = obj.__dict__[name]
    return out


def boxed(arrays: BoxArrays, **fields: object) -> CheckObject:
    """An object of the boxes `arrays` holds, built from them (so it need not work them out again)."""
    axes = arrays.axes.tolist()
    boxes = tuple(
        Box(tuple(centre), (tuple(axis[0]), tuple(axis[1]), tuple(axis[2])), tuple(half), hull)  # type: ignore[arg-type]
        for centre, axis, half, hull in zip(
            arrays.centres.tolist(),
            axes,
            arrays.half.tolist(),
            [None] * len(arrays) if arrays.hulls is None else arrays.hulls,
            strict=True,
        )
    )
    obj = CheckObject(boxes=boxes, **fields)  # type: ignore[arg-type]
    obj.__dict__["arrays"] = arrays
    return obj


def box_arrays(boxes: Sequence[Box]) -> BoxArrays:
    if not boxes:
        return BoxArrays(np.zeros((0, 3)), np.zeros((0, 3, 3)), np.zeros((0, 3)))
    return BoxArrays(
        np.array([box.centre for box in boxes], dtype=np.float64),
        np.array([box.axes for box in boxes], dtype=np.float64),
        np.array([box.half for box in boxes], dtype=np.float64),
        hulls_of([box.hull for box in boxes]),
    )


def hulls_of(hulls: Sequence[Hull | None]) -> np.ndarray | None:
    """`BoxArrays.hulls` of the boxes' hulls in order."""
    if all(hull is None for hull in hulls):
        return None
    out = np.empty(len(hulls), dtype=object)
    out[:] = hulls
    return out


def concat(parts: Sequence[BoxArrays]) -> BoxArrays:
    if not parts:
        return box_arrays(())
    return BoxArrays(
        np.concatenate([part.centres for part in parts]),
        np.concatenate([part.axes for part in parts]),
        np.concatenate([part.half for part in parts]),
        None
        if all(part.hulls is None for part in parts)
        else np.concatenate(
            [np.full(len(part), None, dtype=object) if part.hulls is None else part.hulls for part in parts]
        ),
    )


# --- bounds ----------------------------------------------------------------------------------------------


def _vec(values: np.ndarray) -> Vec3:
    return (float(values[0]), float(values[1]), float(values[2]))


def primitive_bounds(primitive: Primitive) -> tuple[LocalBox, ...]:
    """A procedural primitive's bounds in its item's frame (`_extents`), each with the primitive's convex
    outline in it (T-292, `solids.primitive_corners`)."""
    if primitive.kind == "sweep":
        return _sweep_bounds(primitive)
    boxes = _extents(primitive)
    pieces = primitive_corners(primitive)
    if not pieces:
        return boxes
    return tuple(
        replace(box, hull=hull_in(points, np.asarray(box.lo), np.asarray(box.hi)))
        for box, points in zip(boxes, pieces, strict=True)
    )


def _extents(primitive: Primitive) -> tuple[LocalBox, ...]:
    """A procedural primitive's bounds in its item's frame, from its parameters: a box is itself, a cylinder
    its square prism, and an extrusion its profile's bounds along its length. The round solids and the plate
    of T-273 have the box of their extents, and a text the box of its letters. None for an imported model,
    whose bounds come from its stored mesh (`points_bounds`)."""
    if primitive.kind == "box":
        sx, sy, sz = primitive.size
        return (LocalBox(primitive.transform, (-sx / 2, -sy / 2, 0.0), (sx / 2, sy / 2, sz)),)
    if primitive.kind == "cylinder":
        r = primitive.radius
        return (LocalBox(primitive.transform, (-r, -r, 0.0), (r, r, primitive.height)),)
    if primitive.kind == "extrusion":
        u = [point[0] for point in primitive.profile]
        v = [point[1] for point in primitive.profile]
        return (LocalBox(primitive.transform, (0.0, min(u), min(v)), (primitive.length, max(u), max(v))),)
    if primitive.kind in ("frustum", "tube"):
        r = max(primitive.radius, primitive.radius_top)
        return (LocalBox(primitive.transform, (-r, -r, 0.0), (r, r, primitive.height)),)
    if primitive.kind == "sphere":
        top, bottom = primitive.polar
        r = primitive.radius * (1.0 if top <= math.pi / 2 <= bottom else max(math.sin(top), math.sin(bottom)))
        low, high = primitive.radius * math.cos(bottom), primitive.radius * math.cos(top)
        return (LocalBox(primitive.transform, (-r, -r, low), (r, r, high)),)
    if primitive.kind == "plate":
        y = [point[0] for point in primitive.profile]
        z = [point[1] for point in primitive.profile]
        return (LocalBox(primitive.transform, (0.0, min(y), min(z)), (primitive.length, max(y), max(z))),)
    if primitive.kind == "text":
        faces = text_faces(primitive.value, primitive.height, primitive.align, primitive.max_width)
        if not faces:
            return ()
        points = np.vstack([face.points for face in faces])
        (y0, z0), (y1, z1) = points.min(axis=0), points.max(axis=0)
        return (
            LocalBox(
                primitive.transform, (-primitive.length, float(y0), float(z0)), (0.0, float(y1), float(z1))
            ),
        )
    return ()


def _sweep_bounds(primitive: Primitive) -> tuple[LocalBox, ...]:
    """One box per segment of a sweep's path (a wire that climbs between two masts is a thin sloping box, not
    the box of its whole rise): along the segment, as wide each way as the profile reaches from the path (so
    any turn of the profile about the path is inside), and that reach longer at each end, or as long as the
    mitre of a sharp corner reaches. Its hull is the segment between its two mitred ends."""
    reach = max((math.hypot(u, v) for u, v in primitive.profile), default=0.0)
    nodes = np.asarray(primitive.path, dtype=np.float64)
    outer = as_matrix(primitive.transform)
    out: list[LocalBox] = []
    for a, b, corners in zip(nodes[:-1], nodes[1:], primitive_corners(primitive), strict=True):
        step = b - a
        length = float(np.linalg.norm(step))
        if length <= 0.0:
            continue
        d = step / length
        helper = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        u = np.cross(helper, d)
        u /= np.linalg.norm(u)
        v = np.cross(d, u)
        frame = np.eye(4)
        frame[:3, 0], frame[:3, 1], frame[:3, 2], frame[:3, 3] = d, u, v, a
        own = (corners - a) @ frame[:3, :3]
        lo = np.minimum([-reach, -reach, -reach], own.min(axis=0))
        hi = np.maximum([length + reach, reach, reach], own.max(axis=0))
        out.append(LocalBox(as_tuple(outer @ frame), _vec(lo), _vec(hi), hull_in(own, lo, hi)))
    return tuple(out)


def points_bounds(points: np.ndarray, transform: Transform = IDENTITY) -> LocalBox | None:
    """The bounds of points given in the frame `transform` places in the item's frame; None without points."""
    array = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(array) == 0:
        return None
    return LocalBox(transform, _vec(array.min(axis=0)), _vec(array.max(axis=0)))


def item_bounds(resolved: ResolvedItem) -> tuple[LocalBox, ...]:
    """The bounds of the procedural primitives of an item, in its frame."""
    return tuple(bounds for primitive in resolved.primitives for bounds in primitive_bounds(primitive))


def world_boxes(pose: np.ndarray, bounds: Sequence[LocalBox]) -> tuple[Box, ...]:
    """The boxes of `bounds` placed by the rigid transform `pose` (4 x 4, item frame to project
    coordinates)."""
    out: list[Box] = []
    for local in bounds:
        matrix = pose @ as_matrix(local.transform)
        lo = np.asarray(local.lo, dtype=np.float64)
        hi = np.asarray(local.hi, dtype=np.float64)
        centre = matrix[:3, :3] @ ((lo + hi) / 2.0) + matrix[:3, 3]
        rotation = matrix[:3, :3]
        axes = tuple(_vec(rotation[:, k]) for k in range(3))
        out.append(Box(_vec(centre), axes, _vec((hi - lo) / 2.0), local.hull))  # type: ignore[arg-type]
    return tuple(out)


# --- stations ----------------------------------------------------------------------------------------------


class Projector:
    """Points projected onto an alignment's axis in plan. The axis is sampled every `SEED_STEP_M`, with its
    heading and curvature there, and the samples are hashed in a plan grid of `CELL_M`. A point's nearest
    sample is found among those in its cell and the eight around it (among every sample when none is there),
    and its foot is solved on the circle that sample's heading and curvature give (a straight line where it is
    straight): within half a sample of the foot the axis's curvature hardly changes, so the foot is as
    `lrs.project_xy` finds it to well under a millimetre, without evaluating the alignment again."""

    def __init__(self, alignment: Alignment, step: float = SEED_STEP_M) -> None:
        self.alignment = alignment
        h = alignment.horizontal
        self.start = float(h.stations[0])
        self.end = float(h.station_end)
        self.samples = np.union1d(np.arange(self.start, self.end, step), [self.end])
        self.points = h.point(self.samples)
        self.heading = h.heading(self.samples)
        self.kappa = h.curvature(self.samples)
        self.lo = self.points.min(axis=0)
        self.hi = self.points.max(axis=0)
        self._x = np.ascontiguousarray(self.points[:, 0])
        self._y = np.ascontiguousarray(self.points[:, 1])
        keys = self._keys(np.floor(self.points / CELL_M).astype(np.int64))
        self._order = np.argsort(keys, kind="stable")
        self._sorted = keys[self._order]
        _unique, counts = np.unique(self._sorted, return_counts=True)
        self._most = int(counts.max())

    @staticmethod
    def _keys(cells: np.ndarray) -> np.ndarray:
        return (cells[..., 0] + _CELL_OFFSET) * _CELL_SPAN + (cells[..., 1] + _CELL_OFFSET)

    def near_box(self, lo: np.ndarray, hi: np.ndarray, gap: float) -> bool:
        """Whether the plan box `[lo, hi]` comes within `gap` of the axis's sampled bounds."""
        return bool(np.all(lo[:2] - gap <= self.hi) and np.all(self.lo <= hi[:2] + gap))

    def nearest(self, q: np.ndarray) -> np.ndarray:
        """The index of each point's nearest sample."""
        cells = np.floor(q / CELL_M).astype(np.int64)
        around = cells[:, None, :] + _NEIGHBOURS[None, :, :]  # (n, 9, 2)
        keys = self._keys(around)
        lo = np.searchsorted(self._sorted, keys, side="left")
        hi = np.searchsorted(self._sorted, keys, side="right")
        slots = lo[:, :, None] + np.arange(self._most)[None, None, :]  # (n, 9, most)
        valid = slots < hi[:, :, None]
        index = self._order[np.minimum(slots, len(self._order) - 1)].reshape(len(q), -1)
        dx = self._x[index] - q[:, :1]
        dy = self._y[index] - q[:, 1:]
        d2 = np.where(valid.reshape(len(q), -1), dx * dx + dy * dy, np.inf)
        best = np.argmin(d2, axis=1)
        out = index[np.arange(len(q)), best]
        lost = np.flatnonzero(~np.isfinite(d2[np.arange(len(q)), best]))
        for start in range(0, len(lost), _CHUNK):
            part = lost[start : start + _CHUNK]
            dx = q[part, :1] - self._x[None, :]
            dy = q[part, 1:] - self._y[None, :]
            out[part] = np.argmin(dx * dx + dy * dy, axis=1)
        return out

    def project(self, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """`(s, y, along, heading, curvature)` of each point: its foot's station, its offset (left positive),
        how far it lies along the tangent beyond an end of the axis (zero when its foot is inside), and the
        axis's heading and curvature at the foot."""
        q = np.atleast_2d(np.asarray(xy, dtype=np.float64))[:, :2]
        if len(q) == 0:
            empty = np.zeros(0)
            return empty, empty, empty, empty, empty
        index = self.nearest(q)
        theta = self.heading[index]
        kappa = self.kappa[index]
        rel = q - self.points[index]
        u = rel[:, 0] * np.cos(theta) + rel[:, 1] * np.sin(theta)
        v = -rel[:, 0] * np.sin(theta) + rel[:, 1] * np.cos(theta)
        curved = np.abs(kappa) > CURVED_EPS
        safe = np.where(curved, kappa, 1.0)
        angle = np.arctan2(u * safe, 1.0 - v * safe)
        sigma = np.where(curved, angle / safe, u)
        radius = 1.0 / safe
        y = np.where(curved, radius - np.sign(radius) * np.hypot(u, v - radius), v)
        free = self.samples[index] + sigma
        s = np.clip(free, self.start, self.end)
        along = free - s
        heading = theta + np.where(curved, kappa * (s - self.samples[index]), 0.0)
        return s, y, along, heading, kappa


@dataclass(frozen=True)
class BoxStations:
    """Each box's station range on one design, its centre's station, and its plan distance from the axis (inf
    for a box that lies beyond an end of the axis)."""

    s_from: np.ndarray
    s_to: np.ndarray
    centre: np.ndarray
    lateral: np.ndarray


def box_stations(arrays: BoxArrays, projector: Projector, owners: np.ndarray | None = None) -> BoxStations:
    """Where boxes lie on a design. The boxes of one owner (an object; each box its own owner by default) are
    placed from one projected point, the mean of their centres: a box's centre lies along and across the axis
    from that point's foot as the foot's tangent and normal measure it. A box's half reach along and across
    the axis gives its range; along the axis the reach is scaled to the axis's stations (`1 / (1 − κ·y)` at
    the box's offset), so a box beside a curve covers the stations it stands at."""
    n = len(arrays)
    if n == 0:
        empty = np.zeros(0)
        return BoxStations(empty, empty, empty, empty)
    _ids, owner = np.unique(np.arange(n) if owners is None else np.asarray(owners), return_inverse=True)
    count = int(owner.max()) + 1
    sums = np.zeros((count, 2))
    np.add.at(sums, owner, arrays.centres[:, :2])
    refs = sums / np.bincount(owner, minlength=count)[:, None]
    s, y, along, th, kappa = projector.project(refs)
    s, y, along, th, kappa = s[owner], y[owner], along[owner], th[owner], kappa[owner]
    cos, sin = np.cos(th), np.sin(th)
    rel = arrays.centres[:, :2] - refs[owner]
    du = rel[:, 0] * cos + rel[:, 1] * sin
    v = y + (-rel[:, 0] * sin + rel[:, 1] * cos)
    zero = np.zeros(n)
    t = np.column_stack([cos, sin, zero])
    normal = np.column_stack([-sin, cos, zero])
    reach_t = (np.abs(np.einsum("nkj,nj->nk", arrays.axes, t)) * arrays.half).sum(axis=1)
    reach_n = (np.abs(np.einsum("nkj,nj->nk", arrays.axes, normal)) * arrays.half).sum(axis=1)
    scale = np.clip(1.0 / np.maximum(1.0 - kappa * v, 1e-9), MIN_SCALE, MAX_SCALE)
    free = s + along + du * scale
    lo_free = free - reach_t * scale
    hi_free = free + reach_t * scale
    s_from = np.clip(lo_free, projector.start, projector.end)
    s_to = np.clip(hi_free, projector.start, projector.end)
    centre = np.clip(free, projector.start, projector.end)
    beyond = (lo_free > projector.end + 1e-9) | (hi_free < projector.start - 1e-9)
    y_lo, y_hi = v - reach_n, v + reach_n
    lateral = np.where((y_lo <= 0.0) & (y_hi >= 0.0), 0.0, np.minimum(np.abs(y_lo), np.abs(y_hi)))
    lateral = np.where(beyond, np.inf, lateral)
    return BoxStations(s_from, s_to, centre, lateral)


def object_stations(
    objects: Sequence[BoxArrays], projector: Projector, near_m: float = NEAR_M
) -> list[tuple[float, float] | None]:
    """The station range of each object's boxes on one design, over the boxes within `near_m` of its axis;
    None for an object with none there. One projection serves every object."""
    return [found for found, _centres in object_placings(objects, projector, near_m)]


def object_placings(
    objects: Sequence[BoxArrays], projector: Projector, near_m: float = NEAR_M
) -> list[tuple[tuple[float, float] | None, np.ndarray]]:
    """`object_stations`, with the station of each box's centre (of the boxes within `near_m`)."""
    counts = [len(item) for item in objects]
    if not counts or sum(counts) == 0:
        return [(None, np.zeros(0)) for _item in objects]
    owners = np.repeat(np.arange(len(counts)), counts)
    found = box_stations(concat(objects), projector, owners)
    out: list[tuple[tuple[float, float] | None, np.ndarray]] = []
    start = 0
    for count in counts:
        stop = start + count
        near = found.lateral[start:stop] <= near_m
        if np.any(near):
            out.append(
                (
                    (float(found.s_from[start:stop][near].min()), float(found.s_to[start:stop][near].max())),
                    found.centre[start:stop][near],
                )
            )
        else:
            out.append((None, np.zeros(0)))
        start = stop
    return out


class StationSource(Protocol):
    """Where the lazy station ranges of objects come from: the designs in order, and a batch fill."""

    def design_ids(self) -> Sequence[str]: ...

    def fill(self, items: Sequence[LazyStations], design_id: str) -> None:
        """Set `found[design_id]` of every item: its range there, or None."""
        ...


class LazyStations(Mapping[str, tuple[float, float]]):
    """`CheckObject.stations` worked out per design when it is first asked for (a design no check asks about
    is never projected on). `prefetch` fills one design for many objects in one projection."""

    def __init__(
        self,
        source: StationSource,
        arrays: BoxArrays | None = None,
        aabb: np.ndarray | None = None,
        profile: SweptProfile | None = None,
    ) -> None:
        self.source = source
        self.arrays = arrays
        self.aabb = aabb
        self.profile = profile
        self.found: dict[str, tuple[float, float] | None] = {}
        self.centres: dict[str, np.ndarray] = {}  # the station of each box's centre near a design
        self.samples: np.ndarray | None = None  # a profile's polygon in project coordinates along its range
        self.bounds: np.ndarray | None = (
            None  # a profile's bounds in project coordinates (`clash.profile_bounds`)
        )

    def forget(self, design_ids: Iterable[str]) -> None:
        """Drop the ranges on these designs (their alignment changed), to be worked out again, and a profile's
        sampled polygon and bounds when its own design is one of them."""
        for design_id in design_ids:
            self.found.pop(design_id, None)
            self.centres.pop(design_id, None)
            if self.profile is not None and self.profile.design_id == design_id:
                self.samples = None
                self.bounds = None

    def range_on(self, design_id: str) -> tuple[float, float] | None:
        if design_id not in self.found:
            self.source.fill([self], design_id)
        return self.found.get(design_id)

    def __getitem__(self, design_id: str) -> tuple[float, float]:
        found = self.range_on(design_id)
        if found is None:
            raise KeyError(design_id)
        return found

    def __contains__(self, design_id: object) -> bool:
        return isinstance(design_id, str) and self.range_on(design_id) is not None

    def __iter__(self) -> Iterator[str]:
        return iter([design for design in self.source.design_ids() if self.range_on(design) is not None])

    def __len__(self) -> int:
        return sum(1 for _design in self)


def prefetch(items: Sequence[CheckObject], design_id: str) -> None:
    """Work out the station range on `design_id` of every object whose stations are lazy and lack it, one
    batch per source."""
    by_source: dict[int, tuple[StationSource, list[LazyStations]]] = {}
    for obj in items:
        stations = obj.stations
        if isinstance(stations, LazyStations) and design_id not in stations.found:
            by_source.setdefault(id(stations.source), (stations.source, []))[1].append(stations)
    for source, lazy in by_source.values():
        source.fill(lazy, design_id)


class AlignmentStations:
    """A `StationSource` over the alignments of the designs, by id, in the view's order. Its projectors are
    kept in `projectors` (a mapping the caller may keep across views) while their alignment is the same."""

    def __init__(
        self,
        alignments: Mapping[str, Alignment],
        order: Sequence[str] | None = None,
        projectors: MutableMapping[str, Projector] | None = None,
    ) -> None:
        self.alignments = alignments
        self.order = tuple(alignments) if order is None else tuple(d for d in order if d in alignments)
        self.projectors = {} if projectors is None else projectors

    def design_ids(self) -> Sequence[str]:
        return self.order

    def rebind(self, alignments: Mapping[str, Alignment], order: Sequence[str]) -> set[str]:
        """Take the designs' alignments as they are now; returns the designs whose alignment is another one
        (or that came or went), whose ranges are to be worked out again."""
        changed = {
            design_id
            for design_id in set(self.alignments) | set(alignments)
            if self.alignments.get(design_id) is not alignments.get(design_id)
        }
        self.alignments = dict(alignments)
        self.order = tuple(d for d in order if d in alignments)
        for design_id in changed:
            self.projectors.pop(design_id, None)
        return changed

    def projector(self, design_id: str) -> Projector | None:
        alignment = self.alignments.get(design_id)
        if alignment is None:
            return None
        found = self.projectors.get(design_id)
        if found is None or found.alignment is not alignment:
            found = Projector(alignment)
            self.projectors[design_id] = found
        return found

    def fill(self, items: Sequence[LazyStations], design_id: str) -> None:
        projector = self.projector(design_id)
        boxed: list[LazyStations] = []
        for item in items:
            if projector is None:
                item.found[design_id] = None
            elif item.profile is not None:
                item.found[design_id] = self._profile_on(item, design_id, projector)
            elif item.arrays is None or item.aabb is None or len(item.arrays) == 0:
                item.found[design_id] = None
            elif not projector.near_box(item.aabb[0], item.aabb[1], NEAR_M):
                item.found[design_id] = None
            else:
                boxed.append(item)
        if boxed and projector is not None:
            arrays = [item.arrays for item in boxed]
            placings = object_placings(arrays, projector)  # type: ignore[arg-type]
            for item, (found, centres) in zip(boxed, placings, strict=True):
                item.found[design_id] = found
                item.centres[design_id] = centres

    def _profile_on(
        self, item: LazyStations, design_id: str, projector: Projector
    ) -> tuple[float, float] | None:
        profile = item.profile
        assert profile is not None
        if profile.design_id == design_id:
            lo = max(profile.s_from, projector.start)
            hi = min(profile.s_to, projector.end)
            return (lo, hi) if hi >= lo else None
        own = self.alignments.get(profile.design_id)
        if own is None:
            return None
        if item.samples is None:
            item.samples = profile_samples(profile, own)
        samples = item.samples  # (stations, vertices, 3)
        flat = samples.reshape(-1, 3)
        lo, hi = flat.min(axis=0), flat.max(axis=0)
        if not projector.near_box(lo, hi, NEAR_M):
            return None
        s, y, along, _th, _k = projector.project(flat[:, :2])
        shape = samples.shape[:2]
        s, y, along = s.reshape(shape), y.reshape(shape), along.reshape(shape)
        inside = np.abs(along) <= 1e-9
        y_lo = np.where(inside, y, np.inf).min(axis=1)
        y_hi = np.where(inside, y, -np.inf).max(axis=1)
        straddles = (y_lo <= 0.0) & (y_hi >= 0.0)
        lateral = np.where(straddles, 0.0, np.minimum(np.abs(y_lo), np.abs(y_hi)))
        near = lateral <= NEAR_M
        if not np.any(near):
            return None
        chosen = s[near][inside[near]]
        if chosen.size == 0:
            return None
        return (
            max(projector.start, float(chosen.min()) - PROFILE_SAMPLE_M),
            min(projector.end, float(chosen.max()) + PROFILE_SAMPLE_M),
        )


def profile_samples(profile: SweptProfile, alignment: Alignment) -> np.ndarray:
    """A profile's polygon in project coordinates at its ends and every `PROFILE_SAMPLE_M` or less between
    them (stations, vertices, 3), through its design's frames."""
    stations = cut_stations(profile.s_from, profile.s_to, step=PROFILE_SAMPLE_M)
    stations = np.clip(stations, alignment.station_start, alignment.station_end)
    planes = Planes.of_frames(frames(alignment, stations))
    polygon = np.asarray(profile.polygon, dtype=np.float64)
    return (
        planes.origin[:, None, :]
        + polygon[None, :, :1] * planes.left[:, None, :]
        + polygon[None, :, 1:] * planes.up[:, None, :]
    )


def with_stations(
    items: Sequence[CheckObject],
    alignments: Mapping[str, Alignment],
    order: Sequence[str] | None = None,
) -> tuple[CheckObject, ...]:
    """The objects with lazy station ranges on the given alignments (for a view built in memory)."""
    source = AlignmentStations(alignments, order)
    return tuple(
        derived(
            obj,
            stations=LazyStations(
                source,
                obj.arrays if obj.boxes else None,
                obj.aabb,
                obj.profile,
            ),
        )
        for obj in items
    )


def cut_stations(
    s_from: float, s_to: float, extra: Sequence[float] = (), step: float = CUT_STEP_M
) -> np.ndarray:
    """The stations an object is cut at over `[s_from, s_to]`: its ends and every `step` or less between them,
    and the `extra` stations inside the range (its boxes' centres)."""
    if s_to <= s_from:
        base = np.array([s_from], dtype=np.float64)
    else:
        count = max(1, math.ceil((s_to - s_from) / step - 1e-12))
        base = np.linspace(s_from, s_to, count + 1)
    inside = [value for value in extra if s_from <= value <= s_to]
    return np.unique(np.concatenate([base, np.asarray(inside, dtype=np.float64)]))


# --- cross-sections ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class JunctionExtent:
    """A junction's stations on one track, as its record holds them (T-187): the junction's id, the design of
    the track and the station range it occupies there, and its family's kind (`turnout`, `diamond`, ...;
    T-265), "" when the family is not known. The junction checks read these numbers, never a solution."""

    id: str
    track: str
    s_from: float
    s_to: float
    kind: str = ""


@dataclass(frozen=True)
class CrossingRecord:
    """A level crossing placed by rule (T-285): the generator's id, the rail and the road design, how it is
    protected (`PROTECTIONS`) and its road's clear width in metres, None when the rule gives none. The
    generator's objects have its id as their `group`."""

    id: str
    rail: str
    road: str
    protection: str
    road_width: float | None = None


CROSSES: Final = "crosses"
LIGHTS: Final = "lights"
BARRIERS: Final = "barriers"
PROTECTIONS: Final = ("", CROSSES, LIGHTS, BARRIERS)
"""How a crossing is protected: not at all, by warning crosses alone, by light signals, or by barriers."""


@dataclass(frozen=True)
class WidthSpan:
    """A road's carriageway width over `[s_from, s_to]` of the road, in metres (T-285)."""

    s_from: float
    s_to: float
    width: float


@dataclass(frozen=True, eq=False)
class Planes:
    """Cutting planes: each one's origin, normal (the track's tangent) and in-plane axes (the track frame's
    `left` and `up`, rolled by the cant). `of_frames` takes them from `lrs.frames`."""

    origin: np.ndarray
    normal: np.ndarray
    left: np.ndarray
    up: np.ndarray

    @classmethod
    def of_frames(cls, fr: TrackFrames) -> Planes:
        return cls(fr.origin, fr.tangent, fr.left, fr.up)

    def take(self, index: np.ndarray) -> Planes:
        return Planes(self.origin[index], self.normal[index], self.left[index], self.up[index])

    def to_track(self, points: np.ndarray, index: np.ndarray | int) -> np.ndarray:
        """Points (..., 3) in project coordinates as `(y, z)` in plane `index`'s frame."""
        rel = points - self.origin[index]
        return np.stack([(rel * self.left[index]).sum(axis=-1), (rel * self.up[index]).sum(axis=-1)], axis=-1)


def box_spans(arrays: BoxArrays, planes: Planes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For every box and plane: whether the plane meets the box, and the box's `(y, z)` centre and half reach
    in the plane's frame. Arrays (boxes, planes), (boxes, planes, 2) and (boxes, planes, 2)."""
    rel = arrays.centres[:, None, :] - planes.origin[None, :, :]
    distance = (rel * planes.normal[None]).sum(axis=-1)
    reach_n = (np.abs(np.einsum("bkj,pj->bpk", arrays.axes, planes.normal)) * arrays.half[:, None, :]).sum(-1)
    reach_y = (np.abs(np.einsum("bkj,pj->bpk", arrays.axes, planes.left)) * arrays.half[:, None, :]).sum(-1)
    reach_z = (np.abs(np.einsum("bkj,pj->bpk", arrays.axes, planes.up)) * arrays.half[:, None, :]).sum(-1)
    centre = np.stack([(rel * planes.left[None]).sum(-1), (rel * planes.up[None]).sum(-1)], axis=-1)
    meets = np.abs(distance) <= reach_n + ON_PLANE_M
    return meets, centre, np.stack([reach_y, reach_z], axis=-1)


def pair_spans(
    arrays: BoxArrays, planes: Planes, box: np.ndarray, plane: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """`box_spans` for the pairs `(box[i], plane[i])` alone: whether the plane meets the box, and the box's
    `(y, z)` centre and half reach in the plane's frame. Arrays (pairs,), (pairs, 2) and (pairs, 2)."""
    axes = arrays.axes[box]
    half = arrays.half[box]
    rel = arrays.centres[box] - planes.origin[plane]
    normal, left, up = planes.normal[plane], planes.left[plane], planes.up[plane]
    distance = (rel * normal).sum(axis=-1)

    def reach(direction: np.ndarray) -> np.ndarray:
        return (np.abs(np.einsum("pkj,pj->pk", axes, direction)) * half).sum(axis=-1)

    centre = np.stack([(rel * left).sum(axis=-1), (rel * up).sum(axis=-1)], axis=-1)
    meets = np.abs(distance) <= reach(normal) + ON_PLANE_M
    return meets, centre, np.stack([reach(left), reach(up)], axis=-1)


def pairs_near(arrays: BoxArrays, planes: Planes, box: np.ndarray, plane: np.ndarray) -> np.ndarray:
    """The pairs `(box[i], plane[i])`, by index, whose plane comes as near the box's centre as its farthest
    corner: no other plane meets its box. It costs a fraction of `pair_spans`, which a long wire of many boxes
    asks for at every station along it."""
    along = ((arrays.centres[box] - planes.origin[plane]) * planes.normal[plane]).sum(axis=-1)
    return np.flatnonzero(np.abs(along) <= np.linalg.norm(arrays.half, axis=1)[box] + ON_PLANE_M)


def cut_box(corners: np.ndarray, planes: Planes, plane: int) -> np.ndarray | None:
    """The section of one box (its 8 corners) by plane `plane`, as a convex polygon `(y, z)` in that plane's
    frame, counter-clockwise; None when the plane misses the box. A face in the plane is its section."""
    d = (corners - planes.origin[plane]) @ planes.normal[plane]
    points = [corners[np.abs(d) <= ON_PLANE_M]]
    a, b = _EDGES[:, 0], _EDGES[:, 1]
    crossing = (d[a] > ON_PLANE_M) & (d[b] < -ON_PLANE_M) | (d[a] < -ON_PLANE_M) & (d[b] > ON_PLANE_M)
    if np.any(crossing):
        ca, cb = a[crossing], b[crossing]
        w = (d[ca] / (d[ca] - d[cb]))[:, None]
        points.append(corners[ca] + w * (corners[cb] - corners[ca]))
    found = np.concatenate(points)
    if len(found) == 0:
        return None
    return convex_order(planes.to_track(found, plane))


def cut_solid(solid: np.ndarray, planes: Planes, plane: int) -> np.ndarray | None:
    """The section of the convex solid of the corners `solid` (`BoxArrays.solid`) by plane `plane`, as
    `cut_box` gives a box's."""
    return cut_corners(
        solid, planes.origin[plane], planes.normal[plane], planes.left[plane], planes.up[plane]
    )


def convex_order(points: np.ndarray) -> np.ndarray:
    """Points of a convex polygon in counter-clockwise order about their centroid (a duplicate stays; a point
    or a segment stays as it is)."""
    if len(points) < 3:
        return points
    centre = points.mean(axis=0)
    angle = np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0])
    return points[np.argsort(angle, kind="stable")]


def profile_in(
    profile: SweptProfile, own: Planes, own_index: int, target: Planes, target_index: int
) -> np.ndarray:
    """A profile's polygon at one of its own stations (`own`, the frames of its design) as `(y, z)` in the
    frame of another track's plane: the polygon carried into project coordinates through its own frame
    there."""
    polygon = np.asarray(profile.polygon, dtype=np.float64)
    world = (
        own.origin[own_index]
        + polygon[:, :1] * own.left[own_index][None, :]
        + polygon[:, 1:] * own.up[own_index][None, :]
    )
    return target.to_track(world, target_index)


# --- polygons ----------------------------------------------------------------------------------------------


def _segments(polygon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return polygon, np.concatenate([polygon[1:], polygon[:1]])


def contains(polygon: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Whether each point lies inside the closed polygon (even-odd rule)."""
    if len(polygon) < 3 or len(points) == 0:
        return np.zeros(len(points), dtype=bool)
    a, b = _segments(polygon)
    px, py = points[:, 0][:, None], points[:, 1][:, None]
    ay, by = a[:, 1][None, :], b[:, 1][None, :]
    ax, bx = a[:, 0][None, :], b[:, 0][None, :]
    straddles = (ay > py) != (by > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_cross = ax + (py - ay) * (bx - ax) / (by - ay)
    crosses = straddles & (px < x_cross)
    return (crosses.sum(axis=1) % 2) == 1


def boundary_distance(polygon: np.ndarray, points: np.ndarray) -> np.ndarray:
    """The distance from each point to the nearest edge of the closed polygon (a point or a segment counts as
    its edges)."""
    if len(points) == 0:
        return np.zeros(0)
    if len(polygon) == 1:
        return np.linalg.norm(points - polygon[0], axis=1)
    a, b = _segments(polygon) if len(polygon) > 2 else (polygon[:1], polygon[1:2])
    ab = b - a
    length2 = (ab * ab).sum(axis=1)
    rel = points[:, None, :] - a[None, :, :]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(length2 > 0.0, (rel * ab[None]).sum(axis=2) / length2, 0.0)
    t = np.clip(t, 0.0, 1.0)
    foot = a[None] + t[:, :, None] * ab[None]
    return np.sqrt(((points[:, None, :] - foot) ** 2).sum(axis=2)).min(axis=1)


def _edges_cross(p: np.ndarray, q: np.ndarray) -> bool:
    """Whether an edge of polygon `p` properly crosses an edge of polygon `q`."""
    if len(p) < 2 or len(q) < 2:
        return False
    a, b = _segments(p) if len(p) > 2 else (p[:1], p[1:2])
    c, d = _segments(q) if len(q) > 2 else (q[:1], q[1:2])

    def orient(u: np.ndarray, v: np.ndarray, w: np.ndarray) -> np.ndarray:
        return (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (
            w[..., 0] - u[..., 0]
        )

    a_, b_ = a[:, None, :], b[:, None, :]
    c_, d_ = c[None, :, :], d[None, :, :]
    o1, o2 = orient(a_, b_, c_), orient(a_, b_, d_)
    o3, o4 = orient(c_, d_, a_), orient(c_, d_, b_)
    return bool(np.any((o1 * o2 < 0.0) & (o3 * o4 < 0.0)))


def _edge_points(polygon: np.ndarray) -> np.ndarray:
    if len(polygon) < 2:
        return polygon
    a, b = _segments(polygon) if len(polygon) > 2 else (polygon[:1], polygon[1:2])
    t = np.linspace(0.0, 1.0, EDGE_SAMPLES + 2)[1:-1]
    return (a[:, None, :] + t[None, :, None] * (b - a)[:, None, :]).reshape(-1, 2)


def signed_distance(p: np.ndarray, q: np.ndarray) -> float:
    """The distance between two polygons `(y, z)`, positive when they are apart; when they overlap, minus the
    depth of the overlap: the deepest point of either one's boundary (its corners, and `EDGE_SAMPLES` points
    along each edge) inside the other, measured to the other's boundary. Touching gives zero."""
    p = np.asarray(p, dtype=np.float64)
    q = np.asarray(q, dtype=np.float64)
    p_in = contains(q, p) if len(q) >= 3 else np.zeros(len(p), dtype=bool)
    q_in = contains(p, q) if len(p) >= 3 else np.zeros(len(q), dtype=bool)
    if np.any(p_in) or np.any(q_in) or _edges_cross(p, q):
        p_all = np.concatenate([p, _edge_points(p)])
        q_all = np.concatenate([q, _edge_points(q)])
        depths = [0.0]
        if len(q) >= 3:
            inside = contains(q, p_all)
            if np.any(inside):
                depths.append(float(boundary_distance(q, p_all[inside]).max()))
        if len(p) >= 3:
            inside = contains(p, q_all)
            if np.any(inside):
                depths.append(float(boundary_distance(p, q_all[inside]).max()))
        return -max(depths)
    return float(min(boundary_distance(q, p).min(), boundary_distance(p, q).min()))


def is_convex(polygon: np.ndarray) -> bool:
    """Whether a closed polygon is convex (every turn the same way; collinear points allowed)."""
    if len(polygon) < 3:
        return True
    a = polygon
    b = np.roll(polygon, -1, axis=0)
    c = np.roll(polygon, -2, axis=0)
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - b[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - b[:, 0])
    return bool(np.all(cross >= -PARALLEL_EPS) or np.all(cross <= PARALLEL_EPS))


def convex_depth(p: np.ndarray, q: np.ndarray) -> float:
    """The separating-axis depth of two convex polygons: the smallest overlap of their projections on the
    normals of both one's edges, negative by the widest gap when they are apart (the 2-D form of
    `box_penetration`). A zero-length edge is skipped."""
    edges = np.concatenate([np.roll(p, -1, axis=0) - p, np.roll(q, -1, axis=0) - q])
    normals = np.stack([-edges[:, 1], edges[:, 0]], axis=1)
    length = np.linalg.norm(normals, axis=1)
    normals = normals[length > PARALLEL_EPS] / length[length > PARALLEL_EPS][:, None]
    if len(normals) == 0:
        return 0.0
    on_p = p @ normals.T
    on_q = q @ normals.T
    overlap = np.minimum(on_p.max(axis=0), on_q.max(axis=0)) - np.maximum(on_p.min(axis=0), on_q.min(axis=0))
    return float(overlap.min())


def section_depths(
    arrays: BoxArrays, planes: Planes, box: np.ndarray, plane: np.ndarray, polygon: np.ndarray
) -> np.ndarray:
    """`convex_depth` of the section of box `box[i]` by plane `plane[i]` against a convex polygon `(y, z)` in
    that plane's frame, for every pair at once; minus infinity where the plane misses the box. The section's
    edges lie in the box's faces, so its edge normals are the box's axes projected into the plane: those and
    the polygon's edge normals are the separating axes, and the section's extent along each is that of the
    points where the plane cuts the box's edges (and the corners in it)."""
    count = len(box)
    if count == 0:
        return np.zeros(0)
    corners = arrays.take(box).corners()  # (P, 8, 3)
    origin, normal = planes.origin[plane], planes.normal[plane]
    left, up = planes.left[plane], planes.up[plane]
    d = ((corners - origin[:, None, :]) * normal[:, None, :]).sum(axis=-1)  # (P, 8)
    on = np.abs(d) <= ON_PLANE_M
    da, db = d[:, _EDGES[:, 0]], d[:, _EDGES[:, 1]]
    crossing = ((da > ON_PLANE_M) & (db < -ON_PLANE_M)) | ((da < -ON_PLANE_M) & (db > ON_PLANE_M))
    with np.errstate(divide="ignore", invalid="ignore"):
        w = np.where(crossing, da / (da - db), 0.0)[:, :, None]
    ca, cb = corners[:, _EDGES[:, 0]], corners[:, _EDGES[:, 1]]
    points = np.concatenate([corners, ca + w * (cb - ca)], axis=1)  # (P, 20, 3)
    valid = np.concatenate([on, crossing], axis=1)
    rel = points - origin[:, None, :]
    yz = np.stack([(rel * left[:, None, :]).sum(-1), (rel * up[:, None, :]).sum(-1)], axis=-1)  # (P, 20, 2)
    own = np.stack(
        [np.einsum("pkj,pj->pk", arrays.axes[box], left), np.einsum("pkj,pj->pk", arrays.axes[box], up)],
        axis=-1,
    )  # (P, 3, 2): the box's axes in the plane, the section's edge normals among them
    length = np.linalg.norm(own, axis=-1, keepdims=True)
    usable = length[..., 0] > PARALLEL_EPS
    own = np.where(usable[..., None], own / np.where(length > 0.0, length, 1.0), 0.0)
    edges = np.roll(polygon, -1, axis=0) - polygon
    fixed = np.stack([-edges[:, 1], edges[:, 0]], axis=1)
    fixed_length = np.linalg.norm(fixed, axis=1)
    fixed = fixed[fixed_length > PARALLEL_EPS] / fixed_length[fixed_length > PARALLEL_EPS][:, None]
    axes = np.concatenate([np.broadcast_to(fixed, (count, *fixed.shape)), own], axis=1)  # (P, A, 2)
    usable = np.concatenate([np.ones((count, len(fixed)), dtype=bool), usable], axis=1)
    on_section = np.einsum("pnj,paj->pna", yz, axes)  # (P, 20, A)
    high = np.where(valid[:, :, None], on_section, -np.inf).max(axis=1)
    low = np.where(valid[:, :, None], on_section, np.inf).min(axis=1)
    on_polygon = np.einsum("vj,paj->pva", polygon, axes)  # (P, V, A)
    overlap = np.minimum(high, on_polygon.max(axis=1)) - np.maximum(low, on_polygon.min(axis=1))
    overlap = np.where(usable, overlap, np.inf).min(axis=1)
    return np.where(valid.any(axis=1), overlap, -np.inf)


def rect_gap(centre: np.ndarray, reach: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """The distance between rectangles `centre ± reach` (..., 2) and the rectangle `[lo, hi]`; zero when they
    meet. A lower bound of the distance between anything inside each."""
    gap = np.maximum(0.0, np.maximum(lo - (centre + reach), (centre - reach) - hi))
    return np.sqrt((gap * gap).sum(axis=-1))


def widened(outline: np.ndarray, widening: float) -> np.ndarray:
    """An outline widened by `widening` on each side: every point moves away from the axis across the track
    (`y` grows by `widening` in size; a point on the axis stays)."""
    if widening == 0.0:
        return outline
    out = outline.copy()
    out[:, 0] = outline[:, 0] + np.sign(outline[:, 0]) * widening
    return out


# --- boxes against boxes ------------------------------------------------------------------------------------


def box_penetration(a: BoxArrays, b: BoxArrays, *, edge_axes: bool = True) -> np.ndarray:
    """The separating-axis test of box pairs (`a[i]` with `b[i]`): the depth of each pair's overlap, the
    smallest overlap of their projections over the 15 axes (each box's 3 face normals and the 9 cross products
    of their edges); zero or less when an axis separates them (minus the widest gap). A cross product of
    parallel edges is skipped. `edge_axes=False` tests the 6 face axes only."""
    n = len(a)
    if n == 0:
        return np.zeros(0)
    axes = [a.axes[:, k, :] for k in range(3)] + [b.axes[:, k, :] for k in range(3)]
    if edge_axes:
        for i in range(3):
            for j in range(3):
                axes.append(np.cross(a.axes[:, i, :], b.axes[:, j, :]))
    stacked = np.stack(axes, axis=1)  # (n, m, 3)
    length = np.linalg.norm(stacked, axis=2)
    usable = length > PARALLEL_EPS
    unit = stacked / np.where(usable, length, 1.0)[:, :, None]
    distance = np.abs(((b.centres - a.centres)[:, None, :] * unit).sum(axis=2))
    reach_a = (np.abs(np.einsum("nmj,nkj->nmk", unit, a.axes)) * a.half[:, None, :]).sum(axis=2)
    reach_b = (np.abs(np.einsum("nmj,nkj->nmk", unit, b.axes)) * b.half[:, None, :]).sum(axis=2)
    overlap = reach_a + reach_b - distance
    overlap = np.where(usable, overlap, np.inf)
    return overlap.min(axis=1)
