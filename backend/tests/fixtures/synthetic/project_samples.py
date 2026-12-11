"""Shared by the T-145 project-file tests: an exact value comparison, and a synthetic alignment that
uses every horizontal element kind."""

from __future__ import annotations

import dataclasses

import numpy as np

from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment
from coypu_kernel.modes import Mode


def assert_same(a, b, where: str = "value") -> None:
    """Equal values, with numpy arrays compared byte for byte and floats compared exactly."""
    if isinstance(a, np.ndarray):
        assert isinstance(b, np.ndarray), where
        assert a.dtype.str == b.dtype.str and a.shape == b.shape, where
        assert a.tobytes() == b.tobytes(), where
    elif dataclasses.is_dataclass(a):
        assert type(a) is type(b), where
        for f in dataclasses.fields(a):
            if f.init:
                assert_same(getattr(a, f.name), getattr(b, f.name), f"{where}.{f.name}")
    elif isinstance(a, (tuple, list)):
        assert type(a) is type(b) and len(a) == len(b), where
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            assert_same(x, y, f"{where}[{i}]")
    elif isinstance(a, dict):
        assert a.keys() == b.keys(), where
        for key in a:
            assert_same(a[key], b[key], f"{where}[{key!r}]")
    elif isinstance(a, (float, np.floating)):
        assert isinstance(b, float) and float(a).hex() == float(b).hex(), where
    else:
        assert type(a) is type(b) and a == b, where


def clothoid_alignment() -> Alignment:
    """A synthetic alignment with every horizontal element kind, each starting where the last ends."""
    line_a = Line(0.0, 0.0, 0.3, 120.0)
    x, y = line_a.end
    spiral_in = Clothoid(float(x), float(y), line_a.heading_end, 80.0, 0.0, 1.0 / 300.0)
    x, y = spiral_in.end
    arc = CircularArc(float(x), float(y), spiral_in.heading_end, 140.0, 1.0 / 300.0)
    x, y = arc.end
    spiral_out = Clothoid(float(x), float(y), arc.heading_end, 80.0, 1.0 / 300.0, 0.0)
    x, y = spiral_out.end
    line_b = Line(float(x), float(y), spiral_out.heading_end, 150.0)
    horizontal = HorizontalAlignment((line_a, spiral_in, arc, spiral_out, line_b), station_start=1000.0)
    vertical = VerticalAlignment(
        np.array([1000.0, 1400.0, horizontal.station_end]), np.array([250.0, 252.5, 251.0])
    )
    cant = CantProfile(np.array([1000.0, horizontal.station_end]), np.array([0.0, 85.0]))
    return Alignment(horizontal, vertical, cant, name="clothoid", mode=Mode.LIGHT_RAIL_TRAM)
