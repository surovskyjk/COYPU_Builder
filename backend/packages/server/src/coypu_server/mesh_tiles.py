"""Meshes sent as float32 near an origin of their own: the tiles the cables' (T-282) and the drainage's
(T-330) scenes are cut into, so that a line kilometres long keeps its float32 points near an origin."""

from __future__ import annotations

from typing import Final

import numpy as np

TILE_M: Final = 512.0


def tiles(points: np.ndarray, corners: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """The faces (or the segments) of `corners`, (n, 3) or (n, 2) indices into `points`, by the tile their
    middle lies in: each tile's origin and the rows of `corners` in it, in order."""
    middle = points[corners].mean(axis=1)
    found, which = np.unique(np.floor(middle[:, [0, 2]] / TILE_M), axis=0, return_inverse=True)
    out = []
    for index, (x, z) in enumerate(found):
        origin = np.array([(x + 0.5) * TILE_M, 0.0, (z + 0.5) * TILE_M])
        origin[1] = np.round(float(points[:, 1].mean()) / TILE_M) * TILE_M
        out.append((origin, np.flatnonzero(which.reshape(-1) == index)))
    return out
