"""The radius of welded rail (T-320, family `earthworks`, full runs only): does a curve hold its rails with
the bed and the sleepers its section lays?

The limits are the section's own, as each sleeper with its rail and spacing has other ones, so the check needs
no limit of a pack. It reads the parameters of `PARAMETERS` at each station of the design's current corridor
build, where `welded_rail` is 1, and the alignment's own radius there, in a transition curve too.

- Below `radius_anchor_1` no anchor is enough: an error.
- Below `radius_anchor_2`, `radius_anchor_3` or `radius_heaped` the sleepers need an anchor on every one,
  every second or every third of them: a note that says which.
- Steel Y sleepers take no anchors: `radius_steel_y` is their only limit, below which is an error.

The other limits are those of the sleepers, spacing and rail a section comes with. A region that lays others
and keeps the limits as they came gets one note, which names both, so its user looks the radii up.

Each stretch of one of these is one issue, from the station where the radius passes the limit to the one where
it leaves it, valued at the least radius in it; a stretch that starts or ends with a bed that is not welded
does so at its own section. The radius is read every metre.

The second track of a double section is judged by its own radius at its own stations, where it is a design
with no section of its own; its issues name that design. A section with rails that names none of the
parameters is not checked, and the check says so (`no_parameters`); jointed track has nothing to check.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

import numpy as np

from coypu_design.checks.earthworks import FAMILY, _built
from coypu_design.checks.issues import NO_PARAMETERS, Issue, Severity
from coypu_design.checks.platforms import runs
from coypu_design.checks.registry import Check, Context, register, view_bound_by
from coypu_design.sections.evaluate import STATION_TOL_M, CrossSection
from coypu_design.sections.schema import resolve
from coypu_design.sections.sweep import Corridor
from coypu_design.track.types import RAIL_PROFILE, SLEEPER_TYPE, TYPE_VALUES, type_name
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames

CHECK: Final = "track.welded_radius"
WELDED: Final = "welded_rail"
LEAST: Final = "radius_anchor_1"
ANCHORS: Final = (("radius_anchor_2", 1), ("radius_anchor_3", 2), ("radius_heaped", 3))
"""From the tightest: below this radius, an anchor on every sleeper, every second and every third one."""
PARAMETERS: Final = (WELDED, LEAST, *(name for name, _nth in ANCHORS))
LEAST_Y: Final = "radius_steel_y"
STEEL_Y: Final = TYPE_VALUES["steel_y"]
RADII: Final = ("radius_basic", "radius_widened", *PARAMETERS[1:])
LAID: Final = (SLEEPER_TYPE, "sleeper_spacing", RAIL_PROFILE)
"""What a section's least radii are looked up by."""
RAIL: Final = "rail_head"
STEP_M: Final = 1.0
SAME_PLACE_M: Final = 1e-3
OTHER_SLEEPERS: Final = "other_sleepers"
TOLERANCE: Final = 1e-9  # of a curvature, relative: a curve of exactly the least radius is allowed


def _has_rails(section: CrossSection) -> bool:
    return any(code.startswith(RAIL) for code in section.code)


def _has_limits(section: CrossSection) -> bool:
    names = (WELDED, LEAST_Y) if _on_steel_y(section) else PARAMETERS
    return all(name in section.parameters for name in names)


def _on_steel_y(section: CrossSection) -> bool:
    return section.parameters.get(SLEEPER_TYPE) == STEEL_Y


def _limits(section: CrossSection) -> tuple[float, ...]:
    """The section's least radius, then the ones below which its sleepers need anchors (0 for none)."""
    if _on_steel_y(section):
        return (section.parameters.get(LEAST_Y, 0.0), *(0.0 for _ in ANCHORS))
    return tuple(section.parameters.get(name, 0.0) for name in (LEAST, *(name for name, _nth in ANCHORS)))


def _other_sleepers(design_id: str, corridor: Corridor) -> Iterator[Issue]:
    """One note per region of welded rail whose sleepers, spacing or rail are not those its section comes
    with, while every least radius still is."""
    for index, region in enumerate(corridor.laid):
        given = {*dict(region.parameter_overrides), *dict(region.parameter_profiles)}
        shipped = region.section
        if not {*RADII, *LAID, WELDED} <= {*shipped.order} or given & {*RADII}:
            continue
        came = resolve(shipped).parameters
        for section in corridor.sections:
            laid = section.parameters
            if section.region != index or laid[WELDED] <= 0.5 or _on_steel_y(section):
                continue
            if all(abs(laid[name] - came[name]) <= SAME_PLACE_M for name in LAID):
                continue
            args = {"design": design_id, "at": section.station, "region": index + 1}
            for held, prefix in ((came, "own_"), (laid, "")):
                args[prefix + "sleeper"] = type_name(SLEEPER_TYPE, held[SLEEPER_TYPE]) or ""
                args[prefix + "rail"] = type_name(RAIL_PROFILE, held[RAIL_PROFILE]) or ""
                args[prefix + "spacing_mm"] = round(1000.0 * held["sleeper_spacing"], 1)
            yield Issue.make(
                CHECK,
                FAMILY,
                objects=(design_id,),
                s_from=region.station_from,
                s_to=region.station_to,
                value=args["spacing_mm"],
                limit=None,
                unit="mm",
                args=args,
                severity="info",
                key=f"check.{CHECK}.{OTHER_SLEEPERS}",
            )
            break


def _carried(ctx: Context, design_id: str, alignment: Alignment) -> list[tuple[float, CrossSection]]:
    """The sections that lay this design as a second track of the design that binds it, each at the station it
    has on this one, in this one's order; a section is matched by the place where it meets the track."""
    owner = view_bound_by(ctx.view, design_id)
    corridor = None if owner is None else ctx.corridor(owner)
    met = [
        (float(station), section.centre + float(offset) * np.array(section.across), section)
        for section in (() if corridor is None else corridor.sections)
        for role, station, offset, _height in section.targets
        if section.other_track is not None and section.other_track[0] == role and np.isfinite(station)
    ]
    start, end = alignment.station_start, alignment.station_end
    met = [item for item in met if start - STATION_TOL_M <= item[0] <= end + STATION_TOL_M]
    if not met:
        return []
    places = alignment.horizontal.point(np.clip([station for station, _place, _section in met], start, end))
    apart = np.linalg.norm(places[:, :2] - np.array([place for _station, place, _section in met]), axis=1)
    return sorted(
        ((s, section) for (s, _, section), d in zip(met, apart, strict=True) if d <= SAME_PLACE_M),
        key=lambda item: item[0],
    )


def _welded(ctx: Context, design_id: str) -> Iterator[Issue]:
    corridor = _built(ctx, CHECK, design_id)
    evaluation = ctx.view.evaluation(design_id)
    if evaluation is None:
        return
    if corridor is not None:
        laid = list(zip(corridor.stations, corridor.sections, strict=True))
    else:
        laid = _carried(ctx, design_id, evaluation.alignment)
    railed = [section for _station, section in laid if _has_rails(section)]
    sections = [s for s in railed if _has_limits(s)]
    if len(sections) < len(railed):
        ctx.not_checked(CHECK, WELDED, NO_PARAMETERS, (design_id,))
    if not any(section.parameters[WELDED] > 0.5 for section in sections):
        return
    # every metre, with the parameters of the section before: the sections may stand further apart than the
    # radius takes to pass from one limit to the next
    own = np.array([station for station, _section in laid])
    stations = np.union1d(own, np.arange(own[0], own[-1], STEP_M))
    held = {id(section) for section in sections}
    places = np.searchsorted(own, stations, side="right") - 1
    sections = [laid[k][1] for k in places]
    curvature = np.abs(frames(evaluation.alignment, stations).curvature)
    welded = np.array([id(s) in held and s.parameters[WELDED] > 0.5 for s in sections])
    # how tight the curve is at each section, as a share of the tightest each class allows: above 1 is beyond
    limits = np.array([_limits(section) for section in sections]).T
    share = curvature * limits
    worst = int(np.argmax(np.where(welded, share[0], -1.0)))
    if curvature[worst] > 0.0:
        place = {"design": design_id, "s_from": stations[worst]}
        least = float(limits[0, worst])
        ctx.measured(CHECK, "", 1.0 / curvature[worst], least, least=True, unit="m", **place)
    else:
        ctx.applied(CHECK)
    if corridor is not None:
        yield from _other_sleepers(design_id, corridor)
    for k in range(len(limits)):
        beyond = welded & (share[k] > 1.0 + TOLERANCE)
        severity: Severity = "error" if k == 0 else "info"
        suffix = "" if k == 0 else f".anchor_{ANCHORS[k - 1][1]}"
        within = np.zeros(len(sections), dtype=bool) if k == 0 else share[k - 1] > 1.0 + TOLERANCE
        for first, last in runs(beyond & ~within):
            tightest = first + int(np.argmax(curvature[first : last + 1]))
            s_from = _edge(evaluation.alignment, stations, welded, share[: k + 1], first, -1)
            s_to = _edge(evaluation.alignment, stations, welded, share[: k + 1], last, 1)
            yield Issue.make(
                CHECK,
                FAMILY,
                objects=(design_id,),
                s_from=s_from,
                s_to=s_to,
                value=1.0 / float(curvature[tightest]),
                limit=float(limits[k, tightest]),
                unit="m",
                args={"design": design_id, "at": float(stations[tightest])},
                severity=severity,
                key=f"check.{CHECK}{suffix}",
            )


def _edge(
    alignment: Alignment, stations: np.ndarray, welded: np.ndarray, share: np.ndarray, end: int, outward: int
) -> float:
    """Where the stretch that ends with the section `end` does end, between it and the next one `outward`:
    the station at which the radius passes the stretch's own limit, the last of `share`, or the next tighter
    one."""
    inside, other = float(stations[end]), end + outward
    if not 0 <= other < len(stations) or not welded[other]:
        return inside
    passed = [k for k in range(max(0, len(share) - 2), len(share)) if _beyond(share[k, end], share[k, other])]
    if not passed:
        return inside
    # the curvature the limit stands for, as the section at the stretch's own end holds it
    bend = float(np.abs(frames(alignment, np.array([inside])).curvature[0]))
    limit = bend / share[passed[-1], end] if bend > 0.0 else 0.0
    beyond, outside = bend > limit * (1.0 + TOLERANCE), float(stations[other])
    while abs(outside - inside) > STATION_TOL_M:
        middle = 0.5 * (inside + outside)
        here = float(np.abs(frames(alignment, np.array([middle])).curvature[0]))
        if (here > limit * (1.0 + TOLERANCE)) == beyond:
            inside = middle
        else:
            outside = middle
    return inside


def _beyond(own: float, other: float) -> bool:
    return (own > 1.0 + TOLERANCE) != (other > 1.0 + TOLERANCE)


WELDED_RADIUS = register(
    Check(CHECK, FAMILY, frozenset({"alignment_design", "corridor"}), (), False, _welded)
)
