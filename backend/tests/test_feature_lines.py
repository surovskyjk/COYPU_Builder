"""Feature lines of a swept corridor (T-216 A, contract A4 and acceptance criterion 5): every vertex is its
section point's world position, a missing code and a structure-flagged section split a line, and daylight
points give one line per side."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.sections.evaluate import CrossSection
from coypu_design.sections.lines import DAYLIGHT, feature_lines, section_frames

NAN = math.nan


def _section(
    station: float,
    *,
    centre: tuple[float, float] = (1000.0, 2000.0),
    across: tuple[float, float] = (0.0, 1.0),
    codes: tuple[str, ...] = ("top", "top", "formation"),
    keys: tuple[str, ...] = ("l.top", "r.top", "l.form"),
    offsets: tuple[float, ...] = (-3.0, 3.0, -1.5),
    heights: tuple[float, ...] = (150.0, 151.0, 148.5),
    flags: int = 0,
    daylight: tuple[float, float] = (NAN, NAN),
    daylight_height: tuple[float, float] = (NAN, NAN),
) -> CrossSection:
    return CrossSection(
        station=station,
        region=0,
        transition=0.0,
        centre=centre,
        across=across,
        roll=0.0,
        offset=np.array(offsets, dtype=np.float64),
        height=np.array(heights, dtype=np.float64),
        code=codes,
        key=keys,
        plane=tuple("track" for _ in codes),
        links=np.empty((0, 2), dtype=np.int64),
        link_code=(),
        link_key=(),
        daylight_offset=np.array(daylight, dtype=np.float64),
        daylight_height=np.array(daylight_height, dtype=np.float64),
        daylight_kind=("none", "none"),
        ground_offset=np.empty(0),
        ground_height=np.empty(0),
        ground_h=NAN,
        cut_area=0.0,
        fill_area=0.0,
        topsoil_area=0.0,
        flags=flags,
        targets=(),
        parameters={},
        context=(),
        frame=np.zeros(1),
    )


def _world(section: CrossSection, offset: float, height: float) -> np.ndarray:
    return np.array(
        [
            section.centre[0] + offset * section.across[0],
            section.centre[1] + offset * section.across[1],
            height,
        ]
    )


def _lines(sections, codes):
    return feature_lines(sections, section_frames(sections), codes)


def test_every_vertex_equals_its_section_points_world_position_within_a_nanometre():
    sections = [
        _section(0.0, across=(math.cos(0.3), math.sin(0.3))),
        _section(10.0, centre=(1010.0, 2003.0), across=(math.cos(0.4), math.sin(0.4))),
        _section(20.0, centre=(1021.0, 2011.0), across=(math.cos(0.5), math.sin(0.5))),
    ]
    lines = _lines(sections, ["top", "formation"])
    assert len(lines["top"]) == 2
    left, right = lines["top"]
    for index, section in enumerate(sections):
        assert np.allclose(left[index], _world(section, -3.0, 150.0), rtol=0.0, atol=1e-9)
        assert np.allclose(right[index], _world(section, 3.0, 151.0), rtol=0.0, atol=1e-9)
    assert len(lines["formation"]) == 1
    assert len(lines["formation"][0]) == 3


def test_a_missing_code_splits_the_line():
    sections = [
        _section(0.0),
        _section(10.0),
        _section(20.0, codes=("formation",), keys=("l.form",), offsets=(-1.5,), heights=(148.5,)),
        _section(30.0),
        _section(40.0),
    ]
    lines = _lines(sections, ["top"])["top"]
    assert [len(run) for run in lines] == [2, 2, 2, 2]
    assert np.allclose(lines[2][0], _world(sections[3], -3.0, 150.0), atol=1e-9)
    assert np.allclose(lines[2][1], _world(sections[4], -3.0, 150.0), atol=1e-9)


def test_a_section_flagged_no_ground_or_structure_splits_the_line():
    for flag in (FLAG_NO_GROUND, FLAG_STRUCTURE):
        sections = [_section(0.0), _section(10.0), _section(20.0, flags=flag), _section(30.0), _section(40.0)]
        lines = _lines(sections, ["top"])["top"]
        assert [len(run) for run in lines] == [2, 2, 2, 2]
        assert np.allclose(lines[0][1], _world(sections[1], -3.0, 150.0), atol=1e-9)
        assert np.allclose(lines[2][0], _world(sections[3], -3.0, 150.0), atol=1e-9)


def test_a_run_of_one_point_is_no_line():
    sections = [
        _section(0.0),
        _section(10.0, codes=("formation",), keys=("l.form",), offsets=(0.0,), heights=(1.0,)),
    ]
    assert _lines(sections, ["top"])["top"] == ()


def test_daylight_gives_one_line_per_side_and_breaks_at_a_missing_side():
    daylight = (-6.0, 6.0)
    heights = (146.0, 147.0)
    sections = [
        _section(0.0, daylight=daylight, daylight_height=heights),
        _section(10.0, daylight=daylight, daylight_height=heights),
        _section(20.0, daylight=(NAN, 6.0), daylight_height=(NAN, 147.0)),
        _section(30.0, daylight=daylight, daylight_height=heights),
    ]
    lines = _lines(sections, [DAYLIGHT])[DAYLIGHT]
    assert [len(run) for run in lines] == [2, 4]
    assert np.allclose(lines[0][0], _world(sections[0], -6.0, 146.0), atol=1e-9)
    assert np.allclose(lines[1][0], _world(sections[0], 6.0, 147.0), atol=1e-9)
    assert np.allclose(lines[1][3], _world(sections[3], 6.0, 147.0), atol=1e-9)


def test_frames_must_hold_one_section_line_per_section():
    sections = [_section(0.0), _section(10.0)]
    with pytest.raises(ValueError) as refused:
        feature_lines(sections, np.zeros((1, 4)), ["top"])
    assert refused.value.key == "feature_lines.frames_shape"
    assert refused.value.message_args == {"shape": (1, 4), "sections": 2}


def test_the_same_key_stays_one_line_across_sections_and_order_follows_first_appearance():
    sections = [
        _section(
            0.0, codes=("formation", "top"), keys=("l.form", "r.top"), offsets=(-1.5, 3.0), heights=(1.0, 2.0)
        ),
        _section(
            10.0,
            codes=("top", "formation"),
            keys=("r.top", "l.form"),
            offsets=(3.0, -1.5),
            heights=(2.0, 1.0),
        ),
    ]
    lines = _lines(sections, ["top"])["top"]
    assert len(lines) == 1
    assert np.allclose(lines[0][:, 2], [2.0, 2.0])
