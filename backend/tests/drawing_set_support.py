"""The scenario-1-sized project of T-220's tests (acceptance 5), built in process: Kralupy's design with the
parallel second track and both corridors on the synthetic terrain (`quantity_support.build_kralupy`), a
bridge, two turnouts and two platforms laid out by the example platform rule, all over the 3 km range the
set draws. Every value is synthetic and round. Not a test module: the tests import it."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coypu_drafting.sets import BuiltinSetDefinitions, DrawingSet, SetPlan, plan_set
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.fonts import load_font_metrics
from coypu_server.drawing_context import set_view
from quantity_support import Model, build_kralupy

S_FROM = 5000.0
S_TO = 8000.0
BRIDGE = ("bridge_beam_spans_max30", 6000.0, 6120.0)
PLATFORMS = ((5600.0, 5700.0), (7000.0, 7100.0))
TURNOUT = "heavy_rail_turnout_r500_1in12"
TURNOUT_STATIONS = (5400.0, 7600.0)
TIME = "2026-12-19T10:00:00"


@dataclass
class Scenario:
    model: Model
    bridge_id: str = ""
    platforms: tuple[str, ...] = ()
    junctions: tuple[str, ...] = ()
    stages: tuple[str, ...] = field(default_factory=tuple)

    @property
    def design_id(self) -> str:
        return self.model.design_id

    @property
    def project(self) -> Any:
        return self.model.project

    def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return self.model.call(method, params)

    def close(self) -> None:
        self.model.close()


def _rule(design: str, rule: str, s_from: float, s_to: float) -> dict[str, Any]:
    inputs = {"tracks": [{"design": design, "s_from": s_from, "s_to": s_to}], "side": 1}
    return {"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": rule, "inputs": inputs}}


def build(tmp: Path, *, stages: int = 0) -> Scenario:
    """The scenario; with `stages`, that many construction stages, the second track in the last one."""
    model = build_kralupy(tmp, catenary=None, double=False)
    built = Scenario(model)
    try:
        design = model.design_id
        packs = model.call("rules.list", {})["packs"]
        pack = next(p for p in packs if p["source"] == "builtin" and "heavy_rail" in p["modes"])
        model.call("rules.set_active", {"mode": "heavy_rail", "hash": pack["hash"]})
        family, s_from, s_to = BRIDGE
        placed = model.call(
            "structure.place", {"alignment_id": design, "s_from": s_from, "s_to": s_to, "family": family}
        )
        built.bridge_id = placed["structure_id"]
        built.platforms = tuple(
            model.call("generator.create", _rule(design, "example_platform", a, b))["generator_id"]
            for a, b in PLATFORMS
        )
        built.junctions = tuple(
            model.call(
                "junction.place",
                {"family": TURNOUT, "placement": {"main": design, "station": station, "hand": "right"}},
            )["junction_id"]
            for station in TURNOUT_STATIONS
        )
        made = [
            model.call("stage.create", {"name": f"Stage {index}"})["id"] for index in range(1, stages + 1)
        ]
        built.stages = tuple(made)
        if made:
            model.call("entity.set_stage", {"ids": [model.parallel_id], "stage_id": made[-1]})
        for track in (design, model.parallel_id):
            model.call("corridor.build", {"design_id": track, "spacing_m": 5.0})
        model.session.settle()
    except BaseException:
        model.close()
        raise
    return built


def view_of(scenario: Scenario) -> Any:
    """What the set's plan reads, as the command reads it, on the terrain the build made."""
    project = scenario.project
    return set_view(project, project.active_variant_id(), scenario.design_id, terrain=project.terrain_cache())


def plan_of(
    scenario: Scenario, definition: DrawingSet, s_from: float = S_FROM, s_to: float = S_TO
) -> SetPlan:
    """The plan of `definition` over the scenario's range, made directly with the built-in templates."""
    return plan_set(
        view_of(scenario),
        definition,
        scenario.design_id,
        s_from,
        s_to,
        BuiltinSetDefinitions(builtin_definitions()),
        load_font_metrics(),
    )
