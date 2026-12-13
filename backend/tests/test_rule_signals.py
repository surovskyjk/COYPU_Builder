"""T-197 Part A: `signals` is a known layout kind. Its example rule loads and `rule.list` shows it as not
available; a generator of it, made or run in process, is refused with `rule.not_available`, the revision
unchanged. Part B places the signals."""

from __future__ import annotations

from importlib import resources

import pytest

from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, load_layout, run_rule
from coypu_design.systems.layout import KINDS, NOT_AVAILABLE, SIGNALS, RuleError
from fixtures.synthetic.placement import bend_design, bend_session, ok, refused
from fixtures.synthetic.systems import activate, rule_params


def _signals():
    text = (resources.files("coypu_design.systems") / "catalogue" / "example_signals.yaml").read_bytes()
    return load_layout(text.decode(), source="example_signals")


def test_the_signals_example_loads_and_is_not_available():
    rule = _signals()
    assert SIGNALS in KINDS
    assert rule.kind == SIGNALS and rule.available is False
    assert rule.limits == ("signals.approach_distance_m",)


def test_running_signals_is_refused_with_the_kind():
    _design, evaluation = bend_design()
    spec = RuleSpec("r", (TrackRange("d", 0.0, 900.0),))
    inputs = RuleInputs(spec, {"d": evaluation.alignment}, {"d": "heavy_rail"}, {})
    with pytest.raises(RuleError) as caught:
        run_rule(_signals(), inputs)
    assert caught.value.key == NOT_AVAILABLE
    assert caught.value.args_map["kind"] == SIGNALS


async def test_a_signals_generator_is_refused_and_nothing_changes():
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    listed = {item["name"]: item for item in (await ok(session, "rule.list", {"kind": "signals"}))["rules"]}
    assert listed["example_signals"]["available"] is False
    revision = session.project.revision
    error = await refused(
        session, "generator.create", rule_params("example_signals", [(design_id, 0.0, 900.0)])
    )
    assert error.key == NOT_AVAILABLE
    assert error.message_args["kind"] == SIGNALS
    assert session.project.revision == revision
