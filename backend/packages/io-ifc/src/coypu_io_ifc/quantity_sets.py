"""The quantity sets of an IFC export (ADR 0024 §8, T-224 B contract 7): T-211's quantity records on the
products they measure, the same numbers as the quantity report.

**Where each record goes.**
- A record of an entity with one product goes on that product: an object, a junction's assembly, a bridge, a
  tunnel's part, a culvert or a wall.
- A ranged `earthworks.*` or `layer.<code>.volume` record of a track is split at the boundaries of the
  track's corridor pieces with T-211 B's `split`, and each part goes on the piece of its class (the cut, fill
  or topsoil body, or the course of its code) of the piece that holds it. A part with no such piece (a
  junction's or a structure's span, or a piece whose body is empty) goes on the track's part.
- Every other track record goes on the track's `TRACK` part.
- A cable route's `cable.trench.*` records go on the cut of its trench (T-291).

**Which set.** `QTO_MAP` maps a code (an exact code, or a pattern with one `*`) to a quantity of a standard
base quantity set. A record goes there when that set applies to its product's class in ifcopenshell's 4.3
templates and no other code of the product has taken that quantity; otherwise it goes to `COYPU_Quantities`
under its code. Records of one code on one product are summed into one quantity, so the values of an entity
and a code sum to its records' sum.

**Values** are `IfcQuantityLength`, `Area`, `Volume`, `Weight` or `Count`, by the record's dimension, in SI
(a count that is not whole is an `IfcQuantityNumber`). The GlobalIds are paths: `qto/<product>/<set>` and
`rel/defines/<set's GlobalId>`.
"""

from __future__ import annotations

import fnmatch
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.quantities.records import Quantity, QuantityResult
from coypu_design.quantities.rules import DEDUCTED, INCLUDED
from coypu_design.quantities.split import split
from coypu_design.sections.sweep import ORIGINAL_GROUND, STRIPPED_GROUND
from coypu_io_ifc import spatial
from coypu_io_ifc.elements_structures import trench_path
from coypu_io_ifc.psets import PropertyWriter

COYPU_QUANTITIES: Final = "COYPU_Quantities"
SCHEMA: Final = "IFC4X3_ADD2"
QTO_MAP: Final[Mapping[str, tuple[str, str]]] = {
    "earthworks.cut": ("Qto_EarthworksCutBaseQuantities", "UndisturbedVolume"),
    "earthworks.topsoil": ("Qto_EarthworksCutBaseQuantities", "UndisturbedVolume"),
    "earthworks.fill": ("Qto_EarthworksFillBaseQuantities", "CompactedVolume"),
    "layer.*.volume": ("Qto_CourseBaseQuantities", "Volume"),
    "cable.trench.excavation": ("Qto_EarthworksCutBaseQuantities", "UndisturbedVolume"),
    "track.length": ("Qto_FacilityPartBaseQuantities", "Length"),
    "structure.tunnel.length": ("Qto_FacilityPartBaseQuantities", "Length"),
    "structure.culvert.length": ("Qto_PipeSegmentBaseQuantities", "Length"),
    "structure.wall.length": ("Qto_WallBaseQuantities", "Length"),
    "structure.wall.face_area": ("Qto_WallBaseQuantities", "GrossSideArea"),
}
"""A record's code to its quantity in the base quantity set of its product's class (T-224 B contract 7)."""
QUANTITY_CLASSES: Final[Mapping[str, tuple[str, str]]] = {
    "length": ("IfcQuantityLength", "LengthValue"),
    "area": ("IfcQuantityArea", "AreaValue"),
    "volume": ("IfcQuantityVolume", "VolumeValue"),
    "mass": ("IfcQuantityWeight", "WeightValue"),
    "count": ("IfcQuantityCount", "CountValue"),
}
"""The IFC quantity of each record dimension (ADR 0027 §1), and the attribute that holds its value."""
MEASURE_TYPES: Final[Mapping[str, str]] = {
    "length": "Q_LENGTH",
    "area": "Q_AREA",
    "volume": "Q_VOLUME",
    "mass": "Q_WEIGHT",
    "count": "Q_COUNT",
}
"""The template's measure type of each record dimension, which a `QTO_MAP` entry's quantity must have."""
GROSS_VOLUME: Final = ("Qto_CourseBaseQuantities", "GrossVolume")
"""Where a ballast bed's volume with the space its sleepers take goes, whatever the measuring rule (T-322).
The set's `Volume` is the quantity by the rule, as every other reader has it."""
NET_SUFFIX: Final = ".net"
"""The name in `COYPU_Quantities` of the same bed without its sleepers' space, whatever the rule."""
MEASURING: Final = "COYPU_Measuring"
"""The property set that says by which measuring rule a product's volumes are measured (T-322): a quantity
cannot say it. Its properties are named after the volume they speak of."""
MEASURED_TEXTS: Final[Mapping[str, tuple[str, str]]] = {
    ORIGINAL_GROUND: ("CompactedVolume", "from the original ground"),
    STRIPPED_GROUND: ("CompactedVolume", "from the ground after the topsoil is taken off"),
    INCLUDED: ("BallastVolume", "with the space the sleepers take"),
    DEDUCTED: ("BallastVolume", "without the space the sleepers take"),
}
"""Each rule's value as (property, text). The text is English, as every name in the file is."""
FILL: Final = "earthworks.fill"
TRENCH_PREFIX: Final = "cable.trench."
SPLIT_PREFIXES: Final = ("earthworks.", "layer.")
EARTHWORK_KINDS: Final = {"earthworks.cut": "cut", "earthworks.fill": "fill", "earthworks.topsoil": "topsoil"}
STATION_TOL_M: Final = 1e-6
"""How far a split part's range may reach past a piece's and still go on it."""


def qto_entry(code: str) -> tuple[str, str] | None:
    """The `QTO_MAP` entry of a code: its exact entry, else the first pattern it matches."""
    found = QTO_MAP.get(code)
    if found is not None:
        return found
    for pattern, entry in QTO_MAP.items():
        if "*" in pattern and fnmatch.fnmatchcase(code, pattern):
            return entry
    return None


def is_split(record: Quantity) -> bool:
    """Whether a record is split at the pieces: a ranged earthworks or layer volume of a track."""
    if record.track_id is None or record.s_from is None or record.s_to is None:
        return False
    if not record.s_to > record.s_from:
        return False
    return whole_code(record.code) in EARTHWORK_KINDS or _is_layer_volume(record.code)


def whole_code(code: str) -> str:
    """The code of the whole a record is a part of: a zone of a fill is one of the fill's (T-322)."""
    return FILL if code.startswith(f"{FILL}.") else code


def _is_layer_volume(code: str) -> bool:
    return code.startswith("layer.") and code.endswith(".volume")


def piece_path(design_id: str, code: str, key: str) -> str | None:
    """The path of the piece a split record's part goes on: its earthwork body, or its course."""
    design = uuid.UUID(design_id)
    kind = EARTHWORK_KINDS.get(whole_code(code))
    if kind is not None:
        return f"earthworks/{design}/{kind}/{key}"
    if _is_layer_volume(code):
        return f"course/{design}/{code[len('layer.') : -len('.volume')]}/{key}"
    return None


@dataclass(frozen=True)
class PieceRange:
    key: str
    lo: float
    hi: float


@dataclass
class Placed:
    """The quantities one product holds, by `(set, quantity)`, each with its dimension, its value and the
    code it came from."""

    product: Any
    quantities: dict[tuple[str, str], tuple[str, float, str]] = field(default_factory=dict)
    measured: dict[str, str] = field(default_factory=dict)  # `MEASURED_TEXTS` of what it holds


class _Templates:
    """Which base quantity sets apply to a class and its type, from ifcopenshell's 4.3 templates."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str], frozenset[str]] = {}

    def applies(self, product: Any, set_name: str) -> bool:
        ifc_class = product.is_a()
        predefined = getattr(product, "PredefinedType", None) or ""
        key = (ifc_class, str(predefined))
        if key not in self._cache:
            from ifcopenshell.util import pset  # deferred: the templates are read on first use

            template = pset.get_template(SCHEMA)
            found = template.get_applicable(ifc_class, key[1], qto_only=True, schema=SCHEMA)
            self._cache[key] = frozenset(item.Name for item in found)
        return set_name in self._cache[key]


def _canonical(entity_id: str) -> str | None:
    try:
        return str(uuid.UUID(entity_id))
    except ValueError:
        return None


class QuantityWriter:
    """Puts the records of one result on the products of one export (see the module)."""

    def __init__(
        self,
        skeleton: spatial.Skeleton,
        products: Mapping[str, Any],
        pieces: Mapping[str, Sequence[PieceRange]],
    ) -> None:
        self.skeleton = skeleton
        self.products = products
        self.pieces = pieces
        self._templates = _Templates()
        self._placed: dict[int, Placed] = {}

    def _add(self, product: Any, record: Quantity, value: float) -> None:
        placed = self._placed.setdefault(product.id(), Placed(product))
        whole = whole_code(record.code)
        entry = qto_entry(whole)
        own = (COYPU_QUANTITIES, record.code)
        if record.basis:
            name, text = MEASURED_TEXTS[record.basis]
            placed.measured[name] = text
        values = {record.basis: value, **{item.basis: item.value for item in record.other}}
        if DEDUCTED in values:
            net = (COYPU_QUANTITIES, record.code + NET_SUFFIX)
            self._sum(placed, net, record.dimension, values[DEDUCTED], record.code)
        if entry is not None and self._templates.applies(product, entry[0]):
            held = placed.quantities.get(entry)
            if held is None or held[2] == whole:
                self._sum(placed, entry, record.dimension, value, whole)
                if INCLUDED in values:
                    self._sum(placed, GROSS_VOLUME, record.dimension, values[INCLUDED], whole)
                if whole == record.code:
                    return
        self._sum(placed, own, record.dimension, value, record.code)

    @staticmethod
    def _sum(placed: Placed, key: tuple[str, str], dimension: str, value: float, code: str) -> None:
        held = placed.quantities.get(key)
        placed.quantities[key] = (dimension, value + (0.0 if held is None else held[1]), code)

    def _piece_product(self, design_id: str, code: str, part: Quantity) -> Any | None:
        if part.s_from is None or part.s_to is None:
            return None
        for piece in self.pieces.get(design_id, ()):
            if piece.lo - STATION_TOL_M <= part.s_from and part.s_to <= piece.hi + STATION_TOL_M:
                path = piece_path(design_id, code, piece.key)
                # a piece with no body of this kind has no product: the part goes on the track
                return None if path is None else self._by_path(path)
        return None

    def _by_path(self, path: str) -> Any | None:
        """The product the export wrote for `path`, or None."""
        try:
            return self.skeleton.file.by_guid(self.skeleton.gid(path))
        except RuntimeError:
            return None

    def place(self, records: Iterable[Quantity]) -> None:
        """Puts each record, or each part of a split one, on its product. A record of an entity the export
        did not write is left out."""
        ranged: dict[tuple[str, str], list[Quantity]] = {}
        for record in records:
            entity = _canonical(record.entity_id)
            product = None if entity is None else self.products.get(entity)
            if product is None:
                continue
            track = None if record.track_id is None else _canonical(record.track_id)
            if is_split(record) and track == entity and track in self.pieces:
                assert record.track_id is not None
                ranged.setdefault((track, record.track_id), []).append(record)
                continue
            if record.code.startswith(TRENCH_PREFIX):
                product = self._by_path(trench_path(record.entity_id)) or product
            self._add(product, record, record.value)
        for (track, track_text), found in ranged.items():
            breakpoints = sorted({edge for piece in self.pieces[track] for edge in (piece.lo, piece.hi)})
            for part in split(found, track_text, breakpoints):
                target = self._piece_product(track, part.code, part) or self.products[track]
                self._add(target, part, part.value)

    def write(self) -> int:
        """Writes one quantity element per set and product, in a fixed order. Returns how many it wrote."""
        file = self.skeleton.file
        written = 0
        properties = PropertyWriter(file, self.skeleton.project_id)
        for placed in sorted(self._placed.values(), key=lambda item: item.product.GlobalId):
            properties.add_set(placed.product, placed.product.GlobalId, MEASURING, placed.measured)
            by_set: dict[str, list[tuple[str, str, float]]] = {}
            for (set_name, name), (dimension, value, _code) in placed.quantities.items():
                by_set.setdefault(set_name, []).append((name, dimension, value))
            for set_name, items in sorted(by_set.items()):
                quantities = []
                for name, dimension, value in sorted(items):
                    quantities.append(_quantity(file, name, dimension, value))
                element = file.create_entity(
                    "IfcElementQuantity",
                    GlobalId=self.skeleton.gid(f"qto/{placed.product.GlobalId}/{set_name}"),
                    Name=set_name,
                    Quantities=quantities,
                )
                file.create_entity(
                    "IfcRelDefinesByProperties",
                    GlobalId=self.skeleton.gid(f"rel/defines/{element.GlobalId}"),
                    RelatedObjects=[placed.product],
                    RelatingPropertyDefinition=element,
                )
                written += 1
        return written


def _quantity(file: Any, name: str, dimension: str, value: float) -> Any:
    """One quantity by its dimension. A count is an integer in IFC; a count that is not whole (a share of an
    object split between pieces) is an `IfcQuantityNumber`, so its value is kept."""
    ifc_class, attribute = QUANTITY_CLASSES[dimension]
    if dimension == "count":
        if float(value).is_integer():
            return file.create_entity(ifc_class, Name=name, CountValue=int(value))
        return file.create_entity("IfcQuantityNumber", Name=name, NumberValue=float(value))
    return file.create_entity(ifc_class, Name=name, **{attribute: float(value)})


def write(
    skeleton: spatial.Skeleton,
    result: QuantityResult,
    products: Mapping[str, Any],
    pieces: Mapping[str, Sequence[PieceRange]],
) -> int:
    """The quantity sets of `result` on `products` (entity id, as canonical UUID text, to its product);
    `pieces` gives each track's corridor pieces. Returns the number of quantity elements written."""
    writer = QuantityWriter(skeleton, products, pieces)
    writer.place(result.records)
    return writer.write()
