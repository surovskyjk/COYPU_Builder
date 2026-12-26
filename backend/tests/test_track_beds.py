"""The ballast bed drawn under a track is its section's own at every station (T-320): a table along the track,
two beds that part, the bed of welded rail in a curve, on the section's track and on its second one.

The drawn rings are read back from the baked chunks, in their tile's axes, and compared with the outline of
the section evaluated alone, with its daylight, at the ring's station."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.sections.evaluate import CorridorDesign, section_at
from coypu_design.track.beds import TrackBed, bare, bed_of
from coypu_design.track.types import track_ranges
from coypu_io_mesh.track import BedSpan, bake_track_mesh
from coypu_kernel.lrs import project_xy
from test_bed_shapes import DOUBLE, SINGLE, laid
from test_section_extend import in_the_arc, section_named
from test_section_overlaps import polygons
from test_sections_along import Wire as Client
from test_sections_along import regions_of, with_a_table

NEAR_M = 0.005


def with_table(design: CorridorDesign, **tables) -> CorridorDesign:
    region = replace(design.regions[0], parameter_profiles={k: tuple(v) for k, v in tables.items()})
    return replace(design, regions=(region,))


def drawn(design: CorridorDesign, role: str | None = None):
    """The ballast chunks of the track of `role`, and its alignment."""
    track = design.alignment if role is None else design.targets["o"]
    start, end = track.station_start, track.station_end
    if role is not None:  # the stretch of it that lies beside the design's own track
        ends = design.alignment.horizontal.point(np.array([design.regions[0].station_from, 1000.0]))
        start, end = (float(s) for s in project_xy(track, ends)[0])
    bed = bed_of(bare(design), 0, {role})
    assert isinstance(bed, TrackBed)
    ranges = track_ranges(track.station_start, track.station_end, "heavy_rail")
    chunks = bake_track_mesh(track, ranges=ranges, beds=(BedSpan(start, end, bed),))
    return track, [chunk for chunk in chunks if chunk.surface == "ballast"]


def ring_at(chunks, station: float) -> tuple[float, np.ndarray]:
    """The ring nearest to `station`: its own station, and its corners in the project's axes."""
    chunk = min(chunks, key=lambda c: abs((c.station_start + c.station_end) / 2.0 - station))
    at = float(min(np.unique(chunk.uvs[:, 1]), key=lambda s: abs(s - station)))
    x, y, z = chunk.vertices[chunk.uvs[:, 1] == np.float32(at)].astype(np.float64).T
    return at, np.column_stack([x, -z, y]) + chunk.tile_origin


def to_line(point, ring) -> float:
    """The distance of a point to a closed line of corners."""
    found = math.inf
    for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], ring[0]], strict=True):
        size = (x1 - x0) ** 2 + (y1 - y0) ** 2
        t = 0.0 if size == 0.0 else ((point[0] - x0) * (x1 - x0) + (point[1] - y0) * (y1 - y0)) / size
        t = min(max(t, 0.0), 1.0)
        found = min(found, math.hypot(point[0] - x0 - t * (x1 - x0), point[1] - y0 - t * (y1 - y0)))
    return found


def apart(design: CorridorDesign, name: str, station: float, role: str | None = None) -> tuple[float, list]:
    """How far the drawn ring nearest to `station` of the design's track is from the section's outline, and
    that outline."""
    track, chunks = drawn(design, role)
    wanted = (
        station
        if role is None
        else float(project_xy(track, design.alignment.horizontal.point([station]))[0][0])
    )
    at, corners = ring_at(chunks, wanted)
    own = at if role is None else float(project_xy(design.alignment, track.horizontal.point([at]))[0][0])
    section = section_at(design, own)
    outline = polygons(section_named(name), section)["ballast" if role is None else "ballast_2"]
    offset = (corners[:, :2] - section.centre) @ np.array(section.across)
    ring = list(zip(offset.tolist(), corners[:, 2].tolist(), strict=True))
    return max(*(to_line(p, outline) for p in ring), *(to_line(p, ring) for p in outline)), outline


def width(outline) -> float:
    xs = [x for x, _ in outline]
    return max(xs) - min(xs)


@pytest.mark.parametrize(
    ("name", "table", "spacing"),
    [
        ("heavy_rail_ballasted_single", {"ballast_depth": ((400.0, "0.7 m"), (600.0, "0.9 m"))}, 4.0),
        (SINGLE, {"ballast_crown": ((400.0, "1.7 m"), (600.0, "2 m"))}, 4.0),
        (DOUBLE, {"bed_split": ((400.0, "0"), (600.0, "1"))}, 5.0),
        ("heavy_rail_ballasted_double", {"ballast_shoulder": ((400.0, "0.4 m"), (600.0, "0.7 m"))}, 7.0),
    ],
)
def test_the_drawn_bed_is_the_sections_in_the_middle_of_a_change(name, table, spacing):
    design = with_table(laid(name, spacing=spacing), **table)
    roles = (None, "other_track") if design.targets else (None,)
    for role in roles:
        shapes = []
        for station in (300.0, 460.0, 500.0, 700.0):
            gap, outline = apart(design, name, station, role)
            assert gap <= NEAR_M
            shapes.append(outline)
        # the change shows: the middle is neither end
        assert not np.allclose(shapes[0], shapes[2], atol=0.01)
        assert not np.allclose(shapes[2], shapes[3], atol=0.01)


@pytest.mark.parametrize("hand", [1.0, -1.0])
@pytest.mark.parametrize("cant", [0.0, 120.0])
@pytest.mark.parametrize("name", [SINGLE, DOUBLE])
def test_the_drawn_bed_of_welded_rail_is_wider_and_raised_in_a_tight_curve(name, cant, hand):
    curved = laid(name, 300.0, hand, cant, 5.0)
    station = in_the_arc(curved.alignment)
    for role in (None, "other_track") if curved.targets else (None,):
        gap, _outline = apart(curved, name, station, role)
        assert gap <= NEAR_M
    jointed = laid(name, 300.0, hand, cant, 5.0, welded_rail="0")
    assert apart(jointed, name, station)[0] <= NEAR_M
    outer = [apart(d, name, station)[1] for d in (curved, jointed)]
    if name == SINGLE:
        assert width(outer[0]) > width(outer[1]) + 0.05


def test_a_station_the_section_has_no_bed_for_keeps_the_ranges_own_shape(monkeypatch):
    design = laid(SINGLE)
    plain = bake_track_mesh(design.alignment, ranges=track_ranges(0.0, 1200.0, "heavy_rail"))
    found = bed_of(bare(design), 0, {None})
    lost = np.full((1, found.size), np.nan)

    def nothing(self, stations, places):
        from coypu_design.track.beds import Outlines

        n = len(stations)
        return Outlines(np.repeat(lost, n, 0), np.repeat(lost, n, 0), np.zeros((n, 2)), np.zeros((n, 2)))

    monkeypatch.setattr(TrackBed, "outlines", nothing)
    _track, chunks = drawn(design)
    bare_ballast = [c for c in plain if c.surface == "ballast"]
    for a, b in zip(chunks, bare_ballast, strict=True):
        assert np.isfinite(a.vertices).all()
        assert a.vertices.max(axis=0) == pytest.approx(b.vertices.max(axis=0), abs=1e-4)


async def drawn_ranges(wire: Client, design: str) -> list[dict]:
    params = {"alignment_id": design, "metadata_only": True}
    return (await wire.ok("alignment.track_mesh", params))["ranges"]


async def test_the_wire_says_when_a_table_makes_another_bed():
    """The client draws a track again when a range differs, and a table changes no plain size."""
    wire = Client()
    design, _start, _end, held = await with_a_table(wire)
    before = await drawn_ranges(wire, design)
    assert before[0]["beds_key"]
    points = [{"station": 100.0, "value": "0.7 m"}, {"station": 300.0, "value": "0.9 m"}]
    region = {**held, "parameter_profiles": {"ballast_depth": points}}
    await wire.ok("section.assign", {"design_id": design, "regions": [region]})
    after = await drawn_ranges(wire, design)
    assert after[0]["beds_key"] != before[0]["beds_key"]
    assert [{**row, "beds_key": ""} for row in after] == [{**row, "beds_key": ""} for row in before]
    await wire.ok("history.undo")
    assert await drawn_ranges(wire, design) == before
    await wire.ok("section.assign", {"design_id": design, "regions": []})
    assert await regions_of(wire, design) == []
    assert (await drawn_ranges(wire, design))[0]["beds_key"] == ""
