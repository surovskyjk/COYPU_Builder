"""A plan sheet on the Kralupy project, composed through the server's snapshot (T-216 A). The first tests use
the tracks alone; the last composes every layer group of contract 4 through the `drawing.compose` handler, on
a corridor, two turnouts, objects (one with a drawing symbol), a bridge, a synthetic terrain, three context
layers, and an imagery tile the session holds. Synthetic data only; nothing is fetched."""

from __future__ import annotations

import io
import json
from pathlib import Path as FsPath

import laspy
import numpy as np
from PIL import Image as PilImage

from coypu_document import migrations
from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import Path, Symbol
from coypu_drafting.views.plan_layers import cells_between
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_gis.imagery.mesh_tiles import IMAGE_SIZE, ImageryTile
from coypu_io_mesh.terrain_tiles import tile_edge
from coypu_server import handlers
from coypu_server.drawing_context import prepare
from coypu_server.placement_scene import alignment_of
from fixtures.synthetic.project_wire import KRALUPY_COYPU
from fixtures.synthetic.terrain import sample_irregular
from test_document_edits import Wire

CATALOGUE_DIR = (
    FsPath(__file__).resolve().parents[1]
    / "packages"
    / "design"
    / "src"
    / "coypu_design"
    / "placement"
    / "catalogue"
)


async def _kralupy_plan_sheet() -> tuple[Wire, str]:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    await wire.ok("design.derive", {"alignment_id": alignment_id})
    design_ids = [
        row.id for row in wire.project.design.values() if row.kind == migrations.ALIGNMENT_DESIGN_KIND
    ]
    assert design_ids
    set_id = (await wire.ok("sheet_set.create", {"name": "Kralupy"}))["sheet_set_id"]
    sheet = (
        await wire.ok(
            "sheet.create",
            {"sheet_set_id": set_id, "title": "Plan", "template": "a1_landscape", "style": "neutral"},
        )
    )["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": sheet,
            "viewport": {
                "kind": "plan",
                "rect": [20, 20, 800, 500],
                "scale_n": 1000,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_ids[0],
                    "s_from": 0.0,
                    "s_to": 700.0,
                },
                "orientation": "along_alignment",
            },
        },
    )
    return wire, sheet


async def test_a_kralupy_plan_sheet_composes_its_track_layers_with_their_counts():
    wire, sheet = await _kralupy_plan_sheet()
    prepared = prepare(wire.project, sheet)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    items = composed.viewports[0].model_items
    paths = [item for item in items if isinstance(item, Path)]
    counts: dict[str, int] = {}
    for item in paths:
        counts[item.layer] = counts.get(item.layer, 0) + 1
    cells = len(cells_between(0.0, 700.0))
    assert counts["track.axis"] == cells
    assert counts["track.rail"] == 2 * cells
    assert all(item.key.startswith(item.layer + ":") for item in paths)
    keys = [item.key for item in paths]
    assert len(keys) == len(set(keys))
    assert not [issue for issue in composed.issues if issue.key == "drawing.viewport_overflow"]


async def test_a_kralupy_plan_sheet_keys_and_counts_are_the_same_on_a_second_compose():
    wire, sheet = await _kralupy_plan_sheet()
    prepared = prepare(wire.project, sheet)
    first = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    second = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    assert first.digest == second.digest
    assert [i.key for i in first.viewports[0].model_items] == [i.key for i in second.viewports[0].model_items]


# --- every layer group of contract 4 on the Kralupy project, through the handler ------------------------


BOLLARD_TEXT = (CATALOGUE_DIR / "bollard.yaml").read_bytes().decode("utf-8")
DRAWN_TEXT = BOLLARD_TEXT.replace("name: bollard\n", "name: drawn_bollard\n", 1).replace(
    "licence: CC0-1.0\n", "drawing:\n  plan_symbol: tick\n  layer: object\nlicence: CC0-1.0\n", 1
)
TURNOUT_FAMILY_PREFERENCE = ("heavy_rail", "tram", "trolleybus")


def _stations_box(
    alignment, s_from: float, s_to: float, margin: float = 250.0
) -> tuple[float, float, float, float]:
    points = np.asarray(alignment.horizontal.point(np.linspace(s_from, s_to, 200)))
    return (
        float(points[:, 0].min()) - margin,
        float(points[:, 1].min()) - margin,
        float(points[:, 0].max()) + margin,
        float(points[:, 1].max()) + margin,
    )


def _world_at(alignment, station: float, offset: float, height: float = 150.0) -> dict:
    """A world placement `offset` metres to the left of the alignment at `station`, at `height`."""
    point = np.asarray(alignment.horizontal.point(np.array([station])))[0]
    heading = float(alignment.horizontal.heading(np.array([station]))[0])
    return {
        "kind": "world",
        "e": float(point[0] - offset * np.sin(heading)),
        "n": float(point[1] + offset * np.cos(heading)),
        "h": height,
    }


def _write_terrain(path: FsPath, box: tuple[float, float, float, float]) -> FsPath:
    points = sample_irregular(box, 8.0, seed=23)
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [box[0], box[1], 150.0]
    data = laspy.LasData(header)
    data.x, data.y, data.z = points[:, 0], points[:, 1], points[:, 2] + 150.0
    data.write(path)
    return path


def _write_polygons(path: FsPath, centres: list[tuple[float, float]], half: float) -> FsPath:
    features = []
    for east, north in centres:
        ring = [
            [east - half, north - half],
            [east + half, north - half],
            [east + half, north + half],
            [east - half, north + half],
            [east - half, north - half],
        ]
        features.append(
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
        )
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    return path


async def _full_plan(tmp_path: FsPath) -> tuple[Wire, str]:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    await wire.ok("design.derive", {"alignment_id": alignment_id})
    design_id = next(
        row.id for row in wire.project.design.values() if row.kind == migrations.ALIGNMENT_DESIGN_KIND
    )
    alignment = alignment_of(wire.project, design_id)
    s0 = float(alignment.horizontal.station_start)
    s1 = min(float(alignment.horizontal.station_end), s0 + 800.0)
    assert s1 - s0 >= 760.0, "the Kralupy design is too short for the plan scenario"
    box = _stations_box(alignment, s0, s1)

    # the terrain comes first: sections built without ground are flagged and break every feature line
    await wire.ok(
        "import.run",
        {
            "path": str(_write_terrain(tmp_path / "ground.las", box)),
            "kind": "terrain",
            "settings": {"horizontal_crs": "EPSG:5514"},
        },
    )
    listed = (await wire.ok("section.list"))["sections"]
    assigned = False
    for item in listed:
        region = {
            "station_from": float(alignment.horizontal.station_start),
            "station_to": float(alignment.horizontal.station_end),
            "section_ref": item["section_ref"],
        }
        reply, _, _ = await wire.call("section.assign", {"design_id": design_id, "regions": [region]})
        if reply.type == "res":
            assigned = True
            break
    assert assigned, "no section of the catalogue can be assigned to the Kralupy design alone"
    await wire.ok("corridor.build", {"design_id": design_id, "spacing_m": 5.0})
    families = (await wire.ok("junction.families"))["families"]
    turnouts = 0
    for family in families:
        if turnouts == 2:
            break
        for station in (s0 + 300.0 + 150.0 * turnouts,):
            reply, _, _ = await wire.call(
                "junction.place",
                {"family": family["name"], "placement": {"main": design_id, "station": station}},
            )
            if reply.type == "res":
                turnouts += 1
                break
    assert turnouts == 2, "two turnouts could not be placed on the Kralupy design"

    definition = await wire.ok("catalogue.import", {"text": DRAWN_TEXT})
    assert definition["name"] == "drawn_bollard"
    await wire.ok(
        "object.place",
        {"ref": "drawn_bollard", "placement": _world_at(alignment, s0 + 150.0, 3.0)},
    )
    for s in (s0 + 200.0, s0 + 260.0):
        await wire.ok("object.place", {"ref": "bollard", "placement": _world_at(alignment, s, -3.0)})
    await wire.ok(
        "structure.place",
        {
            "alignment_id": design_id,
            "s_from": s0 + 500.0,
            "s_to": s0 + 600.0,
            "family": "bridge_beam_spans_max30",
        },
    )

    centre = np.asarray(alignment.horizontal.point(np.array([s0 + 400.0])))[0]
    heading = float(alignment.horizontal.heading(np.array([s0 + 400.0]))[0])
    side = (centre[0] - 30.0 * np.sin(heading), centre[1] + 30.0 * np.cos(heading))
    for kind in ("buildings", "water", "vegetation"):
        path = _write_polygons(tmp_path / f"{kind}.geojson", [side, (side[0] + 40.0, side[1] + 40.0)], 6.0)
        await wire.ok(
            "import.run",
            {"path": str(path), "kind": kind, "settings": {"horizontal_crs": "EPSG:5514"}},
        )

    set_id = (await wire.ok("sheet_set.create", {"name": "Kralupy"}))["sheet_set_id"]
    sheet = (
        await wire.ok(
            "sheet.create",
            {"sheet_set_id": set_id, "title": "Plan", "template": "a1_landscape", "style": "neutral"},
        )
    )["sheet_id"]
    await wire.ok(
        "viewport.add",
        {
            "sheet_id": sheet,
            "viewport": {
                "kind": "plan",
                "rect": [20, 20, 800, 500],
                "scale_n": 1000,
                "target": {
                    "kind": "alignment_range",
                    "alignment_id": design_id,
                    "s_from": s0,
                    "s_to": s0 + 700.0,
                },
                "orientation": "along_alignment",
                "options": {
                    "contour_interval_m": 1.0,
                    "context": "buildings,vegetation,water",
                    "base_map": True,
                },
            },
        },
    )
    hold_imagery_tile(wire.project, box)
    return wire, sheet


def hold_imagery_tile(project, box: tuple[float, float, float, float]) -> None:
    """A composed imagery tile the session holds (the base map reads only these; nothing is fetched). The
    tile's grid is the imagery's (`tile_bounds`), at level 0, covering the box's centre."""
    cache = project.imagery_cache()
    edge = tile_edge(0)
    centre_e, centre_n = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    ix, iy = int(np.floor(centre_e / edge)), int(np.floor(centre_n / edge))
    buffer = io.BytesIO()
    PilImage.new("RGB", (IMAGE_SIZE, IMAGE_SIZE), (120, 160, 90)).save(buffer, format="JPEG")
    cache.tiles[(0, ix, iy)] = ImageryTile(
        level=0, ix=ix, iy=iy, edge_m=edge, jpeg=buffer.getvalue(), alpha=None, source_ids=("held",)
    )


async def test_a_plan_sheet_on_kralupy_has_content_in_every_layer_group_of_contract_4(tmp_path):
    wire, sheet = await _full_plan(tmp_path)
    reply, _blobs, _events = await wire.call("drawing.compose", {"sheet_id": sheet})
    assert reply.type == "res", reply.error

    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    index = await handlers._context_index(wire.session, wire.project, wire.project.context_cache())
    prepared = prepare(wire.project, sheet, terrain=terrain, context=index)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    items = composed.viewports[0].model_items
    layers = [item.layer for item in items]
    groups = {
        "track.axis": any(layer == "track.axis" for layer in layers),
        "track.rail": any(layer == "track.rail" for layer in layers),
        "corridor": any(layer.startswith("corridor.") for layer in layers),
        "junction.rail": any(layer.startswith("junction.rail.") for layer in layers),
        # the bearers' layer has `max_n` 500 (T-218 B): this sheet's view holds them, and a detail draws them
        "junction.bearer": any(junction.components.bearers for junction in prepared.view.plan_junctions()),
        "object": any(layer == "object" for layer in layers),
        "object symbol": any(isinstance(s, Symbol) and s.name == "tick" for s in composed.paper_items),
        "structure.deck": any(layer == "structure.deck" for layer in layers),
        "structure.pier": any(layer == "structure.pier" for layer in layers),
        "terrain.contour": any(layer.startswith("terrain.contour") for layer in layers),
        "context.buildings": any(layer == "context.buildings" for layer in layers),
        "context.vegetation": any(layer == "context.vegetation" for layer in layers),
        "context.water": any(layer == "context.water" for layer in layers),
        "basemap": any(layer == "basemap" for layer in layers),
    }
    assert all(groups.values()), (
        {name: present for name, present in groups.items() if not present},
        sorted(set(layers)),
    )
    assert not [issue for issue in composed.issues if issue.key == "drawing.viewport_overflow"]
