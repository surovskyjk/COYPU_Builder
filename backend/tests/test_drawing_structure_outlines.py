"""T-263 (contract 2, criterion 3): a plan sheet over a bridge, a tunnel and a noise wall draws each as a
closed outline on its structure's layer, hatched by its material, and its legend lists the three layers and
their hatches. The design is T-257's synthetic straight line with its corridor
(`test_structure_authoring`), on a level ground with one hill for the tunnel.

T-269 (contract 4): at the sheet's 1:2000 the noise wall's 0.2 m footprint is 0.1 mm on paper, under the
neutral style's 1 mm `solid_fill_below_mm`, so it is filled solid in its layer pen's colour, not hatched,
and the legend lists it as a solid."""

from __future__ import annotations

import numpy as np

from coypu_drafting.model import Path
from coypu_server import handlers
from coypu_server.drawing_context import composition_key_of
from test_corridor_sweep import Ground
from test_document_edits import Wire
from test_structure_authoring import E0, FILL_GROUND, build, straight_with_corridor

PLACED = {
    "bridge_beam_spans_max30": ("structure.deck", (150.0, 240.0)),
    "tunnel_single_track": ("structure.tunnel", (600.0, 900.0)),
    "noise_wall_3m": ("structure.noise_wall", (1000.0, 1100.0)),
}
HATCH = {
    "structure.deck": "reinforced_concrete",
    "structure.tunnel": "concrete",
}
SOLID = "structure.noise_wall"


def _ground(e, n):
    s = np.asarray(e, dtype=np.float64) - E0
    return np.where((s > 550.0) & (s < 950.0), 230.0, FILL_GROUND)


class _PlanGround(Ground):
    """The analytic ground with the heights a plan's terrain reads."""

    def heights(self, e, n, **_kwargs):
        return self.heights_and_source(e, n)[0]


def _use_ground(monkeypatch) -> None:
    async def ensure(session, project):
        cache = project.terrain_cache()
        cache.stack = _PlanGround(_ground)
        return cache

    monkeypatch.setattr(handlers, "_ensure_terrain", ensure)


async def _composed(monkeypatch):
    _use_ground(monkeypatch)
    wire = Wire()
    design_id = await straight_with_corridor(wire)
    for family, (_layer, (s0, s1)) in PLACED.items():
        await wire.ok(
            "structure.place", {"alignment_id": design_id, "s_from": s0, "s_to": s1, "family": family}
        )
    await build(wire, design_id)
    set_id = (await wire.ok("sheet_set.create", {"name": "Structures"}))["sheet_set_id"]
    sheet_id = (
        await wire.ok(
            "sheet.create",
            {"sheet_set_id": set_id, "title": "Plan", "template": "a1_landscape", "style": "neutral"},
        )
    )["sheet_id"]
    viewport = {
        "kind": "plan",
        "rect": [30, 160, 760, 400],
        "scale_n": 2000,
        "target": {"kind": "alignment_range", "alignment_id": design_id, "s_from": 100.0, "s_to": 1200.0},
    }
    await wire.ok("viewport.add", {"sheet_id": sheet_id, "viewport": viewport})
    await wire.ok("drawing.compose", {"sheet_id": sheet_id})
    held = wire.session.project.drawings.lookup(composition_key_of(wire.session.project, sheet_id))
    assert held is not None and held.sheet is not None
    return held.sheet


def _outlines(composed, layer: str) -> list[Path]:
    return [
        item
        for viewport in composed.viewports
        for item in viewport.model_items
        if isinstance(item, Path) and item.layer == layer and (item.key or "").endswith(".area")
    ]


async def test_a_bridge_a_tunnel_and_a_noise_wall_are_closed_hatched_outlines_listed_in_the_legend(
    monkeypatch,
):
    composed = await _composed(monkeypatch)
    for family, (layer, (s0, s1)) in PLACED.items():
        outlines = _outlines(composed, layer)
        assert len(outlines) == 1, (family, layer)
        (outline,) = outlines
        assert outline.closed and len(outline.points) >= 4
        if layer == SOLID:
            pen = next(found.pen for found in composed.layers if found.name == layer)
            assert outline.fill is not None and outline.fill.kind == "solid", layer
            assert outline.fill.colour == pen.colour
        else:
            assert outline.fill is not None and outline.fill.hatch is not None, layer
            assert outline.fill.hatch.name == HATCH[layer]
        # The outline spans its structure along the track and has a width across it.
        frame = next(viewport.frame for viewport in composed.viewports if viewport.frame.kind == "plan")
        length_mm = (s1 - s0) * 1000.0 / frame.scale_n
        points = np.asarray(outline.points, dtype=np.float64)
        extent = np.ptp(points, axis=0)
        assert max(extent) >= 0.9 * length_mm and min(extent) > 0.0
    labels = {layer.name: layer.label for layer in composed.layers}
    for layer, hatch in HATCH.items():
        assert layer in composed.legend.layers
        assert hatch in composed.legend.hatches
        assert labels[layer] != layer, layer  # named by the style's label, not by the layer's name
    assert SOLID in composed.legend.layers and SOLID in composed.legend.solids
    assert not set(HATCH) & set(composed.legend.solids)
    assert labels[SOLID] != SOLID
