"""The solids of a built corridor (T-322): `corridor.solids`, the volume of each layer, of the cut, of the
fill and its zones and of the topsoil between two stations.

`SOLID_METHODS` joins the method table through `messages.FEATURE_METHODS`. A read: it changes no project and
sends no blob. This module imports `spec.py`, and the rules' type from `messages_quantities`.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.messages_quantities import MeasureRulesDTO
from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class CorridorSolidsParams(msgspec.Struct, frozen=True):
    design_id: str
    station_from: float | None = None  # absolute metres; null is the corridor's start
    station_to: float | None = None  # null is its end
    station: float | None = None  # where to give each solid's area


class SolidMeasureDTO(msgspec.Struct, frozen=True):
    """A solid by one value of the measuring rule it depends on; `basis` is empty when it depends on none."""

    basis: str
    volume_m3: float
    area_m2: float | None  # in the section's plane at `station`; null where the solid is not measured there


class CorridorSolidDTO(msgspec.Struct, frozen=True):
    kind: str  # "layer", "fill", "fill_zone" (a part of the fill above it), "cut" or "topsoil"
    code: str  # its quantity code, as `quantities.get` gives it
    name: str  # the layer's or the zone's own code; else the kind
    title: str  # what the section calls it; empty when it says nothing
    material: str
    measure: SolidMeasureDTO  # by the project's measuring rule
    other: tuple[SolidMeasureDTO, ...]  # by the rule's other values
    sleepers: str  # of a ballast bed: whose sleepers are deducted, `section` or `drawn`


class CorridorSolidsResult(msgspec.Struct, frozen=True):
    design_id: str
    station_from: float  # the range measured, within the corridor's own
    station_to: float
    solids: tuple[CorridorSolidDTO, ...]
    rules: MeasureRulesDTO
    # why there are none: `corridor_not_built`, `corridor_stale` or `no_terrain`, as `quantities.get` gives it
    # in `not_measured`; empty when the corridor is current
    reason: str = ""


SOLID_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="corridor.solids",
        summary=(
            "Each solid of the design's current corridor between two stations: its layers, its fill and the "
            "fill's zones, its cut and its topsoil, with the title and material the section gives it, its "
            "volume by the project's measuring rule and by the other one, and its area at `station`. An end "
            "between two sections is interpolated as the volumes are, and a track's bed leaves out the "
            "junctions, so the solids of a whole region are its quantities. A corridor that is not current "
            "gives no solids and the `reason`. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CorridorSolidsParams,
        result=CorridorSolidsResult,
        errors=(ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.NOT_FOUND),
    ),
)
