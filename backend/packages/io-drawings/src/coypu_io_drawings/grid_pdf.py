"""Tables of short cells as a PDF (T-311): A4 landscape pages for a timetable, which has many narrow columns.

A table is a title, its columns' widths in millimetres and its rows, the first `header` of them repeated on
every page it runs over. Tables follow each other down a page. One that fits on a page is not cut, and a
longer one starts a new page rather than leave less than `LEAST_ROWS` rows on this one. A cell never wraps: a
text wider than its column ends with an ellipsis. Text is measured and drawn with the bundled font, and equal
input gives equal bytes, as in `table_pdf`.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass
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
from coypu_io_drawings.table_pdf import (
    BOLD,
    FOOTER_MM,
    HEADER_FILL,
    INK,
    MARGIN_MM,
    PAGE_MM,
    REGULAR,
    RULE,
    _width_mm,
)

WIDTH_MM: Final = PAGE_MM[0] - 2 * MARGIN_MM
CELL_PT: Final = 7.5
TITLE_PT: Final = 11.0
PAGE_TITLE_PT: Final = 14.0
ROW_MM: Final = 4.2
TITLE_MM: Final = 7.0
PAGE_TITLE_MM: Final = 9.0
GAP_MM: Final = 6.0
PAD_MM: Final = 0.9
LEAST_ROWS: Final = 4
MARKED_FILL: Final = "#eef1f4"
ELLIPSIS: Final = "…"


@dataclass(frozen=True)
class GridTable:
    """`widths` are millimetres; the columns from `right_from` on end at the right. A row in `marked`, counted
    from the first one below the header, has a tint and bold text."""

    title: str
    widths: tuple[float, ...]
    rows: tuple[tuple[str, ...], ...]
    header: int = 1
    right_from: int = 1
    marked: frozenset[int] = frozenset()


@dataclass(frozen=True)
class GridDocument:
    """`page_label` is the footer's page text with `{page}` and `{pages}`."""

    title: str
    tables: tuple[GridTable, ...]
    page_label: str
    footer: str = ""


@dataclass(frozen=True)
class _Piece:
    """The rows `start` to `stop` of a table's body, below its header, on one page."""

    table: GridTable
    top: float
    start: int
    stop: int


def layout(document: GridDocument) -> list[list[_Piece]]:
    """The pages, each with its pieces of tables; at least one page."""
    bottom = MARGIN_MM + FOOTER_MM
    whole = PAGE_MM[1] - MARGIN_MM - bottom
    pages: list[list[_Piece]] = [[]]
    top = PAGE_MM[1] - MARGIN_MM - PAGE_TITLE_MM
    for table in document.tables:
        body = len(table.rows) - table.header
        at = 0
        while True:
            head = TITLE_MM + table.header * ROW_MM
            fit = max(0, int((top - bottom - head) / ROW_MM + 1e-6))
            if pages[-1] and fit < (body if head + body * ROW_MM <= whole else LEAST_ROWS):
                pages.append([])
                top = PAGE_MM[1] - MARGIN_MM
                continue
            stop = min(body, at + max(fit, 1))
            pages[-1].append(_Piece(table, top, at, stop))
            top -= head + (stop - at) * ROW_MM + GAP_MM
            at = stop
            if at >= body:
                break
            pages.append([])
            top = PAGE_MM[1] - MARGIN_MM
    return pages


def fitted(face: FaceMetrics, text: str, width: float, size: float = CELL_PT) -> str:
    """`text`, or as much of it as `width` millimetres hold with an ellipsis."""
    if _width_mm(face, text, size) <= width:
        return text
    while text and _width_mm(face, text + ELLIPSIS, size) > width:
        text = text[:-1]
    return text.rstrip() + ELLIPSIS


class _Drawer:
    def __init__(self, canvas: Any, metrics: FontMetrics) -> None:
        self.canvas, self.metrics = canvas, metrics

    def colour(self, colour: str) -> None:
        from reportlab.lib.colors import HexColor

        self.canvas.setFillColor(HexColor(colour))

    def box(self, top: float, width: float, height: float, colour: str) -> None:
        self.colour(colour)
        place = (MARGIN_MM * PT_PER_MM, (top - height) * PT_PER_MM)
        self.canvas.rect(*place, width * PT_PER_MM, height * PT_PER_MM, stroke=0, fill=1)

    def text(self, x: float, y: float, text: str, face: str, size: float) -> None:
        self.canvas.setFont(FONT_NAMES[face], size)
        self.canvas.drawString(x * PT_PER_MM, y * PT_PER_MM, text)

    def row(self, table: GridTable, cells: tuple[str, ...], top: float, face: str) -> None:
        x = MARGIN_MM
        metrics = self.metrics.faces[face]
        for column, (width, cell) in enumerate(zip(table.widths, cells, strict=True)):
            if cell:
                text = fitted(metrics, cell, width - 2 * PAD_MM)
                left = x + PAD_MM
                if column >= table.right_from:
                    left = x + width - PAD_MM - _width_mm(metrics, text, CELL_PT)
                self.text(left, top - 0.72 * ROW_MM, text, face, CELL_PT)
            x += width

    def piece(self, piece: _Piece) -> None:
        from reportlab.lib.colors import HexColor

        table, top = piece.table, piece.top
        width = sum(table.widths)
        self.colour(INK)
        title = fitted(self.metrics.faces[BOLD], table.title, WIDTH_MM, TITLE_PT)
        self.text(MARGIN_MM, top - 5.0, title, BOLD, TITLE_PT)
        top -= TITLE_MM
        self.box(top, width, table.header * ROW_MM, HEADER_FILL)
        self.colour("#ffffff")
        for cells in table.rows[: table.header]:
            self.row(table, cells, top, BOLD)
            top -= ROW_MM
        self.canvas.setStrokeColor(HexColor(RULE))
        self.canvas.setLineWidth(0.3)
        for index in range(piece.start, piece.stop):
            marked = index in table.marked
            if marked:
                self.box(top, width, ROW_MM, MARKED_FILL)
            self.colour(INK)
            self.row(table, table.rows[table.header + index], top, BOLD if marked else REGULAR)
            top -= ROW_MM
            y = top * PT_PER_MM
            self.canvas.line(MARGIN_MM * PT_PER_MM, y, (MARGIN_MM + width) * PT_PER_MM, y)

    def page(self, document: GridDocument, pieces: list[_Piece], number: int, pages: int) -> None:
        self.colour(INK)
        regular = self.metrics.faces[REGULAR]
        if number == 1:
            title = fitted(self.metrics.faces[BOLD], document.title, WIDTH_MM, PAGE_TITLE_PT)
            self.text(MARGIN_MM, PAGE_MM[1] - MARGIN_MM - 5.5, title, BOLD, PAGE_TITLE_PT)
        for piece in pieces:
            self.piece(piece)
        self.colour(INK)
        shown = document.page_label.format(page=number, pages=pages)
        self.text(MARGIN_MM, MARGIN_MM, fitted(regular, document.footer, WIDTH_MM - 40.0), REGULAR, CELL_PT)
        place = PAGE_MM[0] - MARGIN_MM - _width_mm(regular, shown, CELL_PT)
        self.text(place, MARGIN_MM, shown, REGULAR, CELL_PT)


def grid_pdf(
    document: GridDocument,
    *,
    time: datetime,
    compress: bool = True,
    checkpoint: Callable[[], None] = lambda: None,
) -> tuple[bytes, int]:
    """The file's bytes and its page count. Raises `DrawingWriterUnavailable` when reportlab is not
    installed."""
    canvas_module = _reportlab_canvas()
    metrics = load_font_metrics()
    pages = layout(document)
    with WRITE_LOCK:
        _register_fonts()
        buffer = io.BytesIO()
        canvas = canvas_module.Canvas(
            buffer,
            pagesize=(PAGE_MM[0] * PT_PER_MM, PAGE_MM[1] * PT_PER_MM),
            pageCompression=1 if compress else 0,
            invariant=True,
            initialFontName=FONT_NAMES[REGULAR],
        )
        canvas.setCreator(CREATOR)
        canvas.setTitle(document.title)
        canvas.setSubject(document.footer)
        stamp = _pdf_date(time)
        canvas.setDateFormatter(lambda *_: stamp)
        drawer = _Drawer(canvas, metrics)
        for number, pieces in enumerate(pages, start=1):
            checkpoint()
            drawer.page(document, pieces, number, len(pages))
            canvas.showPage()
        canvas.save()
    return buffer.getvalue(), len(pages)
