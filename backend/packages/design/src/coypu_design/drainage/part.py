"""A built part of a drainage network (T-330, contract 1): `load_part` reads a `coypu/drainage_part/1` text.

What the parameters of each form mean, in metres. The *invert* is the lowest line the water runs on:

- `ditch`: an open profile with a bottom `bottom_width_m` wide on the invert, sides that run `slope_left` and
  `slope_right` out for each metre up, `depth_m` deep, on `lining_m` of lining (0 or left out: none);
- `channel`: a U of concrete, `inner_width_m` by `inner_depth_m` inside, with walls of `wall_m` and a floor of
  `base_m`, under a cover of `cover_m` (0 or left out: open);
- `pipe`: a pipe of `inner_diameter_m` with a wall of `wall_m`, in a trench `trench_width_m` wide, on `bed_m`
  of bedding and with `surround_m` of it above the pipe;
- `drain`: a perforated pipe with the same parameters, its trench filled with filter stone up to
  `filter_top_m` below the surface (0 or left out: up to it);
- `manhole`, `inlet`: a shaft, round (`inner_diameter_m`) or square (`inner_width_m` across the line of its
  first link, `inner_length_m` along it), with walls of `wall_m`, a floor of `base_m` that lies `sump_m` below
  the invert, and a cover of `cover_m` at its top;
- `soakaway`: a body of stone or crates below the invert, of which the share `porosity` holds water;
- `outfall`: a headwall `headwall_width_m` wide and `headwall_height_m` high from its foot, or nothing built.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.drainage.schema import (
    CHANNEL,
    DITCH,
    DRAIN,
    HEADWALL,
    INLET,
    MANHOLE,
    MAY_BE_ZERO,
    OPTIONAL,
    OUTFALL,
    PIPE,
    PLAN_BOX,
    PLAN_ROUND,
    REGISTRY,
    REQUIRED,
)
from coypu_design.message_keys import MESSAGES
from coypu_design.sources import Source, read_sources, unknown_key, unknown_message
from coypu_kernel.messages import keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import load

SHAFTS: Final = (MANHOLE, INLET)
PIPES: Final = (PIPE, DRAIN)
FIT_EPS_M: Final = 1e-9


@dataclass(frozen=True)
class Part:
    """A built part: its form, its parameters with their values, and the SHA-256 of its text."""

    name: str
    form: str
    parameters: tuple[tuple[str, float], ...]
    title: str = ""
    description: str = ""
    modes: tuple[str, ...] = ()
    material: str = ""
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
            "drainage.definition",
            source=source,
            line=error.line,
            column=error.column,
            detail=error.message,
        ) from error


def _checked(form: str, name: str, value: float) -> None:
    low_ok = value >= 0.0 if name in MAY_BE_ZERO else value > 0.0
    if not math.isfinite(value) or not low_ok or (name == "porosity" and value > 1.0):
        raise keyed(MESSAGES, "drainage.parameter", name=name, value=str(value), form=form)


def _missing(form: str, name: str) -> Exception:
    return keyed(MESSAGES, "drainage.parameter_missing", name=name, form=form)


def _complete(form: str, values: Mapping[str, float]) -> None:
    """Every parameter the form needs is there, with a shaft's plan and a headwall whole or not at all."""
    for name in REQUIRED[form]:
        if name not in values:
            raise _missing(form, name)
    if form in SHAFTS:
        box = [name for name in PLAN_BOX if name in values]
        if (PLAN_ROUND[0] in values) == bool(box):
            raise keyed(MESSAGES, "drainage.shaft_plan", form=form)
        if box and len(box) < len(PLAN_BOX):
            raise _missing(form, next(name for name in PLAN_BOX if name not in values))
    if form == OUTFALL and any(name in values for name in HEADWALL):
        for name in HEADWALL:
            if name not in values:
                raise _missing(form, name)


def _fits(form: str, values: Mapping[str, float]) -> None:
    ok = True
    if form == DITCH:
        ok = values.get("lining_m", 0.0) < values["depth_m"]
    elif form == CHANNEL:
        ok = values.get("cover_m", 0.0) < values["inner_depth_m"]
    elif form in PIPES:
        ok = outer_diameter(values) <= values["trench_width_m"] + FIT_EPS_M
    if not ok:
        raise keyed(MESSAGES, "drainage.parts_too_large", form=form)


def load_part(text: str, *, source: str = "drainage part") -> Part:
    """Read a part from `text`. Raises a keyed `MessageError` for one that cannot be used."""
    data = _definition(text, source)
    form = str(data["form"])
    raw = {str(name): float(value) for name, value in data["parameters"].items()}
    known = (*REQUIRED[form], *OPTIONAL[form])
    for name in raw:
        if name not in known:
            raise keyed(MESSAGES, "drainage.parameter_unknown", name=name, form=form)
    unknown = unknown_key(data.get("sources"), lambda name: name in raw)
    if unknown is not None:
        raise unknown_message(unknown)
    found = Part(
        name=str(data["name"]),
        form=form,
        parameters=tuple(sorted(raw.items())),
        title=str(data.get("title", "")),
        description=str(data.get("description", "")),
        modes=tuple(str(mode) for mode in data.get("modes", ())),
        material=str(data.get("material", "")),
        sources=tuple(read_sources(data.get("sources")).items()),
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text=text,
    )
    resolve(found, {})
    return found


def resolve(part: Part, overrides: Mapping[str, float]) -> dict[str, float]:
    """The part's values with an element's overrides, each checked. An override names a parameter the part
    itself has, so it cannot turn a round shaft into a square one."""
    values = part.values
    for name, value in sorted(overrides.items()):
        if name not in values:
            raise keyed(MESSAGES, "drainage.parameter_unknown", name=name, form=part.form)
        values[name] = float(value)
    _complete(part.form, values)
    for name, value in values.items():
        _checked(part.form, name, value)
    _fits(part.form, values)
    return values


def outer_diameter(values: Mapping[str, float]) -> float:
    return values["inner_diameter_m"] + 2.0 * values["wall_m"]


def crown(form: str, values: Mapping[str, float]) -> float:
    """The height of a pipe's or a drain's outer top over its invert; 0 for any other form."""
    return values["inner_diameter_m"] + values["wall_m"] if form in PIPES else 0.0


def underside(form: str, values: Mapping[str, float]) -> float:
    """How far below the invert the trench of a link goes: the wall and the bedding, the lining, or the floor
    of a channel."""
    if form in PIPES:
        return values["wall_m"] + values["bed_m"]
    if form == CHANNEL:
        return values["base_m"]
    return values.get("lining_m", 0.0)


def shaft_plan(values: Mapping[str, float]) -> tuple[float, float, bool]:
    """A shaft's outer width and length, and whether it is round."""
    wall = 2.0 * values["wall_m"]
    if PLAN_ROUND[0] in values:
        across = values[PLAN_ROUND[0]] + wall
        return across, across, True
    return values[PLAN_BOX[0]] + wall, values[PLAN_BOX[1]] + wall, False
