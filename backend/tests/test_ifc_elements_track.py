"""T-224 A, contracts 1 to 3 and the element identity: the track elements of the IFC export on Kralupy
(two tracks, one section region each, and the corridors swept), and the slab's prismatic course.

The export is written once per module. A body is read back from the file, placed by its local
placement, and compared with the backend's world mesh. A volume is the divergence-theorem volume of the body,
taken about its own centroid so that the absolute projected coordinates do not lose digits.
"""

from __future__ import annotations

import uuid
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.measures_track import layer_volume
from coypu_design.track import DEFAULT_SPACING_M, in_chunk, sleeper_grid
from coypu_io_ifc.elements_track import GROUND_PATH
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.guid import global_id_for_path
from coypu_io_ifc.psets import COYPU_IDENTITY
from coypu_io_mesh.corridor_solids import _topsoil_rings, course_solids, earthwork_solids, lobe_boundaries
from coypu_kernel.lrs import frames
from coypu_server import track_detail
from coypu_server.ifc_view import snapshot_of
from quantity_support import LOADER, SLAB_LENGTH_M, SLAB_SECTION, SLAB_TRACK, build_kralupy, slab_view

ifcopenshell = pytest.importorskip("ifcopenshell")

TIME = "2026-12-15T10:00:00"
PIECE_MIN_M = 25.0
PIECE_MAX_M = 250.0
COURSE_TOLERANCE = 0.01
EARTHWORK_TOLERANCE = 0.02
VERTEX_TOLERANCE_M = 1e-6


def volume_of(vertices: np.ndarray, triangles: np.ndarray) -> float:
    """The signed volume of a closed body by the divergence theorem, about its own centroid."""
    local = np.asarray(vertices, dtype=np.float64)
    local = local - local.mean(axis=0)
    corners = local[np.asarray(triangles, dtype=np.int64)]
    return float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() / 6.0)


def is_closed(triangles: np.ndarray) -> bool:
    """Every edge of the body is shared by exactly two triangles."""
    edges: Counter[tuple[int, int]] = Counter()
    for a, b, c in np.asarray(triangles, dtype=np.int64).tolist():
        for u, v in ((a, b), (b, c), (c, a)):
            edges[(min(u, v), max(u, v))] += 1
    return bool(edges) and all(count == 2 for count in edges.values())


def _sum_in(pieces, code: str, kind: str, lo: float, hi: float) -> float:
    total = 0.0
    for piece in pieces:
        if piece.station_from < lo - 1e-9 or piece.station_to > hi + 1e-9:
            continue
        for name, mesh in getattr(piece, kind):
            if name == code:
                total += volume_of(mesh.vertices, mesh.triangles)
    return total


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("elements_track"))
    try:
        view = snapshot_of(model.project, None)
        out: Path = tmp_path_factory.mktemp("export") / "kralupy_track.ifc"
        export(view, out, ExportOptions(time=TIME, sleepers="instances", overwrite=True))
        file = ifcopenshell.open(str(out))
        yield model, view, file
    finally:
        model.close()


_PIECES: dict[tuple[str, str], tuple] = {}


def _materialised(entity, which: str) -> tuple:
    """An entity's pieces as a tuple, built once per export: the callables build them afresh on each call."""
    key = (entity.id, which)
    if key not in _PIECES:
        _PIECES[key] = tuple(getattr(entity, which)())
    return _PIECES[key]


def _track_entities(view):
    return [entity for entity in view.entities() if entity.track_pieces is not None]


def _rail_global_id(project_id: str, design_id: str, key: str, side: str) -> str:
    return global_id_for_path(project_id, f"rail/{design_id}/{key}/{side}")


def _body_in_model(product) -> np.ndarray:
    coords = np.array(
        product.Representation.Representations[0].Items[0].Coordinates.CoordList, dtype=np.float64
    )
    location = np.array(product.ObjectPlacement.RelativePlacement.Location.Coordinates, dtype=np.float64)
    return coords + location


def test_every_track_piece_has_two_rails_and_each_is_a_rail_element(exported):
    model, view, file = exported
    project_id = str(uuid.UUID(view.project().id))
    checked = 0
    for entity in _track_entities(view):
        for piece in _materialised(entity, "track_pieces"):
            for side in ("left", "right"):
                rail = file.by_guid(_rail_global_id(project_id, entity.id, piece.key, side))
                assert rail is not None, f"{entity.id} {piece.key} {side}"
                assert rail.is_a("IfcRail")
                checked += 1
    assert checked > 0
    assert checked == 2 * sum(len(_materialised(entity, "track_pieces")) for entity in _track_entities(view))


def test_every_track_piece_is_between_25_and_250_metres(exported):
    _model, view, _file = exported
    for entity in _track_entities(view):
        pieces = _materialised(entity, "track_pieces")
        assert pieces
        for piece in pieces:
            length = piece.station_to - piece.station_from
            assert PIECE_MIN_M <= length <= PIECE_MAX_M + 1e-9, (entity.id, piece.key, length)


def test_each_rail_body_is_the_world_rail_to_a_micrometre(exported):
    model, view, file = exported
    project_id = str(uuid.UUID(view.project().id))
    base = np.array(view.project().base_point, dtype=np.float64)
    for entity in _track_entities(view):
        for piece in _materialised(entity, "track_pieces"):
            rails = dict(piece.rails)
            for surface, side in (("rail_left", "left"), ("rail_right", "right")):
                product = file.by_guid(_rail_global_id(project_id, entity.id, piece.key, side))
                world = rails[surface].vertices - base
                assert np.max(np.abs(_body_in_model(product) - world)) <= VERTEX_TOLERANCE_M


def test_each_course_volume_is_the_layer_volume_of_its_range_within_one_percent(exported):
    model, view, _file = exported
    records = compute(model.view(), model.project.active_variant_id(), measures=("corridor",)).records
    layers = [
        record for record in records if record.code.startswith("layer.") and record.code.endswith(".volume")
    ]
    assert layers
    for record in layers:
        code = record.code[len("layer.") : -len(".volume")]
        entity = next(item for item in _track_entities(view) if item.id == str(uuid.UUID(record.track_id)))
        volume = _sum_in(
            _materialised(entity, "corridor_pieces"), code, "courses", record.s_from, record.s_to
        )
        assert volume > 0.0, (record.code, record.s_from)
        assert abs(volume - record.value) <= COURSE_TOLERANCE * abs(record.value), (
            record.code,
            volume,
            record.value,
        )


def test_each_earthworks_body_is_closed(exported):
    _model, view, _file = exported
    for entity in _track_entities(view):
        for piece in _materialised(entity, "corridor_pieces"):
            for _name, mesh in piece.earthworks:
                assert mesh.triangles.size == 0 or is_closed(mesh.triangles), (entity.id, piece.key)


def _shoelace(xy: np.ndarray) -> float:
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def test_each_section_lobe_area_is_the_engine_section_area_on_kralupy(exported):
    """The lobes come from the engine's datum, so before fitting their areas are the sections' cut and fill
    areas. One Kralupy section differs by 2.0e-6 m2 (6e-9 of its area), from two engine datum breaks 1.4e-10 m
    apart at offset -3.5; the tolerance is 1e-6 m2, or 1e-8 of the area where that is larger."""
    model, _view, _file = exported
    view = model.view()
    checked = 0
    for entity in view.entities():
        corridor = view.corridor(entity.entity_id)
        if corridor is None or corridor.corridor is None:
            continue
        for section in corridor.corridor.sections:
            cut, fill = lobe_boundaries(section)
            for area, boundaries in ((section.cut_area, cut), (section.fill_area, fill)):
                lobes = sum(abs(_shoelace(b)) for b in boundaries)
                assert abs(lobes - area) <= max(1e-6, 1e-8 * area), (entity.entity_id, section.station)
                checked += 1
    assert checked > 0


def test_each_topsoil_strip_has_the_engine_topsoil_area_on_kralupy(exported):
    """T-247: the topsoil strip's area is the engine's, whatever the reduction keeps of the ground line, since
    both of its lines share the kept offsets."""
    model, _view, _file = exported
    view = model.view()
    checked = 0
    for entity in view.entities():
        corridor = view.corridor(entity.entity_id)
        if corridor is None or corridor.corridor is None:
            continue
        sections = corridor.corridor.sections
        for section, ring in zip(sections, _topsoil_rings(sections), strict=True):
            if ring is None:
                continue
            area = abs(_shoelace(ring.outline))
            assert abs(area - section.topsoil_area) <= 1e-9 * section.topsoil_area, (
                entity.entity_id,
                section.station,
            )
            checked += 1
    assert checked > 0


def test_each_earthworks_volume_is_the_record_within_two_percent_on_kralupy(exported):
    model, view, _file = exported
    records = compute(model.view(), model.project.active_variant_id(), measures=("corridor",)).records
    for code in ("earthworks.cut", "earthworks.fill"):
        for record in (item for item in records if item.code == code):
            entity = next(
                item for item in _track_entities(view) if item.id == str(uuid.UUID(record.track_id))
            )
            name = code.split(".", 1)[1]
            volume = _sum_in(
                _materialised(entity, "corridor_pieces"), name, "earthworks", record.s_from, record.s_to
            )
            if record.value == 0.0:
                assert abs(volume) <= 1e-9
                continue
            assert abs(volume - record.value) <= EARTHWORK_TOLERANCE * abs(record.value), (
                code,
                volume,
                record.value,
            )


def test_a_prismatic_course_volume_is_the_layer_volume_to_1e_9():
    view = slab_view()
    corridor = view.corridor(SLAB_TRACK).corridor
    section = LOADER.load(SLAB_SECTION, source="slab.yaml")
    areas = {area.code: tuple(area.points) for area in section.areas}
    solids = course_solids(corridor.sections, areas, 0.0, SLAB_LENGTH_M)
    assert set(solids) == set(areas)
    for code, points in areas.items():
        expected = layer_volume(corridor.sections, points, code)
        volume = volume_of(solids[code].vertices, solids[code].triangles)
        assert volume == pytest.approx(expected, rel=1e-9)


def test_a_prismatic_earthworks_body_is_closed():
    view = slab_view()
    corridor = view.corridor(SLAB_TRACK).corridor
    bodies = earthwork_solids(corridor.sections, 0.0, SLAB_LENGTH_M)
    assert set(bodies) == {"cut", "fill", "topsoil"}
    for body in bodies.values():
        assert body.triangles.size == 0 or is_closed(body.triangles)


def test_the_sleepers_of_each_piece_are_the_golden_rule_stations_of_its_range(exported):
    model, view, file = exported
    project_id = str(uuid.UUID(view.project().id))
    for entity in _track_entities(view):
        alignment = entity.alignment
        stations = sleeper_grid(alignment.station_start, alignment.station_end, DEFAULT_SPACING_M)
        ranges = track_detail.ranges_of(model.project, entity.id, alignment)
        assert {item.spacing_m for item in ranges} == {DEFAULT_SPACING_M}
        for piece in _materialised(entity, "track_pieces"):
            last = piece.station_to >= alignment.station_end - 1e-9
            wanted = stations[in_chunk(stations, piece.station_from, piece.station_to, last)]
            assert len(piece.sleepers) == len(wanted), (entity.id, piece.key)
            if len(wanted) == 0:
                continue
            product = file.by_guid(global_id_for_path(project_id, f"sleepers/{entity.id}/{piece.key}"))
            assert product is not None
            assert len(product.Representation.Representations[0].Items) == len(wanted)
            fr = frames(alignment, wanted[:1], alignment.cant.pivot)
            expected = (
                fr.origin[0] - track_detail.range_at(ranges, float(wanted[0])).sleeper_drop_m * fr.up[0]
            )
            assert np.max(np.abs(np.array(piece.sleepers[0].origin) - expected)) <= VERTEX_TOLERANCE_M


def test_every_element_carries_the_entity_id_of_an_entity_of_the_variant(exported):
    _model, view, file = exported
    variant_ids = {entity.id for entity in view.entities()}
    elements = file.by_type("IfcElement")
    assert elements
    ground_id = global_id_for_path(str(uuid.UUID(view.project().id)), GROUND_PATH)
    for element in elements:
        if element.GlobalId == ground_id:
            continue
        entity_ids = []
        for relation in element.IsDefinedBy or ():
            if not relation.is_a("IfcRelDefinesByProperties"):
                continue
            definition = relation.RelatingPropertyDefinition
            if not definition.is_a("IfcPropertySet") or definition.Name != COYPU_IDENTITY:
                continue
            values = {prop.Name: prop.NominalValue.wrappedValue for prop in definition.HasProperties}
            entity_ids.append(values.get("EntityId"))
        assert len(entity_ids) == 1, (element.is_a(), element.Name)
        assert entity_ids[0] in variant_ids, (element.is_a(), element.Name, entity_ids[0])
