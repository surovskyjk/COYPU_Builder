"""The DXF writer of the model (T-283, contract 3; ADR 0023, ADR 0028): one file in true coordinates, with no
sheet.

The caller gives a `ModelDrawing`: the layers by key, the blocks and the entities, in metres of the project's
CRS. The writer turns each entity into the DXF entity that says it best:

- `ModelLine` is a LINE and `ModelArc` an ARC, so another program reads the element and not its chords;
- `ModelPolyline` is a LWPOLYLINE in a 2D file and a 3D POLYLINE in a 3D one;
- `ModelText` is a TEXT, `ModelFace` a 3DFACE;
- `ModelInsert` is an INSERT of a block with invisible attributes, which a CAD program lists with the block.

A 2D file holds every entity at height 0. Equal input and `time` give equal bytes, by the pinned metadata of
the sheet writer (`dxf._PinnedDrawing`). The file is written beside its target and renamed, so a cancel leaves
nothing behind.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from ezdxf.enums import TextEntityAlignment
from ezdxf.lldxf.const import INVALID_LAYER_NAME_CHARACTERS

from coypu_io_drawings._files import write_all
from coypu_io_drawings.dxf import CHECK_EVERY, TEXT_STYLES, _dxf_bytes, _moment, _new_document, _rgb
from coypu_io_drawings.fonts import FACE_FILES
from coypu_io_drawings.message_keys import MESSAGES
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed

MAX_VERTICES: Final = 5_000_000
"""The most vertices a model file holds: the limit of the DXF reader, so the app can read what it writes."""
MAX_LAYER_NAME: Final = 200
COLOUR: Final = re.compile(r"#[0-9a-fA-F]{6}\Z")
ATTRIBUTE_HEIGHT_M: Final = 0.5
TEXT_ALIGNMENT: Final = {
    "left": TextEntityAlignment.MIDDLE_LEFT,
    "centre": TextEntityAlignment.MIDDLE_CENTER,
    "right": TextEntityAlignment.MIDDLE_RIGHT,
}


@dataclass(frozen=True)
class ModelLayer:
    """A layer of the file: the key the entities name it by, its name and its colour (`#rrggbb`)."""

    key: str
    name: str
    colour: str


@dataclass(frozen=True, eq=False)
class ModelLine:
    layer: str
    start: tuple[float, float, float]
    end: tuple[float, float, float]


@dataclass(frozen=True, eq=False)
class ModelArc:
    """An arc about `centre` from `start_deg` to `end_deg`, counter-clockwise from the east axis."""

    layer: str
    centre: tuple[float, float, float]
    radius: float
    start_deg: float
    end_deg: float


@dataclass(frozen=True, eq=False)
class ModelPolyline:
    layer: str
    points: Any  # an array (n, 3) float64, n >= 2
    closed: bool = False


@dataclass(frozen=True, eq=False)
class ModelText:
    layer: str
    at: tuple[float, float, float]
    text: str
    height_m: float
    rotation_deg: float = 0.0
    align: str = "left"  # a key of TEXT_ALIGNMENT


@dataclass(frozen=True, eq=False)
class ModelFace:
    layer: str
    points: Any  # an array (3, 3) float64


@dataclass(frozen=True, eq=False)
class ModelBlock:
    """A block: closed rings, arrays (n, 2), in the block's own axes, metres. `tags` are its attributes
    in order."""

    name: str
    rings: tuple[Any, ...]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, eq=False)
class ModelInsert:
    layer: str
    block: str
    at: tuple[float, float, float]
    rotation_deg: float
    attributes: tuple[tuple[str, str], ...] = ()


ModelEntity = ModelLine | ModelArc | ModelPolyline | ModelText | ModelFace | ModelInsert


@dataclass(frozen=True, eq=False)
class ModelDrawing:
    layers: tuple[ModelLayer, ...]
    entities: tuple[ModelEntity, ...]
    blocks: tuple[ModelBlock, ...] = ()


@dataclass(frozen=True)
class ModelWriteReport:
    """What the writer wrote: the file, and the entities by layer key."""

    path: Path
    entities: int
    by_layer: tuple[tuple[str, int], ...]


def check_layers(layers: Sequence[ModelLayer]) -> None:
    """Refuses a name DXF cannot hold, a colour that is not `#rrggbb`, and one name with two colours."""
    colours: dict[str, str] = {}
    for layer in layers:
        name = layer.name.strip()
        bad = any(char in INVALID_LAYER_NAME_CHARACTERS or ord(char) < 32 for char in name)
        if not name or len(name) > MAX_LAYER_NAME or bad:
            raise keyed(MESSAGES, "dxf_model.layer_name", name=layer.name)
        if not COLOUR.match(layer.colour):
            raise keyed(MESSAGES, "dxf_model.layer_colour", name=layer.name, colour=layer.colour)
        held = colours.setdefault(name.casefold(), layer.colour.lower())
        if held != layer.colour.lower():
            raise keyed(MESSAGES, "dxf_model.layer_two_colours", name=layer.name)


def write_model_dxf(
    drawing: ModelDrawing,
    path: Path,
    *,
    three_d: bool,
    time: datetime | None = None,
    cancel: CancelToken | None = None,
) -> ModelWriteReport:
    """Writes the model to `path` as DXF release 2018, in 2D or 3D."""
    token = cancel if cancel is not None else CancelToken()
    check_layers(drawing.layers)
    vertices = sum(_vertex_count(entity) for entity in drawing.entities)
    if vertices > MAX_VERTICES:
        raise keyed(MESSAGES, "dxf_model.too_large", vertices=vertices, limit=MAX_VERTICES)
    token.check()
    doc = _new_document(_moment(time), [_digest(drawing, three_d)])
    for name, font in FACE_FILES.items():
        doc.styles.add(TEXT_STYLES[name], font=font)
    names = {layer.key: layer.name.strip() for layer in drawing.layers}
    for layer in drawing.layers:
        if not doc.layers.has_entry(names[layer.key]):
            doc.layers.add(names[layer.key]).rgb = _rgb(layer.colour)
    for block in drawing.blocks:
        _write_block(doc, block)
    space = doc.modelspace()
    counts: Counter[str] = Counter()
    for index, entity in enumerate(drawing.entities):
        if index % CHECK_EVERY == 0:
            token.check()
        _write_entity(space, entity, names[entity.layer], three_d)
        counts[entity.layer] += 1
    token.check()
    payload = _dxf_bytes(doc, token)
    files = write_all([(Path(path), payload)], token)
    by_layer = tuple((layer.key, counts[layer.key]) for layer in drawing.layers if counts[layer.key])
    return ModelWriteReport(path=files[0], entities=sum(counts.values()), by_layer=by_layer)


def _vertex_count(entity: ModelEntity) -> int:
    return len(entity.points) if isinstance(entity, (ModelPolyline, ModelFace)) else 1


def _point(point: Sequence[float], three_d: bool) -> tuple[float, float, float]:
    return (float(point[0]), float(point[1]), float(point[2]) if three_d else 0.0)


def _write_block(doc: Any, block: ModelBlock) -> None:
    entry = doc.blocks.new(name=block.name)
    for ring in block.rings:
        entry.add_lwpolyline([(float(x), float(y)) for x, y in ring], close=True)
    for tag in block.tags:
        definition = entry.add_attdef(tag, (0.0, 0.0), dxfattribs={"height": ATTRIBUTE_HEIGHT_M})
        definition.is_invisible = True


def _write_entity(space: Any, entity: ModelEntity, layer: str, three_d: bool) -> None:
    attribs: dict[str, Any] = {"layer": layer}
    if isinstance(entity, ModelLine):
        space.add_line(_point(entity.start, three_d), _point(entity.end, three_d), dxfattribs=attribs)
    elif isinstance(entity, ModelArc):
        space.add_arc(
            _point(entity.centre, three_d),
            float(entity.radius),
            float(entity.start_deg),
            float(entity.end_deg),
            dxfattribs=attribs,
        )
    elif isinstance(entity, ModelPolyline):
        if three_d:
            space.add_polyline3d(
                [_point(point, True) for point in entity.points], close=entity.closed, dxfattribs=attribs
            )
        else:
            space.add_lwpolyline(
                [(float(point[0]), float(point[1])) for point in entity.points],
                close=entity.closed,
                dxfattribs=attribs,
            )
    elif isinstance(entity, ModelText):
        attribs |= {
            "height": float(entity.height_m),
            "rotation": float(entity.rotation_deg),
            "style": TEXT_STYLES["regular"],
        }
        text = space.add_text(entity.text, dxfattribs=attribs)
        text.set_placement(_point(entity.at, three_d), align=TEXT_ALIGNMENT[entity.align])
    elif isinstance(entity, ModelFace):
        space.add_3dface([_point(point, three_d) for point in entity.points], dxfattribs=attribs)
    else:
        at = _point(entity.at, three_d)
        insert = space.add_blockref(
            entity.block, at, dxfattribs={**attribs, "rotation": float(entity.rotation_deg)}
        )
        for tag, value in entity.attributes:
            attribute = insert.add_attrib(
                tag, value, at, dxfattribs={**attribs, "height": ATTRIBUTE_HEIGHT_M}
            )
            attribute.is_invisible = True


def _digest(drawing: ModelDrawing, three_d: bool) -> str:
    """The digest of the content, from which the file's GUIDs are made."""
    found = hashlib.sha256(b"3d" if three_d else b"2d")

    def add(*parts: Any) -> None:
        for part in parts:
            data = part.tobytes() if hasattr(part, "tobytes") else repr(part).encode("utf-8")
            found.update(len(data).to_bytes(8, "little"))
            found.update(data)

    for layer in drawing.layers:
        add(layer.key, layer.name, layer.colour)
    for block in drawing.blocks:
        add(block.name, block.tags, *block.rings)
    for entity in drawing.entities:
        for name in entity.__dataclass_fields__:
            add(getattr(entity, name))
    return found.hexdigest()


def arc_degrees(
    centre: Sequence[float], start: Sequence[float], end: Sequence[float], curvature: float
) -> tuple[float, float]:
    """The start and end angles of the DXF arc (always counter-clockwise) of an element that runs from `start`
    to `end` about `centre`: a right-hand curve is written from its end to its start."""
    first, last = (start, end) if curvature > 0.0 else (end, start)
    return (
        math.degrees(math.atan2(first[1] - centre[1], first[0] - centre[0])),
        math.degrees(math.atan2(last[1] - centre[1], last[0] - centre[0])),
    )
