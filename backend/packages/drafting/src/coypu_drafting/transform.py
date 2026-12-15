"""The model-to-paper transform of a viewport (ADR 0023 §3; contract A4).

`paper = c + (1000 / N) · R(θ) · (model − model_origin)`, with `c` the centre of the frame rectangle, N the
scale and θ the rotation. Points are (2,) or (n, 2) arrays, in metres on the model side and millimetres on
the paper side.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coypu_drafting.model import ViewportFrame


@dataclass(frozen=True)
class ViewTransform:
    frame: ViewportFrame
    scale_n: int
    rotation: float
    model_origin: tuple[float, float]

    @property
    def centre(self) -> tuple[float, float]:
        x, y, width, height = self.frame.rect
        return (x + width / 2.0, y + height / 2.0)

    def _matrix(self) -> np.ndarray:
        cos, sin = np.cos(self.rotation), np.sin(self.rotation)
        return np.array([[cos, -sin], [sin, cos]], dtype=np.float64)

    def to_paper(self, points: object) -> np.ndarray:
        """The paper millimetres of model points: rows are multiplied by R^T, which is R applied to column
        vectors."""
        array = np.asarray(points, dtype=np.float64)
        origin = np.asarray(self.model_origin, dtype=np.float64)
        scale = 1000.0 / self.scale_n
        return np.asarray(self.centre, dtype=np.float64) + scale * ((array - origin) @ self._matrix().T)

    def to_model(self, points: object) -> np.ndarray:
        """The model metres of paper points, the inverse of `to_paper`."""
        array = np.asarray(points, dtype=np.float64)
        origin = np.asarray(self.model_origin, dtype=np.float64)
        scale = 1000.0 / self.scale_n
        relative = (array - np.asarray(self.centre, dtype=np.float64)) / scale
        return origin + relative @ self._matrix()
