"""T-287, criterion 2: signs by rule.

The pure rule on a hand-written speed profile of three speeds: the station, the side, the heading and the text
of every speed and warning board of both directions, by hand. Then the profile itself on a tram line with two
arcs, whose speeds follow by hand from `V = sqrt(R·I / 11.8)`, and the rule in a project: the reruns that a
design edit, a line speed, a pack and a platform owe it, each in its own command and undone as one step.

The items here are the test's own, so no set of signs shipped with the app is needed for a result."""

from __future__ import annotations

import math
from importlib import resources
from pathlib import Path

import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.placement.item import load_item
from coypu_design.placement.primitives import item_mesh
from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, layout, load_layout, run_rule
from coypu_design.systems.engine import PlatformSpan
from coypu_design.systems.layout import RuleError
from coypu_design.systems.signs import gradient_text, number_text, rounded
from coypu_design.systems.speeds import SpeedSection, speed_profile
from coypu_document import placement_rows
from coypu_kernel.modes import Mode
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused, saved
from fixtures.synthetic.systems import activate, design, example_pack_text, new_project, objects, rule_params

TRAM = "light_rail_tram"
OFFSET_M = 2.5
WARNING_M = 50.0
KMH = 3.6

RULE = """schema: coypu/layout/1
name: test_signs
description: A rule of this test.
kind: signs
mode: light_rail_tram
parameters:
  offset: 2.5 m
  warning_distance: 50 m
  speed_step: 5 km/h
places:
  speed: board
  warning: tens_board
  gradient: slope_board
  station_name: name_board
texts:
  speed: {parameter: number}
  warning: {parameter: number, divide: 10}
  gradient: {parameter: grade}
  gradient_length: {parameter: reach}
  station_name: {parameter: name}
limits:
  - cant_deficiency.max
licence: CC0-1.0
attribution: COYPU Builder project
"""


def item(name: str, parameters: str) -> str:
    return f"""schema: coypu/item/1
name: {name}
description: A board of this test.
kind: equipment
modes: [light_rail_tram]
parameters:
{parameters}geometry:
  - box: {{size: [0.1 m, 0.5 m, 2 m]}}
    material: aluminium
anchoring: lrs
height_ref: top_of_rail
follows: level
licence: CC0-1.0
attribution: COYPU Builder project
"""


ITEMS = (
    item("board", '  number: {text: "0", max_length: 3}\n  speed: 1 m/s\n'),
    item("tens_board", '  number: {text: "0", max_length: 3}\n'),
    item("slope_board", '  grade: {text: "0", max_length: 6}\n  reach: {text: "0", max_length: 5}\n'),
    item("name_board", '  name: {text: "", max_length: 12}\n'),
)
ROLE_TEXTS = {
    "speed": {"number": 3},
    "warning": {"number": 2},
    "gradient": {"grade": 6, "reach": 5},
    "station_name": {"name": 12},
}
ROLE_PARAMETERS = {
    "speed": frozenset({"number", "speed"}),
    "warning": frozenset({"number"}),
    "gradient": frozenset({"grade", "reach"}),
    "station_name": frozenset({"name"}),
}


def _alignment(*heights: tuple[float, float]):
    pis = (PI(0.0, 0.0, None), PI(1000.0, 0.0, None))
    vpis = tuple(VPI(*item) for item in heights or ((0.0, 200.0), (1000.0, 200.0)))
    plan = AlignmentDesign(id="d", name="d", mode=Mode.LIGHT_RAIL_TRAM, station_start=0.0, pis=pis, vpis=vpis)
    return evaluate_full(plan).alignment


THREE_SPEEDS = (
    SpeedSection(0.0, 300.0, 50.0),
    SpeedSection(300.0, 700.0, 30.0),
    SpeedSection(700.0, 1000.0, 40.0),
)


def _run(
    text=RULE, *, spec=None, speeds=THREE_SPEEDS, heights=(), platforms=(), roles=("speed", "warning"), **kw
):
    rule = load_layout(text, source="test_signs")
    parameters = kw.pop("parameters", {})
    alignment = _alignment(*heights)
    inputs = RuleInputs(
        spec or RuleSpec("r", (TrackRange("d", 0.0, 1000.0),), kw.pop("side", -1), roles=roles, **kw),
        {"d": alignment},
        {"d": TRAM},
        {layout.CANT_DEFICIENCY: 100.0},
        parameters,
        role_parameters=ROLE_PARAMETERS,
        role_texts=ROLE_TEXTS,
        speeds={"d": speeds},
        spans=platforms,
    )
    return run_rule(rule, inputs)


def _seen(run) -> dict[str, tuple[float, float, float, dict]]:
    return {
        key: (spec.placement.s, spec.placement.y, spec.placement.heading_offset, dict(spec.parameters))
        for key, spec in run.slots.items()
    }


# --- the speed and warning boards ---------------------------------------------------------------------------


def test_three_speeds_give_every_board_of_both_directions_by_hand():
    """Criterion 2. The speeds are 50, 30 and 40 km/h, changing at 300 m and 700 m, on the right-hand side.
    Up the stations a driver meets 30 at 300 m (warned at 250 m) and 40 at 700 m; down them 30 at 700 m
    (warned at 750 m) and 50 at 300 m. The right of a driver going down is the track's left."""
    run = _run()
    assert run.not_placed == []
    up, down = (-OFFSET_M, 0.0), (OFFSET_M, math.pi)
    assert _seen(run) == {
        "speed@d:up:0": (300.0, *up, {"number": "30", "speed": pytest.approx(30.0 / KMH)}),
        "warning@d:up:0": (250.0, *up, {"number": "3"}),
        "speed@d:up:1": (700.0, *up, {"number": "40", "speed": pytest.approx(40.0 / KMH)}),
        "speed@d:down:0": (300.0, *down, {"number": "50", "speed": pytest.approx(50.0 / KMH)}),
        "speed@d:down:1": (700.0, *down, {"number": "30", "speed": pytest.approx(30.0 / KMH)}),
        "warning@d:down:1": (750.0, *down, {"number": "3"}),
    }
    assert {spec.ref for spec in run.slots.values()} == {"board", "tens_board"}
    assert {spec.placement.z for spec in run.slots.values()} == {0.0}


def test_the_left_side_mirrors_every_board():
    left = _seen(_run(side=1))
    right = _seen(_run())
    assert {key: item[1] for key, item in left.items()} == {key: -item[1] for key, item in right.items()}
    assert {key: item[0] for key, item in left.items()} == {key: item[0] for key, item in right.items()}


def test_a_warning_stands_only_before_a_drop_of_at_least_the_rules_own():
    """50 to 30 is a drop of 20 km/h, 40 to 30 one of 10: a rule that warns from 20 leaves the second out."""
    text = RULE.replace("  speed_step: 5 km/h\n", "  speed_step: 5 km/h\n  warning_drop: 20 km/h\n")
    keys = {key for key in _run(text).slots if key.startswith("warning@")}
    assert keys == {"warning@d:up:0"}


def test_only_changes_within_the_range_get_boards_and_a_warning_may_stand_before_it():
    spec = RuleSpec("r", (TrackRange("d", 280.0, 500.0),), -1, roles=("speed", "warning"))
    seen = _seen(_run(spec=spec))
    assert set(seen) == {"speed@d:up:0", "warning@d:up:0", "speed@d:down:0"}
    assert seen["warning@d:up:0"][0] == 250.0


def test_a_warning_off_the_design_is_not_placed_with_its_reason():
    speeds = (SpeedSection(0.0, 30.0, 50.0), SpeedSection(30.0, 1000.0, 20.0))
    run = _run(speeds=speeds)
    assert set(run.slots) == {"speed@d:up:0", "speed@d:down:0"}
    (item_,) = run.not_placed
    assert (item_.slot, item_.key) == ("warning@d:up:0", layout.SIGN_OUTSIDE)
    assert item_.args["station"] == 30.0 - WARNING_M
    assert "-20" in item_.message


def test_a_text_longer_than_its_parameter_is_not_placed_with_its_reason():
    """The warning board takes two characters, and 25 km/h in tens of km/h is written `2.5`."""
    speeds = (SpeedSection(0.0, 300.0, 50.0), SpeedSection(300.0, 1000.0, 25.0))
    run = _run(speeds=speeds)
    assert set(run.slots) == {"speed@d:up:0", "speed@d:down:0"}
    (item_,) = run.not_placed
    assert (item_.slot, item_.key) == ("warning@d:up:0", layout.SIGN_TEXT)
    assert (item_.args["text"], item_.args["characters"]) == ("2.5", 2)


def test_an_item_without_the_named_text_parameter_is_refused():
    text = RULE.replace("speed: {parameter: number}", "speed: {parameter: digits}")
    with pytest.raises(RuleError) as caught:
        _run(text)
    assert caught.value.key == layout.SIGN_PARAMETER
    assert caught.value.args_map["parameter"] == "digits"


def test_a_design_with_no_speed_is_refused_and_a_zero_step_too():
    with pytest.raises(RuleError) as caught:
        _run(speeds=(SpeedSection(0.0, 1000.0, math.inf),))
    assert caught.value.key == layout.SIGN_NO_SPEED
    with pytest.raises(RuleError) as caught:
        _run(RULE.replace("speed_step: 5 km/h", "speed_step: 0 km/h"))
    assert caught.value.key == layout.PARAMETER


def test_the_profile_is_rounded_down_and_a_short_fast_stretch_keeps_the_lower_speed():
    sections = (
        SpeedSection(0.0, 100.0, 29.1),
        SpeedSection(100.0, 115.0, 50.0),
        SpeedSection(115.0, 400.0, 33.0),
        SpeedSection(400.0, 500.0, 50.0),
    )
    assert [(s.s_from, s.kmh) for s in rounded(sections, 5.0)] == [(0, 25), (100, 50), (115, 30), (400, 50)]
    assert [(s.s_from, s.kmh) for s in rounded(sections, 5.0, 20.0)] == [(0, 25), (100, 30), (400, 50)]
    assert [s.kmh for s in rounded((SpeedSection(0.0, 1.0, 3.7),), 5.0)] == [3.0]


# --- the gradient boards ------------------------------------------------------------------------------------


def test_a_gradient_board_shows_the_gradient_ahead_and_the_length_to_the_next_change():
    """+10 ‰ over 400 m, then -25 ‰ over 200 m, then level over 400 m."""
    heights = ((0.0, 200.0), (400.0, 204.0), (600.0, 199.0), (1000.0, 199.0))
    run = _run(heights=heights, roles=("gradient",))
    up, down = (-OFFSET_M, 0.0), (OFFSET_M, math.pi)
    assert _seen(run) == {
        "gradient@d:up:0": (400.0, *up, {"grade": "-25", "reach": "200"}),
        "gradient@d:down:0": (400.0, *down, {"grade": "-10", "reach": "400"}),
        "gradient@d:up:1": (600.0, *up, {"grade": "0", "reach": "400"}),
        "gradient@d:down:1": (600.0, *down, {"grade": "+25", "reach": "200"}),
    }


def test_a_gradient_below_the_rules_least_gets_no_board():
    """5.1 per mille is signed and 5 is not, up and down; the length still runs to the next change, signed or
    not. Mutant: the gradient before the vertex in place of the one beyond it."""
    heights = ((0.0, 0.0), (200.0, 1.0), (400.0, 2.02), (600.0, 1.0), (800.0, 0.0), (1000.0, -5.0))
    run = _run(heights=heights, roles=("gradient",), parameters={"gradient_from": 0.0051})
    shown = {key: dict(spec.parameters) for key, spec in run.slots.items()}
    assert shown == {
        "gradient@d:up:0": {"grade": "+5.1", "reach": "200"},
        "gradient@d:up:1": {"grade": "-5.1", "reach": "200"},
        "gradient@d:down:1": {"grade": "-5.1", "reach": "200"},
        "gradient@d:down:2": {"grade": "+5.1", "reach": "200"},
        "gradient@d:up:3": {"grade": "-25", "reach": "200"},
    }
    every = _run(heights=heights, roles=("gradient",))
    assert set(shown) < set(every.slots) and len(every.slots) == 8


def test_the_texts_of_numbers_and_gradients():
    assert [number_text(v) for v in (80.0, 12.5, 0.0, -0.01)] == ["80", "12.5", "0", "0"]
    assert [gradient_text(v) for v in (0.0125, -0.008, 0.0)] == ["+12.5", "-8", "0"]
    assert gradient_text(-0.008, signed=False) == "8"


# --- the station names --------------------------------------------------------------------------------------


def test_a_platform_gets_its_name_at_both_ends_each_facing_the_trains_that_come():
    """A platform on the right from 1.4 m to 4.4 m across, 0.3 m high: its boards 0.5 m in from its back."""
    platform = PlatformSpan("d", 420.0, 460.0, -1.4, -4.4, 0.3, "Mill Street")
    seen = _run(platforms=(platform,), roles=("station_name",))
    assert _seen(seen) == {
        "station_name@d:0:start": (420.0, pytest.approx(-3.9), 0.0, {"name": "Mill Street"}),
        "station_name@d:0:end": (460.0, pytest.approx(-3.9), math.pi, {"name": "Mill Street"}),
    }
    assert {spec.placement.z for spec in seen.slots.values()} == {0.3}
    given = _run(platforms=(platform,), roles=("station_name",), station_name="Quay")
    assert {item[3]["name"] for item in _seen(given).values()} == {"Quay"}


@pytest.mark.parametrize("rule", ["cz_line_signs", "cz_tram_signs", "example_signs"])
def test_a_shipped_rules_name_board_stands_wholly_on_the_platform(rule):
    root = Path(str(resources.files("coypu_design")))
    file = next(root.rglob(f"{rule}.yaml"))
    signs = load_layout(file.read_text(encoding="utf-8"), source=file.name)
    board = next(root.rglob(f"{signs.places['station_name']}.yaml"))
    points = item_mesh(load_item(board.read_text(encoding="utf-8"), source=board.name).resolve()).positions
    inset = next(item.default for item in signs.parameters if item.name == "name_inset")
    assert inset >= abs(points[:, 1]).max()


def test_a_gradient_boards_direction_and_a_name_boards_floor_level_are_passed(monkeypatch):
    monkeypatch.setitem(ROLE_PARAMETERS, "gradient", frozenset({"grade", "reach", "direction"}))
    monkeypatch.setitem(ROLE_PARAMETERS, "station_name", frozenset({"name", "floor_level"}))
    platform = PlatformSpan("d", 420.0, 460.0, 1.4, 4.4, 0.3, name="Quay")
    heights = ((0.0, 200.0), (400.0, 204.0), (1000.0, 189.0))
    run = _run(heights=heights, platforms=(platform,), roles=("gradient", "station_name"))
    given = {key: dict(spec.parameters) for key, spec in run.slots.items()}
    assert given["gradient@d:up:0"]["direction"] == -1.0 and given["gradient@d:down:0"]["direction"] == -1.0
    assert {item["floor_level"] for item in given.values() if "name" in item} == {0.0}


def test_a_platform_without_a_name_gets_no_board_with_the_reason():
    run = _run(platforms=(PlatformSpan("d", 420.0, 460.0, 1.4, 4.4, 0.3),), roles=("station_name",))
    assert run.slots == {}
    assert {item.key for item in run.not_placed} == {layout.SIGN_NO_NAME}


# --- the rule file ------------------------------------------------------------------------------------------


def test_the_texts_have_defaults_and_belong_to_a_signs_rule_only():
    plain = load_layout(RULE[: RULE.index("texts:")] + RULE[RULE.index("limits:") :], source="r")
    assert {name: item.parameter for name, item in plain.texts.items()} == {
        "speed": "text",
        "warning": "text",
        "gradient": "text",
        "gradient_length": "length_text",
        "station_name": "text",
    }
    assert {item.name: item.dimension for item in plain.parameters}["speed_step"] == layout.SPEED
    text = (
        (resources.files("coypu_design.systems") / "catalogue" / "example_signals.yaml").read_bytes().decode()
    )
    with pytest.raises(RuleError) as caught:
        load_layout(text + "texts:\n  speed: {parameter: text}\n", source="r")
    assert caught.value.key == layout.TEXTS
    with pytest.raises(RuleError) as caught:
        load_layout(RULE.replace("speed_step: 5 km/h", "speed_step: 5 m"), source="r")
    assert caught.value.key == layout.UNIT


def test_the_station_name_is_kept_by_the_row_and_left_out_when_empty():
    for name in ("", "Mill Street"):
        spec = RuleSpec("a" * 64, (TrackRange("d", 0.0, 10.0),), 1, station_name=name)
        record = placement_rows.GeneratorRecord("0" * 22, "a" * 64, "layout", "signs", spec)
        text = placement_rows.generator_text(record)
        assert ("station_name" in text) is bool(name)
        assert placement_rows.generator_of(text).spec == spec


# --- the profile of a design, and the rule in a project -----------------------------------------------------

# Straights of 300 m between the PIs, a left arc of R 100 and a right one of R 40, each of 45 degrees.
C45 = 300.0 * math.cos(math.pi / 4)
PIS = [(0.0, 0.0, None), (300.0, 0.0, 100.0), (300.0 + C45, C45, 40.0), (600.0 + C45, C45, None)]
T1, T2 = 100.0 * math.tan(math.pi / 8), 40.0 * math.tan(math.pi / 8)
A1 = 300.0 - T1
B1 = A1 + 100.0 * math.pi / 4
A2 = B1 + 300.0 - T1 - T2
B2 = A2 + 40.0 * math.pi / 4
V100, V40 = math.sqrt(100.0 * 100.0 / 11.8), math.sqrt(40.0 * 100.0 / 11.8)  # 29.1 and 18.4 km/h


async def _line(text: str = RULE, line_speed: float | None = 50.0) -> tuple[Session, str, dict]:
    """A tram line of three speeds, 50, 25 and 15 km/h, with the test's rule over all of it."""
    session = await new_project()
    await activate(session, TRAM)
    design_id = await design(session, "Line 1", PIS, TRAM)
    if line_speed is not None:
        await ok(session, "design.set_line_speed", {"design_id": design_id, "line_speed_kmh": line_speed})
    for item_text in (*ITEMS, text):
        await ok(session, "catalogue.import", {"text": item_text})
    created = await ok(
        session, "generator.create", rule_params("test_signs", [(design_id, 0.0, 890.0)], side=-1)
    )
    return session, design_id, created


def _speeds(session: Session, generator_id: str, prefix: str = "speed@") -> list[tuple[str, float, str]]:
    found = objects(session, generator_id)
    return sorted(
        (key.split(":", 1)[1], round(found[key]["placement"]["s"], 6), found[key]["parameters"]["number"])
        for key in found
        if key.startswith(prefix)
    )


def _by_hand(speeds: list[int]) -> list[tuple[str, float, str]]:
    """The speed boards at the four ends of the arcs, `speeds` before, between and after them."""
    at = [round(s, 6) for s in (A1, B1, A2, B2)]
    return sorted(
        entry
        for k, s in enumerate(at)
        for entry in ((f"up:{k}", s, str(speeds[k + 1])), (f"down:{k}", s, str(speeds[k])))
    )


def test_the_profile_is_one_speed_per_element_from_its_radius_and_the_line_speed():
    from coypu_design.rules import load_pack

    plan = AlignmentDesign(
        "d", "d", Mode.LIGHT_RAIL_TRAM, 0.0, tuple(PI(*p) for p in PIS), (VPI(0.0, 200.0), VPI(890.0, 200.0))
    )
    pack = load_pack(example_pack_text("example_tram.yaml"), source="pack")
    found = speed_profile(pack, TRAM, evaluate_full(plan).alignment, 50.0)
    assert [item.kmh for item in found] == pytest.approx([50.0, V100, 50.0, V40, 50.0], rel=2e-3)
    assert [item.s_from for item in found] == pytest.approx([0.0, A1, B1, A2, B2], abs=1e-6)
    free = speed_profile(pack, TRAM, evaluate_full(plan).alignment, None)
    assert [item.kmh for item in free][::2] == [70.0] * 3  # the pack's top band


async def test_a_tram_line_gets_its_boards_and_a_line_speed_moves_them_in_its_own_command(tmp_path):
    session, design_id, created = await _line()
    generator_id = created["generator_id"]
    assert created["not_placed"] == ()
    assert _speeds(session, generator_id) == _by_hand([50, 25, 50, 15, 50])
    assert _speeds(session, generator_id, "warning@") == sorted(
        (
            ("up:0", round(A1 - WARNING_M, 6), "2.5"),
            ("down:1", round(B1 + WARNING_M, 6), "2.5"),
            ("up:2", round(A2 - WARNING_M, 6), "1.5"),
            ("down:3", round(B2 + WARNING_M, 6), "1.5"),
        )
    )
    path = tmp_path / "line.coypub"
    before, revision = await saved(session, path), session.project.revision
    await ok(session, "design.set_line_speed", {"design_id": design_id, "line_speed_kmh": 20.0})
    assert session.project.revision == revision + 1
    at = [round(A2, 6), round(B2, 6)]
    assert _speeds(session, generator_id) == [
        ("down:0", at[0], "20"),
        ("down:1", at[1], "15"),
        ("up:0", at[0], "15"),
        ("up:1", at[1], "20"),
    ]
    await ok(session, "history.undo")
    assert await saved(session, path) == before


async def test_a_moved_curve_moves_its_boards_in_the_edits_own_command(tmp_path):
    session, design_id, created = await _line()
    path = tmp_path / "line.coypub"
    before, revision = await saved(session, path), session.project.revision
    pi = (await ok(session, "design.get", {"design_id": design_id}))["pis"][1]
    edit = {"kind": "move_pi", "index": 1, "e": pi["e"] - 20.0, "n": pi["n"]}
    await ok(session, "design.edit", {"design_id": design_id, "edit": edit})
    assert session.project.revision == revision + 1
    first = min(s for _way, s, _text in _speeds(session, created["generator_id"]))
    assert first != pytest.approx(A1, abs=1.0)
    await ok(session, "history.undo")
    assert await saved(session, path) == before


async def test_a_platforms_name_boards_follow_the_platform():
    """A platform made, renamed by its generator, and deleted: its two boards come and go in its commands."""
    session, design_id, created = await _line()
    text = (
        (resources.files("coypu_design.systems") / "catalogue" / "example_platform.yaml")
        .read_bytes()
        .decode()
    )
    text = text.replace("name: example_platform", "name: tram_platform").replace("heavy_rail", TRAM)
    await ok(session, "catalogue.import", {"text": text})

    def names() -> dict[str, tuple[float, str]]:
        found = objects(session, created["generator_id"])
        return {
            key.rsplit(":", 1)[1]: (item_["placement"]["s"], item_["parameters"]["name"])
            for key, item_ in found.items()
            if key.startswith("station_name@")
        }

    revision = session.project.revision
    params = {**rule_params("tram_platform", [(design_id, 400.0, 440.0)], side=-1), "name": "Mill Street"}
    platform = await ok(session, "generator.create", params)
    assert session.project.revision == revision + 1
    assert names() == {"start": (400.0, "Mill Street"), "end": (440.0, "Mill Street")}
    await ok(session, "generator.delete", {"id": platform["generator_id"]})
    assert names() == {}
    await ok(session, "history.undo")
    assert names() == {"start": (400.0, "Mill Street"), "end": (440.0, "Mill Street")}


async def test_a_preview_reports_what_a_run_would_and_no_pack_is_refused():
    session, design_id, created = await _line()
    params = rule_params("test_signs", [(design_id, 0.0, 890.0)], side=-1)
    preview = await ok(session, "generator.preview", {**params, "seq": 1})
    assert set(preview["slots"]) == set(objects(session, created["generator_id"]))
    bare = await new_project()
    other = await design(bare, "Line 1", PIS, TRAM)
    error = await refused(bare, "generator.create", rule_params("example_signs", [(other, 0.0, 890.0)]))
    assert error.key == layout.LIMIT_MISSING


async def test_the_czech_rule_signs_a_line_with_a_curve_and_a_platform():
    """A curve of 300 m between 120 km/h straights: boards in whole tens, advance boards in tens of km/h, and
    name boards whose posts start on the platform, 0.55 m above the rails."""
    pack = Path(str(resources.files("coypu_design"))) / "packs" / "cz_rail"
    session = await new_project()
    files = ["rules/cz_heavy_rail", "layouts/cz_line_signs", "layouts/cz_platform"]
    files += [
        f"items/{name}"
        for name in ("cz_speed_board", "cz_speed_warning_board", "cz_station_name_board", "cz_gradient_board")
    ]
    files += ["items/cz_platform_slab"]
    for name in files:
        text = (pack / f"{name}.yaml").read_text(encoding="utf-8")
        if name.startswith("rules/"):
            made = await ok(session, "rules.import", {"text": text})
            await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": made["hash"]})
        else:
            await ok(session, "catalogue.import", {"text": text})
    pis = [(0.0, 0.0, None), (1500.0, 0.0, 300.0), (2600.0, 1100.0, None)]
    line = await design(session, "Line", pis, "heavy_rail")
    await ok(session, "design.set_line_speed", {"design_id": line, "line_speed_kmh": 120.0})
    platform = {**rule_params("cz_platform", [(line, 200.0, 300.0)], side=-1), "name": "Mill Street"}
    await ok(session, "generator.create", platform)
    made = await ok(session, "generator.create", rule_params("cz_line_signs", [(line, 0.0, 2900.0)], side=-1))
    assert made["not_placed"] == ()
    found = objects(session, made["generator_id"])
    texts = {key: item_["parameters"]["text"] for key, item_ in found.items()}
    slow = next(text for key, text in texts.items() if key.startswith("speed@") and key.endswith("up:0"))
    assert int(slow) % 10 == 0 and 40 <= int(slow) < 120
    assert [t for k, t in texts.items() if k.startswith("speed@")].count("120") == 2
    assert {t for k, t in texts.items() if k.startswith("warning@")} == {str(int(slow) // 10)}
    names = [item_ for key, item_ in found.items() if key.startswith("station_name@")]
    assert [item_["parameters"]["text"] for item_ in names] == ["Mill Street"] * 2
    assert {(item_["parameters"]["floor_level"], round(item_["placement"]["z"], 6)) for item_ in names} == {
        (0.0, 0.55)
    }
