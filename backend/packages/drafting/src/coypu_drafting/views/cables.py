"""The cables in the plan and in the cross-section (T-282, contract 5).

**In plan** the cables of one system in a route are one line on `cable.<system>`, in its colour and line type,
and a route without a cable is a line on `cable.route`. Each is cut into the plan's 100 m pieces by its
chainage and labelled once in a viewport, along its longest part inside: `label.cable_route` with
the route's name, the system and the number of cables, or `label.cable_route_empty`.

The lines of a route's systems are drawn beside each other, `SPACING_MM` apart on paper, since at a plan's
scale they lie on one line, and their labels are spread along the route.

**In a cross-section** the trench, its layers, the pipes and the trough are closed outlines on
`cable.route`, the warning tape is on `cable.tape`, and a cable is a disc on its system's layer, filled in
the layer's colour.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

import numpy as np

from coypu_drafting.annotate.candidates import line_candidates
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE, Annotation
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import style_label
from coypu_drafting.model import Fill, Path
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import PlanCable
from coypu_drafting.views.plan_layers import cut_pieces, piece_key

ROUTE: Final = "cable.route"
TAPE: Final = "cable.tape"
CABLE_PART: Final = "cable"
TAPE_PART: Final = "tape"
PRIORITY: Final = 35
MIN_LABEL_RUN_MM: Final = 20.0
LABEL_STEP_MM: Final = 5.0
SPACING_MM: Final = 0.8
MITRE_MAX: Final = 2.0
"""How far a corner's point may move outwards, in spacings."""


def system_layer(system: str) -> str:
    return f"cable.{system}" if system else ROUTE


def beside(cables: tuple[PlanCable, ...], scale_n: float) -> tuple[PlanCable, ...]:
    """The cables with the systems of each route moved apart, evenly about the route's own line."""
    held: dict[str, list[PlanCable]] = {}
    for cable in cables:
        held.setdefault(cable.route_id, []).append(cable)
    step = SPACING_MM * scale_n / 1000.0
    return tuple(
        _moved(cable, (index - (len(own) - 1) / 2.0) * step)
        for own in held.values()
        for index, cable in enumerate(own)
    )


def _moved(cable: PlanCable, across: float) -> PlanCable:
    """The cable's line `across` metres to its right, its corners mitred and its repeated points left out."""
    chainage, first = np.unique(cable.chainage, return_index=True)
    line = np.asarray(cable.line, dtype=np.float64)[first]
    steps = np.diff(line, axis=0)
    length = np.linalg.norm(steps, axis=1)
    if len(line) >= 2 and across != 0.0:
        ahead = steps / np.maximum(length, 1e-9)[:, None]
        right = np.stack([ahead[:, 1], -ahead[:, 0]], axis=1)
        before, after = np.vstack([right[:1], right]), np.vstack([right, right[-1:]])
        turn = np.maximum(1.0 + np.einsum("ij,ij->i", before, after), 2.0 / MITRE_MAX**2)
        line = line + across * (before + after) / turn[:, None]
    return replace(cable, line=line, chainage=chainage)


def cable_items(cable: PlanCable) -> list[Path]:
    """The line of one system in a route, in pieces."""
    layer = system_layer(cable.system)
    chainage, first = np.unique(cable.chainage, return_index=True)
    line = np.asarray(cable.line, dtype=np.float64)[first]
    return [
        Path(
            points=line[indices],
            closed=False,
            layer=layer,
            status=cable.status,
            stage=cable.stage,
            key=piece_key(layer, cable.lineage, cable.route_id, cell),
        )
        for cell, indices in cut_pieces(chainage)
    ]


def _longest_inside(points: np.ndarray, rect: tuple[float, float, float, float]) -> np.ndarray:
    """The longest run of consecutive paper points inside a frame."""
    x, y, w, h = rect
    inside = (points[:, 0] >= x) & (points[:, 0] <= x + w) & (points[:, 1] >= y) & (points[:, 1] <= y + h)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], inside.astype(np.int8), [0]])))
    runs = [points[a:b] for a, b in edges.reshape(-1, 2) if b - a >= 2]
    return max(runs, key=_length, default=np.zeros((0, 2)))


def _length(points: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum()) if len(points) >= 2 else 0.0


def cable_annotation(
    cables: tuple[PlanCable, ...], transform: ViewTransform, style: DrawingStyle, viewport_id: str
) -> Annotation:
    """The label of each line that runs far enough inside the viewport."""
    face = style.text_roles[LABEL_ROLE].face
    requests = []
    routes = [cable.route_id for cable in cables]
    for index, cable in enumerate(cables):
        share = (routes[:index].count(cable.route_id) + 1) / (routes.count(cable.route_id) + 1)
        run = _longest_inside(np.asarray(transform.to_paper(cable.line)), transform.frame.rect)
        length = _length(run)
        if length < MIN_LABEL_RUN_MM:
            continue
        values: dict[str, object] = {"name": cable.name}
        if cable.system:
            system = style_label(style.labels, f"cable.system.{cable.system}", {}, style.number_formats)
            values |= {"system": system, "count": cable.count}
        key = "label.cable_route" if cable.system else "label.cable_route_empty"
        middle = length * share
        steps = np.linalg.norm(np.diff(run, axis=0), axis=1)
        reach = np.concatenate([[0.0], np.cumsum(steps)])
        anchor = tuple(float(np.interp(middle, reach, run[:, k])) for k in range(2))
        requests.append(
            LabelRequest(
                key=f"cable:{viewport_id}:{cable.route_id}:{cable.system}",
                viewport_id=viewport_id,
                text=style_label(style.labels, key, values, style.number_formats),
                role=LABEL_ROLE,
                face=face,
                anchor=(anchor[0], anchor[1]),
                candidates=line_candidates(run, middle, "left", LABEL_GAP_MM, LABEL_STEP_MM),
                priority=PRIORITY,
            )
        )
    return Annotation(label_requests=tuple(requests))


def section_part(part: str, system: str, style: DrawingStyle) -> tuple[str, Fill | None]:
    """The layer of a part cut by a section, and the fill of a cable."""
    if part == TAPE_PART:
        return TAPE, None
    if part != CABLE_PART:
        return ROUTE, None
    layer = system_layer(system)
    known = style.has_layer(layer)
    return layer, Fill("solid", style.layer(layer).pen.colour) if known else None
