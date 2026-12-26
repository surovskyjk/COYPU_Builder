"""The wires of the Czech pack's catenary rule meet the cantilevers of its masts (T-317, F456): T-300's test
over the pack's rule, with the parameters the engine passes to the pack's own definitions."""

from __future__ import annotations

from functools import cache
from importlib import resources

import numpy as np
import pytest

from coypu_design.placement.assembly import flatten_full, load_any
from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix, lrs_pose
from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, load_layout, run_rule
from fixtures.synthetic.placement import bend_design

PACK = resources.files("coypu_design") / "packs" / "cz_rail"
LIMITS = {
    "catenary.stagger_m": 0.2,
    "catenary.max_offset_m": 0.4,
    "catenary.max_span_m": 60.0,
    "catenary.min_span_m": 20.0,
}


@cache
def _library() -> dict:
    files = [path for folder in ("items", "assemblies") for path in (PACK / folder).iterdir()]
    loaded = [load_any(path.read_bytes().decode("utf-8"), source=path.name) for path in files]
    return {d.name: d for d in loaded}


@cache
def _attach_points(ref: str, given: tuple) -> dict:
    library, parameters = _library(), dict(given)
    if isinstance(library[ref], Item):
        return library[ref].resolve(parameters).attach_points
    return flatten_full(
        library[ref], parameters, lambda _kind, part: (library[part].sha256, library[part])
    ).attach_points


def _world(alignment, spec, name: str) -> np.ndarray:
    points = _attach_points(spec.ref, spec.parameters)
    return (lrs_pose(alignment, spec.placement, "level") @ as_matrix(points[name]))[:3, 3]


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("height", [5.0, 5.5, 6.0])
@pytest.mark.parametrize("offset", [3.2, 3.6, 3.8, 5.0])
def test_the_packs_wires_meet_the_cantilevers_of_their_masts(offset, height, side):
    """The packs' own offset and heights and others, both sides, straights and a curve: each contact wire
    starts and ends within 1 mm of the place its masts' cantilevers hold it."""
    path = PACK / "layouts" / "cz_catenary.yaml"
    layout = load_layout(path.read_bytes().decode("utf-8"), source=path.name)
    alignment = bend_design()[1].alignment
    roles = {
        role: frozenset(parameter.name for parameter in _library()[ref].parameters)
        for role, ref in layout.places.items()
    }
    run = run_rule(
        layout,
        RuleInputs(
            RuleSpec("r", (TrackRange("d", 0.0, 800.0),), side=side),
            {"d": alignment},
            {"d": layout.mode},
            LIMITS,
            {"mast_offset": offset, "contact_height": height},
            role_parameters=roles,
        ),
    )
    masts = [key for key in run.slots if key.startswith("mast@")]
    assert len(masts) > 5
    for k in range(len(masts) - 1):
        wire = run.slots[f"wire@d:{k}"]
        for end, mast in (("start", k), ("end", k + 1)):
            arm = _world(alignment, run.slots[f"mast@d:{mast}"], "cantilever.contact_wire")
            assert np.linalg.norm(_world(alignment, wire, end) - arm) <= 1e-3, (k, end)
