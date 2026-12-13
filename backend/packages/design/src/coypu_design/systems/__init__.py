"""Systems by rule (T-197, ADR 0022 §5): the layout rules `coypu/layout/1` and the pure rule engine that
places catenary, platforms, trolleybus wires, signals and level crossings from a project's designs, its rule
pack and the user's inputs.

The example rules in `catalogue/` are package data: the server reads them through `importlib.resources` and
hands their text to `load_layout`. This package reads no file.
"""

from coypu_design.systems.engine import (
    NotPlaced,
    ObjectSpec,
    RuleInputs,
    RuleRun,
    RuleSpec,
    TrackRange,
    run_rule,
)
from coypu_design.systems.layout import KINDS, Layout, RuleError, load_layout

CATALOGUE: str = "catalogue"
"""The folder of the example layout rules, beside this module."""

__all__ = [
    "CATALOGUE",
    "KINDS",
    "Layout",
    "NotPlaced",
    "ObjectSpec",
    "RuleError",
    "RuleInputs",
    "RuleRun",
    "RuleSpec",
    "TrackRange",
    "load_layout",
    "run_rule",
]
