"""Which parameters drive a link of a section (T-260, contract 4): what the Inspector offers to edit when the
user picks a corridor surface or a link of the cross-section.

A link of a component is driven by the expressions of its two points (their `dx` and `dy`, and the bounds of
a point's horizontal target), and by those of the points it hangs from: the attach point of its component,
that point's own component's attach point, and so on to the axis. A daylight link is driven by its side's
rule (T-257: the side's own `left:` or `right:` rule, else the shared one): a slope in cut by the cut slope, a
slope in fill by the fill slope, a fill's berm by its width, its spacing and the fill slope, a cut's bench by
its width, its fall, its spacing and the cut slope, and a ditch, a cut's at its foot or a fill's beyond its
toe, by its four values. A fill with a break (T-262) has two slope links: the upper one is driven by the fill
slope and the break height, the lower one by the lower slope and the break height. A wall's face is driven by
none. Every parameter those expressions name counts, and
every parameter those parameters name, to the end. The answer keeps the order in which the section declares
its parameters.

Pure: it reads the compiled section only.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from coypu_design.sections.evaluate import DAYLIGHT_CODE
from coypu_design.sections.schema import AXIS, ComponentDef, CutDef, FillDef, PointDef, Section

ATTACH_END: Final = -1


def link_parameters(section: Section, link_key: str, link_code: str, kind: str = "") -> tuple[str, ...]:
    """The parameters of `section` that drive the link with key `link_key` (`CrossSection.link_key`) and code
    `link_code`; `kind` is its side's daylight kind (`cut`, `fill` or `wall`) for a daylight link. Empty for a
    key the section does not hold."""
    parts = link_key.split(".")
    names: set[str] = set()
    if parts[0] == DAYLIGHT_CODE:
        side = -1 if len(parts) > 1 and parts[1] == "R" else 1
        index = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        names = _daylight_names(section, link_code, parts[2] if len(parts) > 2 else kind, side, index)
    elif len(parts) == 3:
        component = section.component(parts[0])
        side = 1 if parts[1] == "L" else -1
        if component is not None and parts[2].isdigit() and int(parts[2]) < len(component.links):
            link = component.links[int(parts[2])]
            for end in (link.start, link.end):
                if end == ATTACH_END:
                    names |= _attach_names(section, component, side)
                else:
                    names |= _point_names(component.points[end])
                    names |= _end_names(section, component, end, side)
                    names |= _attach_names(section, component, side)
    return _closure(section, names)


def _expr_names(exprs: Iterable[object]) -> set[str]:
    found: set[str] = set()
    for expr in exprs:
        if expr is not None:
            found.update(getattr(expr, "names", ()))
    return found


def _point_names(point: PointDef) -> set[str]:
    target = point.target_offset
    bounds = () if target is None else (target.min, target.max)
    turns = () if point.tilt is None else (point.tilt.rising, point.tilt.falling)
    return _expr_names((point.dx, point.dy, *bounds, *turns))


def _end_names(section: Section, component: ComponentDef, index: int, side: int) -> set[str]:
    """The names behind a point that ends on a link (T-303): its line's other point and the link's points;
    those behind the point it moves out with or lies on (T-317); and those behind the point it falls to, with
    its line's other point (T-320)."""
    move = component.points[index].moves_with
    leader = None if move is None else section.component(move.component)
    if move is not None and leader is not None:
        return _point_names(leader.points[move.point]) | _end_names(section, leader, move.point, side)
    meets = component.points[index].meets
    met = None if meets is None else section.component(meets.component)
    if meets is not None and met is not None:
        return _point_names(met.points[meets.point])
    falls = component.points[index].falls_to
    lower = None if falls is None else section.component(falls.component)
    if falls is not None and lower is not None:
        around = _point_names(lower.points[falls.point]) | _point_names(component.points[index - 1])
        return around | _expr_names((falls.back,))
    extend = component.points[index].extend_to
    held = None if extend is None else section.component(extend.component)
    if extend is None or held is None:
        return set()
    names = _attach_names(section, held, side)
    if index > 0:
        names |= _point_names(component.points[index - 1])
    link = held.links[extend.link]
    return names | _point_names(held.points[link.start]) | _point_names(held.points[link.end])


def _attach_names(section: Section, component: ComponentDef, side: int) -> set[str]:
    """The names of the point `component` hangs from on `side`, and of the points that one hangs from."""
    names: set[str] = set()
    seen: set[str] = set()
    current = component
    while current.attach != AXIS and current.id not in seen:
        seen.add(current.id)
        holder = _holder(section, current, side)
        if holder is None:
            break
        owner, point = holder
        names |= _point_names(point)
        current = owner
    return names


def _holder(section: Section, component: ComponentDef, side: int) -> tuple[ComponentDef, PointDef] | None:
    """The last component before `component` on `side` that holds its attach code, and that point: the
    template's own rule (`evaluate._find_attach`)."""
    before = []
    for other in section.components:
        if other.id == component.id:
            break
        before.append(other)
    for other in reversed(before):
        if side not in other.sides:
            continue
        for point in other.points:
            if point.code == component.attach:
                return other, point
    return None


def _daylight_names(section: Section, code: str, kind: str, side: int, index: int = 0) -> set[str]:
    """The names a daylight link of `code` on `side` (1 left, -1 right) names through its side's rule: that
    side's own cut or fill where its block gives one (T-257), else the shared one. `index` is the link's place
    along the side's daylight path: a broken fill's second link is its lower slope (T-262)."""
    rule = section.daylight
    if rule is None:
        return set()
    own = rule.left if side > 0 else rule.right
    cut: CutDef = rule.cut if own is None or own.cut is None else own.cut
    fill: FillDef = rule.fill if own is None or own.fill is None else own.fill
    if code == "ditch":
        ditch = cut.ditch if kind == "cut" else fill.toe_ditch if kind == "fill" else None
        if ditch is None:
            return set()
        return _expr_names((ditch.width, ditch.depth, ditch.slope_in, ditch.slope_out))
    if code == "berm":
        if kind == "cut":
            return _expr_names((cut.bench_width, cut.bench_slope, cut.bench_every, cut.slope))
        return _expr_names((fill.berm_width, fill.berm_every, fill.slope))
    if code == "slope":
        if kind == "cut":
            return _expr_names((cut.slope,))
        if fill.break_height is not None:
            lower = index >= 1
            return _expr_names(((fill.lower_slope if lower else fill.slope), fill.break_height))
        return _expr_names((fill.slope,))
    return set()


def _closure(section: Section, names: set[str]) -> tuple[str, ...]:
    exprs = dict(section.parameters)
    eased = dict(section.ease)  # T-320: the length over which a parameter's steps are spread
    found: set[str] = set()
    stack = [name for name in names if name in exprs]
    while stack:
        name = stack.pop()
        if name in found:
            continue
        found.add(name)
        behind = _expr_names((exprs[name], eased.get(name)))
        stack.extend(other for other in behind if other in exprs)
    return tuple(name for name, _expr in section.parameters if name in found)
