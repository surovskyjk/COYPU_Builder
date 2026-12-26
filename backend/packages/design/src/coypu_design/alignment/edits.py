"""Edits to an AlignmentDesign. Each returns an `EditResult`: the new design, its `EditSpan` and its
evaluation (ADR 0015 §6). Pass the committed evaluation as `base` and a preview costs one span evaluation.

An edit that would leave the design infeasible raises `Infeasible` and returns nothing: the commit is refused.
A locked property raises `LockedEdit`. Horizontal edits move the VPIs and chainage breaks beyond their span by
its delta and map those inside it proportionally; vertical and cant edits keep the horizontal unchanged, so
their delta is zero.
"""

from __future__ import annotations

from dataclasses import replace

from coypu_design.alignment.alignment_design import (
    LOCK_POSITION,
    LOCK_RADIUS,
    LOCK_TRANSITION_LENGTHS,
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    EditResult,
    Evaluation,
    LockedEdit,
    Ramp,
    TransitionSpec,
    apply_cant,
    apply_horizontal,
    apply_vertical,
    apply_vertical_count,
    apply_vertical_radius,
)


def _replace_at(items: tuple, index: int, item) -> tuple:
    return items[:index] + (item,) + items[index + 1 :]


def _pi_at(design: AlignmentDesign, index: int) -> PI:
    if not 0 <= index < len(design.pis):
        raise IndexError(f"PI {index} does not exist")
    return design.pis[index]


def _vpi_at(design: AlignmentDesign, index: int) -> VPI:
    if not 0 <= index < len(design.vpis):
        raise IndexError(f"VPI {index} does not exist")
    return design.vpis[index]


def move_pi(
    design: AlignmentDesign,
    index: int,
    e: float,
    n: float,
    base: Evaluation | None = None,
) -> EditResult:
    pi = _pi_at(design, index)
    if LOCK_POSITION in pi.locks:
        raise LockedEdit(f"PI {index} has its position locked")
    pis = _replace_at(design.pis, index, replace(pi, e=float(e), n=float(n)))
    return apply_horizontal(design, pis, design.cant, base, index)


def set_radius(
    design: AlignmentDesign,
    index: int,
    radius: float | None,
    base: Evaluation | None = None,
) -> EditResult:
    pi = _pi_at(design, index)
    if LOCK_RADIUS in pi.locks:
        raise LockedEdit(f"PI {index} has its radius locked")
    new_radius = None if radius is None else float(radius)
    pis = _replace_at(design.pis, index, replace(pi, radius=new_radius))
    return apply_horizontal(design, pis, design.cant, base, index)


def set_transition(
    design: AlignmentDesign,
    index: int,
    *,
    entry: TransitionSpec | None = None,
    exit: TransitionSpec | None = None,
    base: Evaluation | None = None,
) -> EditResult:
    pi = _pi_at(design, index)
    new_entry = pi.entry if entry is None else entry
    new_exit = pi.exit if exit is None else exit
    lengths_changed = new_entry.length != pi.entry.length or new_exit.length != pi.exit.length
    if lengths_changed and LOCK_TRANSITION_LENGTHS in pi.locks:
        raise LockedEdit(f"PI {index} has its transition lengths locked")
    pis = _replace_at(design.pis, index, replace(pi, entry=new_entry, exit=new_exit))
    return apply_horizontal(design, pis, design.cant, base, index)


def insert_pi(
    design: AlignmentDesign,
    index: int,
    pi: PI,
    base: Evaluation | None = None,
) -> EditResult:
    """Insert `pi` as PI `index`. The end point stays last, so 1 <= index <= last inner PI + 1."""
    if not 1 <= index <= len(design.pis) - 1:
        raise ValueError(f"a PI can be inserted at 1..{len(design.pis) - 1}, not {index}")
    pis = design.pis[:index] + (pi,) + design.pis[index:]
    cant = tuple(replace(c, pi_index=c.pi_index + 1) if c.pi_index >= index else c for c in design.cant)
    return apply_horizontal(design, pis, cant, base, index)


def delete_pi(
    design: AlignmentDesign,
    index: int,
    base: Evaluation | None = None,
) -> EditResult:
    """Delete inner PI `index`. Cant set on it is removed; cant set beyond it is renumbered."""
    if not 1 <= index <= len(design.pis) - 2:
        raise ValueError("the start and end points cannot be deleted")
    if LOCK_POSITION in design.pis[index].locks:
        raise LockedEdit(f"PI {index} has its position locked")
    pis = design.pis[:index] + design.pis[index + 1 :]
    cant = tuple(
        replace(c, pi_index=c.pi_index - 1) if c.pi_index > index else c
        for c in design.cant
        if c.pi_index != index
    )
    return apply_horizontal(design, pis, cant, base, index)


def move_vpi(
    design: AlignmentDesign,
    index: int,
    *,
    station: float | None = None,
    height: float | None = None,
    base: Evaluation | None = None,
) -> EditResult:
    vpi = _vpi_at(design, index)
    new = replace(
        vpi,
        station=vpi.station if station is None else float(station),
        height=vpi.height if height is None else float(height),
        derived=False,  # a point the designer sets is the designer's
    )
    return apply_vertical(design, _replace_at(design.vpis, index, new), index, base)


def insert_vpi(
    design: AlignmentDesign,
    index: int,
    vpi: VPI,
    base: Evaluation | None = None,
) -> EditResult:
    """Insert `vpi` as VPI `index`, between VPI `index - 1` and the VPI now at `index`. The start and end VPIs
    stay at the ends, so 1 <= index <= the end VPI's index."""
    if not 1 <= index <= len(design.vpis) - 1:
        raise ValueError(f"a VPI can be inserted at 1..{len(design.vpis) - 1}, not {index}")
    vpis = design.vpis[:index] + (vpi,) + design.vpis[index:]
    return apply_vertical_count(design, vpis, index - 1, index, base)


def delete_vpi(
    design: AlignmentDesign,
    index: int,
    base: Evaluation | None = None,
) -> EditResult:
    """Delete inner VPI `index`; its neighbours are joined by one grade."""
    if not 1 <= index <= len(design.vpis) - 2:
        raise ValueError("the start and end VPIs cannot be deleted")
    vpis = design.vpis[:index] + design.vpis[index + 1 :]
    return apply_vertical_count(design, vpis, index - 1, index + 1, base)


def set_vertical_radius(
    design: AlignmentDesign,
    index: int,
    radius: float | None,
    base: Evaluation | None = None,
) -> EditResult:
    vpi = _vpi_at(design, index)
    new_radius = None if radius is None else float(radius)
    new = replace(vpi, radius=new_radius, derived=False)
    return apply_vertical_radius(design, _replace_at(design.vpis, index, new), index, base)


def set_cant(
    design: AlignmentDesign,
    pi_index: int,
    cant_mm: float,
    ramp_in: Ramp = (None, None),
    ramp_out: Ramp = (None, None),
    base: Evaluation | None = None,
) -> EditResult:
    """Set (or replace) the cant of the curve at PI `pi_index`, with optional explicit ramps."""
    others = tuple(c for c in design.cant if c.pi_index != pi_index)
    new = CurveCant(pi_index, float(cant_mm), ramp_in, ramp_out)
    return apply_cant(design, others + (new,), pi_index, base)
