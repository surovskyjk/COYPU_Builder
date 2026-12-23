"""The DXF writer (ADR 0023 §9; T-219 A, contracts 1 to 6).

One DXF release 2018 file. Model space holds the geometry of every viewport in metres, at true scale: a crs
region at its CRS coordinates, a local region moved by its offset. An item whose key is already written at the
same offset is skipped, so a piece two viewports show is there once. Each sheet is a paper-space layout in
millimetres, with a VIEWPORT per viewport that has model items, at the scale 1000/N.

ezdxf stamps the save time, a new version GUID and its own marker at every write, which would make two equal
writes differ. `_PinnedDrawing` writes the caller's time and uuid5 GUIDs instead, through the one method that
does that."""

from __future__ import annotations

import io
import math
import re
import struct
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

import ezdxf
from ezdxf.document import CREATED_BY_EZDXF, Drawing
from ezdxf.enums import TextEntityAlignment
from ezdxf.lldxf.const import (
    BOUNDARY_PATH_OUTERMOST,
    INVALID_LAYER_NAME_CHARACTERS,
    VALID_DXF_LINEWEIGHTS,
)
from ezdxf.tools.codepage import tocodepage
from ezdxf.tools.juliandate import juliandate

from coypu_drafting import model
from coypu_drafting.model import SymbolShape
from coypu_io_drawings._files import write_all
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.fonts import FACE_FILES
from coypu_io_drawings.message_keys import MESSAGES
from coypu_io_drawings.report import WriteReport
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

DXF_VERSION: Final = "R2018"
UNITS_METRES: Final = 6
CHECK_EVERY: Final = 1000
VIEWPORT_LAYER: Final = "coypu.viewports"
ZOOM_LOCK: Final = 16384
MIN_LINEWEIGHT_MM: Final = 0.05
CONTINUOUS: Final = "Continuous"
INVALID_LAYER_CHARACTER: Final = re.compile(r"[^A-Za-z0-9_.-]")
DEFAULT_LAYOUT: Final = "Layout1"
TEXT_STYLES: Final = {"regular": "COYPU_REGULAR", "bold": "COYPU_BOLD"}
JUSTIFY_ALIGNMENT: Final = {
    "bl": TextEntityAlignment.BOTTOM_LEFT,
    "bc": TextEntityAlignment.BOTTOM_CENTER,
    "br": TextEntityAlignment.BOTTOM_RIGHT,
    "ml": TextEntityAlignment.MIDDLE_LEFT,
    "mc": TextEntityAlignment.MIDDLE_CENTER,
    "mr": TextEntityAlignment.MIDDLE_RIGHT,
    "tl": TextEntityAlignment.TOP_LEFT,
    "tc": TextEntityAlignment.TOP_CENTER,
    "tr": TextEntityAlignment.TOP_RIGHT,
}
GUID_NAMESPACE: Final = uuid.uuid5(uuid.NAMESPACE_OID, "coypu-builder.drawings.dxf")
PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"


class _PinnedDrawing(Drawing):
    """An ezdxf drawing whose save-time metadata is the caller's.

    `pinned_julian` and `pinned_version` are set after creation. The rest of ezdxf's header update is kept:
    the handle seed and the code page."""

    pinned_julian: float = 0.0
    pinned_version: str = ""

    def _update_metadata(self) -> None:
        self.header["$TDUPDATE"] = self.pinned_julian
        self.header["$VERSIONGUID"] = self.pinned_version
        self.header["$HANDSEED"] = str(self.entitydb.handles)
        self.header["$DWGCODEPAGE"] = tocodepage(self.encoding)


@dataclass
class _Writer:
    """The state of one write: the drawing, the layers and linetypes, the entity count and the image files."""

    path: Path
    token: CancelToken
    symbols: Mapping[str, SymbolShape]
    doc: _PinnedDrawing
    layers: Mapping[str, model.Layer]
    entities: int = 0
    images: list[tuple[Path, bytes]] = field(default_factory=list)
    written: set[Any] = field(default_factory=set)
    blocks: set[str] = field(default_factory=set)
    shapes: dict[tuple[str, SymbolShape], str] = field(default_factory=dict)
    sheet_symbols: Mapping[str, SymbolShape] = field(default_factory=dict)

    def tick(self) -> None:
        self.entities += 1
        if self.entities % CHECK_EVERY == 0:
            self.token.check()

    def layer(self, name: str) -> model.Layer:
        if name not in self.layers:
            raise keyed(MESSAGES, "drawing.layer_unknown", layer=name)
        return self.layers[name]

    def write_sheet(
        self,
        sheet: model.ComposedSheet,
        regions: Mapping[tuple[str, str], model.ModelRegion],
        label: str,
        taken: set[str],
    ) -> None:
        self.token.check()
        self.sheet_symbols = {**self.symbols, **sheet.symbols}
        placed: list[tuple[model.ComposedViewport, model.ModelRegion]] = []
        for viewport in sheet.viewports:
            if not viewport.model_items:
                continue
            region = regions.get((sheet.sheet_id, viewport.frame.viewport_id))
            if region is None:
                raise keyed(MESSAGES, "drawing.region_missing", viewport_id=viewport.frame.viewport_id)
            placed.append((viewport, region))
            for item in viewport.model_items:
                self._model_item(item, region, viewport.frame)
        layout = self.doc.layouts.new(_layout_name(label, taken))
        width, height = sheet.paper
        layout.page_setup(size=(width, height), margins=(0.0, 0.0, 0.0, 0.0), units="mm", scale=(1, 1))
        for item in sheet.paper_items:
            self._paper_item(layout, item)
        for viewport, region in placed:
            self._viewport(layout, viewport, region)

    def _model_item(
        self, item: model.Path | model.Image, region: model.ModelRegion, frame: model.ViewportFrame
    ) -> None:
        offset = region.offset
        if isinstance(item, model.Path):
            if item.key is not None:
                if ("path", offset, item.key) in self.written:
                    return
                self.written.add(("path", offset, item.key))
            rings = [_shifted(ring, offset) for ring in item.rings]
            scale = frame.scale_n / 1000.0
            self._path(self.doc.modelspace(), item, rings, scale, math.degrees(frame.rotation_rad))
            return
        identity = ("image", offset, item.frame, item.png)
        if identity in self.written:
            return
        self.written.add(identity)
        self._image(self.doc.modelspace(), item, offset)

    def _paper_item(self, layout: Any, item: model.Path | model.Text | model.Symbol | model.Image) -> None:
        if isinstance(item, model.Path):
            self._path(layout, item, [_shifted(ring, (0.0, 0.0)) for ring in item.rings], 1.0, 0.0)
        elif isinstance(item, model.Text):
            self.layer(item.layer)
            entity = layout.add_text(
                item.text,
                dxfattribs={
                    "layer": _dxf_layer(item.layer),
                    "height": item.height_mm,
                    "style": TEXT_STYLES[item.face],
                    "rotation": math.degrees(item.rotation_rad),
                },
            )
            entity.set_placement(item.anchor, align=JUSTIFY_ALIGNMENT[item.justify])
            self.tick()
        elif isinstance(item, model.Symbol):
            self.layer(item.layer)
            layout.add_blockref(
                self._block(item.name),
                insert=item.at,
                dxfattribs={
                    "layer": _dxf_layer(item.layer),
                    "xscale": item.scale,
                    "yscale": item.scale,
                    "zscale": item.scale,
                    "rotation": math.degrees(item.rotation_rad),
                },
            )
            self.tick()
        else:
            self._image(layout, item, (0.0, 0.0))

    def _path(
        self,
        entities: Any,
        item: model.Path,
        rings: Sequence[Sequence[tuple[float, float]]],
        scale: float,
        turn_deg: float,
    ) -> None:
        points = rings[0]
        if not points:
            return
        layer = self.layer(item.layer)
        if item.fill is not None and len(points) >= 3:
            self._hatch(entities, rings, item.fill, _dxf_layer(layer.name), scale, turn_deg)
        for ring in rings:
            entities.add_lwpolyline(
                ring,
                close=item.closed,
                dxfattribs=_entity_attribs(layer, item.pen),
            )
            self.tick()

    def _hatch(
        self,
        entities: Any,
        rings: Sequence[Sequence[tuple[float, float]]],
        fill: model.Fill,
        layer: str,
        scale: float,
        turn_deg: float,
    ) -> None:
        hatch = entities.add_hatch(color=7, dxfattribs={"layer": layer})
        hatch.paths.add_polyline_path(list(rings[0]), is_closed=True)
        for hole in rings[1:]:
            hatch.paths.add_polyline_path(list(hole), is_closed=True, flags=BOUNDARY_PATH_OUTERMOST)
        if fill.kind == "solid":
            hatch.set_solid_fill(color=7)
            hatch.rgb = _rgb(fill.colour)
        else:
            pattern = fill.hatch
            assert pattern is not None, "a hatch fill always carries its pattern (model.Fill)"
            first = pattern.families[0].angle_deg
            hatch.set_pattern_fill(
                "USER",
                color=7,
                angle=first - turn_deg,
                scale=1.0,
                pattern_type=0,
                definition=pattern_lines(pattern, scale),
            )
            hatch.rgb = _rgb(pattern.pen.colour)
        self.tick()

    def _image(self, entities: Any, image: model.Image, offset: tuple[float, float]) -> None:
        layer = self.layer(image.layer)
        x0, y0, x1, y1 = image.frame
        left, right = min(x0, x1), max(x0, x1)
        bottom, top = min(y0, y1), max(y0, y1)
        file_name = f"{self.path.stem}_{len(self.images) + 1}.png"
        width, height = _png_size(file_name, image.png)
        image_def = self.doc.add_image_def(filename=file_name, size_in_pixel=(width, height))
        entities.add_image(
            image_def,
            insert=(left + offset[0], bottom + offset[1]),
            size_in_units=(right - left, top - bottom),
            dxfattribs={"layer": _dxf_layer(layer.name)},
        )
        self.images.append((self.path.with_name(file_name), image.png))
        self.tick()

    def _viewport(self, layout: Any, viewport: model.ComposedViewport, region: model.ModelRegion) -> None:
        frame = viewport.frame
        x, y, width, height = frame.rect
        model_point = (frame.model_origin[0] + region.offset[0], frame.model_origin[1] + region.offset[1])
        view_centre = _display_point(model_point, frame.rotation_rad)
        entity = layout.add_viewport(
            center=(x + width / 2.0, y + height / 2.0),
            size=(width, height),
            view_center_point=view_centre,
            view_height=height * frame.scale_n / 1000.0,
            dxfattribs={"layer": VIEWPORT_LAYER},
        )
        entity.dxf.view_twist_angle = math.degrees(frame.rotation_rad)
        entity.dxf.flags = entity.dxf.flags | ZOOM_LOCK
        self.tick()

    def _block(self, name: str) -> str:
        """The block of symbol `name` as the current sheet draws it (its style's shape, T-258). A second shape
        of one name gets its own block, `<name>_2` and on."""
        library = self.sheet_symbols or self.symbols
        if name not in library:
            raise keyed(MESSAGES, "drawing.symbol_unknown", name=name)
        shape = library[name]
        found = self.shapes.get((name, shape))
        if found is not None:
            return found
        block_name, count = name, 1
        while block_name in self.blocks:
            count += 1
            block_name = f"{name}_{count}"
        block = self.doc.blocks.new(name=block_name)
        for path in shape.paths:
            block.add_lwpolyline(_shifted(path.points, (0.0, 0.0)), close=path.closed)
        for centre_x, centre_y, radius in shape.circles:
            block.add_circle((centre_x, centre_y), radius)
        self.blocks.add(block_name)
        self.shapes[(name, shape)] = block_name
        return block_name


def pattern_lines(pattern: model.HatchPattern, scale: float) -> list[Any]:
    """The USER pattern's definition lines of a hatch (T-258), one per family, in the pattern's frame turned
    by its first family's angle: each line's angle from the first, its base point (the family's offset),
    its offset to the next line (its shift along and its spacing across, turned by its angle) and its dashes,
    all times `scale`."""
    first = pattern.families[0].angle_deg
    lines: list[Any] = []
    for family in pattern.families:
        relative = family.angle_deg - first
        turn = math.radians(relative)
        cos, sin = math.cos(turn), math.sin(turn)
        along, across = family.shift_mm * scale, family.spacing_mm * scale
        back = math.radians(-first)
        bx, by = family.offset_mm[0] * scale, family.offset_mm[1] * scale
        base = (math.cos(back) * bx - math.sin(back) * by, math.sin(back) * bx + math.cos(back) * by)
        offset = (cos * along - sin * across, sin * along + cos * across)
        lines.append((relative, _clean(base), _clean(offset), [value * scale for value in family.dashes]))
    return lines


def _clean(point: tuple[float, float]) -> tuple[float, float]:
    return (round(point[0], 12) + 0.0, round(point[1], 12) + 0.0)


def write_dxf(
    composed_sheets: Sequence[model.ComposedSheet],
    model_regions: Sequence[model.ModelRegion],
    path: Path,
    *,
    time: datetime | None = None,
    cancel: CancelToken | None = None,
    symbols: Mapping[str, SymbolShape] | None = None,
    layout_names: Mapping[str, str] | None = None,
) -> WriteReport:
    """Writes the sheets to `path` as DXF release 2018 (contract 1).

    `time` fixes the file's times, so equal input and `time` give equal bytes. `symbols` is the style's symbol
    library, and the built-in one when it is None; a sheet's own symbols (its style's, T-258) come first. A
    sheet's layout is named by `layout_names[sheet_id]`, which defaults to the sheet id. The write raises
    `Cancelled` with no file left behind when the token is cancelled, and a keyed `MessageError`
    when a sheet cannot be written."""
    sheets = tuple(composed_sheets)
    token = cancel if cancel is not None else CancelToken()
    target = Path(path)
    when = _moment(time)
    token.check()
    library = symbols if symbols is not None else _builtin_symbols()
    names = dict(layout_names or {})
    regions = {(region.sheet_id, region.viewport_id): region for region in model_regions}
    layers, linetypes = _collect_styles(sheets)
    digests = [sheet.digest for sheet in sheets]
    token.check()
    doc = _new_document(when, digests)
    _install_tables(doc, linetypes, layers)
    writer = _Writer(target, token, library, doc, layers)
    taken = {"model", DEFAULT_LAYOUT.casefold()}
    for sheet in sheets:
        label = names.get(sheet.sheet_id, sheet.sheet_id)
        writer.write_sheet(sheet, regions, label, taken)
    if sheets:
        doc.layouts.delete(DEFAULT_LAYOUT)
    token.check()
    payload = _dxf_bytes(doc, token)
    token.check()
    files = write_all([(target, payload), *writer.images], token)
    return WriteReport(files=files, sheets=len(sheets), entities=writer.entities)


def _moment(time: datetime | None) -> datetime:
    if time is None:
        return datetime.now(UTC).replace(tzinfo=None)
    if time.tzinfo is None:
        return time
    return time.astimezone(UTC).replace(tzinfo=None)


@lru_cache(maxsize=1)
def _builtin_symbols() -> Mapping[str, SymbolShape]:
    definitions = builtin_definitions()
    return definitions.style(definitions.builtin["neutral"]).symbols


def _guid(tag: str, digests: Sequence[str]) -> str:
    return "{" + str(uuid.uuid5(GUID_NAMESPACE, tag + "\n" + "\n".join(digests))).upper() + "}"


def _new_document(when: datetime, digests: Sequence[str]) -> _PinnedDrawing:
    julian = juliandate(when)
    doc = _PinnedDrawing.new(DXF_VERSION)
    doc.pinned_julian = julian
    doc.pinned_version = _guid("version", digests)
    doc.ezdxf_metadata()[CREATED_BY_EZDXF] = f"{ezdxf.__version__} @ {when.isoformat()}"
    doc.header["$TDCREATE"] = julian
    doc.header["$FINGERPRINTGUID"] = _guid("fingerprint", digests)
    doc.header["$VERSIONGUID"] = doc.pinned_version
    doc.header["$INSUNITS"] = UNITS_METRES
    doc.header["$MEASUREMENT"] = 1
    doc.header["$PSLTSCALE"] = 1
    doc.header["$LTSCALE"] = 1.0
    return doc


def _collect_styles(
    sheets: Sequence[model.ComposedSheet],
) -> tuple[dict[str, model.Layer], dict[str, model.Linetype]]:
    layers: dict[str, model.Layer] = {}
    linetypes: dict[str, model.Linetype] = {}

    def note_linetype(linetype: model.Linetype | None) -> None:
        if linetype is None:
            return
        existing = linetypes.get(linetype.name)
        if existing is not None and existing != linetype:
            raise keyed(MESSAGES, "drawing.linetype_conflict", linetype=linetype.name)
        linetypes[linetype.name] = linetype

    for sheet in sheets:
        for layer in sheet.layers:
            existing = layers.get(layer.name)
            if existing is not None and existing != layer:
                raise keyed(MESSAGES, "drawing.layer_conflict", layer=layer.name)
            layers[layer.name] = layer
            note_linetype(layer.pen.linetype)
        for linetype in sheet.linetypes:
            note_linetype(linetype)
        for pen in sheet.pens:
            note_linetype(pen.linetype)
        pens = [item.pen for item in sheet.paper_items if isinstance(item, model.Path)]
        for viewport in sheet.viewports:
            pens += [item.pen for item in viewport.model_items if isinstance(item, model.Path)]
        for pen in pens:
            if pen is not None:
                note_linetype(pen.linetype)
    return layers, linetypes


def _install_tables(
    doc: _PinnedDrawing, linetypes: Mapping[str, model.Linetype], layers: Mapping[str, model.Layer]
) -> None:
    for linetype in linetypes.values():
        total = sum(abs(dash) for dash in linetype.dashes)
        doc.linetypes.add(linetype.name, pattern=[total, *linetype.dashes], description=linetype.name)
    for name, font in FACE_FILES.items():
        doc.styles.add(TEXT_STYLES[name], font=font)
    for layer in layers.values():
        entity = doc.layers.add(
            _dxf_layer(layer.name),
            linetype=_linetype_name(layer.pen),
            lineweight=_lineweight(layer.pen.width_mm),
            plot=layer.plot,
        )
        entity.rgb = _rgb(layer.pen.colour)
    doc.layers.add(VIEWPORT_LAYER, plot=False)


def _linetype_name(pen: model.Pen | None) -> str:
    if pen is None or pen.linetype is None:
        return CONTINUOUS
    return pen.linetype.name


def _entity_attribs(layer: model.Layer, pen: model.Pen | None) -> dict[str, Any]:
    attribs: dict[str, Any] = {"layer": _dxf_layer(layer.name)}
    if pen is not None and pen != layer.pen:
        attribs["lineweight"] = _lineweight(pen.width_mm)
        attribs["linetype"] = _linetype_name(pen)
        attribs["true_color"] = int(pen.colour[1:], 16)
    return attribs


def _display_point(point: tuple[float, float], twist_rad: float) -> tuple[float, float]:
    """The view centre in display coordinates: DCS = R(+twist) · (WCS − target), target at the origin."""
    cos, sin = math.cos(twist_rad), math.sin(twist_rad)
    return (cos * point[0] - sin * point[1], sin * point[0] + cos * point[1])


def _shifted(points: Sequence[Sequence[float]], offset: tuple[float, float]) -> list[tuple[float, float]]:
    return [(float(x) + offset[0], float(y) + offset[1]) for x, y in points]


def _dxf_layer(name: str) -> str:
    return INVALID_LAYER_CHARACTER.sub("_", name)


def _lineweight(width_mm: float) -> int:
    target = max(width_mm, MIN_LINEWEIGHT_MM) * 100.0
    return min(VALID_DXF_LINEWEIGHTS[1:], key=lambda value: (abs(value - target), value))


def _rgb(colour: str) -> tuple[int, int, int]:
    return (int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16))


def _layout_name(label: str, taken: set[str]) -> str:
    cleaned = "".join(
        "_" if char in INVALID_LAYER_NAME_CHARACTERS or ord(char) < 32 else char for char in label
    ).strip()
    base = cleaned[:200] or "Sheet"
    name, count = base, 1
    while name.casefold() in taken:
        count += 1
        name = f"{base} ({count})"
    taken.add(name.casefold())
    return name


def _png_size(name: str, data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != PNG_SIGNATURE or data[12:16] != b"IHDR":
        raise keyed(MESSAGES, "drawing.image_not_png", name=name)
    width, height = struct.unpack(">II", data[16:24])
    if width == 0 or height == 0:
        raise keyed(MESSAGES, "drawing.image_not_png", name=name)
    return width, height


class _CheckedStream(io.StringIO):
    """A text stream that checks the token every `CHECK_EVERY` writes, so a cancel also stops the
    serialisation: ezdxf writes a 20-sheet drawing in about 100 000 writes and 0.6 s, with no check of its
    own."""

    def __init__(self, token: CancelToken) -> None:
        super().__init__()
        self._token = token
        self._writes = 0

    def write(self, text: str) -> int:
        self._writes += 1
        if self._writes % CHECK_EVERY == 0:
            self._token.check()
        return super().write(text)


def _dxf_bytes(doc: _PinnedDrawing, token: CancelToken) -> bytes:
    stream = _CheckedStream(token)
    doc.write(stream)
    return stream.getvalue().encode(doc.output_encoding)
