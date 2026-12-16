"""Object labels on a plan (T-216 B, contract B11): an object whose item's `drawing` member has a `label`
template is labelled at its position, with `point_candidates` and a leader (priority 50).

The template's fields are `{name}` (the object's name), `{item}` (its item's name) and the names of the
object's parameters. A number field takes a format spec as a style label does (`{height:.1f}`); without one
it is written without trailing zeros. `{{` and `}}` are literal braces. A field that is none of these gives
`drawing.object_label_field` and no label.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

from coypu_drafting.annotate.candidates import point_candidates
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE, Annotation, in_rect, symbol_radius
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import SPEC, NumberFormats, format_trimmed
from coypu_drafting.model import DrawingIssue
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import PlanObject

PRIORITY: Final = 50
TOKEN: Final = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")
OUTLINE_GAP_MM: Final = 1.0
"""The label's gap from an object drawn as a hull, which has no symbol to measure."""


class LabelFieldError(Exception):
    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


def _format(value: object, spec: str, formats: NumberFormats) -> str:
    if isinstance(value, str):
        return value
    number = float(value)  # type: ignore[arg-type]
    if not spec:
        return format_trimmed(number, formats)
    return format(number, spec).replace(".", formats.decimal_sign)


def object_text(template: str, values: Mapping[str, object], formats: NumberFormats) -> str:
    """The text of an object's label template over `values`. Raises `LabelFieldError`, naming the first
    unknown or malformed field."""
    parts: list[str] = []
    position = 0
    for match in TOKEN.finditer(template):
        parts.append(template[position : match.start()])
        token = match.group(0)
        if token == "{{":
            parts.append("{")
        elif token == "}}":
            parts.append("}")
        else:
            name, _, spec = (match.group(1) or "").partition(":")
            if name not in values or SPEC.fullmatch(spec) is None:
                raise LabelFieldError(name)
            if spec.endswith("d"):
                spec = spec[:-1] + ".0f"
            parts.append(_format(values[name], spec, formats))
        position = match.end()
    rest = template[position:]
    if "{" in rest or "}" in rest:
        raise LabelFieldError(rest)
    parts.append(rest)
    return "".join(parts)


def object_annotation(
    objects: tuple[PlanObject, ...], transform: ViewTransform, style: DrawingStyle, viewport_id: str
) -> Annotation:
    """The labels of a plan's objects (contract B11), ordered by object id."""
    rect = transform.frame.rect
    face = style.text_roles[LABEL_ROLE].face
    requests: list[LabelRequest] = []
    issues: list[DrawingIssue] = []
    for obj in sorted(objects, key=lambda item: item.id):
        template = obj.drawing.label
        if template is None:
            continue
        anchor = transform.to_paper(obj.position)
        if not in_rect(anchor, rect):
            continue
        values: dict[str, object] = {name: obj.parameters[name] for name in sorted(obj.parameters)}
        values["name"] = obj.name
        values["item"] = obj.item
        try:
            text = object_text(template, values, style.number_formats)
        except LabelFieldError as error:
            issues.append(
                DrawingIssue(
                    "drawing.object_label_field", {"object": obj.id, "field": error.field}, viewport_id
                )
            )
            continue
        if not text:
            continue
        symbol = obj.drawing.plan_symbol
        if symbol is not None and symbol in style.symbols:
            gap = symbol_radius(style, symbol) + LABEL_GAP_MM
        else:
            gap = OUTLINE_GAP_MM + LABEL_GAP_MM
        point = (float(anchor[0]), float(anchor[1]))
        requests.append(
            LabelRequest(
                key=f"object:{viewport_id}:{obj.id}",
                viewport_id=viewport_id,
                text=text,
                role=LABEL_ROLE,
                face=face,
                anchor=point,
                candidates=point_candidates(point, gap),
                priority=PRIORITY,
                leader=True,
            )
        )
    return Annotation(label_requests=tuple(requests), issues=tuple(issues))
