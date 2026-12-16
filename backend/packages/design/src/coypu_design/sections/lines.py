"""Feature lines of a swept corridor (ADR 0023 §4; T-216 A, contracts A4 and A5).

A feature line is the run of one section point (a top edge, a formation corner, a toe) across consecutive
sections. Points are joined by their key, so the same component point is one line. A line breaks where its
code is missing from a section, and at a section flagged no ground (1) or structure (32): the sections
there hold no ground under the centreline, or a structure's cleared range.

Each vertex is the section point's world position: the section line's centre plus the offset along its
across vector, at the point's height (absolute metres, the same mapping as the corridor surfaces). The
daylight code gives the two daylight points, one line per side and run.

Pure numpy: the sections and their section lines are the inputs, nothing else.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Final

import numpy as np

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.message_keys import MESSAGES
from coypu_design.sections.evaluate import CrossSection
from coypu_kernel.messages import keyed

DAYLIGHT: Final = "daylight"
BREAK_FLAGS: Final = FLAG_NO_GROUND | FLAG_STRUCTURE


def section_frames(sections: Sequence[CrossSection]) -> np.ndarray:
    """The section lines of `sections`, one row each: the centre (E, N) and the across vector (E, N). The
    argument `frames` of `feature_lines` is this array."""
    if not sections:
        return np.empty((0, 4), dtype=np.float64)
    return np.array(
        [[s.centre[0], s.centre[1], s.across[0], s.across[1]] for s in sections],
        dtype=np.float64,
    )


def _world(lines: np.ndarray, index: int, offset: float, height: float) -> np.ndarray:
    e = lines[index, 0] + offset * lines[index, 2]
    n = lines[index, 1] + offset * lines[index, 3]
    return np.array([e, n, height], dtype=np.float64)


FeatureRun = tuple[np.ndarray, np.ndarray]
"""A feature line: its vertices (n, 3) in (E, N, H) and the station of each vertex (n,)."""


def _code_runs(sections: Sequence[CrossSection], lines: np.ndarray, code: str) -> list[FeatureRun]:
    """The runs of the points of `code`, each with at least 2 vertices, in the order they start. A run is
    broken where its key is missing from a section and at a flagged section; a key that resumes starts a new
    run."""
    runs: list[tuple[list[np.ndarray], list[float]]] = []
    active: dict[str, int] = {}
    for index, section in enumerate(sections):
        if int(section.flags) & BREAK_FLAGS:
            active = {}
            continue
        present: dict[str, np.ndarray] = {}
        for key, point_code in zip(section.key, section.code, strict=True):
            if point_code != code or key in present:
                continue
            offset, height = section.point(key)
            present[key] = _world(lines, index, offset, height)
        for key in [k for k in active if k not in present]:
            del active[key]
        for key, world in present.items():
            if key not in active:
                runs.append(([], []))
                active[key] = len(runs) - 1
            runs[active[key]][0].append(world)
            runs[active[key]][1].append(section.station)
    return [
        (np.array(points, dtype=np.float64), np.array(stations, dtype=np.float64))
        for points, stations in runs
        if len(points) >= 2
    ]


def _close_run(points: list[np.ndarray], stations: list[float], out: list[FeatureRun]) -> None:
    """Keeps the open run as a feature run when it has two points, and empties it."""
    if len(points) >= 2:
        out.append((np.array(points, dtype=np.float64), np.array(stations, dtype=np.float64)))
    points.clear()
    stations.clear()


def _daylight_runs(sections: Sequence[CrossSection], lines: np.ndarray) -> list[FeatureRun]:
    """The daylight runs: one per side and unbroken stretch, broken where a side has no daylight point or at a
    flagged section."""
    out: list[FeatureRun] = []
    for side in (0, 1):
        points: list[np.ndarray] = []
        stations: list[float] = []

        for index, section in enumerate(sections):
            offset = float(section.daylight_offset[side])
            height = float(section.daylight_height[side])
            if int(section.flags) & BREAK_FLAGS or not (np.isfinite(offset) and np.isfinite(height)):
                _close_run(points, stations, out)
                continue
            points.append(_world(lines, index, offset, height))
            stations.append(section.station)
        _close_run(points, stations, out)
    return out


def feature_runs(
    sections: Sequence[CrossSection],
    frames: np.ndarray,
    point_codes: Iterable[str],
) -> dict[str, tuple[FeatureRun, ...]]:
    """The feature lines of `sections` for each code, each with its stations (T-216 A): the vertices and the
    station of each. `frames` is `section_frames(sections)`. The code `daylight` gives the daylight lines."""
    lines = np.asarray(frames, dtype=np.float64)
    if lines.shape != (len(sections), 4):
        raise keyed(MESSAGES, "feature_lines.frames_shape", shape=lines.shape, sections=len(sections))
    result: dict[str, tuple[FeatureRun, ...]] = {}
    for code in point_codes:
        found = _daylight_runs(sections, lines) if code == DAYLIGHT else _code_runs(sections, lines, code)
        result[code] = tuple(found)
    return result


def feature_lines(
    sections: Sequence[CrossSection],
    frames: np.ndarray,
    point_codes: Iterable[str],
) -> dict[str, tuple[np.ndarray, ...]]:
    """The feature lines of `sections` for each code: a tuple of (n, 3) float64 polylines (E, N, H) per code,
    in the order they start. `frames` is `section_frames(sections)`: one section line per section. The code
    `daylight` gives the daylight lines."""
    return {
        code: tuple(points for points, _stations in runs)
        for code, runs in feature_runs(sections, frames, point_codes).items()
    }
