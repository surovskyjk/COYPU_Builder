"""The track schematic (T-218 B, contract B9; acceptance criteria 8, 9 and 10).

On Kralupy's network with its parallel track and two crossovers, every link is drawn once, the nodes' x
follow their abscissas on the reference, each crossover's diagonal joins its two tracks' lanes, no two tracks
share a lane over overlapping x, and a second run gives the same drawing. A junction's chainage text is the
style's format of its displayed station. Forty junctions in 200 m on an A3 are crowded and their symbols do
not overlap. Synthetic networks pin the lanes (the nearest free lane on the side a track leaves its parent)
and the x (in abscissa order, not in the links' order)."""

from __future__ import annotations

import math
import time
from pathlib import Path as FilePath

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.compose import compose_sheet
from coypu_drafting.formats import format_chainage
from coypu_drafting.model import Angle, ComposedSheet, NoTarget, Path, Symbol, Text, Viewport
from coypu_drafting.schematic_layout import extended_abscissa, paper_positions, schematic_layout
from coypu_drafting.view import (
    NetworkJunction,
    NetworkLink,
    NetworkNode,
    NetworkTrack,
    SchematicNetwork,
    SchematicPlatform,
)
from coypu_io_drawings.fonts import load_font_metrics
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_server import junction_core
from coypu_server.drawing_context import prepare
from drafting_support import StubView, definitions, legend_viewport, metrics, sheet, titled
from fixtures.synthetic.junctions import kralupy_tracks, place
from test_document_edits import Wire
from timing_budget import assert_median_within_budget, measuring

CROSSOVER = "heavy_rail_crossover_r300_1in9"
CROSSOVERS_AT = (1500.0, 2800.0)
EPS = 1e-9


def straight(x0: float, y0: float, x1: float, y1: float) -> Alignment:
    heading = math.atan2(y1 - y0, x1 - x0)
    return Alignment.flat(
        HorizontalAlignment((Line(x0, y0, heading, math.hypot(x1 - x0, y1 - y0)),), station_start=0.0)
    )


def schematic_viewport(*, rect=(20.0, 20.0, 800.0, 300.0), options=None) -> Viewport:
    return Viewport(
        id="v1",
        kind="schematic",
        rect=rect,
        scale_n=1,
        vertical_n=None,
        target=NoTarget(),
        orientation=Angle(0.0),
        options=dict(options or {}),
    )


class SchematicView(StubView):
    """A stub document holding one network and its platforms."""

    def __init__(
        self, network: SchematicNetwork | None, platforms: tuple[SchematicPlatform, ...] = ()
    ) -> None:
        super().__init__()
        self._network = network
        self._platforms = platforms

    def stage_order(self) -> tuple[str, ...]:
        return ()

    def schematic_network(self, mode: str) -> SchematicNetwork | None:
        return self._network if self._network is not None and self._network.mode == mode else None

    def schematic_platforms(self) -> tuple[SchematicPlatform, ...]:
        return self._platforms


# --- reading a composed schematic ------------------------------------------------------------------------


def track_paths(composed: ComposedSheet) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for item in composed.paper_items:
        if isinstance(item, Path) and (item.key or "").startswith("schematic.track:"):
            link = item.key.removeprefix("schematic.track:")
            assert link not in found, f"link {link} drawn twice"
            found[link] = item
    return found


def node_x(network: SchematicNetwork, paths: dict[str, Path]) -> dict[str, float]:
    """Each node's x as its links' drawn ends give it; every link at a node gives the same x."""
    xs: dict[str, list[float]] = {}
    for link in network.links:
        points = paths[link.id].points
        xs.setdefault(link.start_node, []).append(float(points[0, 0]))
        xs.setdefault(link.end_node, []).append(float(points[-1, 0]))
    for node, values in xs.items():
        assert max(values) - min(values) <= EPS, node
    return {node: values[0] for node, values in xs.items()}


def lane_runs(network: SchematicNetwork, paths: dict[str, Path]) -> list[tuple[str, float, float, float]]:
    """Every horizontal run of a drawn link: (its track, y, x from, x to)."""
    tracks = {link.id: link.track for link in network.links}
    runs = []
    for link, path in paths.items():
        points = path.points
        for a, b in zip(points[:-1], points[1:], strict=True):
            if abs(a[1] - b[1]) <= EPS and abs(a[0] - b[0]) > EPS:
                runs.append((tracks[link], float(a[1]), float(min(a[0], b[0])), float(max(a[0], b[0]))))
    return runs


def assert_no_shared_lane_over_overlapping_x(runs) -> None:
    for i, (track_a, y_a, a0, a1) in enumerate(runs):
        for track_b, y_b, b0, b1 in runs[i + 1 :]:
            if track_a != track_b and abs(y_a - y_b) <= EPS:
                assert not (a0 < b1 - EPS and b0 < a1 - EPS), (track_a, track_b, y_a, (a0, a1), (b0, b1))


def track_lane_y(runs) -> dict[str, float]:
    found: dict[str, set[float]] = {}
    for track, y, _a, _b in runs:
        found.setdefault(track, set()).add(round(y, 9))
    assert all(len(ys) == 1 for ys in found.values()), found
    return {track: next(iter(ys)) for track, ys in found.items()}


def abscissa_order_holds(network: SchematicNetwork, reference: str, xs: dict[str, float]) -> None:
    tracks = {track.id: track for track in network.tracks}
    nodes = [node for node in network.nodes if node.id in xs]
    abscissa = extended_abscissa(tracks[reference].alignment, np.array([node.position for node in nodes]))
    pairs = sorted(zip(abscissa.tolist(), [xs[node.id] for node in nodes], strict=True))
    for (u_a, x_a), (u_b, x_b) in zip(pairs[:-1], pairs[1:], strict=True):
        if u_b - u_a > 1e-6:
            assert x_b > x_a + EPS, (u_a, u_b, x_a, x_b)
        else:
            assert abs(x_b - x_a) <= EPS


# --- criterion 8: Kralupy with a second track and two crossovers -----------------------------------------


@pytest.fixture(scope="module")
def kralupy_network(tmp_path_factory):
    import asyncio

    async def build():
        path = FilePath(tmp_path_factory.mktemp("schematic")) / "kralupy.coypub"
        session, main, parallel = await kralupy_tracks(path)
        for station in CROSSOVERS_AT:
            await place(session, CROSSOVER, main, station, hand="left", second=parallel)
        wire = Wire(session.project)
        set_id = (await wire.ok("sheet_set.create", {"name": "Schematic"}))["sheet_set_id"]
        params = {
            "sheet_set_id": set_id,
            "title": "Schematic",
            "template": "a1_landscape",
            "style": "neutral",
        }
        sheet_id = (await wire.ok("sheet.create", params))["sheet_id"]
        viewport = {
            "kind": "schematic",
            "rect": [20, 100, 780, 300],
            "scale_n": 1,
            "target": {"kind": "none"},
        }
        await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": viewport})
        return session, main, parallel, sheet_id

    return asyncio.run(build())


def _compose_kralupy(kralupy_network) -> tuple[ComposedSheet, SchematicNetwork]:
    session, _main, _parallel, sheet_id = kralupy_network
    prepared = prepare(session.project, sheet_id)
    network = prepared.view.schematic_network("heavy_rail")
    assert network is not None
    composed = compose_sheet(prepared.view, titled(prepared.sheet), prepared.definitions, load_font_metrics())
    return composed, network


def test_kralupy_draws_every_link_once_in_abscissa_order_and_each_crossover_joins_its_tracks_lanes(
    kralupy_network,
):
    composed, network = _compose_kralupy(kralupy_network)
    _session, main, parallel, _sheet = kralupy_network
    paths = track_paths(composed)
    assert sorted(paths) == sorted(link.id for link in network.links)
    assert len(network.links) == 8 and not composed.issues
    reference = max(
        network.tracks, key=lambda t: (t.alignment.station_end - t.alignment.station_start, t.lineage)
    ).id
    assert reference in (main, parallel)
    xs = node_x(network, paths)
    abscissa_order_holds(network, reference, xs)

    runs = lane_runs(network, paths)
    assert_no_shared_lane_over_overlapping_x(runs)
    lanes = track_lane_y(runs)
    assert set(lanes) == {main, parallel} and lanes[main] < lanes[parallel]  # the parallel is left: up
    legs = [link for link in network.links if link.track not in (main, parallel)]
    assert len(legs) == 2
    nodes = {node.id: node for node in network.nodes}
    for leg in legs:
        points = paths[leg.id].points
        assert len(points) == 2 and nodes[leg.start_node].kind == nodes[leg.end_node].kind == "turnout"
        on = {
            link.track
            for link in network.links
            if link.track in (main, parallel) and leg.start_node in (link.start_node, link.end_node)
        }
        (start_track,) = on
        (end_track,) = {main, parallel} - on
        assert abs(points[0, 1] - lanes[start_track]) <= EPS and abs(points[-1, 1] - lanes[end_track]) <= EPS
    symbols = [s for s in composed.paper_items if isinstance(s, Symbol) and s.layer == "schematic.symbol"]
    assert sorted(s.name for s in symbols) == ["schematic.buffer_stop"] * 4 + ["schematic.turnout"] * 4


def test_kralupy_composes_the_same_schematic_twice(kralupy_network):
    first, _ = _compose_kralupy(kralupy_network)
    second, _ = _compose_kralupy(kralupy_network)
    assert first.digest == second.digest


# --- criterion 9: the junction's chainage ------------------------------------------------------------------


def test_each_junction_label_is_its_number_and_the_styles_format_of_its_displayed_station(kralupy_network):
    composed, network = _compose_kralupy(kralupy_network)
    session = kralupy_network[0]
    rows = junction_core.rows(session.project)
    formats = definitions().style(definitions().builtin["neutral"]).number_formats
    labels = {
        item.key.split(":")[-1]: item.text
        for item in composed.paper_items
        if isinstance(item, Text) and (item.key or "").startswith("schematic_junction:")
    }
    assert sorted(labels) == sorted(rows)
    order = sorted(rows, key=lambda j: rows[j][1].placement.station)
    for number, junction_id in enumerate(order, start=1):
        record = rows[junction_id][1]
        breaks = session.project.design_entry(record.placement.main).design.chainage_breaks
        shown = format_chainage(displayed_station(breaks, record.placement.station), formats)
        assert labels[junction_id] == f"{number}  {shown}"
    assert {j.id for j in network.junctions} == set(rows)


def test_a_junction_after_a_chainage_break_shows_the_break_s_chainage():
    reference = straight(0.0, 0.0, 1000.0, 0.0)
    leg = straight(400.0, 0.0, 500.0, 10.0)
    breaks = (ChainageBreak(station=300.0, back=300.0, ahead=12_000.0),)
    network = SchematicNetwork(
        "heavy_rail",
        (
            NetworkTrack("r", "r", "Main", reference, breaks),
            NetworkTrack("l", "l", "Siding", leg),
        ),
        (
            NetworkNode("r/start", "buffer_stop", (0.0, 0.0)),
            NetworkNode("r/end", "buffer_stop", (1000.0, 0.0)),
            NetworkNode("j/turnout", "turnout", (400.0, 0.0), "j"),
            NetworkNode("l/end", "buffer_stop", (500.0, 10.0)),
        ),
        (
            NetworkLink("r@a", "r", "r/start", "j/turnout", 0.0, 400.0),
            NetworkLink("r@b", "r", "j/turnout", "r/end", 400.0, 1000.0),
            NetworkLink("l@a", "l", "j/turnout", "l/end", 0.0, leg.station_end),
        ),
        (NetworkJunction("j", "r", 400.0),),
    )
    composed = compose_sheet(
        SchematicView(network), sheet(viewports=(schematic_viewport(),)), definitions(), metrics()
    )
    (label,) = [i for i in composed.paper_items if isinstance(i, Text) and i.key == "schematic_junction:v1:j"]
    assert label.text == "1  km 12.100"
    cs = definitions().style(definitions().builtin["neutral_cs"]).number_formats
    assert format_chainage(displayed_station(breaks, 400.0), cs) == "km 12,100"


# --- lanes and x on synthetic networks ---------------------------------------------------------------------


def _branching() -> SchematicNetwork:
    """A 1000 m reference with four sidings: two on the left over overlapping x, one on the right, and one on
    the left beyond the first two. The links' ids are in reverse abscissa order."""
    reference = straight(0.0, 0.0, 1000.0, 0.0)
    sidings = {
        "t1": (100.0, 500.0, 4.0),
        "t2": (200.0, 700.0, 8.0),
        "t3": (300.0, 600.0, -4.0),
        "t4": (800.0, 950.0, 4.0),
    }
    tracks = [NetworkTrack("ref", "a", "Main", reference)]
    nodes = [
        NetworkNode("ref/start", "buffer_stop", (0.0, 0.0)),
        NetworkNode("ref/end", "buffer_stop", (1000.0, 0.0)),
    ]
    links = []
    junctions = []
    cuts = sorted(start for start, _end, _y in sidings.values())
    for name, (start, end, y) in sidings.items():
        alignment = straight(start, 0.0, end, y)
        tracks.append(NetworkTrack(name, f"b{name}", name.upper(), alignment))
        nodes.append(NetworkNode(f"{name}/turnout", "turnout", (start, 0.0), name))
        nodes.append(NetworkNode(f"{name}/end", "buffer_stop", (end, y)))
        links.append(
            NetworkLink(
                f"z{9 - len(links)}", name, f"{name}/turnout", f"{name}/end", 0.0, alignment.station_end
            )
        )
        junctions.append(NetworkJunction(name, "ref", start))
    by_start = {start: name for name, (start, _end, _y) in sidings.items()}
    previous, s_prev = "ref/start", 0.0
    for start in [*cuts, 1000.0]:
        node = f"{by_start[start]}/turnout" if start in by_start else "ref/end"
        links.append(NetworkLink(f"y{9 - len(links)}", "ref", previous, node, s_prev, start))
        previous, s_prev = node, start
    return SchematicNetwork("heavy_rail", tuple(tracks), tuple(nodes), tuple(links), tuple(junctions))


def test_each_track_takes_the_nearest_free_lane_on_the_side_it_leaves_its_parent():
    layout = schematic_layout(_branching(), "ref", 600.0, 12.0)
    assert dict(layout.lanes) == {"ref": 0, "t1": 1, "t2": 2, "t3": -1, "t4": 1}
    assert not layout.crowded and not layout.connectors


def test_the_drawing_puts_no_two_tracks_in_one_lane_over_overlapping_x_and_keeps_abscissa_order():
    network = _branching()
    composed = compose_sheet(
        SchematicView(network), sheet(viewports=(schematic_viewport(),)), definitions(), metrics()
    )
    paths = track_paths(composed)
    assert sorted(paths) == sorted(link.id for link in network.links)
    runs = lane_runs(network, paths)
    assert_no_shared_lane_over_overlapping_x(runs)
    lanes = track_lane_y(runs)
    assert lanes["t1"] == lanes["t4"] > lanes["ref"] > lanes["t3"] and lanes["t2"] > lanes["t1"]
    abscissa_order_holds(network, "ref", node_x(network, paths))
    for name in ("t1", "t2", "t3", "t4"):
        (link,) = [link for link in network.links if link.track == name]
        points = paths[link.id].points
        assert abs(points[0, 1] - lanes["ref"]) <= EPS and abs(points[1, 1] - lanes[name]) <= EPS
        assert abs(points[1, 0] - points[0, 0] - 6.0) <= EPS  # the diagonal spans half of min_gap_mm


def test_x_keeps_the_minimum_gap_and_fills_the_width_exactly():
    xs, gap, crowded = paper_positions([0.0, 1.0, 2.0, 500.0, 1000.0], 400.0, 12.0)
    assert not crowded and gap == 12.0 and abs(xs[-1] - 400.0) <= EPS and xs[0] == 0.0
    assert all(b - a >= 12.0 - EPS for a, b in zip(xs[:-1], xs[1:], strict=True))
    xs, gap, crowded = paper_positions([float(k) for k in range(41)], 200.0, 12.0)
    assert crowded and abs(gap - 5.0) <= EPS and abs(xs[-1] - 200.0) <= EPS


def test_a_platform_is_a_rectangle_beside_its_lane_on_its_side_with_its_chainages():
    network = _branching()
    platforms = (
        SchematicPlatform("p1", "Platform 1", "ref", 820.0, 900.0, "right"),
        SchematicPlatform("p2", "Platform 2", "t2", 100.0, 300.0, "left"),
    )
    composed = compose_sheet(
        SchematicView(network, platforms), sheet(viewports=(schematic_viewport(),)), definitions(), metrics()
    )
    lanes = track_lane_y(lane_runs(network, track_paths(composed)))
    rectangles = {
        item.key: item.points
        for item in composed.paper_items
        if (item.key or "").startswith("schematic.platform:")
    }
    below = rectangles["schematic.platform:p1"]
    assert below[:, 1].max() < lanes["ref"] and below[:, 1].min() > lanes["t3"]
    above = rectangles["schematic.platform:p2"]
    assert above[:, 1].min() > lanes["t2"]
    texts = {i.key: i.text for i in composed.paper_items if isinstance(i, Text)}
    assert texts["schematic_platform:v1:p1"] == "Platform 1  km 0.820 – km 0.900"
    assert texts["schematic_platform:v1:p2"] == "Platform 2  km 0.100 – km 0.300"
    assert not composed.unplaced


def test_an_unknown_reference_or_mode_is_reported():
    network = _branching()
    viewport = schematic_viewport(options={"reference": "missing"})
    record = titled(sheet(viewports=(viewport,)))
    composed = compose_sheet(SchematicView(network), record, definitions(), metrics())
    assert [i.key for i in composed.issues] == ["drawing.schematic_reference_unknown"]
    viewport = schematic_viewport(options={"mode": "tram"})
    record = titled(sheet(viewports=(viewport,)))
    composed = compose_sheet(SchematicView(network), record, definitions(), metrics())
    assert [(i.key, i.args) for i in composed.issues] == [("drawing.schematic_unavailable", {"mode": "tram"})]


def test_show_leaves_out_the_junctions_platforms_and_track_names_it_does_not_name():
    network = _branching()
    viewport = schematic_viewport(options={"show": "platforms"})
    composed = compose_sheet(SchematicView(network), sheet(viewports=(viewport,)), definitions(), metrics())
    keys = [item.key or "" for item in composed.paper_items]
    assert not [k for k in keys if k.startswith(("schematic_junction:", "schematic_track:"))]
    names = {s.name for s in composed.paper_items if isinstance(s, Symbol) and s.layer == "schematic.symbol"}
    assert names == {"schematic.buffer_stop"}


@pytest.mark.parametrize("style", ["neutral", "neutral_cs"])
def test_the_legend_names_the_schematic_symbols_in_both_styles(style):
    viewports = (schematic_viewport(rect=(20.0, 20.0, 500.0, 150.0)), legend_viewport())
    the_sheet = sheet(style=style, viewports=viewports)
    composed = compose_sheet(SchematicView(_branching()), the_sheet, definitions(), metrics())
    labels = definitions().style(definitions().builtin[style]).labels
    texts = {item.text for item in composed.paper_items if isinstance(item, Text)}
    for name in ("turnout", "buffer_stop"):
        (template,) = labels[f"legend.symbol.schematic.{name}"]
        assert template in texts
    assert not [issue for issue in composed.issues if issue.key == "drawing.legend_full"]


# --- criterion 10: crowding --------------------------------------------------------------------------------


def _crowded() -> SchematicNetwork:
    """Forty turnouts 5 m apart on a 1000 m reference, each with a 20 m siding to the left."""
    reference = straight(0.0, 0.0, 1000.0, 0.0)
    tracks = [NetworkTrack("ref", "a", "Main", reference)]
    nodes = [
        NetworkNode("ref/start", "buffer_stop", (0.0, 0.0)),
        NetworkNode("ref/end", "buffer_stop", (1000.0, 0.0)),
    ]
    links, junctions = [], []
    previous, s_prev = "ref/start", 0.0
    for k in range(40):
        start = 400.0 + 5.0 * k
        name = f"s{k:02d}"
        alignment = straight(start, 0.0, start + 19.8, 2.2)
        tracks.append(NetworkTrack(name, f"b{name}", "", alignment))
        nodes.append(NetworkNode(f"{name}/turnout", "turnout", (start, 0.0), name))
        nodes.append(NetworkNode(f"{name}/end", "buffer_stop", (start + 19.8, 2.2)))
        links.append(
            NetworkLink(f"{name}@leg", name, f"{name}/turnout", f"{name}/end", 0.0, alignment.station_end)
        )
        links.append(NetworkLink(f"ref@{k:02d}", "ref", previous, f"{name}/turnout", s_prev, start))
        junctions.append(NetworkJunction(name, "ref", start))
        previous, s_prev = f"{name}/turnout", start
    links.append(NetworkLink("ref@end", "ref", previous, "ref/end", s_prev, 1000.0))
    return SchematicNetwork("heavy_rail", tuple(tracks), tuple(nodes), tuple(links), tuple(junctions))


def _symbol_box(item: Symbol, style) -> tuple[float, float, float, float]:
    shape = style.symbols[item.name]
    points = np.array([p for path in shape.paths for p in path.points], dtype=np.float64) * item.scale
    c, s = math.cos(item.rotation_rad), math.sin(item.rotation_rad)
    turned = points @ np.array([[c, s], [-s, c]]) + np.asarray(item.at)
    return (
        float(turned[:, 0].min()),
        float(turned[:, 1].min()),
        float(turned[:, 0].max()),
        float(turned[:, 1].max()),
    )


def test_forty_junctions_in_200_m_on_an_a3_are_crowded_and_their_symbols_do_not_overlap():
    viewport = schematic_viewport(rect=(20.0, 20.0, 380.0, 200.0))
    the_sheet = sheet(template="a3_landscape", viewports=(viewport,))
    composed = compose_sheet(SchematicView(_crowded()), the_sheet, definitions(), metrics())
    (crowded,) = [i for i in composed.issues if i.key == "drawing.schematic_crowded"]
    assert crowded.args["min_gap_mm"] == 12.0 and 0.0 < crowded.args["gap_mm"] < 12.0
    style = definitions().style(definitions().builtin["neutral"])
    symbols = [s for s in composed.paper_items if isinstance(s, Symbol) and s.layer == "schematic.symbol"]
    assert len(symbols) == 82
    boxes = [_symbol_box(s, style) for s in symbols]
    for i, a in enumerate(boxes):
        assert viewport.rect[0] <= a[0] and a[2] <= viewport.rect[0] + viewport.rect[2]
        for b in boxes[i + 1 :]:
            assert a[2] <= b[0] + EPS or b[2] <= a[0] + EPS or a[3] <= b[1] + EPS or b[3] <= a[1] + EPS, (
                a,
                b,
            )
    assert_no_shared_lane_over_overlapping_x(lane_runs(_crowded(), track_paths(composed)))


# --- the budget ---------------------------------------------------------------------------------------------


def test_the_crowded_a3_schematic_composes_within_its_budget():
    viewport = schematic_viewport(rect=(20.0, 20.0, 380.0, 200.0))
    the_sheet = sheet(template="a3_landscape", viewports=(viewport,))
    view = SchematicView(_crowded())
    samples: list[float] = []
    with measuring():
        for _ in range(5):
            began = time.perf_counter()
            compose_sheet(view, the_sheet, definitions(), metrics())
            samples.append((time.perf_counter() - began) * 1000.0)
    assert_median_within_budget(samples, 2000.0, "schematic A3 compose, 40 junctions")
