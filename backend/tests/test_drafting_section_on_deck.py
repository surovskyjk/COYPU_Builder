"""T-269 follow-up: a cross-section sheet draws a section on a bridge's deck as `corridor.section` draws it
there. Where the bridge removes the earthworks, the cell holds the section's track bed alone, its ballast on
the deck's top (the rail less the family's `formation_depth_m`), and no formation, sub-ballast or earthworks
path. On an abutment the cell is the one drawn without the bridge.

The design is T-257's synthetic straight line, level at the rail's 200 m, with its single-track corridor
(`test_structure_authoring`); `bridge_beam_spans_max30` stands over 150 to 240 m, its abutments 10 m long."""

from __future__ import annotations

import numpy as np

from coypu_drafting.compose import compose_sheet
from coypu_drafting.model import Path
from coypu_drafting.transform import ViewTransform
from coypu_drafting.views import cross_section as xs
from coypu_io_drawings.fonts import load_font_metrics
from coypu_server import handlers
from coypu_server.drawing_context import prepare
from coypu_server.structure_scene import builtin_families
from test_corridor_sweep import Ground
from test_document_edits import Wire
from test_structure_authoring import RAIL, build, level, straight_with_corridor

BRIDGE = "bridge_beam_spans_max30"
RANGE = (150.0, 240.0)
ON_DECK, ON_ABUTMENT = 200.0, 155.0
SCALE_N = 200
EXACT = 1e-6
FORMATION_LAYER = "xsec.area.formation_layer"


def _formation_depth() -> float:
    family = next(entry.family for entry in builtin_families() if entry.family.name == BRIDGE)
    return float(family.defaults["formation_depth_m"])


class _PlanGround(Ground):
    """The analytic ground with the heights a sheet's terrain reads."""

    def heights(self, e, n, **_kwargs):
        return self.heights_and_source(e, n)[0]


async def _sheet(monkeypatch, *, bridge: bool):
    async def ensure(session, project):
        cache = project.terrain_cache()
        cache.stack = _PlanGround(level(190.0))
        return cache

    monkeypatch.setattr(handlers, "_ensure_terrain", ensure)
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    if bridge:
        await wire.ok(
            "structure.place",
            {"alignment_id": design_id, "s_from": RANGE[0], "s_to": RANGE[1], "family": BRIDGE},
        )
    await build(wire, design_id)
    set_id = (await wire.ok("sheet_set.create", {"name": "Sections"}))["sheet_set_id"]
    params = {"sheet_set_id": set_id, "title": "Sections", "template": "a1_landscape", "style": "neutral"}
    sheet_id = (await wire.ok("sheet.create", params))["sheet_id"]
    viewport = {
        "kind": "cross_section",
        "rect": [20, 70, 800, 500],
        "scale_n": SCALE_N,
        "target": {"kind": "stations", "alignment_id": design_id, "stations": [ON_ABUTMENT, ON_DECK]},
        "orientation": "along_alignment",
        "options": {},
    }
    await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": viewport})
    terrain = await handlers._ensure_terrain(wire.session, wire.project)
    prepared = prepare(wire.project, sheet_id, terrain=terrain)
    composed = compose_sheet(prepared.view, prepared.sheet, prepared.definitions, load_font_metrics())
    vp = prepared.sheet.viewports[0]
    frame, _ = xs.section_frame(prepared.view, vp)
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    style = prepared.definitions.style(prepared.sheet.style)
    _track, layout, issues = xs.cross_section_layout(prepared.view, vp, transform, style, load_font_metrics())
    assert layout is not None and not issues
    cells = {cell.station: cell.section for cell in layout.cells}
    paths = [item for item in composed.viewports[0].model_items if isinstance(item, Path)]
    return cells, paths


def _in_cell(paths: list[Path], station: float) -> list[Path]:
    mm = f":{xs.station_mm(station)}:"
    return [item for item in paths if mm in (item.key or "")]


def _drawn(items: list[Path]) -> list[tuple[str, str]]:
    """Each path's layer and its key without the design's lineage (a new project's each time)."""
    out = []
    for item in items:
        layer, _lineage, rest = (item.key or "").split(":", 2)
        out.append((item.layer, f"{layer}:{rest}"))
    return sorted(out)


async def test_a_section_on_a_bridges_deck_draws_its_track_bed_on_the_deck_and_one_on_an_abutment_as_before(
    monkeypatch,
):
    cells, paths = await _sheet(monkeypatch, bridge=True)
    bare_cells, bare_paths = await _sheet(monkeypatch, bridge=False)

    deck = cells[ON_DECK]
    assert set(deck.plane) == {"track"}
    assert "rail_head" in deck.code
    assert abs(min(deck.height) - (RAIL - _formation_depth())) <= EXACT
    bare = bare_cells[ON_DECK]
    pairs = np.asarray(bare.links, dtype=np.int64).reshape(-1, 2)
    planes = [{bare.plane[i], bare.plane[j]} for i, j in pairs.tolist()]
    level_links = {bare.link_key[k] for k, both in enumerate(planes) if both != {"track"}}
    assert level_links, "without the bridge the section has its formation and earthworks links"
    assert not level_links & set(deck.link_key)

    def drawn_links(items: list[Path]) -> set[str]:
        return {item.key.rsplit(":", 1)[1] for item in items if item.layer.startswith("xsec.link")}

    drawn = _in_cell(paths, ON_DECK)
    assert drawn_links(drawn) == set(deck.link_key)
    assert level_links <= drawn_links(_in_cell(bare_paths, ON_DECK))
    assert not [item for item in drawn if item.layer in (FORMATION_LAYER, "xsec.cut", "xsec.fill")]

    abutment, bare_abutment = cells[ON_ABUTMENT], bare_cells[ON_ABUTMENT]
    assert tuple(abutment.code) == tuple(bare_abutment.code)
    assert tuple(abutment.plane) == tuple(bare_abutment.plane)
    assert np.array_equal(np.asarray(abutment.links), np.asarray(bare_abutment.links))
    assert np.array_equal(np.asarray(abutment.offset), np.asarray(bare_abutment.offset))
    assert np.array_equal(np.asarray(abutment.height), np.asarray(bare_abutment.height))
    assert _drawn(_in_cell(paths, ON_ABUTMENT)) == _drawn(_in_cell(bare_paths, ON_ABUTMENT))
    assert level_links <= drawn_links(_in_cell(paths, ON_ABUTMENT))
