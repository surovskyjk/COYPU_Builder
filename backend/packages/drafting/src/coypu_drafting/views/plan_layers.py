"""The plan's content by layer (ADR 0023 §4; T-216 A, contracts A3 and A4): model paths in metres of the
project's CRS, built from the design's own evaluations and nothing else.

**Pieces.** An along-track line is cut at absolute stations that are multiples of 100 m. Piece `k` holds the
vertices whose station lies in [100k, 100(k+1)] and the first vertex beyond it, so a segment that crosses a
cut belongs to the piece before. Its key is `<layer>:<lineage>:<code>:<100k in mm>`. The stations of a track
come from its alignment alone (`bake_stations` at 5 m with a 2 mm chord error), so the same piece has the same
points in every viewport. A piece is evaluated from its own stations, so no viewport's range can change its
points.

**Shapes.** The track's axis is the kernel's centreline at those stations; its rails are the running edges at
y = ±gauge/2 through the kernel frames, with the cant applied as `coypu_kernel.lrs.frames` applies it.
Junction rails and structure lines are the solver's (s, y) mapped by the main track's `to_xyz`.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Final

import numpy as np

from coypu_design.analysis.contours import Contour
from coypu_design.sections.lines import feature_runs, section_frames
from coypu_drafting.model import Path, Pen, Symbol
from coypu_drafting.view import PlanCorridor, PlanJunction, PlanObject, PlanStructure, PlanTrack
from coypu_kernel.lrs import frames, to_xyz
from coypu_kernel.sampling import bake_stations

CELL_M: Final = 100.0
"""The along-track cut: absolute stations at multiples of this (contract A3)."""
TRACK_SPACING_M: Final = 5.0
"""The track's sampling spacing: no segment is longer than this."""
TRACK_CHORD_M: Final = 0.002
"""The track's chord sag bound (2 mm)."""
AXIS: Final = "axis"
LEFT: Final = "left"
RIGHT: Final = "right"
BEARER: Final = "junction.bearer"

CORRIDOR_MARGIN_M: Final = 10.0
"""How far a corridor's band reaches beyond its widest section: a plan strip's fit and a match line."""


def piece_key(layer: str, lineage: str, code: str, cell: int) -> str:
    """The key of the piece of `layer` that starts at the cut station `cell * 100` m."""
    return f"{layer}:{lineage}:{code}:{round(cell * CELL_M * 1000.0)}"


def cells_between(lo: float, hi: float) -> list[int]:
    """The 100 m cells (by their index k) that meet the stations [lo, hi]."""
    return list(range(math.floor(lo / CELL_M), math.floor(hi / CELL_M) + 1))


def piece_indices(stations: np.ndarray, cell: int) -> np.ndarray:
    """The indices of the vertices of piece `cell`: those in [100k, 100(k+1)] and the first beyond. Stations
    are
    ascending."""
    lo, hi = cell * CELL_M, (cell + 1) * CELL_M
    inside = np.nonzero((stations >= lo) & (stations <= hi))[0]
    if inside.size == 0:
        return np.empty(0, dtype=np.int64)
    last = int(inside[-1]) + 1
    last = min(last, len(stations) - 1)
    return np.arange(int(inside[0]), last + 1, dtype=np.int64)


def cut_pieces(stations: np.ndarray, cells: Iterable[int] | None = None) -> list[tuple[int, np.ndarray]]:
    """The pieces of a monotone station array, as (cell, indices in the array's own order) for each cell with
    at least two vertices. A descending array is cut as its reverse and keeps its order."""
    count = stations.size
    if count < 2:
        return []
    flip = bool(stations[0] > stations[-1])
    ascending = stations[::-1] if flip else stations
    chosen = list(range(math.floor(ascending[0] / CELL_M), math.floor(ascending[-1] / CELL_M) + 1))
    if cells is not None:
        wanted = set(cells)
        chosen = [cell for cell in chosen if cell in wanted]
    out: list[tuple[int, np.ndarray]] = []
    for cell in chosen:
        indices = piece_indices(ascending, cell)
        if indices.size < 2:
            continue
        mapped = (count - 1 - indices) if flip else indices
        out.append((cell, np.sort(mapped)))
    return out


def track_items(track: PlanTrack, cells: Iterable[int] | None = None, rails: bool = True) -> list[Path]:
    """The track's axis and its running rails (`track.axis`, `track.rail`), cut into pieces. `cells` limits
    them to the 100 m cells that meet a range (None: the whole alignment)."""
    alignment = track.alignment
    grid = bake_stations(alignment, spacing_m=TRACK_SPACING_M, max_chord_error_m=TRACK_CHORD_M)
    out: list[Path] = []
    half_gauge = track.gauge_mm / 2000.0
    for cell, indices in cut_pieces(grid, cells):
        stations = grid[indices]
        axis = np.asarray(alignment.horizontal.point(stations), dtype=np.float64)
        out.append(_track_path(track, "track.axis", AXIS, cell, axis))
        if not rails:
            continue
        fr = frames(alignment, stations)
        left = fr.origin[:, :2] + half_gauge * fr.left[:, :2]
        right = fr.origin[:, :2] - half_gauge * fr.left[:, :2]
        out.append(_track_path(track, "track.rail", LEFT, cell, left))
        out.append(_track_path(track, "track.rail", RIGHT, cell, right))
    return out


def _track_path(track: PlanTrack, layer: str, code: str, cell: int, points: np.ndarray) -> Path:
    return Path(
        points=points,
        closed=False,
        layer=layer,
        status=track.status,
        stage=track.stage,
        key=piece_key(layer, track.lineage, code, cell),
    )


def corridor_items(corridor: PlanCorridor, codes: Sequence[str]) -> list[Path]:
    """The feature lines of a corridor for each code, in `corridor.<code>` layers, cut into pieces. Each
    code's runs are numbered in the order they start, over the whole corridor, so a piece's key does not
    depend on the viewport."""
    sections = corridor.sections
    runs = feature_runs(sections, section_frames(sections), codes)
    out: list[Path] = []
    for code in codes:
        layer = f"corridor.{code}"
        for index, (points, stations) in enumerate(runs[code]):
            for cell, indices in cut_pieces(stations):
                out.append(
                    Path(
                        points=points[indices][:, :2],
                        closed=False,
                        layer=layer,
                        status=corridor.status,
                        stage=corridor.stage,
                        key=piece_key(layer, corridor.lineage, f"{code}.{index}", cell),
                    )
                )
    return out


def _world_plan(main, s: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.asarray(to_xyz(main, s, y), dtype=np.float64)[:, :2]


def junction_items(junction: PlanJunction) -> list[Path]:
    """The junction's rails by role (`junction.rail.<role>`) cut into pieces, and its bearers as rectangles in
    the main track's (s, y) mapped to plan (`junction.bearer`)."""
    out: list[Path] = []
    for index, rail in enumerate(junction.components.rails):
        layer = f"junction.rail.{rail.role}"
        sy = np.asarray(rail.points, dtype=np.float64)
        plan = _world_plan(junction.main, sy[:, 0], sy[:, 1])
        for cell, indices in cut_pieces(sy[:, 0]):
            out.append(
                Path(
                    points=plan[indices],
                    closed=False,
                    layer=layer,
                    status=junction.status,
                    stage=junction.stage,
                    key=piece_key(layer, junction.lineage, f"{rail.track}.{index}", cell),
                )
            )
    for index, bearer in enumerate(junction.components.bearers):
        corners = bearer_corners(bearer.s, bearer.y_centre, bearer.length, bearer.width, bearer.angle_rad)
        plan = _world_plan(junction.main, corners[:, 0], corners[:, 1])
        out.append(
            Path(
                points=plan,
                closed=True,
                layer=BEARER,
                status=junction.status,
                stage=junction.stage,
                key=f"{BEARER}:{junction.lineage}:{index}",
            )
        )
    return out


def bearer_corners(s: float, y_centre: float, length: float, width: float, angle_rad: float) -> np.ndarray:
    """The four corners (s, y) of a bearer: `length` along the track and `width` across it, turned by the
    bearer's angle about its centre, counter-clockwise."""
    cos, sin = math.cos(angle_rad), math.sin(angle_rad)
    half_l, half_w = length / 2.0, width / 2.0
    local = np.array([[-half_l, -half_w], [half_l, -half_w], [half_l, half_w], [-half_l, half_w]])
    rotation = np.array([[cos, -sin], [sin, cos]])
    return local @ rotation.T + np.array([s, y_centre])


def structure_items(structure: PlanStructure, layer_pen: Pen | None = None) -> list[Path]:
    """A structure's lines (decks, tunnel edges, walls) cut into pieces, and its parts as convex hulls (piers,
    abutments), in `structure.<kind>` layers. The pen is the caller's (a tunnel's hidden line type)."""
    layer = f"structure.{structure.kind}"
    out: list[Path] = []
    main = structure.track
    for index, sy in enumerate(structure.lines):
        sy = np.asarray(sy, dtype=np.float64)
        plan = _world_plan(main, sy[:, 0], sy[:, 1])
        for cell, indices in cut_pieces(sy[:, 0]):
            out.append(
                Path(
                    points=plan[indices],
                    closed=False,
                    layer=layer,
                    pen=layer_pen,
                    status=structure.status,
                    stage=structure.stage,
                    key=piece_key(layer, structure.lineage, f"{structure.id}.{index}", cell),
                )
            )
    for index, part in enumerate(structure.parts):
        sy = np.asarray(part, dtype=np.float64)
        plan = _world_plan(main, sy[:, 0], sy[:, 1])
        hull = convex_hull(plan)
        if len(hull) < 3:
            continue
        out.append(
            Path(
                points=hull,
                closed=True,
                layer=layer,
                pen=None,
                status=structure.status,
                stage=structure.stage,
                key=f"{layer}:{structure.lineage}:{structure.id}.part{index}",
            )
        )
    return out


def convex_hull(points: np.ndarray) -> np.ndarray:
    """The convex hull of (n, 2) points, counter-clockwise, without a repeated first point (Andrew's monotone
    chain). Fewer than three distinct points give those points."""
    unique = sorted({(float(x), float(y)) for x, y in np.asarray(points, dtype=np.float64).reshape(-1, 2)})
    if len(unique) < 3:
        return np.array(unique, dtype=np.float64).reshape(-1, 2)

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for point in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0.0:
            lower.pop()
        lower.append(point)
    upper: list[tuple[float, float]] = []
    for point in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0.0:
            upper.pop()
        upper.append(point)
    hull = lower[:-1] + upper[:-1]
    return np.array(hull, dtype=np.float64)


def object_items(
    obj: PlanObject,
    theta: float,
    paper_point: Callable[[tuple[float, float]], np.ndarray],
    has_symbol: Callable[[str], bool],
) -> tuple[list[Path], list[Symbol], list[str]]:
    """A placed object's plan geometry (contract A4): a paper symbol at its position and heading when its item
    names a plan symbol the style has, else the convex hull of its mesh's plan points as a model path. Returns
    the model paths, the paper symbols and the names of symbols the style lacks."""
    drawing = obj.drawing
    layer = drawing.layer
    key = f"{layer}:{obj.lineage}:{obj.id}"
    if drawing.plan_symbol is not None:
        if has_symbol(drawing.plan_symbol):
            at = paper_point(obj.position)
            symbol = Symbol(
                name=drawing.plan_symbol,
                at=(float(at[0]), float(at[1])),
                scale=1.0,
                rotation_rad=float(obj.heading + theta),
                layer=layer,
                key=key,
            )
            return [], [symbol], []
        missing = [drawing.plan_symbol]
    else:
        missing = []
    hull = convex_hull(obj.outline) if len(obj.outline) else np.empty((0, 2))
    if len(hull) < 3:
        return [], [], missing
    path = Path(points=hull, closed=True, layer=layer, status=obj.status, stage=obj.stage, key=key)
    return [path], [], missing


def contour_paths(contours: Sequence[Contour], interval_m: float) -> list[Path]:
    """The contour lines as model paths: `terrain.contour_index` for every fifth level, else
    `terrain.contour`.
    A contour's key names it by its first grid edge, so it is the same line in every box that holds it."""
    out: list[Path] = []
    for contour in contours:
        index = round(contour.level / interval_m) % 5 == 0
        layer = "terrain.contour_index" if index else "terrain.contour"
        kind, i, j = contour.key
        out.append(
            Path(
                points=contour.points[:, :2],
                closed=contour.closed,
                layer=layer,
                key=f"{layer}:{round(contour.level * 1000.0)}:{kind}.{i}.{j}",
            )
        )
    return out


def corridor_extents(view: Any, alignment_id: str) -> tuple[np.ndarray, np.ndarray]:
    """The stations of the alignment's corridor sections and the widest |offset| of each one's points and
    daylight, in station order; empty without a corridor."""
    stations: list[float] = []
    widths: list[float] = []
    for corridor in view.plan_corridors():
        if corridor.id != alignment_id:
            continue
        for section in corridor.sections:
            offsets = np.concatenate(
                [
                    np.asarray(section.offset, dtype=np.float64),
                    np.asarray(section.daylight_offset, dtype=np.float64).reshape(-1),
                ]
            )
            finite = offsets[np.isfinite(offsets)]
            stations.append(float(section.station))
            widths.append(float(np.abs(finite).max()) if finite.size else 0.0)
    order = np.argsort(np.asarray(stations, dtype=np.float64), kind="stable")
    return np.asarray(stations, dtype=np.float64)[order], np.asarray(widths, dtype=np.float64)[order]


def band_half_width(extents: tuple[np.ndarray, np.ndarray], s_a: float, s_b: float) -> float:
    """The corridor band's half width over [s_a, s_b]: the widest section extent there plus
    `CORRIDOR_MARGIN_M`."""
    stations, widths = extents
    inside = (stations >= s_a) & (stations <= s_b)
    widest = float(widths[inside].max()) if inside.any() else 0.0
    return widest + CORRIDOR_MARGIN_M
