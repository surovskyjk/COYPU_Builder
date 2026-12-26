"""A region's declared quantities where its parameters change along the track (T-320).

A quantity is an expression of the region's length and its parameters. Where one of those parameters takes its
value from a table or a ramp, or follows the station, the quantity is the mean, over the region's stretch less
what a junction takes of it, of what the expression gives with the parameters each swept section has:
`mass_per_metre * length` is then the integral of the mass along the track. Its `Course` holds those values,
so that a split by stations shares the quantity as it lies. The mean runs straight from section to section,
so it is exact for an expression that is linear in a parameter that changes straight. Every other quantity is
the plain value of `schema.quantities_of`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.junction_ranges import measured_length
from coypu_design.quantities.records import Course
from coypu_design.sections.evaluate import CorridorDesign, CrossSection
from coypu_design.sections.rows import Rows, evaluate_rows
from coypu_design.sections.schema import (
    LENGTH_NAME,
    STATION_NAMES,
    parameter_dimensions,
    quantities_of,
    station_scope,
)
from coypu_kernel.messages import keyed
from coypu_params import ExpressionError, Quantity
from coypu_params.units import LENGTH


def region_quantities(
    design: CorridorDesign,
    index: int,
    members: Sequence[CrossSection],
    without: Mapping[str, Sequence[tuple[float, float, float]]],
) -> dict[str, tuple[Quantity, Course | None]]:
    """The quantities of region `index` as `quantities_of` gives them, with `members` its swept sections in
    station order, and the course of each that changes along it. `without` names the ranges each is not
    measured over, with the share left out."""
    region = design.regions[index]
    section = region.section
    lo, hi = region.station_from, region.station_to
    lengths = {item.name: measured_length(lo, hi, without.get(item.name, ())) for item in section.quantities}
    plain = quantities_of(section, dict(region.parameter_overrides), hi - lo, lengths)
    values: dict[str, tuple[Quantity, Course | None]] = {name: (q, None) for name, q in plain.items()}
    prepared = design.prepared[index]
    changing = {*prepared.along, *STATION_NAMES}
    stations = np.array([member.station for member in members], dtype=np.float64)
    if not values or len(members) < 2 or not stations[-1] > stations[0]:
        return values
    dimensions = parameter_dimensions(section)
    for item in section.quantities:
        behind = prepared.resolver.behind(item.expr.names & dimensions.keys())
        read = {
            *item.expr.names,
            *behind,
            *(n for name in behind for n in prepared.resolver.exprs[name].names),
        }
        if not read & changing:
            continue
        scope = {
            name: Rows(np.array([member.parameters[name] for member in members]), dimensions[name])
            for name in item.expr.names & dimensions.keys()
        }
        length = Quantity(lengths[item.name], LENGTH)
        try:
            found = evaluate_rows(item.expr, {**station_scope(), **scope, LENGTH_NAME: length})
        except ExpressionError as error:
            raise keyed(
                MESSAGES, "section.quantity_value", name=item.name, section=section.name, reason=error.message
            ) from None
        if isinstance(found, Rows):
            course = Course(stations, np.asarray(found.value, dtype=np.float64))
            left_out = without.get(item.name, ())
            first, last = float(stations[0]), float(stations[-1])
            measured = measured_length(first, last, left_out)
            total = course.over(first, last, left_out) if measured > 0.0 else course.over(first, last)
            mean = total / (measured if measured > 0.0 else last - first)
            values[item.name] = (Quantity(mean, found.dimension), course)
    return values
