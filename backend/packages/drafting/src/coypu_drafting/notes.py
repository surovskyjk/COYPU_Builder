"""The notes view (T-258, contract 1), registered for the kind `notes`.

A notes viewport holds free text in its option `text` (UTF-8, at most `MAX_NOTE_CHARS` characters; a longer
text is cut with `drawing.notes_too_long`). Paragraphs are split on blank lines. A line that starts `- ` or a
number and a full stop (`1. `) begins a list item, drawn with its marker and a hanging indent; the other lines
of a paragraph run on. Every line is wrapped to the viewport's width, less `PAD_MM` on each side, at word
breaks (a word wider than the line is broken), in the style's `note` text role on the `notes` layer. Lines
are `LINE_FACTOR` times the text height apart, with half a line between paragraphs. The lines that do not
fit above the viewport's bottom are left out and counted in `drawing.notes_overflow`, never clipped silently.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import DrawingIssue, Text, Viewport
from coypu_drafting.text import FontMetrics, text_width
from coypu_drafting.view import ComposeContext, DrawingView, ViewContent, register_view

MAX_NOTE_CHARS: Final = 4000
PAD_MM: Final = 2.0
LINE_FACTOR: Final = 1.6
PARAGRAPH_GAP: Final = 0.5
"""The space between paragraphs, in lines."""
INDENT_GAP_MM: Final = 1.5
"""The space between a list item's marker and its text."""
ROLE: Final = "note"
FALLBACK_ROLE: Final = "field"
LAYER: Final = "notes"
FALLBACK_LAYER: Final = "annotation"
EPSILON: Final = 1e-9
_ITEM: Final = re.compile(r"^(- |\d{1,3}\. )(.*)$")


@dataclass(frozen=True)
class Block:
    """A paragraph or a list item: its marker (empty for a paragraph) and its text."""

    marker: str
    text: str


def blocks(text: str) -> tuple[tuple[Block, ...], ...]:
    """The paragraphs of a note, each its blocks: a paragraph's run-on text, or its list items."""
    paragraphs: list[tuple[Block, ...]] = []
    current: list[Block] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            if current:
                paragraphs.append(tuple(current))
                current = []
            continue
        item = _ITEM.match(line)
        if item is not None:
            current.append(Block(item.group(1).strip(), item.group(2).strip()))
        elif current:
            last = current[-1]
            current[-1] = Block(last.marker, f"{last.text} {line}" if last.text else line)
        else:
            current.append(Block("", line))
    if current:
        paragraphs.append(tuple(current))
    return tuple(paragraphs)


def wrap(text: str, width_mm: float, height_mm: float, face: str, metrics: FontMetrics) -> tuple[str, ...]:
    """`text` in lines no wider than `width_mm`, broken at spaces; a word wider than a line is broken."""

    def fits(candidate: str) -> bool:
        return text_width(metrics, candidate, height_mm, face) <= width_mm + EPSILON

    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if fits(candidate):
            line = candidate
            continue
        if line:
            lines.append(line)
            line = ""
        while word and not fits(word):
            cut = max(1, next((n for n in range(len(word) - 1, 0, -1) if fits(word[:n])), 1))
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    if line:
        lines.append(line)
    return tuple(lines)


def _role(style: DrawingStyle) -> str:
    return ROLE if ROLE in style.text_roles else FALLBACK_ROLE


def _layer(style: DrawingStyle) -> str:
    return LAYER if style.has_layer(LAYER) else FALLBACK_LAYER


def note_items(
    text: str,
    rect: tuple[float, float, float, float],
    style: DrawingStyle,
    metrics: FontMetrics,
    viewport_id: str | None = None,
) -> tuple[tuple[Text, ...], tuple[DrawingIssue, ...]]:
    """The texts of a note in `rect`, and its issues (`drawing.notes_too_long`, `drawing.notes_overflow`)."""
    issues: list[DrawingIssue] = []
    if len(text) > MAX_NOTE_CHARS:
        issues.append(
            DrawingIssue("drawing.notes_too_long", {"chars": len(text), "limit": MAX_NOTE_CHARS}, viewport_id)
        )
        text = text[:MAX_NOTE_CHARS]
    spec = style.text_roles[_role(style)]
    height = spec.height_mm
    face = spec.face
    layer = _layer(style)
    x, y, width, rect_height = rect
    left = x + PAD_MM
    right = x + width - PAD_MM
    pitch = LINE_FACTOR * height
    baseline = y + rect_height - PAD_MM - height
    bottom = y + PAD_MM
    items: list[Text] = []
    cut = 0
    for number, paragraph in enumerate(blocks(text)):
        if number > 0:
            baseline -= PARAGRAPH_GAP * pitch
        for block in paragraph:
            indent = 0.0
            if block.marker:
                indent = text_width(metrics, block.marker, height, face) + INDENT_GAP_MM
            lines = wrap(block.text, right - left - indent, height, face, metrics) or ("",)
            for index, line in enumerate(lines):
                if baseline < bottom - EPSILON:
                    cut += 1
                    baseline -= pitch
                    continue
                if index == 0 and block.marker:
                    items.append(_text(block.marker, (left, baseline), height, spec.name, face, layer))
                if line:
                    items.append(_text(line, (left + indent, baseline), height, spec.name, face, layer))
                baseline -= pitch
    if cut:
        issues.append(DrawingIssue("drawing.notes_overflow", {"lines": cut}, viewport_id))
    return tuple(items), tuple(issues)


def _text(text: str, at: tuple[float, float], height: float, role: str, face: str, layer: str) -> Text:
    return Text(
        text=text,
        anchor=at,
        height_mm=height,
        rotation_rad=0.0,
        justify="bl",
        role=role,
        face=face,
        layer=layer,
    )


class NotesComposer:
    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        text = viewport.options.get("text", "")
        items, issues = note_items(
            str(text) if text is not None else "", viewport.rect, ctx.style, ctx.metrics, viewport.id
        )
        return ViewContent(paper_items=items, issues=issues)


register_view("notes", NotesComposer())
