"""T-224 A, round 2 item 3: the earthwork solids of a track whose volumes are known, each built on the track's
own fixture. The cut-to-fill track is a level straight track over a plane tilted along it, so its section goes
from fill through to cut; the prismatic track is over a plane at a constant depth below the formation, so
every section is the same and its volume is its area times its length.

The volumes are the quantity engine's records on the same view (T-211), and the bodies are closed.
"""

from __future__ import annotations

import uuid

import numpy as np
import pytest

from coypu_design.quantities.engine import compute
from coypu_design.quantities.view import CorridorFact, EntityFact, TrackFact
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_io_ifc.guid import global_id
from coypu_io_mesh.corridor_solids import earthwork_solids, lobes_xy
from quantity_support import LOADER, SLAB_LENGTH_M, SLAB_SECTION, SLAB_TRACK, SyntheticView
from test_sections import straight, whole

TRACK_LEVEL_M = 200.0
SPACING_M = 10.0
PRISM_DEPTH_M = 1.5
TILT = 0.01
REL_TOLERANCE = 0.02


def _tilted(e, n):  # type: ignore[no-untyped-def]
    """Ground 2 m below the formation at the start, 5 m above it at the end: a fill, then a cut."""
    height = TRACK_LEVEL_M + TILT * (np.asarray(e, dtype=np.float64) - SLAB_LENGTH_M / 2.0)
    return height, np.zeros(len(e), dtype=np.int16)


def _prismatic(e, n):  # type: ignore[no-untyped-def]
    height = np.full(len(e), TRACK_LEVEL_M + PRISM_DEPTH_M)
    return height, np.zeros(len(e), dtype=np.int16)


def _view(ground) -> SyntheticView:  # type: ignore[no-untyped-def]
    alignment = straight(SLAB_LENGTH_M, TRACK_LEVEL_M)
    section = LOADER.load(SLAB_SECTION, source="slab.yaml")
    design = CorridorDesign(alignment, (whole(alignment, section),), heights=ground)
    corridor = sweep(design, spacing_m=SPACING_M)
    return SyntheticView(
        entity_facts=(EntityFact(SLAB_TRACK, "alignment_design", "base", None, None, None, False),),
        track_facts=(TrackFact(SLAB_TRACK, "heavy_rail", alignment.station_start, alignment.station_end),),
        corridor_facts={SLAB_TRACK: CorridorFact(SLAB_TRACK, design, corridor)},
    )


def _volume(vertices: np.ndarray, triangles: np.ndarray) -> float:
    if triangles.size == 0:
        return 0.0
    local = np.asarray(vertices, dtype=np.float64)
    local = local - local.mean(axis=0)
    corners = local[np.asarray(triangles, dtype=np.int64)]
    return float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum() / 6.0)


def _is_closed(triangles: np.ndarray) -> bool:
    if triangles.size == 0:
        return True
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    keys = {}
    for a, b in edges:
        keys[(int(a), int(b))] = keys.get((int(a), int(b)), 0) + 1
    return all(keys.get((b, a), 0) == count for (a, b), count in keys.items())


def _records(view: SyntheticView) -> dict[str, float]:
    result = compute(view, "base", measures=("corridor",))
    return {rec.code: rec.value for rec in result.records if rec.track_id == SLAB_TRACK}


def test_a_cut_to_fill_track_has_its_cut_fill_and_topsoil_within_two_percent_of_the_records():
    view = _view(_tilted)
    corridor = view.corridor(SLAB_TRACK).corridor
    bodies = earthwork_solids(corridor.sections, 0.0, SLAB_LENGTH_M)
    records = _records(view)
    kinds = (("cut", "earthworks.cut"), ("fill", "earthworks.fill"), ("topsoil", "earthworks.topsoil"))
    for kind, code in kinds:
        assert records[code] > 0.0, code
        body = bodies[kind]
        assert _is_closed(body.triangles), kind
        assert _volume(body.vertices, body.triangles) == pytest.approx(records[code], rel=REL_TOLERANCE), kind


def _shoelace(xy: np.ndarray) -> float:
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def test_a_prismatic_cut_is_its_section_area_times_length_to_1e_9():
    view = _view(_prismatic)
    corridor = view.corridor(SLAB_TRACK).corridor
    bodies = earthwork_solids(corridor.sections, 0.0, SLAB_LENGTH_M)
    middle = corridor.sections[len(corridor.sections) // 2]
    cut_lobes, _fill_lobes = lobes_xy(middle)
    section_area = sum(abs(_shoelace(xy)) for xy in cut_lobes)
    assert section_area > 0.0
    body = bodies["cut"]
    assert _is_closed(body.triangles)
    assert _volume(body.vertices, body.triangles) == pytest.approx(section_area * SLAB_LENGTH_M, rel=1e-9)
    assert bodies["fill"].triangles.size == 0


def test_a_prismatic_track_has_the_cut_topsoil_and_no_fill_records_it_is_built_from():
    view = _view(_prismatic)
    corridor = view.corridor(SLAB_TRACK).corridor
    bodies = earthwork_solids(corridor.sections, 0.0, SLAB_LENGTH_M)
    records = _records(view)
    assert records["earthworks.fill"] == 0.0
    assert records["earthworks.cut"] > 0.0
    assert records["earthworks.topsoil"] > 0.0
    for kind, code in (("cut", "earthworks.cut"), ("topsoil", "earthworks.topsoil")):
        assert _is_closed(bodies[kind].triangles), kind
        volume = _volume(bodies[kind].vertices, bodies[kind].triangles)
        assert volume == pytest.approx(records[code], rel=REL_TOLERANCE), kind


def test_a_prismatic_cut_equals_the_engine_record_to_1e_9():
    view = _view(_prismatic)
    corridor = view.corridor(SLAB_TRACK).corridor
    bodies = earthwork_solids(corridor.sections, 0.0, SLAB_LENGTH_M)
    records = _records(view)
    volume = _volume(bodies["cut"].vertices, bodies["cut"].triangles)
    assert volume == pytest.approx(records["earthworks.cut"], rel=1e-9)


def test_the_existing_ground_is_written_once_when_the_first_cut_needs_it_and_each_cut_voids_it():
    import ifcopenshell

    from coypu_io_ifc import spatial
    from coypu_io_ifc.elements_track import Ground, _void
    from coypu_io_ifc.view import ProjectInfo
    from coypu_kernel.messages import MessageError

    file = spatial.new_file(ifcopenshell, "test", "2026-12-15T10:00:00", "ground.ifc")
    info = ProjectInfo(
        id=str(uuid.UUID(int=1)), name="Ground", crs_code=None, height_system=None, base_point=None
    )
    skeleton = spatial.build(file, info, ["heavy_rail"])
    ground = Ground(skeleton)
    assert not file.by_type("IfcGeographicElement")
    host = ground.host()
    assert ground.host() is host
    assert len(file.by_type("IfcGeographicElement")) == 1
    assert host.PredefinedType == "TERRAIN"
    cut = file.create_entity(
        "IfcEarthworksCut", GlobalId=global_id(uuid.UUID(int=2).hex), PredefinedType="CUT"
    )
    _void(skeleton, ground, cut)
    voids = file.by_type("IfcRelVoidsElement")
    assert len(voids) == 1
    assert voids[0].RelatingBuildingElement.GlobalId == host.GlobalId
    assert voids[0].RelatedOpeningElement.GlobalId == cut.GlobalId
    with pytest.raises(MessageError):
        _void(skeleton, None, cut)
