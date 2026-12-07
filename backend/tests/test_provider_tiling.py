"""T-154 A, acceptance 2: tiling. A clip along a 20 km line gives only the boxes that touch it, and `halve`
gives
four boxes that cover the original."""

from __future__ import annotations

import math

import pytest
import shapely

from coypu_builder.io.providers import tiling


def _diagonal_clip():
    """A 20 km diagonal corridor, 50 m wide, from the origin."""
    line = shapely.LineString([(0.0, 0.0), (14_142.135, 14_142.135)])
    return line.buffer(25.0, cap_style="flat")


def test_a_20_km_corridor_keeps_only_the_boxes_it_touches():
    clip = _diagonal_clip()
    everything = tiling.grid(clip.bounds, 4000.0)
    boxes = tiling.grid(clip.bounds, 4000.0, clip)
    assert len(everything) == 25  # the lattice cells cover -4 km to 16 km on each axis, 5 x 5 of 4 km
    assert 4 <= len(boxes) < len(everything)
    assert all(shapely.intersects(shapely.box(*box), clip) for box in boxes)
    dropped = [box for box in everything if box not in boxes]
    assert dropped and not any(shapely.intersects(shapely.box(*box), clip) for box in dropped)


def test_a_box_that_only_touches_the_clip_edge_is_kept():
    clip = shapely.box(0.0, 0.0, 4000.0, 1000.0)
    boxes = tiling.grid((0.0, 0.0, 8000.0, 1000.0), 4000.0, clip)
    assert boxes == [(0.0, 0.0, 4000.0, 4000.0), (4000.0, 0.0, 8000.0, 4000.0)]


def test_a_box_clear_of_the_clip_is_dropped():
    clip = shapely.box(0.0, 0.0, 100.0, 100.0)
    assert tiling.grid((0.0, 0.0, 8000.0, 4000.0), 4000.0, clip) == [(0.0, 0.0, 4000.0, 4000.0)]


def test_halve_gives_four_boxes_that_cover_the_original_without_overlap():
    box = (-751_100.0, -1_027_100.0, -747_100.0, -1_023_100.0)
    parts = tiling.halve(box)
    assert len(parts) == 4
    area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in parts)
    assert math.isclose(area, (box[2] - box[0]) * (box[3] - box[1]))
    assert min(b[0] for b in parts) == box[0] and max(b[2] for b in parts) == box[2]
    assert min(b[1] for b in parts) == box[1] and max(b[3] for b in parts) == box[3]
    corners = {(b[0], b[1]) for b in parts}
    assert corners == {
        (box[0], box[1]),
        (box[0] + 2000.0, box[1]),
        (box[0], box[1] + 2000.0),
        (box[0] + 2000.0, box[1] + 2000.0),
    }


def test_grid_refuses_a_bad_edge_or_bounds():
    with pytest.raises(ValueError, match="edge"):
        tiling.grid((0.0, 0.0, 1.0, 1.0), 0.0)
    with pytest.raises(ValueError, match="not a finite box"):
        tiling.grid((1.0, 0.0, 0.0, 1.0), 4000.0)


def test_boxes_lie_on_a_lattice_from_zero_so_similar_clips_share_them():
    assert tiling.grid((1000.0, 0.0, 5000.0, 1000.0), 4000.0) == [
        (0.0, 0.0, 4000.0, 4000.0),
        (4000.0, 0.0, 8000.0, 4000.0),
    ]
    assert tiling.grid((2000.0, 0.0, 3000.0, 1000.0), 4000.0) == [(0.0, 0.0, 4000.0, 4000.0)]
    assert tiling.grid((-1000.0, -1000.0, 1000.0, 1000.0), 4000.0) == [
        (-4000.0, -4000.0, 0.0, 0.0),
        (0.0, -4000.0, 4000.0, 0.0),
        (-4000.0, 0.0, 0.0, 4000.0),
        (0.0, 0.0, 4000.0, 4000.0),
    ]


def test_a_plan_over_the_box_limit_is_refused_before_any_box_is_built():
    assert len(tiling.grid((0.0, 0.0, 400_000.0, 400_000.0), 4000.0)) == tiling.MAX_GRID_BOXES
    with pytest.raises(ValueError, match="limit of 10000"):
        tiling.grid((0.0, 0.0, 404_000.0, 400_000.0), 4000.0)


def test_the_box_limit_is_checked_before_the_clip_is_used(monkeypatch):
    used: list[tuple] = []

    def spy(box, clip):  # every box of the lattice would reach this call if the limit came after the loop
        used.append((box, clip))
        return False

    monkeypatch.setattr(shapely, "intersects", spy)
    with pytest.raises(ValueError, match="limit of 10000"):
        tiling.grid((0.0, 0.0, 404_000.0, 400_000.0), 4000.0, clip=object())
    assert used == []  # the limit is refused before any box is built or tested against the clip
