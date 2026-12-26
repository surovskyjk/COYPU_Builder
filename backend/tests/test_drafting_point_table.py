"""T-253 contract 1: the codes a cross-section's point table lists. The drawing style names them in priority
order under `cross_section.table_codes`; its default, in the reader and the schema, is the axis of each track,
the formation edges, the ditch bottoms and the daylight points. An unnamed code keeps its tick and has no
entry; two named points that read the same give one entry; a style naming every code gives T-218 A's table.
The built-in style files do not change."""

from __future__ import annotations

import dataclasses
import functools
import hashlib

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.sections.evaluate import CorridorDesign, section_at
from coypu_drafting.compose import compose_sheet
from coypu_drafting.definitions import (
    BUILTIN_STYLES,
    DEFAULT_TABLE_CODES,
    DrawingDefinitionError,
    DrawingDefinitions,
    load_drawing_style,
)
from coypu_drafting.model import Path, Stations, Text, Viewport
from coypu_drafting.views import cross_section as xs
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from coypu_kernel.modes import Mode
from drafting_support import metrics, sheet
from test_drafting_cross_sections import TRACK, SectionView, track_of
from test_sections import builtin, straight, whole

STATION = 500.0
SPACING_M = 4.0
GROUND_M = 202.0
"""A level ground 2 m above the rails: both sides are in cut, so each has a ditch."""
BUILTIN_SHA256 = {
    "neutral": "bcb2958995fee7418a3e49171bdfdfb0fd3e595fa3693c36466d47379139c74b",
    "neutral_cs": "20e19c7ffcce8ed8ff94a7a434939e8c93cd6f9c0c7aa4fc6dc600b20eac2fc6",
}
"""The built-in style files' SHA-256 since T-317 (the rows of a corridor not measured), T-315 (the Czech
areas' words) and T-322 (the rows of the measuring rules). Since T-269 thin hatched parts are solid below
`solid_fill_below_mm`: the default lives in the reader."""
SIDE_M = (14.0, 14.0)


def _parallel(offset_m: float):
    design = AlignmentDesign(
        id="other",
        name="other",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, offset_m, None), PI(1000.0, offset_m, None)),
        vpis=(VPI(0.0, 200.0), VPI(1000.0, 200.0)),
    )
    return evaluate_full(design).alignment


def _cut(e, n):
    e = np.asarray(e, dtype=np.float64)
    return np.full(e.shape, GROUND_M), np.zeros(e.shape, dtype=np.int16)


@functools.lru_cache(maxsize=1)
def double_design() -> CorridorDesign:
    """The built-in double-track section on a level straight, its second track 4 m to the left."""
    alignment = straight(1000.0, 200.0)
    region = whole(alignment, builtin("heavy_rail_ballasted_double"), bindings={"other_track": "other"})
    return CorridorDesign(alignment, (region,), targets={"other": _parallel(SPACING_M)}, heights=_cut)


def _style_text(name: str, key: str = "") -> str:
    return read_catalogue(BUILTIN_STYLES[name]) + key


@functools.lru_cache(maxsize=8)
def catalogue_with(key: str) -> tuple[DrawingDefinitions, str]:
    catalogue = builtin_definitions()
    digest = catalogue.add_builtin("custom", _style_text("neutral", key), is_style=True)
    return catalogue, digest


def _style(key: str = ""):
    if not key:
        catalogue = builtin_definitions()
        return catalogue.style(catalogue.builtin["neutral"])
    catalogue, digest = catalogue_with(key)
    return catalogue.style(digest)


def _codes_key(*codes: str) -> str:
    return "cross_section:\n  table_codes: [" + ", ".join(f'"{code}"' for code in codes) + "]\n"


def _entries(key: str = ""):
    section = section_at(double_design(), STATION)
    return section, xs.table_entries(section, SIDE_M, _style(key), 200.0)


def _viewport() -> Viewport:
    return Viewport(
        id="v1",
        kind="cross_section",
        rect=(20.0, 20.0, 780.0, 540.0),
        scale_n=100,
        vertical_n=None,
        target=Stations(TRACK, (STATION,)),
        orientation="along_alignment",
        options={"side_m": "14,14"},
    )


def _compose(key: str = ""):
    view = SectionView(track_of(double_design()))
    if not key:
        return compose_sheet(view, sheet(viewports=(_viewport(),)), builtin_definitions(), metrics())
    catalogue, digest = catalogue_with(key)
    record = dataclasses.replace(sheet(viewports=(_viewport(),)), style=digest)
    return compose_sheet(view, record, catalogue, metrics())


# --- the style key ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(BUILTIN_SHA256))
def test_the_built_in_style_files_and_their_digests_are_unchanged(name: str) -> None:
    text = read_catalogue(BUILTIN_STYLES[name])
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == BUILTIN_SHA256[name]
    assert builtin_definitions().builtin[name] == BUILTIN_SHA256[name]
    assert "table_codes" not in text


def test_the_default_is_the_track_axes_the_formation_edges_the_ditch_bottoms_and_the_daylight_points() -> (
    None
):
    assert DEFAULT_TABLE_CODES == ("track_axis", "formation_edge", "ditch_bottom", "daylight")
    for name in BUILTIN_SHA256:
        catalogue = builtin_definitions()
        assert catalogue.style(catalogue.builtin[name]).table_codes == DEFAULT_TABLE_CODES


def test_a_style_names_its_codes_in_order_and_may_name_the_rest_with_a_star() -> None:
    style = load_drawing_style(_style_text("neutral", _codes_key("daylight", "rail_head", "*")), source="s")
    assert style.table_codes == ("daylight", "rail_head", "*")


@pytest.mark.parametrize(
    "codes",
    [
        "[]",
        "[Formation_Edge]",
        "[daylight, daylight]",
        '["formation edge"]',
        "daylight",
    ],
)
def test_a_bad_code_list_is_refused_at_its_key(codes: str) -> None:
    text = _style_text("neutral", f"cross_section:\n  table_codes: {codes}\n")
    with pytest.raises(DrawingDefinitionError) as refused:
        load_drawing_style(text, source="bad.yaml")
    assert "table_codes" in str(refused.value) or "cross_section" in str(refused.value)


def test_an_unknown_key_under_cross_section_is_refused() -> None:
    text = _style_text("neutral", "cross_section:\n  codes: [daylight]\n")
    with pytest.raises(DrawingDefinitionError):
        load_drawing_style(text, source="bad.yaml")


# --- criterion 1: the table ---------------------------------------------------------------------------------


def test_the_double_track_sections_named_points_are_its_axes_edges_ditch_bottoms_and_daylight() -> None:
    section, entries = _entries()
    named = [(code, round(y, 6), round(h, 6)) for _index, code, y, h in entries]
    edges = sorted(
        (round(float(section.offset[k]), 6), round(float(section.height[k]), 6))
        for k, code in enumerate(section.code)
        if code == "formation_edge"
    )
    daylight = sorted(
        (round(float(section.offset[k]), 6), round(float(section.height[k]), 6))
        for k, code in enumerate(section.code)
        if code == "daylight"
    )
    assert len(edges) == 2 and len(daylight) == 2  # the beds meet between the tracks (T-317)
    (_role, _station, target_offset, target_height), *_ = section.targets
    assert [entry[0] for entry in named] == (
        ["track_axis"] * 2 + ["formation_edge"] * 2 + ["ditch_bottom"] * 2 + ["daylight"] * 2
    )
    assert named[:2] == [("track_axis", 0.0, 200.0), ("track_axis", target_offset, target_height)]
    assert sorted(entry[1:] for entry in named[2:4]) == edges
    assert sorted(entry[1:] for entry in named[6:]) == daylight
    for _code, y, h in named[4:6]:
        assert h < min(height for _y, height in edges)  # the bottom is below the formation
        assert 3.5 < abs(y) < max(abs(edge) for edge, _h in daylight)


def test_a_double_track_table_lists_only_the_named_codes() -> None:
    composed = _compose()
    section = section_at(double_design(), STATION)
    count = len(section.code)
    drawn = {
        int(item.key.split(":")[2])
        for item in composed.paper_items
        if isinstance(item, Text) and (item.key or "").startswith("xsec:")
    }
    codes = {
        section.code[index] if index < count else "track_axis"
        for index in drawn
        if index >= count or section.code[index]
    }
    assert drawn and codes <= set(DEFAULT_TABLE_CODES)
    unplaced = {u.key.split(":")[2] for u in composed.unplaced if u.key.startswith("xsec:")}
    assert unplaced <= set(DEFAULT_TABLE_CODES)


def test_an_unnamed_code_keeps_its_tick_and_has_no_entry_and_is_not_unplaced() -> None:
    composed = _compose()
    section = section_at(double_design(), STATION)
    unnamed = {k for k, code in enumerate(section.code) if code and code not in DEFAULT_TABLE_CODES}
    assert {section.code[k] for k in unnamed} >= {"rail_head", "ballast_toe", "cess_edge", "ballast_toe_2"}
    ticks = {
        int(item.key.rsplit(":", 1)[1])
        for viewport in composed.viewports
        for item in viewport.model_items
        if isinstance(item, Path) and (item.key or "").startswith(xs.POINT + ":")
    }
    assert unnamed <= ticks
    texts = [item.key for item in composed.paper_items if isinstance(item, Text) and item.key]
    assert not [key for key in texts if key.startswith("xsec:") and int(key.split(":")[2]) in unnamed]
    unnamed_codes = {section.code[k] for k in unnamed}
    assert not [
        u for u in composed.unplaced if u.key.startswith("xsec:") and u.key.split(":")[2] in unnamed_codes
    ]


def test_two_named_points_with_the_same_texts_give_one_entry() -> None:
    """A cess edge lies on its formation edge: named after it, it reads the same and gives no entry."""
    section, entries = _entries(_codes_key("formation_edge", "cess_edge"))
    cess = [k for k, code in enumerate(section.code) if code == "cess_edge"]
    assert len(cess) == 2
    assert [code for _index, code, _y, _h in entries] == ["formation_edge"] * 2
    _section, alone = _entries(_codes_key("cess_edge"))
    assert [code for _index, code, _y, _h in alone] == ["cess_edge"] * 2


def test_a_style_naming_every_code_gives_t_218_as_table() -> None:
    """`[daylight, formation_edge, "*"]` is T-218 A's table: every coded point in its order, none merged."""
    section, entries = _entries(_codes_key("daylight", "formation_edge", "*"))
    left, right = SIDE_M
    coded = [
        (k, code, float(section.offset[k]), float(section.height[k]))
        for k, code in enumerate(section.code)
        if code and -right <= float(section.offset[k]) <= left
    ]
    assert entries == xs.table_order(coded)
    assert len(entries) == len(coded)


def test_the_point_table_lists_every_named_point_on_the_composed_sheet_or_reports_it() -> None:
    composed = _compose()
    _section, entries = _entries()
    drawn = {
        int(item.key.split(":")[2])
        for item in composed.paper_items
        if isinstance(item, Text) and (item.key or "").startswith("xsec:")
    }
    reported = [u.key.split(":")[2] for u in composed.unplaced if u.key.startswith("xsec:")]
    for index, code, _y, _h in entries:
        assert index in drawn or code in reported
    assert len(drawn) + len(reported) == len(entries)
