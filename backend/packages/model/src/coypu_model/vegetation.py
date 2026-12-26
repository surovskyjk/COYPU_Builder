"""Vegetation: canopy heights, single trees, tree placement and seeded sizes (ADR 0009, T-152).

Pure: numpy, hashlib and `domain/buildings` only. A woodland's canopy height is the 75th percentile of the
surface model above the bare ground inside it when that gives enough valid samples; else its height
attribute; else a default by subclass (`canopy_height`). A single tree takes its height attribute, else the
surface model at its point, else TREE_DEFAULT_M (`single_tree_heights`). Every height is clamped to
[CANOPY_MIN_M, CANOPY_MAX_M] except the default.

Trees in a woodland stand on a world-anchored grid: the cell of a tree is floor(E / spacing), floor(N /
spacing) in absolute project metres, and its jitter, size factor and yaw come from an integer hash of the
feature's GUID and the cell index (`cell_trees`). A tree therefore keeps its place when the band moves, and
the layout does not depend on the tile it is baked in. Shapely decides which candidates lie in the band, in
`coypu_io_mesh/vegetation.py`.

A woodland also has an extra set of trees (T-245), which the presentation look draws beside today's set: the
same grid shifted by half a cell in E and in N (`extra_grid_span`, `extra_cell_trees`), with salts of its own
for the jitter, the size and the yaw. Each tree carries its set, SET_TODAY or SET_EXTRA.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from coypu_model.buildings import MIN_SURFACE_FRACTION, MIN_SURFACE_SAMPLES, HeightRule

CANOPY_DEFAULT_M = {"wood": 18.0, "scrub": 3.0, "": 15.0}
TREE_DEFAULT_M = 12.0
NEAR_BAND_M = 150.0  # ImportSettings.near_band_m overrides it, 0..1000
TREE_SPACING_M = 7.0  # ImportSettings.tree_spacing_m overrides it, 3..30
ROW_SPACING_M = 8.0  # the spacing of the trees of a tree_row
MAX_TREES_PER_TILE = 60_000
MAX_CANDIDATES_PER_TILE = (
    240_000  # the grid cells a tile's woodlands may hold before their spacing is widened
)
TRACK_CLEARANCE_M = 6.0  # no woodland tree stands within this distance of a centreline, on either side
CANOPY_MIN_M = 2.0  # every height from an attribute, a surface model or a canopy is clamped to [MIN, MAX]
CANOPY_MAX_M = 60.0
CANOPY_PERCENTILE = 75.0
CROWN_RATIO = 0.3  # the crown radius is this share of the height ...
CROWN_MIN_M = 1.0  # ... clamped to [CROWN_MIN_M, CROWN_MAX_M]
CROWN_MAX_M = 8.0
SHRUB_MAX_M = 3.5  # a shrub is drawn no taller than this, whatever canopy its wood has (T-318) ...
SHRUB_CROWN_RATIO = 0.55  # ... and this share of its height wide, either side of its middle
JITTER = 0.4  # the grid's jitter, as a share of the spacing, either side of the cell centre
SIZE_FACTOR_RANGE = (0.8, 1.2)  # a woodland tree is the canopy height times a seeded factor in this range
MODELS = ("tree_broadleaf", "tree_conifer", "shrub")  # the instance models, by index in the transforms

# The salts that separate the seeded values of one GUID: each quantity has its own stream of hashes.
SALT_JITTER_E = 1
SALT_JITTER_N = 2
SALT_SIZE = 3
SALT_CELL_YAW = 4
SALT_POINT_YAW = 5
SALT_ROW_YAW = 6
# The extra set's own streams (T-245).
SALT_EXTRA_JITTER_E = 7
SALT_EXTRA_JITTER_N = 8
SALT_EXTRA_SIZE = 9
SALT_EXTRA_YAW = 10

SET_TODAY = 0  # the set of every tree before T-245, and of every authored tree
SET_EXTRA = 1  # a woodland's extra set (T-245): the presentation look draws it, the others do not
EXTRA_SHIFT = 0.5  # the extra set's grid is the world grid shifted by this share of a cell, in E and in N

_GOLDEN_GAMMA = 0x9E3779B97F4A7C15  # splitmix64's increment and two multipliers
_MIX_A = 0xBF58476D1CE4E5B9
_MIX_B = 0x94D049BB133111EB


@dataclass(frozen=True)
class CanopyHeight:
    """A woodland's canopy height, the rule that gave it, and the evidence of that rule (as for buildings)."""

    height_m: float
    rule: HeightRule
    inputs: Mapping[str, Any] = field(default_factory=dict, compare=False, hash=False)


def canopy_height(
    surface_m: np.ndarray | None, attribute: tuple[float, str, Any] | None, subclass: str
) -> CanopyHeight:
    """The canopy height of one woodland: SURFACE, then ATTRIBUTE, then DEFAULT by subclass.

    `surface_m` holds the surface model's height above the bare ground at each sample of the wood (NaN
    where a sample is not valid), or None when the project has no surface model. `attribute` is the parsed
    height attribute as `domain/buildings.attribute_height` returns it. SURFACE needs at least
    max(MIN_SURFACE_SAMPLES, MIN_SURFACE_FRACTION of the samples) valid samples; its height is their 75th
    percentile. SURFACE and ATTRIBUTE heights are clamped to [CANOPY_MIN_M, CANOPY_MAX_M]; the inputs keep
    the raw attribute."""
    if surface_m is not None:
        values = np.asarray(surface_m, dtype=np.float64).ravel()
        valid = values[np.isfinite(values)]
        if valid.size and valid.size >= max(MIN_SURFACE_SAMPLES, MIN_SURFACE_FRACTION * values.size):
            height = float(np.clip(np.percentile(valid, CANOPY_PERCENTILE), CANOPY_MIN_M, CANOPY_MAX_M))
            return CanopyHeight(
                height, HeightRule.SURFACE, {"samples": int(values.size), "valid_samples": int(valid.size)}
            )
    if attribute is not None:
        metres, name, raw = attribute
        height = float(np.clip(metres, CANOPY_MIN_M, CANOPY_MAX_M))
        return CanopyHeight(height, HeightRule.ATTRIBUTE, {"attribute": name, "value": raw})
    return CanopyHeight(CANOPY_DEFAULT_M.get(subclass, CANOPY_DEFAULT_M[""]), HeightRule.DEFAULT, {})


def single_tree_heights(
    attribute_m: np.ndarray, surface_m: np.ndarray | None
) -> tuple[np.ndarray, np.ndarray]:
    """The heights of single trees and the rule of each (`HeightRule` values, as strings), one per tree.

    `attribute_m` holds each tree's parsed height attribute, NaN where it has none; `surface_m` holds the
    surface model's height above the bare ground at each tree's point (one sample, NaN where not valid), or
    None when the project has no surface model. The attribute comes first, then the surface model, then
    TREE_DEFAULT_M. The attribute and the surface model are clamped to [CANOPY_MIN_M, CANOPY_MAX_M]."""
    attribute = np.clip(np.asarray(attribute_m, dtype=np.float64), CANOPY_MIN_M, CANOPY_MAX_M)
    if surface_m is None:
        surface = np.full(attribute.shape, np.nan)
    else:
        surface = np.asarray(surface_m, dtype=np.float64)
    has_attribute = np.isfinite(attribute)
    has_surface = np.isfinite(surface)
    heights = np.where(
        has_attribute,
        attribute,
        np.where(has_surface, np.clip(surface, CANOPY_MIN_M, CANOPY_MAX_M), TREE_DEFAULT_M),
    )
    rules = np.where(
        has_attribute,
        HeightRule.ATTRIBUTE.value,
        np.where(has_surface, HeightRule.SURFACE.value, HeightRule.DEFAULT.value),
    )
    return heights, rules


def crown_radius(height_m: np.ndarray | float) -> np.ndarray:
    """A tree's crown radius: CROWN_RATIO of its height, clamped to [CROWN_MIN_M, CROWN_MAX_M]."""
    return np.clip(CROWN_RATIO * np.asarray(height_m, dtype=np.float64), CROWN_MIN_M, CROWN_MAX_M)


def shrub_size(height_m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The height and the crown radius a shrub is drawn with (T-318): a scrub's canopy may come from a surface
    model or an attribute meant for trees, and a shrub as tall as one of those is no shrub."""
    height = np.minimum(np.asarray(height_m, dtype=np.float64), SHRUB_MAX_M)
    return height, np.maximum(SHRUB_CROWN_RATIO * height, CROWN_MIN_M)


def _mix(values: np.ndarray) -> np.ndarray:
    """splitmix64's finaliser on a uint64 array: a well-mixed 64-bit hash. Array arithmetic wraps on
    overflow."""
    z = values + np.uint64(_GOLDEN_GAMMA)
    z = (z ^ (z >> np.uint64(30))) * np.uint64(_MIX_A)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(_MIX_B)
    return z ^ (z >> np.uint64(31))


def seeded_units(guid: str, salt: int, first: Any, second: Any = 0) -> np.ndarray:
    """Uniform numbers in [0, 1), one per (first, second) index pair, seeded by the GUID and a salt.

    The seed comes from SHA-256 and the values from an integer hash, so they are the same in every process
    and on every platform, and each value depends only on its own indices, never on the others."""
    digest = hashlib.sha256(guid.encode("utf-8")).digest()
    word0 = np.uint64(int.from_bytes(digest[0:8], "little"))
    word1 = np.uint64(int.from_bytes(digest[8:16], "little"))
    a = np.asarray(first, dtype=np.int64).astype(np.uint64)
    b = np.broadcast_to(np.asarray(second, dtype=np.int64), a.shape).astype(np.uint64)
    # The salt is mixed into the key before the indices, so no salt makes one stream a shifted copy of another
    # (T-152, F2: a salt XORed into the row index made the east and north jitter of a cell mirror each other).
    key = word1 ^ np.uint64((salt * _GOLDEN_GAMMA) & 0xFFFF_FFFF_FFFF_FFFF)
    bits = _mix(word0 ^ _mix(a ^ _mix(b ^ key)))
    return (bits >> np.uint64(11)).astype(np.float64) * 2.0**-53


def seeded_yaws(guid: str, salt: int, indices: np.ndarray) -> np.ndarray:
    """The seeded yaws, in [0, 2 * pi), of the trees with these indices (a single tree is index 0)."""
    return 2.0 * math.pi * seeded_units(guid, salt, indices)


def grid_span(
    min_e: float, min_n: float, max_e: float, max_n: float, spacing: float
) -> tuple[int, int, int, int]:
    """The cells of the world grid of `spacing` that cover a box, as (i0, j0, columns, rows). Cell (i, j) is
    the one with floor(E / spacing) = i and floor(N / spacing) = j, in absolute project metres."""
    if spacing <= 0.0:
        raise ValueError(f"the grid spacing must be positive, got {spacing}")
    i0, j0 = math.floor(min_e / spacing), math.floor(min_n / spacing)
    i1, j1 = math.floor(max_e / spacing), math.floor(max_n / spacing)
    return i0, j0, i1 - i0 + 1, j1 - j0 + 1


def cell_trees(guid: str, i: np.ndarray, j: np.ndarray, spacing: float) -> tuple[np.ndarray, ...]:
    """The candidate trees of the cells (i, j), int arrays: the centre of each cell moved by a seeded offset
    within JITTER x spacing either side, with its seeded size factor and yaw. Returns (east, north, factor,
    yaw), float64.

    The candidates depend on the GUID, the spacing and the cell index only. They do not depend on the band,
    so the trees that a moved track keeps stay where they are."""
    salts = (SALT_JITTER_E, SALT_JITTER_N, SALT_SIZE, SALT_CELL_YAW)
    return _candidates(guid, i, j, spacing, 0.5, salts)


def extra_grid_span(
    min_e: float, min_n: float, max_e: float, max_n: float, spacing: float
) -> tuple[int, int, int, int]:
    """The cells of the extra set's grid (T-245) that cover a box, as (i0, j0, columns, rows). The grid is the
    world grid of `spacing` shifted by EXTRA_SHIFT of a cell in E and in N: its cell (i, j) spans E from
    (i + EXTRA_SHIFT) x spacing to (i + 1 + EXTRA_SHIFT) x spacing, and the same in N."""
    shift = EXTRA_SHIFT * spacing
    return grid_span(min_e - shift, min_n - shift, max_e - shift, max_n - shift, spacing)


def extra_cell_trees(guid: str, i: np.ndarray, j: np.ndarray, spacing: float) -> tuple[np.ndarray, ...]:
    """The candidate trees of the extra set's cells (i, j) (T-245, see `extra_grid_span`), as `cell_trees`
    gives today's: each cell's centre moved by its seeded jitter, with its seeded size factor and yaw, from
    the extra set's own salts. Returns (east, north, factor, yaw), float64."""
    salts = (SALT_EXTRA_JITTER_E, SALT_EXTRA_JITTER_N, SALT_EXTRA_SIZE, SALT_EXTRA_YAW)
    return _candidates(guid, i, j, spacing, 0.5 + EXTRA_SHIFT, salts)


def _candidates(
    guid: str, i: np.ndarray, j: np.ndarray, spacing: float, centre: float, salts: tuple[int, int, int, int]
) -> tuple[np.ndarray, ...]:
    """The candidates of the cells (i, j) of a grid whose cell centre is (i + centre) x spacing, with the
    jitter, size and yaw of the four salts (east, north, size, yaw)."""
    salt_e, salt_n, salt_size, salt_yaw = salts
    centre_e = (np.asarray(i, dtype=np.float64) + centre) * spacing
    centre_n = (np.asarray(j, dtype=np.float64) + centre) * spacing
    offset_e = (2.0 * seeded_units(guid, salt_e, i, j) - 1.0) * JITTER * spacing
    offset_n = (2.0 * seeded_units(guid, salt_n, i, j) - 1.0) * JITTER * spacing
    low, high = SIZE_FACTOR_RANGE
    factor = low + (high - low) * seeded_units(guid, salt_size, i, j)
    yaw = 2.0 * math.pi * seeded_units(guid, salt_yaw, i, j)
    return centre_e + offset_e, centre_n + offset_n, factor, yaw


def row_count(length_m: float, spacing_m: float = ROW_SPACING_M) -> int:
    """How many trees a line of this length holds: one every `spacing_m`, the first at half a spacing from the
    start. An 80 m row holds ten trees (at 4, 12, ..., 76 m). Counted from the length, before any is built."""
    if length_m <= spacing_m / 2.0:
        return 0
    return math.ceil((length_m - spacing_m / 2.0) / spacing_m)


def row_distances(length_m: float, spacing_m: float = ROW_SPACING_M) -> np.ndarray:
    """The distances along a line at which its trees stand (see `row_count`). Allocates one entry per tree, so
    the caller counts first and builds only what the cap admits."""
    return spacing_m / 2.0 + spacing_m * np.arange(row_count(length_m, spacing_m), dtype=np.float64)


def tree_model(subclass: str, leaf_type: str | None) -> str:
    """The instance model of a tree: scrub is a shrub; needleleaved is a conifer; broadleaved, mixed and an
    absent leaf type are broadleaves."""
    if subclass == "scrub":
        return "shrub"
    return "tree_conifer" if leaf_type == "needleleaved" else "tree_broadleaf"


def leaf_type_of(attributes: Mapping[str, Any]) -> str | None:
    """The `leaf_type` attribute of a feature, casefolded and stripped, or None when it has none."""
    for key, value in attributes.items():
        if isinstance(key, str) and key.casefold() == "leaf_type":
            return str(value).strip().casefold()
    return None
