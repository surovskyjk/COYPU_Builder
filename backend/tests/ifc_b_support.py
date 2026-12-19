"""The Kralupy model of T-224 B's tests: both tracks with their corridors, the catenary array of masts, a
bridge with three piers, a tunnel, a culvert, a retaining wall, a catenary and a platform laid out by rule, a
turnout on each track, a world-anchored bollard and 200 seeded track-anchored objects on both tracks, half
level (masts) and half in the track plane (platform edge blocks): about 300 objects, as acceptance 9 asks.

`build` makes the model through the protocol; `export_file` exports it through `ifc.export`, as the app does,
so the structures stand on the terrain and the quantities are computed in the job.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from quantity_support import Model, build_kralupy

TIME = "2026-12-19T10:00:00"
SEED = 224
SEEDED_OBJECTS = 200
LEVEL_ITEM = "catenary_mast_h"
PLANE_ITEM = "platform_edge_block"
WORLD_ITEM = "bollard"
SEEDED_FROM = 500.0
SEEDED_TO = 16_000.0
PARALLEL_FROM = 4100.0
PARALLEL_TO = 12_000.0
"""Every fourth seeded object stands on the parallel track, whose stations start at 4 000 m, so a distance
along its alignment differs from its station."""
BRIDGE = ("bridge_beam_spans_max30", 2000.0, 2120.0)
TUNNEL = ("tunnel_single_track", 7000.0, 7600.0)
CULVERT = ("culvert_box_2x2", 8000.0, 8010.0)
WALL = ("retaining_wall_l", 8500.0, 8700.0)
CATENARY_RULE = ("example_catenary", 9500.0, 10500.0)
PLATFORM_RULE = ("example_platform", 11000.0, 11300.0)
TURNOUT = "heavy_rail_turnout_r500_1in12"
TURNOUT_STATIONS = (2600.0, 6000.0)
"""A turnout on the design, and one on the parallel track."""


@dataclass
class BModel:
    model: Model
    structures: dict[str, str] = field(default_factory=dict)
    """The structure ids by their family's kind."""
    generators: dict[str, str] = field(default_factory=dict)
    """The rule generators' ids by their rule, and the catenary array's as `array`."""
    junctions: tuple[str, ...] = ()
    seeded: tuple[str, ...] = ()
    world: str = ""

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


def build(tmp: Path, *, seeded: int = SEEDED_OBJECTS, junctions: bool = True) -> BModel:
    model = build_kralupy(tmp, catenary=LEVEL_ITEM, double=False)
    built = BModel(model)
    try:
        design = model.design_id
        packs = model.call("rules.list", {})["packs"]
        pack = next(p for p in packs if p["source"] == "builtin" and "heavy_rail" in p["modes"])
        model.call("rules.set_active", {"mode": "heavy_rail", "hash": pack["hash"]})
        for family, s_from, s_to in (BRIDGE, TUNNEL, CULVERT, WALL):
            placed = model.call(
                "structure.place", {"alignment_id": design, "s_from": s_from, "s_to": s_to, "family": family}
            )
            built.structures[family.split("_")[0]] = placed["structure_id"]
        for rule, s_from, s_to in (CATENARY_RULE, PLATFORM_RULE):
            made = model.call("generator.create", _rule(design, rule, s_from, s_to))
            built.generators[rule] = made["generator_id"]
        for row_id, row in model.project.design.items():
            if row.kind == "generator" and row_id not in built.generators.values():
                built.generators["array"] = row_id
        if junctions:
            ids = []
            for track, station in zip((design, model.parallel_id), TURNOUT_STATIONS, strict=True):
                placement = {"main": track, "station": station, "hand": "left"}
                ids.append(
                    model.call("junction.place", {"family": TURNOUT, "placement": placement})["junction_id"]
                )
            built.junctions = tuple(ids)
        rng = np.random.default_rng(SEED)
        ids = []
        for index in range(seeded):
            parallel = index % 4 == 3
            low, high = (PARALLEL_FROM, PARALLEL_TO) if parallel else (SEEDED_FROM, SEEDED_TO)
            placement = {
                "kind": "lrs",
                "alignment_id": model.parallel_id if parallel else design,
                "s": float(rng.uniform(low, high)),
                "y": float(rng.uniform(-8.0, 8.0)),
                "z": float(rng.uniform(0.0, 1.5)),
                "heading_offset": float(rng.uniform(-0.4, 0.4)),
            }
            ref = LEVEL_ITEM if index % 2 == 0 else PLANE_ITEM
            ids.append(model.call("object.place", {"ref": ref, "placement": placement})["object_id"])
        built.seeded = tuple(ids)
        origin = model.project.base_point
        e0 = 0.0 if origin is None else origin.easting
        n0 = 0.0 if origin is None else origin.northing
        h0 = 0.0 if origin is None else origin.height
        world = {"kind": "world", "e": e0 + 12.5, "n": n0 - 7.25, "h": h0 + 3.5, "yaw": 0.75}
        built.world = model.call("object.place", {"ref": WORLD_ITEM, "placement": world})["object_id"]
        for track in (design, model.parallel_id):
            model.call("corridor.build", {"design_id": track, "spacing_m": 5.0})
        model.session.settle()
    except BaseException:
        model.close()
        raise
    return built


def export_file(built: BModel, out: Path, **params: Any) -> dict[str, Any]:
    """Exports the model through `ifc.export`; returns its reply."""
    options = {"time": TIME, **params.pop("options", {})}
    return built.call("ifc.export", {"path": str(out), "overwrite": True, "options": options, **params})
