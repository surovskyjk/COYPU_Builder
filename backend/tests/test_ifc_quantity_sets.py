"""T-224 B, contract 7 and acceptance 7: the quantity sets of the IFC export.

The rules are tested on a small file made here: a track's part and its corridor pieces, given records whose
split is known by hand. The acceptance runs on the Kralupy model of `ifc_b_support`, exported through
`ifc.export`: for every entity and code, the values the file holds sum to the records' value.
"""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.records import Pairs, Quantity, QuantityResult
from coypu_io_ifc import quantity_sets, spatial
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.psets import COYPU_IDENTITY
from coypu_io_ifc.quantity_sets import COYPU_QUANTITIES, QTO_MAP, PieceRange, qto_entry
from coypu_io_ifc.view import ProjectInfo, VariantInfo
from coypu_server import handlers, quantity_jobs, quantity_view
from coypu_server.ifc_view import OBJECT_KIND, snapshot_of

ifcopenshell = pytest.importorskip("ifcopenshell")
element_util = pytest.importorskip("ifcopenshell.util.element")

TIME = "2026-12-19T10:00:00"
PROJECT = ProjectInfo("5a7e0000-0000-4000-8000-000000000001", "quantities", "EPSG:5514", None, None)
TRACK = "5a7e0000-0000-4000-8000-0000000000a1"
MAST = "5a7e0000-0000-4000-8000-0000000000b1"
RELATIVE = 1e-9

EXPECTED_DIMENSIONS = {
    "earthworks.cut": "volume",
    "earthworks.topsoil": "volume",
    "earthworks.fill": "volume",
    "layer.*.volume": "volume",
    "cable.trench.excavation": "volume",
    "track.length": "length",
    "structure.tunnel.length": "length",
    "structure.culvert.length": "length",
    "structure.wall.length": "length",
    "structure.wall.face_area": "area",
}
APPLIES_TO = {
    "earthworks.cut": ("IfcEarthworksCut", "CUT"),
    "earthworks.topsoil": ("IfcEarthworksCut", "TOPSOILREMOVAL"),
    "earthworks.fill": ("IfcEarthworksFill", "EMBANKMENT"),
    "layer.*.volume": ("IfcCourse", "BALLASTBED"),
    "cable.trench.excavation": ("IfcEarthworksCut", "TRENCH"),
    "track.length": ("IfcRailwayPart", "TRACK"),
    "structure.tunnel.length": ("IfcRailwayPart", "USERDEFINED"),
    "structure.culvert.length": ("IfcPipeSegment", "CULVERT"),
    "structure.wall.length": ("IfcWall", "RETAININGWALL"),
    "structure.wall.face_area": ("IfcWall", "RETAININGWALL"),
}
"""The class and type each mapped code is written on."""


# --- the map against the templates --------------------------------------------------------------------------


@pytest.mark.parametrize("code", sorted(QTO_MAP))
def test_every_qto_map_entry_is_a_quantity_of_its_set_in_the_templates(code):
    from ifcopenshell.util import pset

    template = pset.get_template("IFC4X3_ADD2")
    set_name, quantity = QTO_MAP[code]
    found = template.get_by_name(set_name)
    assert found is not None, set_name
    types = {item.Name: item.TemplateType for item in found.HasPropertyTemplates}
    assert quantity in types, (set_name, quantity)
    assert types[quantity] == quantity_sets.MEASURE_TYPES[EXPECTED_DIMENSIONS[code]]
    ifc_class, predefined = APPLIES_TO[code]
    applicable = template.get_applicable(ifc_class, predefined, qto_only=True, schema="IFC4X3_ADD2")
    assert set_name in {item.Name for item in applicable}, (code, ifc_class)


def test_a_pattern_entry_maps_every_layer_volume_and_nothing_else():
    assert qto_entry("layer.ballast.volume") == QTO_MAP["layer.*.volume"]
    assert qto_entry("layer.ballast.area") is None
    assert qto_entry("item.catenary_mast_h.count") is None


# --- the rules on a small file ------------------------------------------------------------------------------


@dataclass
class Small:
    skeleton: spatial.Skeleton
    part: object
    pieces: dict[str, object]


def _small(keys: dict[str, tuple[float, float]]) -> tuple[Small, dict[str, list[PieceRange]]]:
    file = spatial.new_file(ifcopenshell, "test", TIME, "quantities.ifc")
    skeleton = spatial.build(file, PROJECT, {"heavy_rail"})
    part = spatial.add_part(skeleton, TRACK, "IfcRailwayPart", "TRACK", "Track")
    pieces = {}
    for key in keys:
        pieces[key] = file.create_entity(
            "IfcEarthworksCut",
            GlobalId=skeleton.gid(f"earthworks/{uuid.UUID(TRACK)}/cut/{key}"),
            Name="Earthworks cut",
            PredefinedType="CUT",
        )
    ranges = {str(uuid.UUID(TRACK)): [PieceRange(key, lo, hi) for key, (lo, hi) in keys.items()]}
    return Small(skeleton, part, pieces), ranges


def _cut(s_from: float, s_to: float) -> Quantity:
    """A cut whose area grows linearly, 10 m2 + 0.02 m * s, so its volume over a range is known by hand."""
    stations = np.arange(s_from, s_to + 1.0, 100.0)
    areas = 10.0 + 0.02 * stations
    pairs = Pairs(stations, areas, np.ones(len(stations) - 1, dtype=bool))
    value = float(np.sum((areas[:-1] + areas[1:]) / 2.0 * np.diff(stations)))
    return Quantity(TRACK, "base", "earthworks.cut", "volume", value, TRACK, s_from, s_to, pairs=pairs)


def _volume(lo: float, hi: float) -> float:
    return 10.0 * (hi - lo) + 0.01 * (hi * hi - lo * lo)


def _result(records: tuple[Quantity, ...]) -> QuantityResult:
    return QuantityResult(TRACK, 0, records, (), None, ())


def _qtos(product) -> dict[str, dict[str, float]]:
    found = element_util.get_psets(product, qtos_only=True)
    return {name: {k: v for k, v in values.items() if k != "id"} for name, values in found.items()}


def test_a_split_volume_goes_on_its_pieces_in_the_shares_of_its_pairs():
    """Mutant B: a split record put whole on the first piece. Each piece holds its own range's volume."""
    small, ranges = _small({"0.0.0": (0.0, 250.0), "0.0.1": (250.0, 500.0)})
    products = {str(uuid.UUID(TRACK)): small.part}
    record = _cut(0.0, 500.0)
    assert record.value == pytest.approx(_volume(0.0, 500.0), rel=1e-12)
    quantity_sets.write(small.skeleton, _result((record,)), products, ranges)
    first = _qtos(small.pieces["0.0.0"])["Qto_EarthworksCutBaseQuantities"]["UndisturbedVolume"]
    second = _qtos(small.pieces["0.0.1"])["Qto_EarthworksCutBaseQuantities"]["UndisturbedVolume"]
    assert first == pytest.approx(_volume(0.0, 250.0), rel=RELATIVE)
    assert second == pytest.approx(_volume(250.0, 500.0), rel=RELATIVE)
    assert _qtos(small.part) == {}


def test_a_part_that_no_piece_holds_goes_on_the_track_part_under_its_code():
    small, ranges = _small({"0.0.0": (0.0, 200.0), "0.1.0": (300.0, 500.0)})
    products = {str(uuid.UUID(TRACK)): small.part}
    quantity_sets.write(small.skeleton, _result((_cut(0.0, 500.0),)), products, ranges)
    gap = _qtos(small.part)[COYPU_QUANTITIES]["earthworks.cut"]
    assert gap == pytest.approx(_volume(200.0, 300.0), rel=RELATIVE)
    first = _qtos(small.pieces["0.0.0"])["Qto_EarthworksCutBaseQuantities"]["UndisturbedVolume"]
    assert first == pytest.approx(_volume(0.0, 200.0), rel=RELATIVE)


def test_a_code_without_an_entry_goes_to_coypu_quantities_and_a_mapped_one_to_its_set():
    small, _ranges = _small({})
    file = small.skeleton.file
    mast = file.create_entity("IfcColumn", GlobalId=small.skeleton.gid("mast"), PredefinedType="COLUMN")
    products = {str(uuid.UUID(TRACK)): small.part, str(uuid.UUID(MAST)): mast}
    records = (
        Quantity(MAST, "base", "item.catenary_mast_h.count", "count", 1.0),
        Quantity(MAST, "base", "item.catenary_mast_h.height", "length", 8.5),
        Quantity(TRACK, "base", "track.length", "length", 1234.5, TRACK, 0.0, 1234.5),
        Quantity(TRACK, "base", "track.length", "length", 100.25, TRACK, 2000.0, 2100.25),
    )
    quantity_sets.write(small.skeleton, _result(records), products, {})
    assert _qtos(mast) == {
        COYPU_QUANTITIES: {"item.catenary_mast_h.count": 1, "item.catenary_mast_h.height": 8.5}
    }
    count = next(q for q in file.by_type("IfcQuantityCount"))
    assert count.CountValue == 1 and isinstance(count.CountValue, int)
    assert _qtos(small.part) == {"Qto_FacilityPartBaseQuantities": {"Length": pytest.approx(1334.75)}}


def test_a_mapped_code_on_a_class_its_set_does_not_apply_to_goes_to_coypu_quantities():
    small, _ranges = _small({})
    file = small.skeleton.file
    mast = file.create_entity("IfcColumn", GlobalId=small.skeleton.gid("mast"), PredefinedType="COLUMN")
    record = Quantity(MAST, "base", "structure.wall.face_area", "area", 12.0)
    quantity_sets.write(small.skeleton, _result((record,)), {str(uuid.UUID(MAST)): mast}, {})
    assert _qtos(mast) == {COYPU_QUANTITIES: {"structure.wall.face_area": 12.0}}


def test_a_count_that_is_not_whole_is_a_number_with_its_value():
    small, _ranges = _small({})
    record = Quantity(TRACK, "base", "junction.count", "count", 0.5)
    quantity_sets.write(small.skeleton, _result((record,)), {str(uuid.UUID(TRACK)): small.part}, {})
    (number,) = small.skeleton.file.by_type("IfcQuantityNumber")
    assert number.NumberValue == 0.5 and number.Name == "junction.count"


@dataclass
class _EmptyView:
    """A view of a variant with no entities and no quantities."""

    def project(self):
        return PROJECT

    def variant(self):
        return VariantInfo("5a7e0000-0000-4000-8000-0000000000c1", "Variant B")

    def cursor_revision(self):
        return 3

    def entities(self):
        return ()

    def stages(self):
        return ()

    def terrain_tiles(self, buffer_m):
        return None

    def item_meshes(self):
        return {}

    def quantities(self):
        return None


def test_a_variant_without_quantities_writes_none_and_warns(tmp_path):
    summary = export(_EmptyView(), tmp_path / "empty.ifc", ExportOptions(time=TIME))
    assert [warning.key for warning in summary.warnings] == ["ifc.no_quantities"]
    assert summary.warnings[0].args == {"variant": "Variant B"}
    assert not ifcopenshell.open(str(tmp_path / "empty.ifc")).by_type("IfcElementQuantity")


# --- acceptance 7 on Kralupy --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    from ifc_b_support import build, export_file

    built = build(tmp_path_factory.mktemp("quantity_sets_model"), seeded=20)
    try:
        out = tmp_path_factory.mktemp("quantity_sets_export") / "kralupy_b.ifc"
        reply = export_file(built, out)
        assert reply["warnings"] == []
        yield built, ifcopenshell.open(str(out))
    finally:
        built.close()


def _codes_of(product, set_name: str, quantity: str, candidates: set[str]) -> str:
    """The code a standard quantity was written from, among the entity's codes that map to it."""
    if len(candidates) == 1:
        return next(iter(candidates))
    name = product.Name or ""
    if set_name == "Qto_EarthworksCutBaseQuantities":
        return "earthworks.topsoil" if product.PredefinedType == "TOPSOILREMOVAL" else "earthworks.cut"
    if set_name == "Qto_CourseBaseQuantities" and name.startswith("Course "):
        return f"layer.{name.removeprefix('Course ')}.volume"
    raise AssertionError((product, set_name, quantity, candidates))


def test_on_kralupy_each_entity_and_codes_exported_values_sum_to_its_records(kralupy):
    built, file = kralupy
    stack = built.project.terrain_cache().stack
    heights = None if stack is None else handlers._bare_ground(stack)
    result = compute(quantity_view.snapshot(built.project, heights), built.project.active_variant_id())
    expected: dict[tuple[str, str], float] = defaultdict(float)
    codes_of: dict[str, set[str]] = defaultdict(set)
    for record in result.records:
        entity = str(uuid.UUID(record.entity_id))
        expected[(entity, record.code)] += record.value
        codes_of[entity].add(record.code)
    actual: dict[tuple[str, str], float] = defaultdict(float)
    for product in file.by_type("IfcProduct"):
        sets = element_util.get_psets(product)
        identity = sets.get(COYPU_IDENTITY, {}).get("EntityId")
        quantities = _qtos(product)
        if not quantities:
            continue
        assert identity is not None, product
        entity = str(uuid.UUID(identity))
        for set_name, values in quantities.items():
            for quantity, value in values.items():
                if quantity == "GrossVolume" or quantity.endswith(".net"):
                    continue  # T-322: both volumes of a bed, whatever the measuring rule; checked below
                if set_name == COYPU_QUANTITIES:
                    code = quantity
                else:
                    mapped = {code for code in codes_of[entity] if qto_entry(code) == (set_name, quantity)}
                    code = _codes_of(product, set_name, quantity, mapped)
                actual[(entity, code)] += float(value)
    written = {entity for entity, _code in actual}
    assert len(written) > 50
    kinds = {
        built.project.design[row_id].kind
        for row_id in built.project.design
        if str(uuid.UUID(row_id)) in written
    }
    assert {"alignment_design", "junction", "structure", OBJECT_KIND} <= kinds
    wrong = []
    for key, value in expected.items():
        if key[0] not in written:
            continue
        got = actual.get(key, 0.0)
        if not math.isclose(got, value, rel_tol=RELATIVE, abs_tol=1e-9):
            wrong.append((key, value, got))
    assert not wrong, wrong[:10]
    assert set(actual) <= set(expected)
    # T-322: a bed's gross and net volume are both written, whatever the measuring rule
    beds = [record for record in result.records if record.basis == "included"]
    both = [0.0, 0.0]
    for product in file.by_type("IfcProduct"):
        quantities = _qtos(product)
        both[0] += quantities.get("Qto_CourseBaseQuantities", {}).get("GrossVolume", 0.0)
        own = quantities.get(COYPU_QUANTITIES, {})
        # what no course holds, on the ground a structure clears, stays on the track under its code; a
        # junction's own bed has the same code and no rule, so no `.net` beside it
        both[0] += sum(v for k, v in own.items() if f"{k}.net" in own)
        both[1] += sum(v for k, v in own.items() if k.endswith(".net"))
    assert beds
    assert both[0] == pytest.approx(sum(bed.value for bed in beds), rel=RELATIVE)
    assert both[1] == pytest.approx(sum(bed.other[0].value for bed in beds), rel=RELATIVE)


def test_on_kralupy_the_ranged_volumes_sit_on_their_pieces(kralupy):
    """Mutant B: a split record put whole on the first piece. A cut piece's quantity is near its body's
    volume, not the whole record's."""
    _built, file = kralupy
    checked = 0
    for body in file.by_type("IfcEarthworksCut"):
        if body.PredefinedType != "CUT":
            continue
        qto = _qtos(body).get("Qto_EarthworksCutBaseQuantities")
        if qto is None:
            continue
        (faces,) = body.Representation.Representations[0].Items
        volume = _volume_of(faces.Coordinates.CoordList, faces.CoordIndex)
        assert qto["UndisturbedVolume"] == pytest.approx(volume, rel=0.1, abs=5.0), body.GlobalId
        checked += 1
    assert checked >= 2


def _volume_of(points, indices) -> float:
    local = np.asarray(points, dtype=np.float64)
    local = local - local.mean(axis=0)
    corners = local[np.asarray(indices, dtype=np.int64) - 1]
    return abs(
        float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum()) / 6.0
    )


def test_on_kralupy_a_held_result_is_what_the_export_reads(kralupy, tmp_path):
    """The export takes the project's held result when there is one, so the file and the quantity report
    give the same numbers."""
    built, _file = kralupy
    built.call("quantities.compute", {})
    held = built.project.quantity_results[quantity_jobs._cache_key(built.project)]
    view = snapshot_of(built.project, None)
    assert view.quantities() is held
