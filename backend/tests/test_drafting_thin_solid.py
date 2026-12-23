"""T-269 contract 4: a hatched part thinner on paper than the style's `solid_fill_below_mm` is filled solid in
its pen's colour, and the legend lists it as a solid with its layer's name.

The paper thickness is the model's times 1000 over the scale: a 0.2 m noise wall is 0.4 mm at 1:500, under
the neutral styles' 1 mm, and 4 mm at 1:50, over it. The thickness of a band is its width: the narrower side
of the rectangle with its area and perimeter.
"""

from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from coypu_drafting.definitions import BUILTIN_STYLES, DrawingDefinitionError, load_drawing_style
from coypu_drafting.hatching import hatched, thickness_m
from coypu_drafting.legend import legend_entries, legend_items
from coypu_drafting.model import Fill, LegendEntries, Path, Pen
from coypu_drafting.view import ViewContent
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from drafting_support import metrics

LAYER = "structure.noise_wall"


def style(name: str = "neutral"):
    catalogue = builtin_definitions()
    return catalogue.style(catalogue.builtin[name])


def band(width_m: float, length_m: float = 50.0) -> Path:
    points = [(0.0, 0.0), (length_m, 0.0), (length_m, width_m), (0.0, width_m)]
    return Path(np.array(points, dtype=np.float64), closed=True, layer=LAYER, key=f"{LAYER}:wall.area")


def test_the_neutral_styles_set_the_limit_at_one_millimetre_of_paper():
    for name in BUILTIN_STYLES:
        assert style(name).solid_fill_below_mm == 1.0
    assert style().hatch_by[LAYER] == "concrete"


def test_a_02_m_wall_is_filled_solid_at_1_500_and_hatched_at_1_50():
    neutral = style()
    pen = neutral.layer(LAYER).pen
    (at_500,) = hatched((band(0.2),), neutral, 500)
    assert at_500.fill == Fill("solid", pen.colour)
    (at_50,) = hatched((band(0.2),), neutral, 50)
    assert at_50.fill is not None and at_50.fill.kind == "hatch" and at_50.fill.hatch.name == "concrete"


def test_the_limit_is_in_paper_millimetres_not_model_metres():
    """A 0.6 m wall at 1:500 is 1.2 mm: hatched, though 0.6 is under the limit's number. A 1.5 m pier at
    1:2000 is 0.75 mm: solid, though 1.5 is over it."""
    neutral = style()
    (wall,) = hatched((band(0.6),), neutral, 500)
    assert wall.fill.kind == "hatch"
    (pier,) = hatched((band(1.5, 5.0),), neutral, 2000)
    assert pier.fill.kind == "solid"
    (edge,) = hatched((band(0.5 - 1e-6),), neutral, 500)  # just under 1 mm
    assert edge.fill.kind == "solid"
    (over,) = hatched((band(0.5 + 1e-6),), neutral, 500)
    assert over.fill.kind == "hatch"


def test_a_thin_part_takes_its_own_pen_and_one_the_map_does_not_hatch_is_left_alone():
    neutral = style()
    own = Pen(name="status.existing", width_mm=0.35, colour="#123456")
    (styled,) = hatched((replace(band(0.2), pen=own),), neutral, 500)
    assert styled.fill == Fill("solid", "#123456")
    plain = Path(band(0.2).points, closed=True, layer="track.axis")
    assert hatched((plain,), neutral, 500)[0].fill is None
    assert hatched((band(0.2),), neutral)[0].fill.kind == "hatch"  # no scale: hatched as before


def test_a_style_without_the_value_hatches_every_part_and_a_negative_value_is_refused():
    text = read_catalogue(BUILTIN_STYLES["neutral"])
    without = load_drawing_style(text.replace("solid_fill_below_mm: 1.0\n", ""), source="no_limit.yaml")
    assert without.solid_fill_below_mm == 0.0
    assert hatched((band(0.2),), without, 500)[0].fill.kind == "hatch"
    with pytest.raises(DrawingDefinitionError):
        load_drawing_style(
            text.replace("solid_fill_below_mm: 1.0\n", "solid_fill_below_mm: -1\n"), source="bad.yaml"
        )


def test_a_bands_thickness_is_its_width_straight_or_curved_and_a_squares_its_side():
    assert thickness_m(band(0.2).points) == pytest.approx(0.2, rel=1e-12)
    assert thickness_m(np.array([(0, 0), (3, 0), (3, 3), (0, 3)], dtype=np.float64)) == pytest.approx(3.0)
    angles = np.linspace(0.0, math.pi / 2.0, 200)
    outer = np.column_stack([100.2 * np.cos(angles), 100.2 * np.sin(angles)])
    inner = np.column_stack([100.0 * np.cos(angles), 100.0 * np.sin(angles)])[::-1]
    assert thickness_m(np.vstack([outer, inner])) == pytest.approx(0.2, rel=1e-3)


def test_the_legend_lists_a_solid_part_with_its_layers_name_and_a_solid_swatch():
    neutral = style()
    (solid,) = hatched((band(0.2),), neutral, 500)
    viewport = SimpleNamespace(kind="plan", options={})
    entries = legend_entries(neutral, [(viewport, ViewContent(model_items=(solid,)))])
    assert entries.solids == (LAYER,) and entries.layers == (LAYER,) and entries.hatches == ()
    (hatched_part,) = hatched((band(0.2),), neutral, 50)
    shown = legend_entries(neutral, [(viewport, ViewContent(model_items=(hatched_part,)))])
    assert shown.solids == () and shown.hatches == ("concrete",)
    items, issues = legend_items(neutral, metrics(), LegendEntries(solids=(LAYER,)), (0.0, 0.0, 80.0, 40.0))
    assert not issues
    (swatch,) = [item for item in items if getattr(item, "key", None) == f"legend:solid:{LAYER}"]
    assert swatch.closed and swatch.fill == Fill("solid", neutral.layer(LAYER).pen.colour)
    texts = [item.text for item in items if hasattr(item, "text")]
    assert neutral.layer(LAYER).label in texts and neutral.layer(LAYER).label == "Noise wall"
    assert bool(LegendEntries(solids=(LAYER,)))


def test_a_layer_can_keep_the_hatch_of_its_thin_parts():
    """T-284, contract 6: `solid_fill: false` on the wall's layer hatches it at 1:500, and only that layer."""
    text = read_catalogue(BUILTIN_STYLES["neutral"])
    lines = [
        line.replace("plot: true", "plot: true, solid_fill: false") if f"name: {LAYER}," in line else line
        for line in text.splitlines()
    ]
    changed = load_drawing_style("\n".join(lines) + "\n", source="test")
    assert changed.unfilled_layers == {LAYER} and not style().unfilled_layers
    (wall,) = hatched((band(0.2),), changed, 500)
    assert wall.fill.kind == "hatch" and wall.fill.hatch.name == "concrete"
    other = replace(band(0.2), layer="structure.wall", key="structure.wall:wall.area")
    (still,) = hatched((other,), changed, 500)
    assert still.fill.kind == "solid"
