"""Status conventions and filters (T-216 A, contracts A5 and A6; acceptance criterion 7): each status gets the
style's colour, width and line type, markers lie at the specified spacing, and the filters select as A5 says.
The pens and markers come from the neutral style and the composer's own transform, not from fixed numbers."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import Path, ViewportFrame
from coypu_drafting.transform import ViewTransform
from drafting_support import definitions


def style() -> DrawingStyle:
    catalogue = definitions()
    return catalogue.style(catalogue.builtin["neutral"])


# --- criterion 7: status conventions and filters -------------------------------------------------------


def _path(status: str, points, *, key: str = "track.axis:lin:axis:0") -> Path:
    return Path(
        points=np.asarray(points, dtype=np.float64), closed=False, layer="track.axis", status=status, key=key
    )


def _styled(status: str, points, transform: ViewTransform):
    from coypu_drafting.status import apply_status

    layer_pen = style().layer("track.axis").pen
    return apply_status(_path(status, points), layer_pen, transform, style())


def _identity(scale_n: int = 1000) -> ViewTransform:
    return ViewTransform(
        ViewportFrame("v1", "plan", (0.0, 0.0, 300.0, 200.0), scale_n, None, (0.0, 0.0), 0.0, "crs"),
        scale_n,
        0.0,
        (0.0, 0.0),
    )


def test_each_status_gets_the_styles_colour_width_and_line_type():
    st = style()
    line = [[0.0, 0.0], [30.0, 0.0]]
    existing, _ = _styled("existing", line, _identity())
    assert existing.pen.colour == st.statuses["existing"].colour
    assert existing.pen.width_mm == pytest.approx(
        max(st.layer("track.axis").pen.width_mm * 0.5, min(p.width_mm for p in st.pens.values()))
    )
    assert existing.pen.linetype is None
    removed, markers = _styled("to_be_removed", line, _identity())
    assert removed.pen.colour == st.statuses["to_be_removed"].colour
    # The dashed line type at the status pen's width (T-258): 12 and 3 widths of 0.5 mm.
    assert removed.pen.width_mm == pytest.approx(0.5)
    assert removed.pen.linetype is not None and removed.pen.linetype.name == "dashed-050"
    assert removed.pen.linetype.dashes == pytest.approx((6.0, -1.5), abs=1e-12)
    assert {symbol.name for symbol in markers} == {"cross"}
    new, _ = _styled("new", line, _identity())
    assert new.pen is None


def test_an_existing_path_is_not_drawn_with_the_layers_own_pen():
    st = style()
    styled, _ = _styled("existing", [[0.0, 0.0], [30.0, 0.0]], _identity())
    assert styled.pen is not None and styled.pen != st.layer("track.axis").pen


def test_markers_lie_at_the_spacing_and_a_short_path_gets_one_at_its_middle():
    line = [[0.0, 0.0], [23.0, 0.0]]
    origin = _identity().to_paper(np.array([0.0, 0.0]))[0]
    _styled_path, markers = _styled("modified", line, _identity())
    assert [round(symbol.at[0] - origin, 9) for symbol in markers] == [2.5, 7.5, 12.5, 17.5, 22.5]
    gaps = np.diff([symbol.at[0] for symbol in markers])
    assert np.allclose(gaps, 5.0, rtol=0.0, atol=1e-9)
    _path_short, short = _styled("modified", [[0.0, 0.0], [3.0, 0.0]], _identity())
    assert [round(symbol.at[0] - origin, 9) for symbol in short] == [1.5]


def test_the_status_filter_hides_statuses_and_stage_filters_select_their_stages():
    from coypu_drafting.filters import layer_selected, stage_selected, status_selected
    from coypu_drafting.model import StageFilter

    assert status_selected("existing", ("new", "modified")) is False
    assert status_selected("new", ("new", "modified")) is True
    assert status_selected(None, ("new",)) is True
    order = ("stage0", "stage1", "stage2")
    up_to = StageFilter("stage1", "up_to")
    only = StageFilter("stage1", "only")
    assert stage_selected("stage0", up_to, order) is True
    assert stage_selected("stage1", up_to, order) is True
    assert stage_selected("stage2", up_to, order) is False
    assert stage_selected("stage1", only, order) is True
    assert stage_selected("stage0", only, order) is False
    assert stage_selected(None, up_to, order) is True
    assert stage_selected(None, only, order) is False
    assert layer_selected("track.rail", ("track.*",)) is True
    assert layer_selected("corridor.top", ("track.*",)) is False
