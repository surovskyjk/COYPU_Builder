"""What the design readers and the preview show, computed from an evaluation (T-173, ADR 0015 §6, §9). These
functions take values and return values: no session, no connection. The handlers in `handlers` wrap them.

The ghost of an edit is the span's centreline and profile, sampled at the step, from the edited alignment. The
readouts are the edited element's: R, A, the deflection, the grades either side of a VPI and its vertical
curve's length. The PI positions of `design.get` are exact in plan; a PI's height is the profile height at its
vertex station, which is exact at an angle point and read at TS + T1 for a curve, a tangent-length
approximation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from coypu_design.alignment.alignment_design import AlignmentDesign, ChainageBreak, EditResult, Evaluation
from coypu_design.alignment.bands import Heights, compute_bands
from coypu_io_landxml.reader import StationEquation
from coypu_io_landxml.writer import landxml_warnings, write_landxml
from coypu_kernel.crs import BasePoint, ProjectCRS, points_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_protocol import messages as wire

SPAN_STATION_TOLERANCE_M = 1e-9
"""Stations closer than this are one station (the same tolerance as the frame table's grid)."""


def span_stations(alignment: Alignment, lo: float, hi: float, step_m: float) -> np.ndarray:
    """The stations of a span at `step_m`, with its element, vertical and cant key stations, and
    both ends. Sorted, and free of near-duplicates."""
    if not (math.isfinite(step_m) and step_m > 0.0):
        raise ValueError("step_m must be a positive number")
    grid = np.arange(lo, hi, step_m, dtype=np.float64)
    keys = np.concatenate(
        [
            np.asarray(alignment.horizontal.stations, dtype=np.float64),
            np.asarray(alignment.vertical.key_stations(), dtype=np.float64),
            np.asarray(alignment.cant.key_stations(), dtype=np.float64),
        ]
    )
    inside = keys[(keys > lo) & (keys < hi)]
    stations = np.unique(np.concatenate([grid, inside, np.array([lo, hi], dtype=np.float64)]))
    keep = np.concatenate([[True], np.diff(stations) > SPAN_STATION_TOLERANCE_M])
    return stations[keep]


@dataclass(frozen=True)
class Ghost:
    """The ghost of a span: stations, the centreline in Godot axes (float32), and the profile as (station,
    height) pairs (float32)."""

    station: np.ndarray
    position: np.ndarray
    profile: np.ndarray


def ghost(alignment: Alignment, lo: float, hi: float, step_m: float, base: BasePoint) -> Ghost:
    stations = span_stations(alignment, lo, hi, step_m)
    station32 = stations.astype(np.float32)
    # two stations closer than a float32 ulp are one sample on the wire: the ghost stays strictly increasing
    keep = np.concatenate([[True], np.diff(station32) > 0.0])
    stations = stations[keep]
    table = frames(alignment, stations, None)
    position = points_to_godot(np.asarray(table.origin, dtype=np.float64), base, dtype=np.float32)
    heights = np.asarray(alignment.vertical.elevation(stations), dtype=np.float64)
    profile = np.stack([stations, heights], axis=1).astype(np.float32)
    return Ghost(station=stations.astype(np.float32), position=position, profile=profile)


def pi_index_of(edit: object) -> int | None:
    """The PI an edit names, or None for a vertical edit."""
    if isinstance(edit, wire.MovePIEdit | wire.InsertPIEdit | wire.DeletePIEdit | wire.SetRadiusEdit):
        return edit.index
    if isinstance(edit, wire.SetTransitionEdit):
        return edit.index
    if isinstance(edit, wire.SetCantEdit):
        return edit.pi_index
    return None


def vpi_index_of(edit: object) -> int | None:
    if isinstance(
        edit, wire.MoveVPIEdit | wire.SetVerticalRadiusEdit | wire.InsertVPIEdit | wire.DeleteVPIEdit
    ):
        return edit.index
    return None


@dataclass(frozen=True)
class Readouts:
    length_m: float
    delta_m: float
    radius_m: float | None = None
    clothoid_a_m: float | None = None
    deflection_rad: float | None = None
    grade_in: float | None = None
    grade_out: float | None = None
    vertical_curve_m: float | None = None


def readouts(result: EditResult, edit: object) -> Readouts:
    """The readouts of an edit, from its result. The length is the alignment's length after the edit."""
    length = float(result.evaluation.alignment.length)
    delta = float(result.span.delta)
    pi = pi_index_of(edit)
    if pi is not None:
        solves = result.evaluation.horizontal.solves
        if not 0 <= pi < len(solves):
            return Readouts(length_m=length, delta_m=delta)
        solve = solves[pi]
        radius = solve.radius
        clothoid_a = None
        if radius is not None and solve.entry_kind == "clothoid" and solve.l1 > 0.0:
            clothoid_a = math.sqrt(radius * solve.l1)
        return Readouts(
            length_m=length,
            delta_m=delta,
            radius_m=radius,
            clothoid_a_m=clothoid_a,
            deflection_rad=float(solve.deflection),
        )
    vpi = vpi_index_of(edit)
    vpis = result.design.vpis
    if vpi is not None and 0 <= vpi < len(vpis):
        grade_in = None if vpi == 0 else _grade(vpis[vpi - 1], vpis[vpi])
        grade_out = None if vpi == len(vpis) - 1 else _grade(vpis[vpi], vpis[vpi + 1])
        half = float(result.evaluation.alignment.vertical.curve_half_lengths()[vpi])
        return Readouts(
            length_m=length,
            delta_m=delta,
            grade_in=grade_in,
            grade_out=grade_out,
            vertical_curve_m=2.0 * half if half > 0.0 else None,
        )
    return Readouts(length_m=length, delta_m=delta)


def _grade(a, b) -> float:
    return (b.height - a.height) / (b.station - a.station)


def _curve_stations(evaluation: Evaluation, k: int) -> tuple[float, float, float, float] | None:
    """(TS, SC, CS, ST) of the curve at PI k, or None when the PI has no curve."""
    h = evaluation.horizontal
    unit = h.units[k]
    if unit.entry + unit.arc + unit.exit == 0:
        return None
    assert h.horizontal is not None
    stations = h.horizontal.stations
    first = h.offsets[k] + unit.pre_count
    entry_end = first + unit.entry
    arc_end = entry_end + unit.arc
    last = arc_end + unit.exit
    return (
        float(stations[first]),
        float(stations[entry_end]),
        float(stations[arc_end]),
        float(stations[last]),
    )


def _exit_point(design: AlignmentDesign, solves, k: int) -> tuple[float, float]:
    """Where PI k's exit tangent ends: the tangent length t2 along the straight from PI k to PI k+1.
    Zero for an angle point, so the point is PI k itself."""
    start, end = design.pis[k], design.pis[k + 1]
    dx, dy = end.e - start.e, end.n - start.n
    length = math.hypot(dx, dy)
    t2 = float(solves[k].t2)
    return start.e + t2 * dx / length, start.n + t2 * dy / length


def pi_details(evaluation: Evaluation, base: BasePoint) -> tuple[np.ndarray, list[wire.PIInfoDTO]]:
    """Each PI's position in Godot axes (float32, one row each) and its derived values (ADR 0015 §9).

    The vertex station of an angle point is exact: the straight from the previous tangent's end is a line. The
    vertex of a curved PI is read at its TS plus its tangent length T1, an approximation."""
    design = evaluation.design
    alignment = evaluation.alignment
    solves = evaluation.horizontal.solves
    count = len(design.pis)
    curves = [_curve_stations(evaluation, k) for k in range(count)]
    vertex = np.zeros(count, dtype=np.float64)
    tangent_end = np.zeros(count, dtype=np.float64)
    for k, pi in enumerate(design.pis):
        if k == 0:
            vertex[k] = alignment.station_start
        elif curves[k] is not None:
            vertex[k] = curves[k][0] + float(solves[k].t1)
        else:
            x, y = _exit_point(design, solves, k - 1)
            vertex[k] = tangent_end[k - 1] + math.hypot(pi.e - x, pi.n - y)
        tangent_end[k] = curves[k][3] if curves[k] is not None else vertex[k]
    heights = np.asarray(alignment.vertical.elevation(vertex), dtype=np.float64)
    positions = np.array(
        [(pi.e, pi.n, heights[k]) for k, pi in enumerate(design.pis)],
        dtype=np.float64,
    ).reshape(count, 3)
    infos: list[wire.PIInfoDTO] = []
    for k in range(count):
        ts, sc, cs, st = curves[k] if curves[k] is not None else (float(vertex[k]),) * 4
        infos.append(
            wire.PIInfoDTO(
                index=k,
                station_m=float(vertex[k]),
                deflection_rad=float(solves[k].deflection),
                t1_m=float(solves[k].t1),
                t2_m=float(solves[k].t2),
                ts_m=ts,
                sc_m=sc,
                cs_m=cs,
                st_m=st,
            )
        )
    return points_to_godot(positions, base, dtype=np.float32), infos


def vpi_details(evaluation: Evaluation) -> list[wire.VPIInfoDTO]:
    """Each VPI's station, height, grades either side and its vertical curve (ADR 0015 §3)."""
    design = evaluation.design
    halves = evaluation.alignment.vertical.curve_half_lengths()
    infos: list[wire.VPIInfoDTO] = []
    last = len(design.vpis) - 1
    for j, vpi in enumerate(design.vpis):
        half = float(halves[j])
        infos.append(
            wire.VPIInfoDTO(
                index=j,
                station_m=vpi.station,
                height_m=vpi.height,
                grade_in=None if j == 0 else _grade(design.vpis[j - 1], vpi),
                grade_out=None if j == last else _grade(vpi, design.vpis[j + 1]),
                curve_start_m=vpi.station - half if half > 0.0 else None,
                curve_end_m=vpi.station + half if half > 0.0 else None,
            )
        )
    return infos


def landxml_file(
    alignments: list[Alignment],
    designs: list[AlignmentDesign],
    crs: ProjectCRS,
    krovak_tokens: str,
    height_system: str | None = None,
) -> tuple[bytes, tuple[str, ...], int]:
    """The LandXML bytes of the alignments, their chainage breaks as `StaEquation`, the file's warnings, and
    the number of chainage breaks written (T-169, F99 and F100)."""
    equations = [
        [StationEquation(item.station, item.back, item.ahead) for item in design.chainage_breaks]
        for design in designs
    ]
    data = write_landxml(
        alignments,
        crs,
        krovak_tokens=krovak_tokens,
        station_equations=equations,
        height_system=height_system,
    )
    warnings = landxml_warnings(alignments, krovak_tokens=krovak_tokens)
    return data, warnings, sum(len(item) for item in equations)


def bands(
    alignment_id: str,
    alignment: Alignment,
    evaluation: Evaluation | None,
    station_from: float | None,
    station_to: float | None,
    heights: Heights | None,
    revision: int,
    terrain_revision: int,
    breaks: tuple[ChainageBreak, ...] = (),
) -> wire.AlignmentBandsResult:
    """The `alignment.bands` reply (T-175): the domain's bands as their wire rows. Raises ValueError for a
    range outside the alignment."""
    result = compute_bands(alignment, evaluation, station_from, station_to, heights, breaks)
    return wire.AlignmentBandsResult(
        alignment_id=alignment_id,
        revision=revision,
        terrain_revision=terrain_revision,
        station_from=result.station_from,
        station_to=result.station_to,
        horizontal=tuple(
            wire.HorizontalBandDTO(r.kind, r.s0, r.s1, r.radius, r.a, r.direction) for r in result.horizontal
        ),
        vertical=tuple(
            wire.VerticalBandDTO(r.kind, r.s0, r.s1, r.grade_permille, r.radius) for r in result.vertical
        ),
        vpis=tuple(wire.VpiBandDTO(r.station, r.height) for r in result.vpis),
        cant=tuple(wire.CantBandDTO(r.s0, r.s1, r.d0_mm, r.d1_mm, r.shape) for r in result.cant),
        ticks=tuple(wire.TickBandDTO(r.station, r.design_height, r.ground_height) for r in result.ticks),
        chainage_breaks=tuple(
            wire.ChainageBreakDTO(c.station, c.back, c.ahead) for c in result.chainage_breaks
        ),
    )
