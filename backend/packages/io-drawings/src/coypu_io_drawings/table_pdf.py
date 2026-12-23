"""A table as a PDF (T-293): A4 landscape pages with wrapped cells, a repeated header row and page numbers.

The first page starts with the title, a notice when there is one, and a block of facts (a label and a value)
in two columns; the table follows, and runs over as many pages as it needs. A group row spans the table and is
never the last row of a page. A cell wraps at a space, and a word longer than its column breaks after a `.`,
`_`, `/` or `-`, else at any character. A row that is taller than a page is cut into parts.

The layout is made in full before anything is drawn (`layout`), so each page knows how many there are. Text is
measured with the bundled font's metrics (`fonts`), which the page embeds. With `time`, equal input gives
equal bytes.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from coypu_drafting.text import FaceMetrics, FontMetrics
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_drawings.pdf import (
    CREATOR,
    FONT_NAMES,
    PT_PER_MM,
    WRITE_LOCK,
    _pdf_date,
    _register_fonts,
    _reportlab_canvas,
)

PAGE_MM: Final = (297.0, 210.0)
MARGIN_MM: Final = 10.0
FOOTER_MM: Final = 8.0
BODY_PT: Final = 7.5
LINE_MM: Final = 3.3
TITLE_PT: Final = 14.0
PAD_MM: Final = 1.1
WIDTH_MM: Final = PAGE_MM[0] - 2 * MARGIN_MM
BREAK_AFTER: Final = "._/-"
REGULAR: Final = "regular"
BOLD: Final = "bold"
HEADER_FILL: Final = "#343a40"
GROUP_FILL: Final = "#dee2e6"
RULE: Final = "#adb5bd"
INK: Final = "#212529"
NOTICE: Final = "#b02a37"
TITLE_MM: Final = 10.0
NOTICE_MM: Final = 5.0
FACT_GAP_MM: Final = 1.1
_Lines = tuple[str, ...]


@dataclass(frozen=True)
class TableColumn:
    """A column: its label and its share of the page's width."""

    label: str
    share: float
    right: bool = False


@dataclass(frozen=True)
class TableRow:
    """A row of cells, or with `group` a heading over the rows after it. `fill` tints the first cell."""

    cells: tuple[str, ...] = ()
    group: str = ""
    fill: str = ""


@dataclass(frozen=True)
class TableDocument:
    """`page_label` is the footer's page text with `{page}` and `{pages}`; `footer` its left text."""

    title: str
    facts: tuple[tuple[str, str], ...]
    columns: tuple[TableColumn, ...]
    rows: tuple[TableRow, ...]
    page_label: str
    footer: str = ""
    notice: str = ""


@dataclass(frozen=True)
class _Block:
    """A laid-out row: the lines of each cell, and its height."""

    row: TableRow
    lines: tuple[tuple[str, ...], ...]
    height: float


@dataclass
class _Page:
    blocks: list[_Block] = field(default_factory=list)


def _width_mm(face: FaceMetrics, text: str, size_pt: float) -> float:
    units = sum(face.advances.get(ord(char), face.missing_advance) for char in text)
    return units * size_pt / face.units_per_em / PT_PER_MM


def _pieces(face: FaceMetrics, word: str, width: float, size_pt: float) -> list[str]:
    """A word that is wider than the column, in pieces that are not."""
    found: list[str] = []
    rest = word
    while rest and _width_mm(face, rest, size_pt) > width:
        fit = 1
        while fit < len(rest) and _width_mm(face, rest[: fit + 1], size_pt) <= width:
            fit += 1
        marks = [index + 1 for index in range(fit) if rest[index] in BREAK_AFTER]
        cut = marks[-1] if marks else fit
        found.append(rest[:cut])
        rest = rest[cut:]
    if rest:
        found.append(rest)
    return found


def wrap(face: FaceMetrics, text: str, width: float, size_pt: float = BODY_PT) -> tuple[str, ...]:
    """The lines of `text` in a column of `width` millimetres."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        joined = f"{line} {word}" if line else word
        if _width_mm(face, joined, size_pt) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        *whole, line = _pieces(face, word, width, size_pt)
        lines.extend(whole)
    if line:
        lines.append(line)
    return tuple(lines)


def _widths(columns: Sequence[TableColumn]) -> list[float]:
    total = sum(column.share for column in columns)
    return [WIDTH_MM * column.share / total for column in columns]


def _block(row: TableRow, widths: Sequence[float], face: FaceMetrics) -> _Block:
    if row.group:
        return _Block(row, ((row.group,),), LINE_MM + 2 * PAD_MM)
    lines = tuple(wrap(face, text, width - 2 * PAD_MM) for text, width in zip(row.cells, widths, strict=True))
    return _Block(row, lines, max(1, *(len(cell) for cell in lines)) * LINE_MM + 2 * PAD_MM)


def _parts(block: _Block, room: float) -> list[_Block]:
    """A block cut into parts no taller than a page's `room`."""
    if block.height <= room:
        return [block]
    count = max(1, int((room - 2 * PAD_MM) / LINE_MM))
    longest = max(len(cell) for cell in block.lines)
    return [
        _Block(
            block.row,
            tuple(cell[start : start + count] for cell in block.lines),
            min(count, longest - start) * LINE_MM + 2 * PAD_MM,
        )
        for start in range(0, longest, count)
    ]


def _facts(document: TableDocument, metrics: FontMetrics) -> list[tuple[float, list[tuple[str, _Lines]]]]:
    """The two columns of facts: where the values start beside the column's left edge, then each label with
    the lines of its value."""
    bold, regular = metrics.faces[BOLD], metrics.faces[REGULAR]
    half = (len(document.facts) + 1) // 2
    columns = []
    for facts in (document.facts[:half], document.facts[half:]):
        start = max((_width_mm(bold, name, BODY_PT) for name, _value in facts), default=0.0) + 3.0
        room = WIDTH_MM / 2 - start - 4.0
        columns.append((start, [(name, wrap(regular, value, room) or ("",)) for name, value in facts]))
    return columns


def _facts_height(document: TableDocument, metrics: FontMetrics) -> float:
    tallest = max(
        sum(FACT_GAP_MM + len(lines) * LINE_MM for _name, lines in facts)
        for _start, facts in _facts(document, metrics)
    )
    return TITLE_MM + (NOTICE_MM if document.notice else 0.0) + tallest + 3.0


def _header(document: TableDocument, widths: Sequence[float], face: FaceMetrics) -> _Block:
    return _block(TableRow(tuple(column.label for column in document.columns)), widths, face)


def layout(document: TableDocument, metrics: FontMetrics) -> list[_Page]:
    """The pages, each with its blocks."""
    widths = _widths(document.columns)
    header = _header(document, widths, metrics.faces[BOLD]).height
    whole = PAGE_MM[1] - 2 * MARGIN_MM - FOOTER_MM - header
    pages = [_Page()]
    room = whole - _facts_height(document, metrics)
    blocks = [
        part for row in document.rows for part in _parts(_block(row, widths, metrics.faces[REGULAR]), whole)
    ]
    for index, block in enumerate(blocks):
        after = blocks[index + 1].height if block.row.group and index + 1 < len(blocks) else 0.0
        if block.height + after > room and pages[-1].blocks:
            pages.append(_Page())
            room = whole
        pages[-1].blocks.append(block)
        room -= block.height
    return pages


class _Drawer:
    def __init__(self, canvas: Any, document: TableDocument, metrics: FontMetrics, pages: int) -> None:
        self.canvas, self.document, self.metrics, self.pages = canvas, document, metrics, pages
        self.widths = _widths(document.columns)

    def text(self, x: float, y: float, text: str, *, face: str = REGULAR, size: float = BODY_PT) -> None:
        self.canvas.setFont(FONT_NAMES[face], size)
        self.canvas.drawString(x * PT_PER_MM, y * PT_PER_MM, text)

    def colour(self, colour: str) -> None:
        from reportlab.lib.colors import HexColor

        self.canvas.setFillColor(HexColor(colour))

    def box(self, x: float, top: float, width: float, height: float, colour: str) -> None:
        self.colour(colour)
        y = (top - height) * PT_PER_MM
        self.canvas.rect(x * PT_PER_MM, y, width * PT_PER_MM, height * PT_PER_MM, stroke=0, fill=1)

    def rule(self, y: float) -> None:
        from reportlab.lib.colors import HexColor

        self.canvas.setStrokeColor(HexColor(RULE))
        self.canvas.setLineWidth(0.4)
        left, right = MARGIN_MM * PT_PER_MM, (PAGE_MM[0] - MARGIN_MM) * PT_PER_MM
        self.canvas.line(left, y * PT_PER_MM, right, y * PT_PER_MM)

    def cells(self, block: _Block, top: float, face: str, colour: str) -> None:
        x = MARGIN_MM
        self.colour(colour)
        for column, width, lines in zip(self.document.columns, self.widths, block.lines, strict=True):
            for index, line in enumerate(lines):
                left = x + PAD_MM
                if column.right:
                    left = x + width - PAD_MM - _width_mm(self.metrics.faces[face], line, BODY_PT)
                self.text(left, top - PAD_MM - (index + 0.78) * LINE_MM, line, face=face)
            x += width

    def head(self) -> float:
        """The title, the notice and the facts of the first page; the height left under them."""
        document = self.document
        top = PAGE_MM[1] - MARGIN_MM
        self.colour(INK)
        self.text(MARGIN_MM, top - 5.5, document.title, face=BOLD, size=TITLE_PT)
        y = top - TITLE_MM
        if document.notice:
            self.colour(NOTICE)
            self.text(MARGIN_MM, y, document.notice, face=BOLD, size=8.5)
            y -= NOTICE_MM
        self.colour(INK)
        for column, (start, facts) in enumerate(_facts(document, self.metrics)):
            x, line_y = MARGIN_MM + column * WIDTH_MM / 2, y
            for name, lines in facts:
                line_y -= FACT_GAP_MM
                self.text(x, line_y - 0.78 * LINE_MM, name, face=BOLD)
                for line in lines:
                    self.text(x + start, line_y - 0.78 * LINE_MM, line)
                    line_y -= LINE_MM
        return top - _facts_height(document, self.metrics)

    def page(self, page: _Page, number: int) -> None:
        top = self.head() if number == 1 else PAGE_MM[1] - MARGIN_MM
        header = _header(self.document, self.widths, self.metrics.faces[BOLD])
        self.box(MARGIN_MM, top, WIDTH_MM, header.height, HEADER_FILL)
        self.cells(header, top, BOLD, "#ffffff")
        top -= header.height
        for block in page.blocks:
            if block.row.group:
                self.box(MARGIN_MM, top, WIDTH_MM, block.height, GROUP_FILL)
                self.colour(INK)
                self.text(MARGIN_MM + PAD_MM, top - PAD_MM - 0.78 * LINE_MM, block.row.group, face=BOLD)
            else:
                if block.row.fill:
                    self.box(MARGIN_MM, top, self.widths[0], block.height, block.row.fill)
                self.cells(block, top, REGULAR, INK)
            top -= block.height
            self.rule(top)
        self.colour(INK)
        shown = self.document.page_label.format(page=number, pages=self.pages)
        width = _width_mm(self.metrics.faces[REGULAR], shown, BODY_PT)
        self.text(MARGIN_MM, MARGIN_MM, self.document.footer)
        self.text(PAGE_MM[0] - MARGIN_MM - width, MARGIN_MM, shown)


def table_pdf(
    document: TableDocument,
    *,
    time: datetime | None = None,
    compress: bool = True,
    checkpoint: Callable[[], None] = lambda: None,
) -> tuple[bytes, int]:
    """The file's bytes and its page count. `checkpoint` is called before each page, so a cancel stops the
    writer there. Raises `DrawingWriterUnavailable` when reportlab is not installed."""
    canvas_module = _reportlab_canvas()
    metrics = load_font_metrics()
    pages = layout(document, metrics)
    with WRITE_LOCK:
        _register_fonts()
        buffer = io.BytesIO()
        canvas = canvas_module.Canvas(
            buffer,
            pagesize=(PAGE_MM[0] * PT_PER_MM, PAGE_MM[1] * PT_PER_MM),
            pageCompression=1 if compress else 0,
            invariant=time is not None,
            initialFontName=FONT_NAMES[REGULAR],
        )
        canvas.setCreator(CREATOR)
        canvas.setTitle(document.title)
        canvas.setSubject(document.footer)
        if time is not None:
            stamp = _pdf_date(time)
            canvas.setDateFormatter(lambda *_: stamp)
        drawer = _Drawer(canvas, document, metrics, len(pages))
        for number, page in enumerate(pages, start=1):
            checkpoint()
            drawer.page(page, number)
            canvas.showPage()
        canvas.save()
    return buffer.getvalue(), len(pages)
