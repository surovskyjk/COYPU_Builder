"""The second method itself (T-309): it shares no code with the product, and its closed forms, its quadrature
and its exact fractions agree with values worked out by hand."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

from accuracy.reference import Chain, Element, Profile, integrate, swept_volume


def test_the_second_method_imports_nothing_of_the_product():
    tree = ast.parse(Path(__file__).with_name("reference.py").read_text(encoding="utf-8"))
    names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    names += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert names and not [name for name in names if name.startswith("coypu")]
    assert "numpy" not in names and "scipy" not in names


def test_the_quadrature_gives_the_fresnel_integrals_at_one():
    cosine = integrate(lambda t: math.cos(math.pi * t * t / 2.0), 0.0, 1.0)
    sine = integrate(lambda t: math.sin(math.pi * t * t / 2.0), 0.0, 1.0)
    assert cosine == pytest.approx(0.7798934003768228, abs=1e-14)  # a published table's C(1) and S(1)
    assert sine == pytest.approx(0.4382591473903548, abs=1e-14)


def test_a_quarter_circle_ends_where_the_compass_puts_it():
    quarter = Chain(0.0, 0.0, 0.0, 0.0, (Element("arc", 20.0 * math.pi / 2.0, 1 / 20.0, 1 / 20.0),))
    e, n, heading, _ = quarter.at(quarter.end)
    assert (e, n, heading) == pytest.approx((20.0, 20.0, math.pi / 2.0), abs=1e-12)
    assert quarter.nearest(5.0, 15.0) == pytest.approx((10.0 * math.pi / 2.0, 20.0 - math.hypot(5, 5)))


def test_a_parabola_and_a_circle_meet_at_the_vertex_only_to_the_second_order():
    profile = Profile(((0.0, 0.0, 0.0), (100.0, 1.0, 1_000.0), (200.0, 0.0, 0.0)))
    assert profile.height(100.0) == pytest.approx(1.0 - 10.0**2 / 2_000.0, abs=1e-15)
    circle = 1.0 - 1_000.0 * (1.0 / math.cos(math.atan(0.01)) - 1.0)
    assert profile.circle_height(1, 100.0) == pytest.approx(circle, abs=1e-12)


def test_a_swept_rectangle_is_the_sector_of_a_ring():
    rectangle = [(2.0, 0.0), (5.0, 0.0), (5.0, 1.0), (2.0, 1.0)]  # on the inside of a left curve of R 20
    ring = 0.5 * (18.0**2 - 15.0**2) * (30.0 / 20.0)
    assert swept_volume(rectangle, 1 / 20.0, 30.0) == pytest.approx(ring, rel=1e-14)
