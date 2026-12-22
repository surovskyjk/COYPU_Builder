"""The layout of a structure over its station range (T-195, contract 2). Pure: it reads the track's
evaluation, a ground profile under the centreline and, where a kind needs it, the corridor.

- **Bridge.** The abutments stand at the ends, each `abutment_length_m` long. Between them the deck runs in
  spans that are equal and as few as fit `max_span_m`: `n = ceil(L / max_span_m)` spans of `L / n`, with a
  pier at every inner support. A pier runs from the deck soffit (the rail height less the formation depth on
  the deck and the deck's own depth) down to the ground under the centreline less the foundation depth.
- **Tunnel.** A portal at each end, `portal_length_m` long; the crown is the profile's highest point above the
  rail. Between the portals, every metre where the ground lies less than `cover_m` above the crown is warned
  about as `structure.low_cover`, in runs.
- **Culvert.** Its centre line crosses the track at the middle of its range, turned by `skew_deg` from square,
  and runs out to the embankment toes of the corridor's section there, plus `extension_m` beyond each.
- **Wall.** On its side, over its range, from the walled section's start point: its foot at the lower of the
  formation edge and the ground there, its top `freeboard_m` above the higher.

T-257 adds the forms of `family`:

- **Tunnel portals.** A tunnel that gives its headwalls has one at each inner end of its portals, facing out:
  its crown, and its lining, run from headwall to headwall.
- **Cut-and-cover.** A tunnel whose crown is its box's roof top. Its backfill is the box's outer width times
  the depth of the ground under the centreline above the roof, integrated between the headwalls' stations (the
  portals' inner ends) by the trapezoid rule at every `COVER_STEP_M`: `backfill_m3`.
- **Underpass.** A culvert whose box hangs below the track's formation: its invert is the slab's underside
  less the clear height, not the ground.
- **Noise wall.** Its face at `offset_m` on its side, standing on the corridor's datum there (the
  formation, or the slope beyond its crest), `height_m` tall, with a post at both ends and between them at
  equal spacings of at most `post_spacing_m`. Without a corridor it stands at the rail's height, with
  `structure.no_corridor`.

Stations are absolute metres; heights are absolute. A ground profile is a callable from stations to the
ground's height under the centreline, NaN where there is none.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_design.earthworks import station_grid
from coypu_design.sections.evaluate import WALL, CrossSection, earthwork_datum
from coypu_design.structures.earthworks import STATION_RANGE, check_range, cleared_range
from coypu_design.structures.family import StructureError, StructureFamily, crown_of
from coypu_design.structures.schema import BRIDGE, CULVERT, CUT_AND_COVER, NOISE, TUNNEL, UNDERPASS
from coypu_design.structures.schema import WALL as WALL_KIND
from coypu_kernel.geometry.alignment import Alignment

Ground = Callable[[np.ndarray], np.ndarray]
"""Stations to the ground's height under the centreline [m], NaN where there is none."""

LOW_COVER: Final = "structure.low_cover"
NO_GROUND: Final = "structure.no_ground"
NO_CORRIDOR: Final = "structure.no_corridor"
TOO_LONG: Final = "structure.too_long"
PROFILE_STEP_M: Final = 10.0
"""The soffit and the crown are given at every multiple of this, besides their key stations."""
COVER_STEP_M: Final = 1.0
"""The cover over a tunnel is checked at every multiple of this between its portals, and at the portals."""
SPAN_TOL: Final = 1e-9


@dataclass(frozen=True)
class Pier:
    station: float
    top_h: float  # the deck soffit
    ground_h: float  # NaN where there is no ground
    bottom_h: float  # the ground less the foundation depth

    @property
    def height(self) -> float:
        return self.top_h - self.bottom_h


@dataclass(frozen=True)
class LayoutWarning:
    key: str
    message: str
    station_from: float
    station_to: float
    args: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class CulvertLayout:
    """The centre line across the track: where it crosses (`station`, `centre` E, N), its direction in plan
    (`direction`, a unit vector), and its ends as distances along it, left positive; `length_m` between them.
    `invert_h` is the ground under the centreline at the crossing."""

    station: float
    skew_rad: float
    centre: tuple[float, float]
    direction: tuple[float, float]
    u_left: float
    u_right: float
    length_m: float
    invert_h: float

    def end(self, u: float) -> tuple[float, float]:
        return (self.centre[0] + u * self.direction[0], self.centre[1] + u * self.direction[1])


@dataclass(frozen=True)
class WallRow:
    station: float
    offset: float  # across the line, left positive
    bottom_h: float
    top_h: float


@dataclass(frozen=True)
class Layout:
    kind: str
    s_from: float
    s_to: float
    cleared: tuple[float, float] | None = None
    spans: tuple[float, ...] = ()
    piers: tuple[Pier, ...] = ()
    abutments: tuple[tuple[float, float], ...] = ()
    abutment_faces: tuple[Pier, ...] = ()  # the walls at the abutments' inner faces, like piers
    portals: tuple[tuple[float, float], ...] = ()
    soffit: tuple[tuple[float, float], ...] = ()  # (station, height) of the deck soffit
    crown: tuple[tuple[float, float], ...] = ()  # (station, height) of the tunnel crown
    culvert: CulvertLayout | None = None
    wall: tuple[WallRow, ...] = ()
    warnings: tuple[LayoutWarning, ...] = ()
    form: str = ""
    headwalls: tuple[tuple[float, float], ...] = ()  # (station, outward: -1 at the start, 1 at the end)
    posts: tuple[tuple[float, float, float], ...] = ()  # a noise wall's (station, foot, top)
    backfill_m3: float | None = None  # a cut-and-cover box's backfill

    @property
    def length_m(self) -> float | None:
        """A culvert's own length; the range's length for any other kind."""
        if self.kind == CULVERT:
            return None if self.culvert is None else self.culvert.length_m
        return self.s_to - self.s_from


def _stations(lo: float, hi: float, *keys: float) -> np.ndarray:
    """`lo`, `hi`, every multiple of `PROFILE_STEP_M` between them, and the keys inside."""
    grid = station_grid(lo, hi, PROFILE_STEP_M) if hi > lo else np.array([lo])
    inside = [k for k in keys if lo <= k <= hi]
    return np.unique(np.concatenate([grid, np.asarray(inside, dtype=np.float64)]))


def span_stations(c0: float, c1: float, max_span_m: float, max_spans: float | None = None) -> np.ndarray:
    """The supports of a deck from `c0` to `c1`: equal spans, as few as fit `max_span_m`."""
    length = c1 - c0
    count = max(1, math.ceil(length / max_span_m - SPAN_TOL))
    if max_spans is not None and count > max_spans:
        raise StructureError(
            TOO_LONG,
            f"the deck needs {count} spans of at most {max_span_m:g} m; the family allows {max_spans:g}",
            spans=count,
            max_spans=max_spans,
        )
    return c0 + length * np.arange(count + 1, dtype=np.float64) / count


def _runs(stations: np.ndarray, mask: np.ndarray) -> list[tuple[float, float]]:
    runs: list[tuple[float, float]] = []
    start: int | None = None
    for i, on in enumerate(mask.tolist()):
        if on and start is None:
            start = i
        elif not on and start is not None:
            runs.append((float(stations[start]), float(stations[i - 1])))
            start = None
    if start is not None:
        runs.append((float(stations[start]), float(stations[-1])))
    return runs


def _bridge(
    family: StructureFamily,
    params: Mapping[str, float],
    alignment: Alignment,
    ground: Ground,
    s0: float,
    s1: float,
) -> Layout:
    c0, c1 = s0 + params["abutment_length_m"], s1 - params["abutment_length_m"]
    supports = span_stations(c0, c1, params["max_span_m"], params.get("max_spans"))
    below_rail = params["formation_depth_m"] + family.deck_depth_m
    top = alignment.vertical.elevation(supports) - below_rail
    under = np.asarray(ground(supports), dtype=np.float64)
    supported = [
        Pier(s, t, g, g - params["foundation_depth_m"])
        for s, t, g in zip(supports.tolist(), top.tolist(), under.tolist(), strict=True)
    ]
    inner = supports[1:-1]
    piers = supported[1:-1]
    warnings = [
        LayoutWarning(NO_GROUND, f"no ground under the pier at {p.station:.3f} m", p.station, p.station)
        for p in piers
        if not math.isfinite(p.ground_h)
    ]
    line = _stations(s0, s1, c0, c1, *inner.tolist())
    soffit = alignment.vertical.elevation(line) - below_rail
    return Layout(
        form=family.form,
        kind=BRIDGE,
        s_from=s0,
        s_to=s1,
        cleared=cleared_range(family, params, s0, s1),
        spans=tuple(float(v) for v in np.diff(supports)),
        piers=tuple(piers),
        abutments=((s0, c0), (c1, s1)),
        abutment_faces=(supported[0], supported[-1]),
        soffit=tuple(zip(line.tolist(), soffit.tolist(), strict=True)),
        warnings=tuple(warnings),
    )


def _tunnel(
    family: StructureFamily,
    params: Mapping[str, float],
    alignment: Alignment,
    ground: Ground,
    s0: float,
    s1: float,
) -> Layout:
    b0, b1 = s0 + params["portal_length_m"], s1 - params["portal_length_m"]
    headwalls = ((b0, -1.0), (b1, 1.0)) if family.has_headwalls(params) else ()
    line = _stations(b0, b1) if headwalls else _stations(s0, s1, b0, b1)
    above = crown_of(family, params)
    crown = alignment.vertical.elevation(line) + above
    checked = station_grid(b0, b1, COVER_STEP_M)
    under = np.asarray(ground(checked), dtype=np.float64)
    cover = under - (alignment.vertical.elevation(checked) + above)
    need = params["cover_m"]
    low = np.isfinite(cover) & (cover < need)
    warnings = []
    for a, b in _runs(checked, low):
        inside = (checked >= a) & (checked <= b)
        least = float(np.min(cover[inside]))
        warnings.append(
            LayoutWarning(
                LOW_COVER,
                f"the ground lies {least:.2f} m above the crown from {a:.3f} to {b:.3f} m; "
                f"{need:g} m is needed",
                a,
                b,
                (("cover_m", least), ("needed_m", float(need))),
            )
        )
    backfill = None
    if family.form == CUT_AND_COVER:
        outer = params["inner_width_m"] + 2.0 * params["wall_thickness_m"]
        depth = np.where(np.isfinite(cover), np.maximum(cover, 0.0), 0.0)
        backfill = float(np.trapezoid(outer * depth, checked)) if len(checked) > 1 else 0.0
    return Layout(
        kind=TUNNEL,
        s_from=s0,
        s_to=s1,
        cleared=cleared_range(family, params, s0, s1),
        portals=((s0, b0), (b1, s1)),
        crown=tuple(zip(line.tolist(), crown.tolist(), strict=True)),
        warnings=tuple(warnings),
        form=family.form,
        headwalls=headwalls,
        backfill_m3=backfill,
    )


def _culvert(
    family: StructureFamily,
    params: Mapping[str, float],
    alignment: Alignment,
    ground: Ground,
    s0: float,
    s1: float,
    toes: tuple[float, float] | None,
) -> Layout:
    station = 0.5 * (s0 + s1)
    at = np.array([station])
    point = alignment.horizontal.point(at)[0]
    heading = float(alignment.horizontal.heading(at)[0])
    skew = math.radians(params["skew_deg"])
    ax, ay = -math.sin(heading), math.cos(heading)
    direction = (ax * math.cos(skew) - ay * math.sin(skew), ax * math.sin(skew) + ay * math.cos(skew))
    invert = float(np.asarray(ground(at), dtype=np.float64)[0])
    if toes is None or not all(math.isfinite(v) for v in toes):
        warning = LayoutWarning(
            NO_CORRIDOR,
            "the culvert's length needs the corridor's toes: build the corridor",
            station,
            station,
        )
        return Layout(kind=CULVERT, s_from=s0, s_to=s1, warnings=(warning,), form=family.form)
    left, right = toes
    extension = params["extension_m"]
    u_left = left / math.cos(skew) + extension
    u_right = right / math.cos(skew) - extension
    if family.form == UNDERPASS:
        rail = float(alignment.vertical.elevation(at)[0])
        invert = rail - params["formation_depth_m"] - params["deck_thickness_m"] - params["clear_height_m"]
    culvert = CulvertLayout(
        station=station,
        skew_rad=skew,
        centre=(float(point[0]), float(point[1])),
        direction=direction,
        u_left=u_left,
        u_right=u_right,
        length_m=u_left - u_right,
        invert_h=invert,
    )
    return Layout(kind=CULVERT, s_from=s0, s_to=s1, culvert=culvert, form=family.form)


def _wall(params: Mapping[str, float], s0: float, s1: float, sections: Sequence[CrossSection]) -> Layout:
    side = int(params["side"])
    mark = "L" if side > 0 else "R"
    rows: list[WallRow] = []
    for section in sections:
        if not (s0 <= section.station <= s1) or (WALL, side) not in section.structure:
            continue
        try:
            edge = section.point(f"daylight.{mark}.0")
            foot = section.point(f"daylight.{mark}.1")
        except ValueError:
            continue
        low, high = min(edge[1], foot[1]), max(edge[1], foot[1])
        rows.append(WallRow(section.station, edge[0], low, high + params["freeboard_m"]))
    warnings = ()
    if not rows:
        warnings = (
            LayoutWarning(NO_CORRIDOR, "the wall's height needs the corridor: build the corridor", s0, s1),
        )
    return Layout(kind=WALL_KIND, s_from=s0, s_to=s1, wall=tuple(rows), warnings=warnings)


def _datum_at(section: CrossSection, offset: float) -> float:
    """The corridor's datum at `offset` of `section` (`earthwork_datum`): the formation, or the daylight
    beyond it, held level past its ends; NaN where the section has none."""
    xs, hs = earthwork_datum(section)
    if len(xs) == 0:
        return math.nan
    order = np.argsort(xs, kind="stable")
    return float(np.interp(offset, xs[order], hs[order]))


def post_stations(s0: float, s1: float, spacing: float) -> np.ndarray:
    """A noise wall's posts: at both ends and between them at equal spacings of at most `spacing`."""
    count = max(1, math.ceil((s1 - s0) / spacing - SPAN_TOL))
    return s0 + (s1 - s0) * np.arange(count + 1, dtype=np.float64) / count


def _noise_wall(
    params: Mapping[str, float],
    alignment: Alignment,
    s0: float,
    s1: float,
    sections: Sequence[CrossSection],
) -> Layout:
    side = 1.0 if params["side"] > 0 else -1.0
    offset = side * params["offset_m"]
    height = params["height_m"]
    rows: list[WallRow] = []
    for section in sections:
        if s0 - 1e-9 <= section.station <= s1 + 1e-9:
            foot = _datum_at(section, offset)
            if math.isfinite(foot):
                rows.append(WallRow(section.station, offset, foot, foot + height))
    warnings: tuple[LayoutWarning, ...] = ()
    if len(rows) < 2:
        grid = _stations(s0, s1)
        rail = alignment.vertical.elevation(grid)
        rows = [
            WallRow(float(s), offset, float(h), float(h) + height) for s, h in zip(grid, rail, strict=True)
        ]
        warnings = (
            LayoutWarning(
                NO_CORRIDOR, "the noise wall's foot needs the corridor: build the corridor", s0, s1
            ),
        )
    stations = np.array([row.station for row in rows])
    feet = np.array([row.bottom_h for row in rows])
    at = post_stations(s0, s1, params["post_spacing_m"])
    post_feet = np.interp(at, stations, feet)
    posts = tuple((float(s), float(f), float(f) + height) for s, f in zip(at, post_feet, strict=True))
    return Layout(
        kind=WALL_KIND, s_from=s0, s_to=s1, wall=tuple(rows), warnings=warnings, form=NOISE, posts=posts
    )


def layout(
    family: StructureFamily,
    params: Mapping[str, float],
    alignment: Alignment,
    ground: Ground,
    s_from: float,
    s_to: float,
    *,
    toes: tuple[float, float] | None = None,
    sections: Sequence[CrossSection] = (),
) -> Layout:
    """The layout of a structure of `family` with `params` (its resolved parameters) over `[s_from, s_to]` of
    `alignment`. `toes` are the (left, right) offsets of the embankment toes the corridor's section gives at a
    culvert; `sections` are the corridor's sections over a wall. Raises `StructureError` for a range the
    family cannot take."""
    s0, s1 = float(s_from), float(s_to)
    check_range(family, params, s0, s1, alignment.station_start, alignment.station_end)
    if family.kind == BRIDGE:
        return _bridge(family, params, alignment, ground, s0, s1)
    if family.kind == TUNNEL:
        return _tunnel(family, params, alignment, ground, s0, s1)
    if family.kind == CULVERT:
        return _culvert(family, params, alignment, ground, s0, s1, toes)
    if family.kind == WALL_KIND and family.form == NOISE:
        return _noise_wall(params, alignment, s0, s1, sections)
    if family.kind == WALL_KIND:
        return replace(_wall(params, s0, s1, sections), form=family.form)
    raise StructureError(STATION_RANGE, f"unknown kind '{family.kind}'")
