"""Junction families and the junction solver (ADR 0020): turnouts, crossovers, scissors, diamonds and slips.

Pure: the family loader takes text, and the catalogue under `catalogue/` is package data the caller reads.
"""

from coypu_design.junctions.components import Bearer, JunctionComponents, RailLine
from coypu_design.junctions.family import FamilyError, JunctionFamily, load_family
from coypu_design.junctions.network import apply_junctions
from coypu_design.junctions.solve import (
    GeneratedLeg,
    JoinedTrack,
    JunctionInfeasible,
    JunctionNode,
    JunctionPlacement,
    JunctionSolution,
    leg_keys,
    remap,
    solve,
)

__all__ = [
    "Bearer",
    "JoinedTrack",
    "FamilyError",
    "GeneratedLeg",
    "JunctionComponents",
    "JunctionFamily",
    "JunctionInfeasible",
    "JunctionNode",
    "JunctionPlacement",
    "JunctionSolution",
    "RailLine",
    "apply_junctions",
    "leg_keys",
    "load_family",
    "remap",
    "solve",
]
