"""The PDF writer (ADR 0023 §9 and §10; T-219 B, contract 7).

One file, one page per sheet at its paper size. The page is drawn under a scale of 72/25.4 points per
millimetre, so the user space is paper millimetres from the bottom-left corner. Each viewport's model items
are clipped to its frame (saved and restored per viewport). Both faces of the bundled font are embedded as
subsets, with a text operator per composed text. reportlab is imported inside the function: without the `pdf`
extra the writer raises `DrawingWriterUnavailable` and the other writers still work.

Layers (T-258): every style layer the file draws is an optional content group, named by the layer's legend
label, and each run of one layer's primitives is marked with it (`/OC … BDC … EMC`). A layer whose `plot`
is false is on in a viewer and off in print (its group's print usage, applied by the print event).
reportlab has no optional content, so the groups, the catalog's `/OCProperties` and each page's
`/Properties` are written through its document objects. The document's title is the first sheet's code and
title, and its subject lists every sheet's.

With `time`, reportlab's invariant mode is on and the dates are `time`, so equal input gives equal bytes."""

from __future__ import annotations

import io
import math
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from coypu_drafting import model
from coypu_drafting.text import FontMetrics
from coypu_io_drawings._files import write_all
from coypu_io_drawings._paper import (
    CHECK_EVERY,
    CircleOp,
    ClipOp,
    HatchOp,
    ImageOp,
    PathOp,
    SheetScene,
    TextOp,
    build_scene,
    symbol_library,
)
from coypu_io_drawings.fonts import FACE_FILES, font_bytes
from coypu_io_drawings.report import WriteReport, unavailable
from coypu_kernel.cancel import CancelToken

PT_PER_MM: Final = 72.0 / 25.4
FONT_NAMES: Final = {"regular": "COYPU-NotoSans-Regular", "bold": "COYPU-NotoSans-Bold"}
CAP_STYLES: Final = {"butt": 0, "round": 1, "square": 2}
JOIN_STYLES: Final = {"miter": 0, "round": 1, "bevel": 2}
EVEN_ODD: Final = 0
"""reportlab's `FILL_EVEN_ODD`: a ring inside another is a hole."""
CREATOR: Final = "COYPU Builder"
WRITE_LOCK: Final = threading.Lock()


def write_pdf(
    composed_sheets: Sequence[model.ComposedSheet],
    path: Path,
    *,
    metrics: FontMetrics,
    time: datetime | None = None,
    compress: bool = True,
    cancel: CancelToken | None = None,
) -> WriteReport:
    """Writes the sheets to `path`, one page each (contract 7). `time` fixes the dates and the invariant mode,
    so equal input and `time` give equal bytes. The write raises `Cancelled` with no file left behind when the
    token is cancelled, and `DrawingWriterUnavailable` when reportlab is not installed."""
    canvas_module = _reportlab_canvas()
    sheets = tuple(composed_sheets)
    token = cancel if cancel is not None else CancelToken()
    target = Path(path)
    with WRITE_LOCK:
        _register_fonts()
        buffer = io.BytesIO()
        first = _page_size(sheets[0]) if sheets else (1.0, 1.0)
        canvas = canvas_module.Canvas(
            buffer,
            pagesize=first,
            pageCompression=1 if compress else 0,
            invariant=time is not None,
            initialFontName=FONT_NAMES["regular"],
        )
        canvas.setCreator(CREATOR)
        canvas.setTitle(_title(sheets))
        canvas.setSubject(_subject(sheets))
        if time is not None:
            stamp = _pdf_date(time)
            canvas.setDateFormatter(lambda *_: stamp)
        groups = _Groups(canvas)
        writer = _Writer(canvas, metrics, token, groups)
        for index, sheet in enumerate(sheets):
            token.check()
            if index > 0:
                canvas.setPageSize(_page_size(sheet))
            scene = build_scene(sheet, metrics, symbol_library(sheet), token)
            groups.note_layers(sheet.layers)
            writer.page(scene)
            canvas.showPage()
            groups.page_done()
        token.check()
        groups.finish()
        canvas.save()
        payload = buffer.getvalue()
    token.check()
    files = write_all([(target, payload)], token)
    return WriteReport(files=files, sheets=len(sheets), entities=writer.entities)


def _reportlab_canvas() -> Any:
    """reportlab's canvas module, imported here and nowhere else (ADR 0012: an optional dependency)."""
    try:
        from reportlab.pdfgen import canvas
    except ImportError as error:
        raise unavailable("drawing.pdf_unavailable") from error
    return canvas


def _register_fonts() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for face in FACE_FILES:
        pdfmetrics.registerFont(TTFont(FONT_NAMES[face], io.BytesIO(font_bytes(face))))


def _page_size(sheet: model.ComposedSheet) -> tuple[float, float]:
    width, height = sheet.paper
    return (width * PT_PER_MM, height * PT_PER_MM)


def sheet_name(sheet: model.ComposedSheet) -> str:
    """A sheet's name in the document's information: its code and its title, else its id."""
    return " ".join(part for part in (sheet.code, sheet.title) if part) or sheet.sheet_id


def _title(sheets: Sequence[model.ComposedSheet]) -> str:
    return sheet_name(sheets[0]) if sheets else CREATOR


def _subject(sheets: Sequence[model.ComposedSheet]) -> str:
    return "Sheets: " + ", ".join(sheet_name(sheet) for sheet in sheets)


class _Groups:
    """The optional content groups of one file: one per drawn layer, in the order first drawn, with each
    page's names for them."""

    def __init__(self, canvas: Any) -> None:
        self.canvas = canvas
        self.layers: dict[str, model.Layer] = {}
        self.names: dict[str, str] = {}
        self.refs: dict[str, Any] = {}
        self.page_layers: list[str] = []

    def note_layers(self, layers: Sequence[model.Layer]) -> None:
        for layer in layers:
            self.layers.setdefault(layer.name, layer)

    def begin(self, layer: str) -> None:
        if layer not in self.names:
            from reportlab.pdfbase.pdfdoc import PDFDictionary, PDFName, PDFString

            found = self.layers.get(layer)
            label = (found.label if found is not None else "") or layer
            plot = found.plot if found is not None else True
            group = PDFDictionary(
                {
                    "Type": PDFName("OCG"),
                    "Name": PDFString(label),
                    "Usage": PDFDictionary(
                        {
                            "Print": PDFDictionary({"PrintState": PDFName("ON" if plot else "OFF")}),
                            "View": PDFDictionary({"ViewState": PDFName("ON")}),
                        }
                    ),
                }
            )
            self.names[layer] = f"oc{len(self.names) + 1}"
            self.refs[layer] = self.canvas._doc.Reference(group)
        if layer not in self.page_layers:
            self.page_layers.append(layer)
        self.canvas.addLiteral(f"/OC /{self.names[layer]} BDC")

    def end(self) -> None:
        self.canvas.addLiteral("EMC")

    def page_done(self) -> None:
        """Gives the page just shown the names of the groups it marks."""
        from reportlab.pdfbase.pdfdoc import PDFDictionary

        page = self.canvas._doc.Pages.pages[-1]
        properties = {self.names[layer]: self.refs[layer] for layer in self.page_layers}
        self.page_layers = []
        if not properties:
            return
        base = page.check_format

        def check_format(document: Any) -> None:
            base(document)
            page.Resources.Properties = PDFDictionary(properties)

        page.check_format = check_format

    def finish(self) -> None:
        """Writes the catalog's `/OCProperties`: every group on in view, and the print event applying each
        group's print state."""
        if not self.refs:
            return
        from reportlab.pdfbase.pdfdoc import PDFArray, PDFCatalog, PDFDictionary, PDFName

        refs = list(self.refs.values())

        def usage(event: str) -> Any:
            return PDFDictionary(
                {"Event": PDFName(event), "OCGs": PDFArray(refs), "Category": PDFArray([PDFName(event)])}
            )

        catalog = self.canvas._doc.Catalog
        catalog.__NoDefault__ = [*PDFCatalog.__NoDefault__, "OCProperties"]
        catalog.OCProperties = PDFDictionary(
            {
                "OCGs": PDFArray(refs),
                "D": PDFDictionary(
                    {
                        "Order": PDFArray(refs),
                        "ON": PDFArray(refs),
                        "AS": PDFArray([usage("View"), usage("Print")]),
                    }
                ),
            }
        )


def _pdf_date(time: datetime) -> str:
    moment = time.astimezone(UTC) if time.tzinfo is not None else time.replace(tzinfo=UTC)
    return moment.strftime("D:%Y%m%d%H%M%S") + "+00'00'"


def _rgb(colour: str) -> tuple[float, float, float]:
    return (int(colour[1:3], 16) / 255.0, int(colour[3:5], 16) / 255.0, int(colour[5:7], 16) / 255.0)


def _dashes(pen: model.Pen) -> list[float]:
    if pen.linetype is None:
        return []
    return [abs(dash) for dash in pen.linetype.dashes]


class _Writer:
    """Draws scenes onto one reportlab canvas, counting the primitives it draws."""

    def __init__(self, canvas: Any, metrics: FontMetrics, token: CancelToken, groups: _Groups) -> None:
        self.canvas = canvas
        self.metrics = metrics
        self.token = token
        self.groups = groups
        self.entities = 0

    def tick(self) -> None:
        self.entities += 1
        if self.entities % CHECK_EVERY == 0:
            self.token.check()

    def page(self, scene: SheetScene) -> None:
        canvas = self.canvas
        canvas.scale(PT_PER_MM, PT_PER_MM)
        clips = {clip.key: clip for clip in scene.clips}
        ops = scene.ops
        start = 0
        while start < len(ops):
            clip_key = ops[start].clip
            end = start
            while end < len(ops) and ops[end].clip == clip_key:
                end += 1
            if clip_key is None:
                self.marked(ops[start:end])
            else:
                self.clipped(clips[clip_key], ops[start:end])
            start = end

    def marked(self, ops: Sequence[PathOp | CircleOp | TextOp | ImageOp]) -> None:
        """Draws `ops`, each run of one layer marked with its optional content group."""
        start = 0
        while start < len(ops):
            layer = ops[start].layer
            end = start
            while end < len(ops) and ops[end].layer == layer:
                end += 1
            self.groups.begin(layer)
            for op in ops[start:end]:
                self.draw(op)
            self.groups.end()
            start = end

    def clipped(self, clip: ClipOp, ops: Sequence[PathOp | CircleOp | TextOp | ImageOp]) -> None:
        canvas = self.canvas
        x, y, width, height = clip.rect
        canvas.saveState()
        frame = canvas.beginPath()
        frame.moveTo(x, y)
        frame.lineTo(x + width, y)
        frame.lineTo(x + width, y + height)
        frame.lineTo(x, y + height)
        frame.close()
        canvas.clipPath(frame, stroke=0, fill=0)
        self.marked(ops)
        canvas.restoreState()

    def draw(self, op: PathOp | CircleOp | TextOp | ImageOp) -> None:
        if isinstance(op, PathOp):
            self.path(op)
        elif isinstance(op, TextOp):
            self.text(op)
        elif isinstance(op, CircleOp):
            self.circle(op)
        else:
            self.image(op)
        self.tick()

    def path(self, op: PathOp) -> None:
        canvas = self.canvas
        if len(op.points) == 0:
            return
        rings = (op.points, *op.holes)
        if op.solid is not None and len(op.points) >= 3:
            canvas.setFillColorRGB(*_rgb(op.solid))
            canvas.drawPath(self.polygon(rings, closed=True), stroke=0, fill=1, fillMode=EVEN_ODD)
        if op.hatch is not None:
            self.hatch(op.hatch, rings)
        self.stroke(self.polygon(rings, closed=op.closed), op.pen)

    def hatch(self, hatch: HatchOp, rings: Sequence[Sequence[tuple[float, float]]]) -> None:
        canvas = self.canvas
        canvas.saveState()
        canvas.clipPath(self.polygon(rings, closed=True), stroke=0, fill=0, fillMode=EVEN_ODD)
        lines = canvas.beginPath()
        for (start_x, start_y), (end_x, end_y) in hatch.segments:
            lines.moveTo(start_x, start_y)
            lines.lineTo(end_x, end_y)
        self.stroke(lines, hatch.pen)
        canvas.restoreState()

    def circle(self, op: CircleOp) -> None:
        self.set_pen(op.pen)
        self.canvas.circle(op.centre[0], op.centre[1], op.radius, stroke=1, fill=0)

    def text(self, op: TextOp) -> None:
        canvas = self.canvas
        canvas.setFillColorRGB(*_rgb(op.colour))
        cos, sin = math.cos(op.rotation_rad), math.sin(op.rotation_rad)
        origin_x, origin_y = op.origin
        text_object = canvas.beginText()
        text_object.setTextTransform(cos, sin, -sin, cos, origin_x, origin_y)
        text_object.setFont(FONT_NAMES[op.face], op.em_mm)
        text_object.textOut(op.text)
        canvas.drawText(text_object)

    def image(self, op: ImageOp) -> None:
        from reportlab.lib.utils import ImageReader

        canvas = self.canvas
        (x0, y0), (x1, y1), (x2, y2) = op.corners
        canvas.saveState()
        canvas.transform(x1 - x0, y1 - y0, x2 - x0, y2 - y0, x0, y0)
        mask = "auto" if _has_alpha(op.png) else None  # T-259: an overlay keeps its transparency
        canvas.drawImage(ImageReader(io.BytesIO(op.png)), 0, 0, width=1, height=1, mask=mask)
        canvas.restoreState()

    def polygon(self, rings: Sequence[Sequence[tuple[float, float]]], *, closed: bool) -> Any:
        """The rings of a path as one path object: its outline, then its holes."""
        path = self.canvas.beginPath()
        for points in rings:
            first_x, first_y = points[0]
            path.moveTo(first_x, first_y)
            for x, y in points[1:]:
                path.lineTo(x, y)
            if closed:
                path.close()
        return path

    def stroke(self, path: Any, pen: model.Pen) -> None:
        self.set_pen(pen)
        self.canvas.drawPath(path, stroke=1, fill=0)

    def set_pen(self, pen: model.Pen) -> None:
        canvas = self.canvas
        canvas.setStrokeColorRGB(*_rgb(pen.colour))
        canvas.setLineWidth(pen.width_mm)
        canvas.setLineCap(CAP_STYLES[pen.cap])
        canvas.setLineJoin(JOIN_STYLES[pen.join])
        canvas.setDash(_dashes(pen), 0)


def _has_alpha(png: bytes) -> bool:
    """Whether a PNG has an alpha channel or a transparency chunk (T-259: the cadastral overlay on a plan). An
    opaque image is drawn as before, byte for byte."""
    return len(png) > 25 and (png[25] in (4, 6) or b"tRNS" in png[:4096])
