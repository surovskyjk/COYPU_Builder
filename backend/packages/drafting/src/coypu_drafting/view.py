"""The view registry and the records a view composer reads and returns (ADR 0023 §4; contract A10).

A view kind is served by one `ViewComposer`, registered by `register_view(kind, composer)`. A composer
reads the `DrawingView` (the document, seen through the server's session) and returns a `ViewContent`. The
composer of the sheet calls each one with a `ComposeContext`. A sheet annotator
(`register_sheet_annotator`) runs after the label placement, and draws what spans the sheet (a north arrow,
a scale bar).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

import numpy as np

from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.model import (
    Angle,
    Box,
    DrawingIssue,
    Image,
    Path,
    Sheet,
    Symbol,
    Text,
    Viewport,
    ViewportFrame,
    WorldBox,
)
from coypu_drafting.transform import ViewTransform
from coypu_kernel.cancel import CancelToken

if TYPE_CHECKING:
    from coypu_drafting.definitions import DrawingStyle, SheetTemplate
    from coypu_drafting.text import FontMetrics

PaperItem = Path | Text | Symbol | Image


@dataclass(frozen=True)
class ViewportInfo:
    """A viewport of a sheet in a set layout: its kind, its alignment and its station range."""

    id: str
    kind: str
    alignment_id: str | None
    range: tuple[float, float] | None


@dataclass(frozen=True)
class SheetInfo:
    """A sheet of a set layout: its id, its number, its title, its index (from 1) and its viewports."""

    id: str
    number: int
    title: str
    index: int
    viewports: tuple[ViewportInfo, ...]


@dataclass(frozen=True)
class SetLayout:
    """A sheet set as the composer reads it: its id, its name, its user fields and its sheets in order."""

    sheet_set_id: str
    name: str
    fields: Mapping[str, str]
    sheets: tuple[SheetInfo, ...]


class DrawingView(Protocol):
    """What a composition reads from the document. Each view task adds the members it reads."""

    def project_fields(self) -> Mapping[str, str]: ...

    def variant_fields(self, variant_id: str) -> Mapping[str, str]: ...

    def set_layout(self, sheet_set_id: str) -> SetLayout: ...

    def chainage_breaks(self, alignment_id: str) -> tuple[float, ...]: ...


@dataclass(frozen=True, eq=False)
class ViewContent:
    """What a view composer returns: its model items (paths and images, in model metres), their bounds, its
    paper items, its label requests, the protected segments (labels may not cross them, each a 2 by 2
    array) and its issues."""

    model_items: tuple[Path | Image, ...] = ()
    model_bounds: Box | None = None
    paper_items: tuple[PaperItem, ...] = ()
    label_requests: tuple[LabelRequest, ...] = ()
    protected: tuple[np.ndarray, ...] = ()
    issues: tuple[DrawingIssue, ...] = ()


@dataclass(frozen=True, eq=False)
class ComposeContext:
    """What a view composer may read: the transform of its viewport, the sheet, its template and style, the
    font metrics, the cancel token, the viewports composed before it, the set layout and the field values."""

    transform: ViewTransform
    sheet: Sheet
    template: SheetTemplate
    style: DrawingStyle
    metrics: FontMetrics
    cancel: CancelToken | None
    earlier: tuple[tuple[str, ViewContent], ...]
    layout: SetLayout
    values: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, eq=False)
class SheetContext:
    """What a sheet annotator reads: the sheet, its template and style, the viewport frames and their
    contents."""

    view: DrawingView
    sheet: Sheet
    template: SheetTemplate
    style: DrawingStyle
    metrics: FontMetrics
    frames: tuple[ViewportFrame, ...]
    contents: tuple[tuple[str, ViewContent], ...]
    layout: SetLayout


class ViewComposer(Protocol):
    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent: ...


SheetAnnotator = Callable[[SheetContext], tuple[Sequence[PaperItem], Sequence[DrawingIssue]]]

_VIEWS: dict[str, ViewComposer] = {}
_ANNOTATORS: list[SheetAnnotator] = []


def register_view(kind: str, composer: ViewComposer) -> None:
    """Register the composer of a view kind. A later registration replaces an earlier one."""
    _VIEWS[kind] = composer


def unregister_view(kind: str) -> None:
    _VIEWS.pop(kind, None)


def view_composer(kind: str) -> ViewComposer | None:
    return _VIEWS.get(kind)


def registered_kinds() -> tuple[str, ...]:
    return tuple(sorted(_VIEWS))


def register_sheet_annotator(annotator: SheetAnnotator) -> None:
    _ANNOTATORS.append(annotator)


def unregister_sheet_annotator(annotator: SheetAnnotator) -> None:
    _ANNOTATORS.remove(annotator)


def sheet_annotators() -> tuple[SheetAnnotator, ...]:
    return tuple(_ANNOTATORS)


def viewport_placement(viewport: Viewport) -> tuple[tuple[float, float], float]:
    """The model origin and the rotation of a viewport's transform. A world box is centred in its frame; an
    angle orientation turns the model."""
    origin = (0.0, 0.0)
    if isinstance(viewport.target, WorldBox):
        target = viewport.target
        origin = ((target.e0 + target.e1) / 2.0, (target.n0 + target.n1) / 2.0)
    rotation = 0.0
    if isinstance(viewport.orientation, Angle):
        rotation = math.radians(viewport.orientation.degrees)
    return origin, rotation
