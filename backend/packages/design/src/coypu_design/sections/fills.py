"""The fill of a cross-section counted two ways, and cut into zones (T-322).

**From which ground.** The fill of a section reaches from its datum down to the original ground. Where the
topsoil is taken off first, the earth put in reaches down to the stripped ground, which lies lower by the
topsoil's depth: that is the second fill. It holds the first, the strip under it, and what fills the strip
where the datum lies inside it. The strip along the crest of a cut face is not filled: from where the face
last leaves the stripped ground up to the ground, only topsoil was taken (`below_crest`). So a cut slope and
the outer face of a toe ditch add nothing there, and a ditch that lies wholly in the topsoil adds nothing.

**Zones.** A fill rule may cut the fill into zones, from the top down (`schema.FillZoneDef`). A zone's depth
is measured straight down from the top of the earthworks' fill, the section's datum: the bottom of the
sub-ballast where the section has one, else the formation. That line is carried on outwards past its ends at
the slope it has there. A zone is the part of the fill above its depth that no
zone before it holds, and the last one, which has no depth, is the rest. So the zones of either fill sum to
the fill.

Pure numpy. `sections.evaluate` gives the pieces it measures the fill on: on each the datum and the ground
are straight.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np

ZoneAreas = tuple[float, float, float, float]
"""One zone at one section: its area and first moment about the axis, then the same from the stripped
ground."""


class FillZone(NamedTuple):
    """One zone of a section's fill, as a `CrossSection` holds it."""

    code: str
    area: float
    moment: float  # about the axis
    stripped_area: float
    stripped_moment: float


@dataclass(frozen=True, eq=False)
class Pieces:
    """Pieces of the sections' width, (n,) each: the section's row, the offset a piece starts at and its
    direction (+1 left), its width, the datum's height at its two ends, the ground less the datum there, and
    whether the strip under it is filled (`below_crest`)."""

    rows: np.ndarray
    start: np.ndarray
    direction: int
    width: np.ndarray
    ta: np.ndarray
    tb: np.ndarray
    da: np.ndarray
    db: np.ndarray
    filled: np.ndarray


def below_crest(d: np.ndarray, last: np.ndarray, strip: float) -> np.ndarray:
    """(m, n - 1) the pieces of a cut face that lie before the last node deeper than the topsoil: past it the
    face runs up through the strip alone. `d` (m, n) is the ground less the datum along the face, from its
    foot outward, and `last` (m,) the node the face ends at."""
    steps = np.arange(d.shape[1])
    with np.errstate(invalid="ignore"):
        deep = (d > strip) & (steps <= np.asarray(last)[:, None])
    final = np.where(deep.any(axis=1), d.shape[1] - 1 - np.argmax(deep[:, ::-1], axis=1), 0)
    return steps[None, :-1] < final[:, None]


def zone_areas(
    count: int,
    pieces: Sequence[Pieces],
    lines: tuple[np.ndarray, np.ndarray],
    depths: Sequence[float],
    strip: float,
    totals: np.ndarray,
) -> list[tuple[ZoneAreas, ...]]:
    """The zones of the fill of `count` sections. `lines` are the top line's breaks per section, offsets and
    heights (count, k), sorted, NaN-padded; `depths` the zones' depths but the last one's, ascending.
    `totals` (count, 4) holds each section's fill, its moment, and the same from the stripped ground, which
    the last zone completes."""
    held = np.zeros((count, len(depths), 4))
    for part in pieces:
        if len(part.rows):
            _add(held, part, lines, depths, strip)
    whole = np.concatenate([np.zeros((count, 1, 4)), held, totals[:, None, :]], axis=1)
    zones = np.diff(whole, axis=1)
    zones[:, :, (0, 2)] = np.maximum(zones[:, :, (0, 2)], 0.0)  # rounding only: each part holds the one above
    return [tuple(tuple(zone) for zone in row) for row in zones.tolist()]


def _add(
    held: np.ndarray,
    part: Pieces,
    lines: tuple[np.ndarray, np.ndarray],
    depths: Sequence[float],
    strip: float,
) -> None:
    """The fill of `part` down to each depth added to `held`: the pieces are cut at the line's breaks,
    so that every line is straight on each part of one."""
    end = part.start + part.direction * part.width
    low, high = np.minimum(part.start, end), np.maximum(part.start, end)
    kx, kh = lines[0][part.rows], lines[1][part.rows]
    inner = np.clip(np.where(np.isfinite(kx), kx, high[:, None]), low[:, None], high[:, None])
    edges = np.sort(np.concatenate([low[:, None], inner, high[:, None]], axis=1), axis=1)
    x0, x1 = edges[:, :-1], edges[:, 1:]
    n, k = np.nonzero(x1 > x0)
    x0, x1 = x0[n, k], x1[n, k]
    f0, f1 = _line_at(kx[n], kh[n], x0, x1)
    span = np.where(part.width[n] > 0.0, part.width[n], 1.0)

    def along(a: np.ndarray, b: np.ndarray, x: np.ndarray) -> np.ndarray:
        t = part.direction * (x - part.start[n]) / span
        return a[n] + (b[n] - a[n]) * t

    t0, t1 = along(part.ta, part.tb, x0), along(part.ta, part.tb, x1)
    d0, d1 = along(part.da, part.db, x0), along(part.da, part.db, x1)
    rows, filled = part.rows[n], part.filled[n]
    for z, depth in enumerate(depths):
        above = (t0 - f0 + depth, t1 - f1 + depth)
        for column, (g0, g1) in ((0, (-d0, -d1)), (2, (strip - d0, strip - d1))):
            area, moment = _least(x0, x1, (g0, g1), above)
            if column:
                area, moment = area * filled, moment * filled
            held[:, z, column] += np.bincount(rows, weights=area, minlength=len(held))
            held[:, z, column + 1] += np.bincount(rows, weights=moment, minlength=len(held))


def _line_at(kx: np.ndarray, kh: np.ndarray, x0: np.ndarray, x1: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The line's height at the two ends of pieces that hold no break of it inside: on the piece of the
    line their middle lies on, or on its first or last piece, carried on."""
    size = np.isfinite(kx).sum(axis=1)
    middle = (x0 + x1) / 2.0
    with np.errstate(invalid="ignore"):
        i = np.clip((kx <= middle[:, None]).sum(axis=1) - 1, 0, np.maximum(size - 2, 0))
    n = np.arange(len(kx))
    j = np.minimum(i + 1, np.maximum(size - 1, 0))
    a, b, ha, hb = kx[n, i], kx[n, j], kh[n, i], kh[n, j]
    run = b - a
    slope = np.divide(hb - ha, run, out=np.zeros_like(run), where=run > 0.0)
    return ha + slope * (x0 - a), ha + slope * (x1 - a)


def _least(
    x0: np.ndarray, x1: np.ndarray, f: tuple[np.ndarray, np.ndarray], g: tuple[np.ndarray, np.ndarray]
) -> tuple[np.ndarray, np.ndarray]:
    """∫ min(f, g)⁺ dx and ∫ x·min(f, g)⁺ dx from `x0` to `x1`, for `f` and `g` straight between their values
    at the two ends: exact, on the parts between their zeros and their crossing."""

    def zero(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        with np.errstate(divide="ignore", invalid="ignore"):
            t = a / (a - b)
        return np.where(np.isfinite(t), np.clip(t, 0.0, 1.0), 0.0)

    cuts = [np.zeros_like(x0), zero(*f), zero(*g), zero(f[0] - g[0], f[1] - g[1]), np.ones_like(x0)]
    t = np.sort(np.stack(cuts, axis=1), axis=1)
    lowest = np.minimum(
        f[0][:, None] + (f[1] - f[0])[:, None] * t, g[0][:, None] + (g[1] - g[0])[:, None] * t
    )
    h = np.maximum(lowest, 0.0)
    x = x0[:, None] + (x1 - x0)[:, None] * t
    a, b, ha, hb = x[:, :-1], x[:, 1:], h[:, :-1], h[:, 1:]
    width = b - a
    area = (width * (ha + hb) / 2.0).sum(axis=1)
    moment = (width * (a * (2.0 * ha + hb) + b * (ha + 2.0 * hb)) / 6.0).sum(axis=1)
    return area, moment
