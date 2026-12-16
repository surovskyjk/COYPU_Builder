"""A reader for uncompressed PDF test output (T-219 B). The standard library only.

It reads what the drawing tests check: the pages and their media boxes; the paths each page paints, with their
pen (width, colour, dash array, cap and join); the clip paths applied, and the clips in force at each paint;
the text operators with their origins, font sizes and advance widths; the fonts with their subset tags and
ToUnicode maps; and the images placed.

Coordinates are millimetres: device points divided by 72/25.4, the writer's convention, under which one user
unit is one millimetre. Curves contribute their end points only. The reader expects the cross-reference table
that `compress=False` output has; it is not a general PDF reader."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

PT_PER_MM = 72.0 / 25.4
Matrix = tuple[float, float, float, float, float, float]
Point = tuple[float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
NUMBER = re.compile(rb"[+-]?(\d+\.?\d*|\.\d+)")
DELIMITERS = b"()<>[]{}/%"
WHITESPACE = b" \t\r\n\x0c\x00"
BFCHAR = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
BFRANGE = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
ESCAPES = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}


class PdfError(ValueError):
    """The file is not a PDF this reader understands."""


@dataclass(frozen=True)
class Ref:
    number: int


@dataclass(frozen=True)
class Name:
    text: str


@dataclass
class Stream:
    dictionary: dict[str, Any]
    data: bytes


class _Lexer:
    def __init__(self, data: bytes, position: int = 0) -> None:
        self.data = data
        self.position = position

    def skip(self) -> None:
        data = self.data
        while self.position < len(data):
            byte = data[self.position]
            if byte in WHITESPACE:
                self.position += 1
            elif byte == ord("%"):
                while self.position < len(data) and data[self.position] not in b"\r\n":
                    self.position += 1
            else:
                return

    def token(self) -> tuple[str, Any]:
        """The next token as (kind, value): num, str, name, op (keywords, operators, brackets) or eof."""
        self.skip()
        data = self.data
        if self.position >= len(data):
            return ("eof", None)
        byte = data[self.position]
        if byte == ord("/"):
            return ("name", self._regular(self.position + 1))
        if byte == ord("("):
            return ("str", self._literal())
        if byte == ord("<"):
            if data[self.position + 1 : self.position + 2] == b"<":
                self.position += 2
                return ("op", "<<")
            end = data.index(b">", self.position)
            text = re.sub(rb"\s", b"", data[self.position + 1 : end])
            self.position = end + 1
            return ("str", bytes.fromhex(text.decode("ascii")))
        if byte == ord(">") and data[self.position + 1 : self.position + 2] == b">":
            self.position += 2
            return ("op", ">>")
        if byte in b"[]{}":
            self.position += 1
            return ("op", chr(byte))
        word = self._regular(self.position)
        if not word:
            self.position += 1
            return ("op", chr(byte))
        if NUMBER.fullmatch(word.encode("latin-1")):
            return ("num", float(word) if "." in word else int(word))
        return ("op", word)

    def _regular(self, start: int) -> str:
        data = self.data
        end = start
        while end < len(data) and data[end] not in WHITESPACE and data[end] not in DELIMITERS:
            end += 1
        self.position = end
        return data[start:end].decode("latin-1")

    def _literal(self) -> bytes:
        data = self.data
        depth = 0
        out = bytearray()
        position = self.position + 1
        while True:
            byte = data[position]
            position += 1
            if byte == ord("\\"):
                escaped = data[position]
                position += 1
                if escaped in ESCAPES:
                    out.append(ESCAPES[escaped])
                elif escaped in b"01234567":
                    digits = bytes([escaped])
                    while len(digits) < 3 and position < len(data) and data[position] in b"01234567":
                        digits += bytes([data[position]])
                        position += 1
                    out.append(int(digits, 8) & 0xFF)
                elif escaped not in b"\r\n":
                    out.append(escaped)
            elif byte == ord("("):
                depth += 1
                out.append(byte)
            elif byte == ord(")"):
                if depth == 0:
                    self.position = position
                    return bytes(out)
                depth -= 1
                out.append(byte)
            else:
                out.append(byte)


def _value(lexer: _Lexer, kind: str, value: Any) -> Any:
    """The PDF object that starts with the token (kind, value), reading on as its structure needs."""
    if kind == "num":
        if isinstance(value, int):
            saved = lexer.position
            second = lexer.token()
            if second[0] == "num" and isinstance(second[1], int) and lexer.token() == ("op", "R"):
                return Ref(value)
            lexer.position = saved
        return value
    if kind == "name":
        return Name(value)
    if kind == "str":
        return value
    if kind == "op" and value == "[":
        items: list[Any] = []
        while True:
            item_kind, item = lexer.token()
            if item_kind == "op" and item == "]":
                return items
            if item_kind == "eof":
                raise PdfError("an array does not end")
            items.append(_value(lexer, item_kind, item))
    if kind == "op" and value == "<<":
        dictionary: dict[str, Any] = {}
        while True:
            key_kind, key = lexer.token()
            if key_kind == "op" and key == ">>":
                return dictionary
            if key_kind != "name":
                raise PdfError(f"a dictionary key is not a name: {key!r}")
            item_kind, item = lexer.token()
            dictionary[key] = _value(lexer, item_kind, item)
    if kind == "op" and value == "null":
        return None
    if kind == "op" and value in ("true", "false"):
        return value == "true"
    raise PdfError(f"unexpected token {value!r}")


def _resolve(value: Any, objects: Mapping[int, Any]) -> Any:
    hops = 0
    while isinstance(value, Ref):
        value = objects[value.number]
        hops += 1
        if hops > 32:
            raise PdfError("a reference chain does not end")
    return value


def _name(value: Any) -> str:
    return value.text if isinstance(value, Name) else str(value)


def _multiply(first: Matrix, second: Matrix) -> Matrix:
    a1, b1, c1, d1, e1, f1 = first
    a2, b2, c2, d2, e2, f2 = second
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _apply(matrix: Matrix, point: Point) -> Point:
    a, b, c, d, e, f = matrix
    x, y = point
    return (a * x + c * y + e, b * x + d * y + f)


def _scale(matrix: Matrix) -> float:
    a, b, c, d, _, _ = matrix
    return math.sqrt(abs(a * d - b * c))


def _mm(point: Point) -> Point:
    return (point[0] / PT_PER_MM, point[1] / PT_PER_MM)


@dataclass(frozen=True)
class PdfFont:
    """A font resource: its base font (with its subset tag, if any), its advance widths in 1/1000 em from
    `first_char`, the code points its ToUnicode map gives, and whether a font file is embedded."""

    resource: str
    base_font: str
    subtype: str
    first_char: int
    widths: tuple[float, ...]
    unicode: frozenset[int]
    embedded: bool

    @property
    def subset_tag(self) -> str | None:
        head, separator, _ = self.base_font.partition("+")
        return head if separator and len(head) == 6 and head.isalpha() and head.isupper() else None

    def width(self, code: int) -> float:
        index = code - self.first_char
        if 0 <= index < len(self.widths):
            return self.widths[index]
        return 0.0


@dataclass(frozen=True)
class ClipPath:
    """A clip path in millimetres: its subpaths, and its rectangle (x0, y0, x1, y1) when it is one."""

    subpaths: tuple[tuple[Point, ...], ...]
    rectangle: tuple[float, float, float, float] | None


@dataclass(frozen=True)
class PathPaint:
    """A path painted by one operator: its subpaths in millimetres, the paint, the pen and the clips in
    force."""

    subpaths: tuple[tuple[Point, ...], ...]
    closed: tuple[bool, ...]
    stroke: bool
    fill: bool
    stroke_rgb: tuple[float, float, float] | None
    fill_rgb: tuple[float, float, float] | None
    width_mm: float
    dash_mm: tuple[float, ...]
    cap: int
    join: int
    clips: tuple[ClipPath, ...]

    @property
    def points(self) -> tuple[Point, ...]:
        return self.subpaths[0]


@dataclass(frozen=True)
class TextShow:
    """One text operator (Tj): the baseline start in millimetres, the font, its size in millimetres, the codes
    shown, their advance width in millimetres, the rotation of the baseline and the fill colour."""

    origin: Point
    font: PdfFont
    size_mm: float
    codes: bytes
    width_mm: float
    rotation_rad: float
    fill_rgb: tuple[float, float, float] | None


@dataclass(frozen=True)
class ImagePlace:
    """An image drawn under the unit square: its corners in millimetres at the unit square's (0, 0),
    (1, 0) and (0, 1)."""

    name: str
    corners: tuple[Point, Point, Point]


@dataclass(frozen=True)
class PageDrawing:
    paths: tuple[PathPaint, ...]
    texts: tuple[TextShow, ...]
    images: tuple[ImagePlace, ...]
    clips: tuple[ClipPath, ...]


@dataclass(frozen=True)
class _Graphics:
    ctm: Matrix = IDENTITY
    fill_rgb: tuple[float, float, float] | None = None
    stroke_rgb: tuple[float, float, float] | None = None
    width: float = 1.0
    dash: tuple[float, ...] = ()
    cap: int = 0
    join: int = 0
    clips: tuple[ClipPath, ...] = ()
    font: PdfFont | None = None
    size: float = 0.0
    leading: float = 0.0
    char_spacing: float = 0.0
    word_spacing: float = 0.0


@dataclass(frozen=True)
class PdfPage:
    media_box_mm: tuple[float, float, float, float]
    content: bytes
    fonts: Mapping[str, PdfFont]

    def drawing(self) -> PageDrawing:
        """The page's content, interpreted: its paths, texts, images and clips."""
        return _interpret(self.content, self.fonts)


class PdfDocument:
    """A parsed PDF: its info dictionary (text values) and its pages in order."""

    def __init__(self, data: bytes) -> None:
        self.objects = _read_objects(data)
        self.trailer = _read_trailer(data)
        info = _resolve(self.trailer.get("Info"), self.objects)
        self.info: dict[str, str] = {}
        if isinstance(info, dict):
            for key, value in info.items():
                text = _resolve(value, self.objects)
                self.info[key] = text.decode("latin-1") if isinstance(text, bytes) else str(text)
        self.pages: tuple[PdfPage, ...] = tuple(self._pages())

    def _pages(self) -> list[PdfPage]:
        catalog = _resolve(self.trailer["Root"], self.objects)
        found: list[PdfPage] = []
        self._walk(catalog["Pages"], {}, found)
        return found

    def _walk(self, reference: Any, inherited: dict[str, Any], found: list[PdfPage]) -> None:
        node = _resolve(reference, self.objects)
        inherit = dict(inherited)
        for key in ("MediaBox", "Resources"):
            if key in node:
                inherit[key] = node[key]
        if node.get("Type") == Name("Page"):
            found.append(self._page(node, inherit))
            return
        for kid in _resolve(node.get("Kids", []), self.objects):
            self._walk(kid, inherit, found)

    def _page(self, node: dict[str, Any], inherit: dict[str, Any]) -> PdfPage:
        box = [float(_resolve(value, self.objects)) for value in _resolve(inherit["MediaBox"], self.objects)]
        resources = _resolve(inherit.get("Resources", {}), self.objects)
        fonts: dict[str, PdfFont] = {}
        for resource, reference in _resolve(resources.get("Font", {}), self.objects).items():
            fonts[resource] = self._font(resource, _resolve(reference, self.objects))
        contents = _resolve(node.get("Contents", []), self.objects)
        parts = contents if isinstance(contents, list) else [node["Contents"]]
        content = b"\n".join(_stream_data(_resolve(part, self.objects)) for part in parts)
        return PdfPage(tuple(value / PT_PER_MM for value in box), content, fonts)

    def _font(self, resource: str, font: dict[str, Any]) -> PdfFont:
        descriptor = _resolve(font.get("FontDescriptor", {}), self.objects)
        unicode: set[int] = set()
        if "ToUnicode" in font:
            unicode = _to_unicode(_stream_data(_resolve(font["ToUnicode"], self.objects)))
        return PdfFont(
            resource=resource,
            base_font=_name(font.get("BaseFont", "")),
            subtype=_name(font.get("Subtype", "")),
            first_char=int(_resolve(font.get("FirstChar", 0), self.objects)),
            widths=tuple(
                float(_resolve(value, self.objects))
                for value in _resolve(font.get("Widths", []), self.objects)
            ),
            unicode=frozenset(unicode),
            embedded=any(key in descriptor for key in ("FontFile", "FontFile2", "FontFile3")),
        )


def read_pdf(data: bytes) -> PdfDocument:
    """Parses `data`. Raises `PdfError` when it is not a PDF with a cross-reference table."""
    if not data.startswith(b"%PDF-"):
        raise PdfError("not a PDF file")
    return PdfDocument(data)


def _read_objects(data: bytes) -> dict[int, Any]:
    start = data.rindex(b"startxref")
    offset = int(_Lexer(data, start + len(b"startxref")).token()[1])
    lexer = _Lexer(data, offset)
    if lexer.token() != ("op", "xref"):
        raise PdfError("the cross-reference table is missing")
    offsets: dict[int, int] = {}
    while True:
        kind, value = lexer.token()
        if kind != "num":
            break
        first, count = int(value), int(lexer.token()[1])
        for number in range(first, first + count):
            entry_offset = int(lexer.token()[1])
            lexer.token()
            if lexer.token()[1] == "n":
                offsets[number] = entry_offset
    return {number: _read_object(data, entry) for number, entry in offsets.items()}


def _read_object(data: bytes, offset: int) -> Any:
    lexer = _Lexer(data, offset)
    lexer.token()
    lexer.token()
    if lexer.token() != ("op", "obj"):
        raise PdfError(f"no object at {offset}")
    kind, value = lexer.token()
    body = _value(lexer, kind, value)
    if isinstance(body, dict) and lexer.token() == ("op", "stream"):
        position = lexer.position
        if data[position : position + 2] == b"\r\n":
            position += 2
        elif data[position : position + 1] == b"\n":
            position += 1
        length = body.get("Length")
        end = position + int(length) if isinstance(length, int) else data.index(b"endstream", position)
        return Stream(body, data[position:end])
    return body


def _read_trailer(data: bytes) -> dict[str, Any]:
    lexer = _Lexer(data, data.rindex(b"trailer") + len(b"trailer"))
    kind, value = lexer.token()
    return _value(lexer, kind, value)


def _stream_data(value: Any) -> bytes:
    if isinstance(value, Stream):
        if value.dictionary.get("Filter") is not None:
            raise PdfError("a compressed stream: read the output with compress=False")
        return value.data
    return b""


def _to_unicode(data: bytes) -> set[int]:
    found: set[int] = set()
    for section in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for _, target in BFCHAR.findall(section):
            found.add(int(target, 16))
    for section in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for low, high, target in BFRANGE.findall(section):
            first = int(target, 16)
            found.update(range(first, first + int(high, 16) - int(low, 16) + 1))
    return found


def _rectangle(subpaths: tuple[tuple[Point, ...], ...]) -> tuple[float, float, float, float] | None:
    if len(subpaths) != 1 or len(subpaths[0]) != 4:
        return None
    corners = subpaths[0]
    for index in range(4):
        first, second = corners[index], corners[(index + 1) % 4]
        if abs(first[0] - second[0]) > 1e-9 and abs(first[1] - second[1]) > 1e-9:
            return None
    xs = [point[0] for point in corners]
    ys = [point[1] for point in corners]
    if max(xs) - min(xs) <= 1e-9 or max(ys) - min(ys) <= 1e-9:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _interpret(content: bytes, fonts: Mapping[str, PdfFont]) -> PageDrawing:
    lexer = _Lexer(content)
    operands: list[Any] = []
    stack: list[_Graphics] = []
    graphics = _Graphics()
    subpaths: list[list[Point]] = []
    closed: list[bool] = []
    pending: list[ClipPath] = []
    text_matrix: Matrix = IDENTITY
    line_matrix: Matrix = IDENTITY
    paths: list[PathPaint] = []
    texts: list[TextShow] = []
    images: list[ImagePlace] = []
    clips: list[ClipPath] = []

    def to_mm(x: float, y: float) -> Point:
        return _mm(_apply(graphics.ctm, (x, y)))

    def paint(stroke: bool, fill: bool, shape_closed: bool) -> None:
        nonlocal graphics
        drawn = [(points, flag) for points, flag in zip(subpaths, closed, strict=True) if points]
        if drawn and (stroke or fill):
            scale = _scale(graphics.ctm) / PT_PER_MM
            paths.append(
                PathPaint(
                    subpaths=tuple(tuple(points) for points, _ in drawn),
                    closed=tuple(flag or shape_closed for _, flag in drawn),
                    stroke=stroke,
                    fill=fill,
                    stroke_rgb=graphics.stroke_rgb,
                    fill_rgb=graphics.fill_rgb,
                    width_mm=graphics.width * scale,
                    dash_mm=tuple(value * scale for value in graphics.dash),
                    cap=graphics.cap,
                    join=graphics.join,
                    clips=graphics.clips,
                )
            )
        if pending:
            clips.extend(pending)
            graphics = replace(graphics, clips=graphics.clips + tuple(pending))
            pending.clear()
        subpaths.clear()
        closed.clear()

    def show(text: bytes) -> None:
        nonlocal text_matrix
        font = graphics.font
        if font is None:
            raise PdfError("a text operator before a font is set")
        factor = _scale(_multiply(text_matrix, graphics.ctm)) / PT_PER_MM
        origin = _mm(_apply(_multiply(text_matrix, graphics.ctm), (0.0, 0.0)))
        advance = 0.0
        for code in text:
            advance += font.width(code) / 1000.0 * graphics.size + graphics.char_spacing
            if code == 32:
                advance += graphics.word_spacing
        texts.append(
            TextShow(
                origin=origin,
                font=font,
                size_mm=graphics.size * factor,
                codes=text,
                width_mm=advance * factor,
                rotation_rad=math.atan2(text_matrix[1], text_matrix[0]),
                fill_rgb=graphics.fill_rgb,
            )
        )
        text_matrix = _multiply((1.0, 0.0, 0.0, 1.0, advance, 0.0), text_matrix)

    while True:
        kind, value = lexer.token()
        if kind == "eof":
            break
        if kind != "op" or value in ("[", "<<"):
            operands.append(_value(lexer, kind, value))
            continue
        arguments, operands = operands, []
        numbers = [float(item) for item in arguments if isinstance(item, (int, float))]
        if value == "q":
            stack.append(graphics)
        elif value == "Q":
            graphics = stack.pop() if stack else graphics
        elif value == "cm" and len(numbers) == 6:
            graphics = replace(graphics, ctm=_multiply(tuple(numbers), graphics.ctm))  # type: ignore[arg-type]
        elif value == "m" and len(numbers) == 2:
            subpaths.append([to_mm(numbers[0], numbers[1])])
            closed.append(False)
        elif value == "l" and len(numbers) == 2 and subpaths:
            subpaths[-1].append(to_mm(numbers[0], numbers[1]))
        elif value in ("c", "v", "y") and len(numbers) >= 2 and subpaths:
            subpaths[-1].append(to_mm(numbers[-2], numbers[-1]))
        elif value == "re" and len(numbers) == 4:
            x, y, width, height = numbers
            corners = [
                to_mm(*corner)
                for corner in ((x, y), (x + width, y), (x + width, y + height), (x, y + height))
            ]
            subpaths.append(corners)
            closed.append(True)
        elif value == "h" and subpaths:
            closed[-1] = True
        elif value == "w" and len(numbers) == 1:
            graphics = replace(graphics, width=numbers[0])
        elif value == "J" and len(numbers) == 1:
            graphics = replace(graphics, cap=int(numbers[0]))
        elif value == "j" and len(numbers) == 1:
            graphics = replace(graphics, join=int(numbers[0]))
        elif value == "d" and arguments and isinstance(arguments[0], list):
            graphics = replace(graphics, dash=tuple(float(item) for item in arguments[0]))
        elif value == "rg" and len(numbers) == 3:
            graphics = replace(graphics, fill_rgb=(numbers[0], numbers[1], numbers[2]))
        elif value == "RG" and len(numbers) == 3:
            graphics = replace(graphics, stroke_rgb=(numbers[0], numbers[1], numbers[2]))
        elif value == "g" and len(numbers) == 1:
            graphics = replace(graphics, fill_rgb=(numbers[0], numbers[0], numbers[0]))
        elif value == "G" and len(numbers) == 1:
            graphics = replace(graphics, stroke_rgb=(numbers[0], numbers[0], numbers[0]))
        elif value in ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*"):
            paint(
                stroke=value in ("S", "s", "B", "B*", "b", "b*"),
                fill=value in ("f", "F", "f*", "B", "B*", "b", "b*"),
                shape_closed=value in ("s", "b", "b*"),
            )
        elif value == "n":
            paint(stroke=False, fill=False, shape_closed=False)
        elif value in ("W", "W*"):
            parts = tuple(tuple(points) for points in subpaths if points)
            pending.append(ClipPath(parts, _rectangle(parts)))
        elif value == "BT":
            text_matrix = line_matrix = IDENTITY
        elif value == "Tf" and len(arguments) == 2:
            graphics = replace(graphics, font=fonts.get(_name(arguments[0])), size=float(arguments[1]))
        elif value == "TL" and len(numbers) == 1:
            graphics = replace(graphics, leading=numbers[0])
        elif value == "Tc" and len(numbers) == 1:
            graphics = replace(graphics, char_spacing=numbers[0])
        elif value == "Tw" and len(numbers) == 1:
            graphics = replace(graphics, word_spacing=numbers[0])
        elif value == "Tm" and len(numbers) == 6:
            text_matrix = line_matrix = tuple(numbers)  # type: ignore[assignment]
        elif value in ("Td", "TD") and len(numbers) == 2:
            line_matrix = _multiply((1.0, 0.0, 0.0, 1.0, numbers[0], numbers[1]), line_matrix)
            text_matrix = line_matrix
        elif value == "T*":
            line_matrix = _multiply((1.0, 0.0, 0.0, 1.0, 0.0, -graphics.leading), line_matrix)
            text_matrix = line_matrix
        elif value == "Tj" and arguments and isinstance(arguments[0], bytes):
            show(arguments[0])
        elif value == "TJ" and arguments and isinstance(arguments[0], list):
            for element in arguments[0]:
                if isinstance(element, bytes):
                    show(element)
        elif value == "Do" and arguments:
            corners = tuple(to_mm(*point) for point in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))
            images.append(ImagePlace(_name(arguments[0]), corners))  # type: ignore[arg-type]
    return PageDrawing(tuple(paths), tuple(texts), tuple(images), tuple(clips))
