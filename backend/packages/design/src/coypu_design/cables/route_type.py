"""The type of a cable route's piece (T-282, contract 1): `load_route_type` reads a
`coypu/cable_route/1` text.

What the parameters of each form mean, in metres. The *surface* is the ground, or the formation beside the
track, where the piece runs (`path.Piece.level`):

- `trench`: `width_m`, `depth_m` from the surface to the bottom, `bed_m` of sand under the cables,
  `sand_cover_m` of sand above them, `tile_m` the thickness of the cover tiles on the sand (0: none),
  `tape_depth_m` of the warning tape below the surface (0: none), and `spacing_m` between two cables;
- `duct`: a trench with `pipes` pipes of `pipe_diameter_m` on the bed instead of loose cables and tiles;
- `trough`: a concrete channel with its lid at the surface: `width_m` and `depth_m` outside, `wall_m` of its
  walls and floor, `lid_m` of its lid;
- `under_track`: `pipes` protective pipes of `pipe_diameter_m`, their top `depth_m` below the underside of the
  sleepers, which is `sleeper_depth_m` below the top of rail;
- `aerial`: cables `height_m` above the surface on poles `pole_spacing_m` apart.

`cable_level` is the height of the cables' line over the surface (over the top of rail for `under_track`).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.cables.schema import (
    AERIAL,
    DUCT,
    MAY_BE_ZERO,
    REGISTRY,
    REQUIRED,
    TRENCH,
    TROUGH,
    UNDER_TRACK,
)
from coypu_design.message_keys import MESSAGES
from coypu_design.sources import Source, read_sources, unknown_key, unknown_message
from coypu_kernel.messages import keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import load

CABLE_RADIUS_M: Final = 0.015
"""Half the diameter of a cable as a trench or a trough carries it: the line runs this far above the bed."""
MAX_PIPES: Final = 64


@dataclass(frozen=True)
class RouteType:
    """A piece's type: its form, its parameters with their values, and the SHA-256 of its text."""

    name: str
    form: str
    parameters: tuple[tuple[str, float], ...]
    description: str = ""
    sources: tuple[tuple[str, Source], ...] = ()
    sha256: str = ""
    text: str = ""

    @property
    def values(self) -> dict[str, float]:
        return dict(self.parameters)


def _definition(text: str, source: str) -> dict[str, Any]:
    try:
        return REGISTRY.validate(load(text, source=source))
    except DefinitionError as error:
        raise keyed(
            MESSAGES,
            "cable.definition",
            source=source,
            line=error.line,
            column=error.column,
            detail=error.message,
        ) from error


def _checked(form: str, name: str, value: float) -> float:
    low_ok = value >= 0.0 if name in MAY_BE_ZERO else value > 0.0
    whole_ok = name != "pipes" or (value == math.floor(value) and value <= MAX_PIPES)
    if not math.isfinite(value) or not low_ok or not whole_ok:
        raise keyed(MESSAGES, "cable.parameter", name=name, value=str(value), form=form)
    return float(value)


def _fits(form: str, values: Mapping[str, float]) -> None:
    """The parts of a form fit in it: the sand and the tiles in the trench, the walls and the lid in the
    trough, the pipes in the width."""
    if form == TRENCH:
        used = values["bed_m"] + 2.0 * CABLE_RADIUS_M + values["sand_cover_m"] + values["tile_m"]
        ok = used < values["depth_m"]
    elif form == DUCT:
        across = (values["pipes"] - 1.0) * values["spacing_m"] + values["pipe_diameter_m"]
        used = values["bed_m"] + values["pipe_diameter_m"] + values["sand_cover_m"]
        ok = used < values["depth_m"] and across <= values["width_m"] + 1e-9
    elif form == TROUGH:
        ok = (
            2.0 * values["wall_m"] < values["width_m"]
            and values["wall_m"] + values["lid_m"] + 2.0 * CABLE_RADIUS_M < values["depth_m"]
        )
    else:
        ok = values["spacing_m"] >= values.get("pipe_diameter_m", 0.0)
    if not ok:
        raise keyed(MESSAGES, "cable.parts_too_large", form=form)


def load_route_type(text: str, *, source: str = "cable route type") -> RouteType:
    """Read a type from `text`. Raises a keyed `MessageError` for one that cannot be used."""
    data = _definition(text, source)
    form = str(data["form"])
    raw = {str(name): float(value) for name, value in data["parameters"].items()}
    for name in REQUIRED[form]:
        if name not in raw:
            raise keyed(MESSAGES, "cable.parameter_missing", name=name, form=form)
    for name in raw:
        if name not in REQUIRED[form]:
            raise keyed(MESSAGES, "cable.parameter_unknown", name=name, form=form)
    unknown = unknown_key(data.get("sources"), lambda name: name in raw)
    if unknown is not None:
        raise unknown_message(unknown)
    found = RouteType(
        name=str(data["name"]),
        form=form,
        parameters=tuple(sorted(raw.items())),
        description=str(data.get("description", "")),
        sources=tuple(read_sources(data.get("sources")).items()),
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text=text,
    )
    resolve(found, {})
    return found


def resolve(kind: RouteType, overrides: Mapping[str, float]) -> dict[str, float]:
    """The type's values with a piece's overrides, each checked."""
    values = kind.values
    for name, value in sorted(overrides.items()):
        if name not in values:
            raise keyed(MESSAGES, "cable.parameter_unknown", name=name, form=kind.form)
        values[name] = float(value)
    for name, value in values.items():
        _checked(kind.form, name, value)
    _fits(kind.form, values)
    return values


def cable_level(form: str, values: Mapping[str, float]) -> float:
    """The height of the cables' line over the surface, or over the top of rail for `under_track`."""
    if form == TRENCH:
        return -(values["depth_m"] - values["bed_m"] - CABLE_RADIUS_M)
    if form == DUCT:
        return -(values["depth_m"] - values["bed_m"] - values["pipe_diameter_m"] / 2.0)
    if form == TROUGH:
        return -(values["depth_m"] - values["wall_m"] - CABLE_RADIUS_M)
    if form == UNDER_TRACK:
        return -(values["sleeper_depth_m"] + values["depth_m"] + values["pipe_diameter_m"] / 2.0)
    assert form == AERIAL
    return values["height_m"]


def cover_depth(form: str, values: Mapping[str, float]) -> float | None:
    """The cover above the cable or the pipe that a depth limit is compared with: from the surface, or from
    the sleepers' underside for `under_track`; None for a form that has none (a trough, an aerial line)."""
    if form == TRENCH:
        return -cable_level(form, values) - CABLE_RADIUS_M
    if form == DUCT:
        return -cable_level(form, values) - values["pipe_diameter_m"] / 2.0
    if form == UNDER_TRACK:
        return values["depth_m"]
    return None
