"""Whether an item's mesh is closed (T-287): every directed edge is met by its opposite as often as itself,
its corners taken by position, so faces that only touch do not hide a hole."""

from __future__ import annotations

from collections import Counter

import numpy as np

from coypu_design.placement.primitives import Mesh


def open_edges(mesh: Mesh) -> int:
    """How many directed edges have no opposite; 0 for closed bodies with one winding."""
    _unique, corner = np.unique(np.round(mesh.positions, 7), axis=0, return_inverse=True)
    corners = corner.reshape(-1)[np.asarray(mesh.triangles)]
    edges = Counter(
        (int(row[k]), int(row[(k + 1) % 3]))
        for row in corners
        for k in range(3)
        if row[k] != row[(k + 1) % 3]
    )
    return sum(1 for (a, b), count in edges.items() if edges[(b, a)] != count)
