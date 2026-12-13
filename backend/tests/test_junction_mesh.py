"""T-187 criterion 5: junction meshes, and the main track's rails left out inside a junction's extent.

A junction's rails and bearers are built on the main track's `lrs.frames`, so on a canted curve its rail heads
lie in the track plane those frames give. The main track's own rails stop at the extent (the ballast runs
through), and placing a junction re-bakes only the track-mesh chunks its extent touches (T-185's cache)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import curve_stations
from coypu_io_mesh import track
from coypu_io_mesh.junction_mesh import BEARER, MATERIALS, junction_mesh
from coypu_kernel.lrs import frames
from coypu_server import junction_core, junction_views
from coypu_server.session import Session
from fixtures.synthetic.junctions import STRAIGHT_STATION, kralupy_tracks, place
from fixtures.synthetic.placement import call, kralupy, ok, refused

TURNOUT = "heavy_rail_turnout_r500_1in12"
CURVED_TURNOUT = "heavy_rail_turnout_r190_1in7_5"  # may be bent onto a main arc of 600 m or more
CROSSOVER = "heavy_rail_crossover_r300_1in9"
CANT_MM = 80.0
PLANE_TOL_M = 1e-6
RAIL_SURFACES = ("rail_left", "rail_right")


def _project(session: Session):
    project = session.project
    assert project is not None
    return project


@pytest.fixture
def sweeps(monkeypatch) -> list[int]:
    """Counts every profile sweep `coypu_io_mesh.track` makes: the one place it bakes geometry (T-185)."""
    calls: list[int] = []
    real = track.sweep_profile

    def counted(profile, fr):
        calls.append(len(fr))
        return real(profile, fr)

    monkeypatch.setattr(track, "sweep_profile", counted)
    return calls


async def _canted_arc(session: Session, design: str) -> tuple[float, float]:
    """Cant on the first arc of Kralupy's design that the curved family may sit on; its (start, end)."""
    project = _project(session)
    entry = project.design_entry(design)
    assert entry is not None
    evaluation = junction_core.evaluation(project, entry)
    horizontal = evaluation.alignment.horizontal
    for k in range(1, len(entry.design.pis) - 1):
        radius = entry.design.pis[k].radius
        if radius is None or radius < 600.0:
            continue
        ts, st = curve_stations(evaluation, k)
        arcs = [
            (float(horizontal.stations[i]), float(horizontal.stations[i + 1]))
            for i, segment in enumerate(horizontal.segments)
            if segment.kind == "arc" and ts <= horizontal.stations[i] < st
        ]
        if arcs and arcs[0][1] - arcs[0][0] >= 150.0:
            await ok(
                session,
                "design.edit",
                {"design_id": design, "edit": {"kind": "set_cant", "pi_index": k, "cant_mm": CANT_MM}},
            )
            return arcs[0]
    raise AssertionError("Kralupy has no arc of 600 m or more that is 150 m long")


async def test_the_rails_of_a_turnout_on_a_canted_curve_lie_in_the_track_plane(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    lo, hi = await _canted_arc(session, design)
    station = (lo + hi) / 2.0
    project = _project(session)
    main = junction_core.evaluation(project, project.design_entry(design)).alignment
    roll = float(frames(main, np.array([station])).roll[0])
    assert abs(roll) > 0.01  # the plane is tilted, so lying in it is not the level case
    placed = await place(session, CURVED_TURNOUT, design, station, hand="left")
    assert placed["status"] == "ok"
    _row, record = junction_core.row_of(project, placed["junction_id"])
    solved = junction_core.solve_record(project, placed["junction_id"], record)
    mesh = junction_mesh(
        solved.main,
        solved.solution.components,
        junction_views.rail_sides(project, solved),
        head_width_m=solved.family.family.rail.head_width_m,
    )
    k = 10  # the rail profile's points; its first two are the head top's corners, at z = 0
    rail_triangles = mesh.material != MATERIALS.index(BEARER)
    rail_vertices = int(mesh.indices.reshape(-1, 3)[rail_triangles].max()) + 1
    rings = np.arange(rail_vertices).reshape(-1, k)
    heads = rings[:, :2].reshape(-1)
    vertices, stations = mesh.vertices[heads], mesh.uvs[heads, 1]
    fr = frames(solved.main, stations)
    height = np.einsum("ij,ij->i", vertices - fr.origin, fr.up)
    assert np.max(np.abs(height)) <= PLANE_TOL_M, float(np.max(np.abs(height)))
    # and the plane is the canted one: the same points measured from the level plane are well off it
    level = np.abs(vertices[:, 2] - fr.origin[:, 2])
    assert float(np.max(level)) > 0.01


def _rail_stations(blobs: dict[str, np.ndarray], chunk: int) -> np.ndarray:
    return np.concatenate(
        [blobs[f"uvs_{chunk}_{surface}"][:, 1].astype(np.float64) for surface in RAIL_SURFACES]
    )


async def _extent(session: Session, junction_id: str, design: str) -> dict:
    junction = (await ok(session, "junction.get", {"id": junction_id}))["junction"]
    return next(e for e in junction["extent"] if e["track"] == design)


async def _chunks_over(session: Session, design: str, lo: float, hi: float) -> list[int]:
    listed = await ok(session, "alignment.track_mesh", {"alignment_id": design, "metadata_only": True})
    return sorted(
        {c["chunk_index"] for c in listed["chunks"] if c["station_start"] < hi and c["station_end"] > lo}
    )


async def test_the_main_track_rails_are_absent_inside_the_extent_and_the_ballast_kept(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    placed_lo, placed_hi = STRAIGHT_STATION, STRAIGHT_STATION + 51.0
    chunks = await _chunks_over(session, design, placed_lo, placed_hi)
    assert len(chunks) == 1
    chunk = chunks[0]
    _before, blobs = await call(
        session, "alignment.track_mesh", {"alignment_id": design, "chunk_index": chunk}
    )
    rails = _rail_stations(blobs, chunk)
    assert np.any((rails > placed_lo + 1.0) & (rails < placed_hi - 1.0))  # rails run there before

    placed = await place(session, TURNOUT, design, STRAIGHT_STATION, hand="left")
    extent = await _extent(session, placed["junction_id"], design)
    lo, hi = extent["station_start"], extent["station_end"]
    assert lo == STRAIGHT_STATION and hi > lo + 40.0
    after, blobs = await call(session, "alignment.track_mesh", {"alignment_id": design, "chunk_index": chunk})
    assert [list(r) for r in after["excluded"]] == [[lo, hi]]
    rails = _rail_stations(blobs, chunk)
    assert not np.any((rails > lo + 1e-9) & (rails < hi - 1e-9))
    assert np.any(rails >= hi) and np.any(np.isclose(rails, hi, atol=1e-6))  # they start again at its end
    ballast = blobs[f"uvs_{chunk}_ballast"][:, 1].astype(np.float64)
    assert np.any((ballast > lo + 1.0) & (ballast < hi - 1.0))
    for info in after["chunks"]:
        suffix = f"{info['chunk_index']}_{info['surface']}"
        assert blobs[f"vertices_{suffix}"].shape == (info["vertex_count"], 3)
        assert blobs[f"indices_{suffix}"].shape == (info["index_count"],)

    leg = next(iter(placed["legs"].values()))
    on_leg, _ = await call(session, "alignment.track_mesh", {"alignment_id": leg, "metadata_only": True})
    assert len(on_leg["excluded"]) == 1  # a generated leg's own rails are the junction's

    await ok(session, "history.undo")
    undone, blobs = await call(
        session, "alignment.track_mesh", {"alignment_id": design, "chunk_index": chunk}
    )
    assert list(undone["excluded"]) == []
    rails = _rail_stations(blobs, chunk)
    assert np.any((rails > lo + 1.0) & (rails < hi - 1.0))


async def test_placing_a_junction_rebakes_only_the_chunks_it_touches(tmp_path, sweeps):
    session, design = await kralupy(tmp_path / "k.coypub")
    project = _project(session)
    listed = await ok(session, "alignment.track_mesh", {"alignment_id": design, "metadata_only": True})
    every = sorted({c["chunk_index"] for c in listed["chunks"]})
    await ok(session, "alignment.track_mesh", {"alignment_id": design, "chunk_indices": every})
    held = project.track_meshes.chunk_count()
    assert held == len(every)

    placed = await place(session, TURNOUT, design, STRAIGHT_STATION, hand="left")
    extent = await _extent(session, placed["junction_id"], design)
    touched = await _chunks_over(session, design, extent["station_start"], extent["station_end"])
    assert touched == [math.floor((STRAIGHT_STATION - listed["chunks"][0]["station_start"]) / 250.0)]
    sweeps.clear()
    await ok(session, "alignment.track_mesh", {"alignment_id": design, "chunk_indices": every})
    assert project.track_meshes.chunk_count() == held + len(touched)  # T-185's counter: one new chunk
    assert len(sweeps) == 3 * len(touched)  # its ballast and one run of each rail past the extent


async def test_junction_mesh_blobs_agree_with_their_counts_and_wind_clockwise(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION, hand="left")
    reply, blobs = await call(session, "junction.mesh", {"id": placed["junction_id"]})
    assert reply["junction_id"] == placed["junction_id"]
    assert tuple(reply["materials"]) == MATERIALS
    (chunk,) = reply["chunks"]
    vertices = blobs["vertices_0"]
    assert vertices.dtype == np.float32 and vertices.shape == (chunk["vertex_count"], 3)
    assert blobs["normals_0"].shape == vertices.shape
    assert blobs["uvs_0"].shape == (chunk["vertex_count"], 2)
    indices = blobs["indices_0"]
    assert indices.dtype == np.dtype("<i4") and indices.shape == (chunk["index_count"],)
    assert int(indices.min()) >= 0 and int(indices.max()) < chunk["vertex_count"]
    material = blobs["material_0"]
    assert material.dtype == np.dtype("<u2") and len(material) * 3 == len(indices)
    assert set(material.tolist()) >= {MATERIALS.index(BEARER), MATERIALS.index("stock")}
    assert float(np.max(np.abs(vertices))) < 100.0  # tile-local

    v = vertices.astype(np.float64)
    n = blobs["normals_0"].astype(np.float64)
    tri = indices.reshape(-1, 3)
    face = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
    agreement = np.sum(face * n[tri[:, 0]], axis=1)
    bearers = material == MATERIALS.index(BEARER)
    assert np.all(agreement[bearers] < 0.0)  # a box face's normal is exact: clockwise from outside
    assert np.mean(agreement[~bearers] < 0.0) > 0.95  # a rail's normals are averaged at its corners


async def test_an_unknown_junction_has_no_mesh(tmp_path):
    session, _design = await kralupy(tmp_path / "k.coypub")
    error = await refused(session, "junction.mesh", {"id": "no-such-junction"})
    assert error.key == "junction.unknown"
    assert error.message_args == {"id": "no-such-junction"}


async def test_a_crossovers_rail_sides_project_only_the_stretch_it_covers(tmp_path, monkeypatch):
    """T-188: a rail's side is found on the stretch of its track the junction covers, not on the whole track,
    so a crossover's mesh between Kralupy's design and its parallel no longer takes about 25 s; the sides are
    those the whole track gives."""
    session, design, parallel = await kralupy_tracks(tmp_path / "k.coypub")
    placed = await place(session, CROSSOVER, design, STRAIGHT_STATION, hand="left", second=parallel)
    project = _project(session)
    _row, record = junction_core.row_of(project, placed["junction_id"])
    solved = junction_core.solve_record(project, placed["junction_id"], record)
    projected: list[int] = []
    real = junction_views.project_xy

    def counting(alignment, xy, *args, **kwargs):
        projected.append(len(np.atleast_2d(xy)))
        return real(alignment, xy, *args, **kwargs)

    monkeypatch.setattr(junction_views, "project_xy", counting)
    sides = junction_views.rail_sides(project, solved)
    near = max(projected)
    with monkeypatch.context() as whole:
        whole.setattr(junction_views, "_CENTRE_MARGIN_M", math.inf)
        projected.clear()
        assert junction_views.rail_sides(project, solved) == sides
    assert max(projected) > 20 * near  # the whole parallel track is kilometres long; its stretch is not
