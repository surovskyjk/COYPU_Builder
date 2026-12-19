"""The detail view (ADR 0023 §4; T-218 B, contract B7): registered for the kind `detail`.

A detail is a plan or a cross-section at a larger scale, composed by the plan or the cross-section composer at
its own scale:

- **base `plan`**: the target is a `WorldBox`; the frame is the plan's (`plan_frame`: the box centred,
  `north_up` or an angle). Its pieces are the plan's, keyed as the plan keys them, and no tolerance depends on
  the scale (T-216 A contract 3), so a piece the parent shows has the same key and the same points here, and
  the DXF writes it once. A layer whose `max_n` hides it on the parent (bearers, rails) appears at the
  detail's scale;
- **base `cross_section`**: the target is a `Stations` with one station (a second one is left out, with
  `drawing.detail_target`); the frame is the cross-section's.

The title `label.detail_title` (`{label}`, `{scale}` the N of 1:N) sits above the frame, keyed
`detail_title:<viewport id>`.

**Options** (`viewport.options`): `base` (`plan` or `cross_section`; by default `plan` for a box target and
`cross_section` for stations), `label` (such as "A"; the viewport id by default) and `parent`, the viewport
the detail is called out on: `{sheet_id, viewport_id}`, or on the wire the text `<sheet id>/<viewport id>`. A
detail with a parent is listed in its set's layout (`SetLayout.details`), so the parent recomposes when its
details change, and the parent draws its callout (`views/callouts.py`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_drafting.formats import style_label
from coypu_drafting.model import (
    DrawingIssue,
    Stations,
    Text,
    Viewport,
    ViewportFrame,
    WorldBox,
)
from coypu_drafting.view import (
    ComposeContext,
    DetailInfo,
    DrawingView,
    ViewContent,
    register_frame,
    register_view,
)
from coypu_drafting.views.cross_section import CrossSectionComposer, section_frame
from coypu_drafting.views.plan import PlanComposer, plan_frame

KIND: Final = "detail"
PLAN: Final = "plan"
SECTION: Final = "cross_section"
BASES: Final = (PLAN, SECTION)
TITLE_GAP_MM: Final = 1.5
TITLE_ROLE: Final = "field"
TITLE_LAYER: Final = "annotation"
PARENT_SEPARATOR: Final = "/"


@dataclass(frozen=True)
class DetailOptions:
    """A detail's options as read: its base, its label and its parent (sheet id, viewport id) or None."""

    base: str
    label: str
    parent: tuple[str, str] | None


def parent_of(value: Any) -> tuple[str, str] | None:
    """The parent option: a mapping `{sheet_id, viewport_id}` or the text `<sheet id>/<viewport id>`; None for
    anything else."""
    if isinstance(value, Mapping):
        sheet, viewport = value.get("sheet_id"), value.get("viewport_id")
        if isinstance(sheet, str) and isinstance(viewport, str) and sheet and viewport:
            return sheet, viewport
        return None
    if isinstance(value, str):
        sheet, separator, viewport = value.strip().rpartition(PARENT_SEPARATOR)
        if separator and sheet and viewport:
            return sheet, viewport
    return None


def detail_options(viewport: Viewport) -> DetailOptions:
    """The base (by the target when the option is absent), the label and the parent of a detail."""
    options: Mapping[str, Any] = viewport.options
    raw = options.get("base")
    if raw in (None, ""):
        base = SECTION if isinstance(viewport.target, Stations) else PLAN
    else:
        base = str(raw)
    label = options.get("label")
    text = viewport.id if label in (None, "") else str(label)
    return DetailOptions(base=base, label=text, parent=parent_of(options.get("parent")))


def detail_info(sheet_id: str, sheet_number: int, viewport: Viewport) -> DetailInfo | None:
    """A detail viewport of a set as its parent reads it; None for another kind or a detail with no parent."""
    if viewport.kind != KIND:
        return None
    options = detail_options(viewport)
    if options.parent is None:
        return None
    return DetailInfo(
        parent_sheet_id=options.parent[0],
        parent_viewport_id=options.parent[1],
        sheet_id=sheet_id,
        sheet_number=sheet_number,
        viewport_id=viewport.id,
        label=options.label,
        base=options.base,
        target=viewport.target,
        scale_n=viewport.scale_n,
    )


def detail_frame(view: DrawingView, viewport: Viewport) -> tuple[ViewportFrame, tuple[DrawingIssue, ...]]:
    """The frame of a detail: the cross-section's for a section base, else the plan's."""
    if detail_options(viewport).base == SECTION:
        return section_frame(view, viewport)
    return plan_frame(view, viewport)


def _section_target(viewport: Viewport, issues: list[DrawingIssue]) -> Viewport | None:
    target = viewport.target
    if not isinstance(target, Stations) or not target.stations:
        issues.append(DrawingIssue("drawing.detail_target", {"base": SECTION}, viewport.id))
        return None
    if len(target.stations) > 1:
        issues.append(DrawingIssue("drawing.detail_target", {"base": SECTION}, viewport.id))
        return replace(viewport, target=Stations(target.alignment_id, (target.stations[0],)))
    return viewport


class DetailComposer:
    """The composer of a detail viewport (contract B7): the plan's or the cross-section's, and a title."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        options = detail_options(viewport)
        issues: list[DrawingIssue] = []
        content = ViewContent()
        if options.base == SECTION:
            chosen = _section_target(viewport, issues)
            if chosen is not None:
                content = CrossSectionComposer().compose(view, chosen, ctx)
        else:
            if options.base != PLAN:
                issues.append(
                    DrawingIssue("drawing.detail_base_unknown", {"base": options.base}, viewport.id)
                )
            if isinstance(viewport.target, WorldBox):
                content = PlanComposer().compose(view, viewport, ctx)
            else:
                issues.append(DrawingIssue("drawing.detail_target", {"base": PLAN}, viewport.id))
        title = _title(viewport, options, ctx)
        return ViewContent(
            model_items=content.model_items,
            model_bounds=content.model_bounds,
            paper_items=(*content.paper_items, title),
            label_requests=content.label_requests,
            protected=content.protected,
            issues=(*content.issues, *issues),
            obstacles=content.obstacles,
            unplaced=content.unplaced,
        )


def _title(viewport: Viewport, options: DetailOptions, ctx: ComposeContext) -> Text:
    style = ctx.style
    role = style.text_roles[TITLE_ROLE if TITLE_ROLE in style.text_roles else sorted(style.text_roles)[0]]
    text = style_label(
        style.labels,
        "label.detail_title",
        {"label": options.label, "scale": viewport.scale_n},
        style.number_formats,
    )
    x, y, width, height = viewport.rect
    return Text(
        text=text,
        anchor=(x + width / 2.0, y + height + TITLE_GAP_MM),
        height_mm=role.height_mm,
        rotation_rad=0.0,
        justify="bc",
        role=role.name,
        face=role.face,
        layer=TITLE_LAYER,
        key=f"detail_title:{viewport.id}",
    )


register_frame(KIND, detail_frame)
register_view(KIND, DetailComposer())
