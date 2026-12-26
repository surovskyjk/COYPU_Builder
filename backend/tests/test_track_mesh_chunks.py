"""T-185: chunk-local track-mesh baking, a chunk list that bakes no geometry, several chunks per request, and
the cache of baked chunks keyed by the alignment's content.

The reference bake below is the whole-corridor algorithm `docs/data-contracts/track-mesh.md` documents,
written out apart from `coypu_io_mesh.track`: every chunk that `bake_track_chunks` bakes alone, and every
chunk of `bake_track_mesh`, must be bit-identical to it.
"""

from __future__ import annotations

import importlib.util
import inspect
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment.alignment_design import evaluate
from coypu_design.track.types import TrackRange, default_range
from coypu_io_mesh import track
from coypu_io_mesh.profiles import ballast_profile, rail_profile
from coypu_io_mesh.sweep import sweep_profile, tube_indices
from coypu_io_mesh.track import (
    MeshChunk,
    bake_track_chunks,
    bake_track_mesh,
    range_ballast,
    range_rails,
    track_mesh_layout,
)
from coypu_kernel.crs import BasePoint, points_to_godot, vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import CantProfile, RotationPivot
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment
from coypu_kernel.lrs import frames
from coypu_kernel.sampling import bake_stations
from coypu_server import handlers
from coypu_server.app import serve
from coypu_server.errors import ProtocolError
from coypu_server.session import AlignmentEntry, Session
from coypu_server.track_mesh_cache import TrackMeshCache, layout_key
from fixtures.synthetic.project_samples import clothoid_alignment
from fixtures.synthetic.project_wire import KRALUPY_COYPU, Client, _kralupy
from timing_budget import assert_within_budget, measuring, timing_scale

ROOT = Path(__file__).resolve().parents[2]
CZ_PACK = ROOT / "backend" / "packages" / "design" / "src" / "coypu_design" / "packs" / "cz_rail"
CZ_DOUBLE = CZ_PACK / "sections" / "cz_hr_double_60e2_b91s1.yaml"
SURFACES = ("rail_left", "rail_right", "ballast")
BLOB_FIELDS = ("vertices", "normals", "uvs", "indices")

CHUNK_LIST_BUDGET_MS = 10.0
ONE_CHUNK_BUDGET_MS = 30.0
SPAN_CHUNKS_BUDGET_MS = 150.0
BUDGET_STEPS = 20


def _make_golden_module():
    spec = importlib.util.spec_from_file_location("make_golden_under_test", ROOT / "tools" / "make_golden.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def synthetic_alignments():
    maker = _make_golden_module()
    designs = (maker._synthetic_symmetric(), maker._synthetic_asymmetric(), maker._synthetic_transitions())
    return {design.name: evaluate(design) for design in designs}


# --- the reference: the whole-corridor bake, chunk by chunk ------------------------------------------------


def _reference_bake(
    alignment, chunk_length_m: float, spacing_m: float, pivot=None, sleepers: TrackRange | None = None
) -> list[MeshChunk]:
    pivot = pivot or alignment.cant.pivot
    gauge_mm = alignment.cant.gauge_mm
    s0, s1 = alignment.station_start, alignment.station_end
    count = max(1, int(np.ceil((s1 - s0) / chunk_length_m)))
    if count > 1 and (s1 - s0) - (count - 1) * chunk_length_m < spacing_m:
        count -= 1
    boundaries = s0 + np.arange(count + 1, dtype=np.float64) * chunk_length_m
    boundaries[-1] = s1
    boundaries = np.clip(boundaries, s0, s1)
    merged = np.union1d(bake_stations(alignment, spacing_m, 0.002), boundaries)
    stations = merged[np.concatenate([[True], np.diff(merged) > 1e-9])]
    left, right = rail_profile(gauge_mm) if sleepers is None else range_rails(gauge_mm, sleepers)
    ballast = ballast_profile(gauge_mm) if sleepers is None else range_ballast(gauge_mm, sleepers)
    profiles = (("rail_left", left), ("rail_right", right), ("ballast", ballast))

    chunks = []
    for index in range(count):
        s_lo, s_hi = float(boundaries[index]), float(boundaries[index + 1])
        chunk_stations = stations[(stations >= s_lo - 1e-9) & (stations <= s_hi + 1e-9)].copy()
        chunk_stations[0] = s_lo
        chunk_stations[-1] = s_hi
        fr = frames(alignment, chunk_stations, pivot)
        tile_origin = np.round(frames(alignment, np.array([(s_lo + s_hi) / 2.0]), pivot).origin[0])
        for surface, profile in profiles:
            vertices, normals, uvs = sweep_profile(profile, fr)
            triangles = (
                tube_indices(len(fr), profile.points.shape[0]).reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)
            )
            chunks.append(
                MeshChunk(
                    chunk_index=index,
                    station_start=s_lo,
                    station_end=s_hi,
                    tile_origin=tile_origin,
                    vertices=vector_to_godot(vertices - tile_origin, dtype=np.float32),
                    normals=vector_to_godot(normals, dtype=np.float32),
                    uvs=uvs.astype(np.float32),
                    indices=triangles,
                    surface=surface,
                )
            )
    return chunks


def _identical(a: MeshChunk, b: MeshChunk) -> bool:
    scalars = ("chunk_index", "station_start", "station_end", "surface")
    if any(getattr(a, name) != getattr(b, name) for name in scalars):
        return False
    for name in ("tile_origin", "vertices", "normals", "uvs", "indices"):
        x, y = getattr(a, name), getattr(b, name)
        if x.dtype != y.dtype or x.shape != y.shape or x.tobytes() != y.tobytes():
            return False
    return True


def _assert_each_chunk_alone_matches(alignment, chunk_length_m: float, spacing_m: float, pivot=None) -> int:
    reference = _reference_bake(alignment, chunk_length_m, spacing_m, pivot)
    whole = bake_track_mesh(alignment, chunk_length_m=chunk_length_m, spacing_m=spacing_m, pivot=pivot)
    layout = track_mesh_layout(alignment, chunk_length_m=chunk_length_m, spacing_m=spacing_m, pivot=pivot)
    assert layout.chunk_count * len(SURFACES) == len(reference) == len(whole)
    alone = [chunk for index in range(layout.chunk_count) for chunk in bake_track_chunks(layout, [index])]
    for expected, from_whole, from_alone in zip(reference, whole, alone, strict=True):
        where = (expected.chunk_index, expected.surface)
        assert _identical(expected, from_whole), where
        assert _identical(expected, from_alone), where
    return layout.chunk_count


def test_each_kralupy_chunk_baked_alone_is_bit_identical_to_the_whole_bake(kralupy):
    """Item 1: every chunk of Kralupy, at the client's 250 m and at 100 m about the low rail."""
    assert _assert_each_chunk_alone_matches(kralupy.alignment, 250.0, 1.0) == 73
    assert _assert_each_chunk_alone_matches(kralupy.alignment, 100.0, 1.0, RotationPivot.LOW_RAIL) == 182


@pytest.mark.parametrize("name", ["synthetic symmetric", "synthetic asymmetric", "synthetic transitions"])
def test_each_synthetic_golden_chunk_baked_alone_is_bit_identical_to_the_whole_bake(
    synthetic_alignments, name
):
    """Item 1: every chunk of the three synthetic designs of `alignment_design.json`."""
    alignment = synthetic_alignments[name]
    assert _assert_each_chunk_alone_matches(alignment, 250.0, 1.0) > 1
    assert _assert_each_chunk_alone_matches(alignment, 100.0, 1.0, RotationPivot.LOW_RAIL) > 1


def test_each_tram_chunk_baked_alone_is_bit_identical_to_the_whole_bake(tram_alignments):
    for alignment in tram_alignments.values():
        assert _assert_each_chunk_alone_matches(alignment, 100.0, 1.0) >= 1


def test_chunks_come_in_the_order_asked_and_an_unknown_index_is_named(kralupy):
    layout = track_mesh_layout(kralupy.alignment)
    picked = bake_track_chunks(layout, [7, 2])
    assert [(c.chunk_index, c.surface) for c in picked] == [(7, s) for s in SURFACES] + [
        (2, s) for s in SURFACES
    ]
    with pytest.raises(IndexError, match="73, -1"):
        bake_track_chunks(layout, [3, 73, -1])


def _straight(length_m: float) -> Alignment:
    """A level straight of `length_m` from station 0, with no cant."""
    horizontal = HorizontalAlignment((Line(0.0, 0.0, 0.0, length_m),), station_start=0.0)
    vertical = VerticalAlignment(np.array([0.0, horizontal.station_end]), np.array([200.0, 200.0]))
    cant = CantProfile(np.array([0.0, horizontal.station_end]), np.array([0.0, 0.0]))
    return Alignment(horizontal, vertical, cant, name="straight")


SPACING_M = 1.0  # the chunker's sampling step, `spacing_m`: a remainder shorter than it is folded


@pytest.mark.parametrize(
    ("length_m", "chunks", "last_m"),
    [(250.0, 1, 250.0), (250.0 + 1e-10, 1, 250.0 + 1e-10), (250.0 + SPACING_M, 2, SPACING_M)],
)
def test_a_remainder_shorter_than_the_sampling_step_is_folded_into_the_last_chunk(length_m, chunks, last_m):
    """T-254 contract 9 (F279): a track 1e-10 m longer than a chunk is one chunk of 250.0000000001 m, never a
    second chunk of one ring with no triangle; a remainder of a full sampling step keeps its own chunk."""
    alignment = _straight(length_m)
    assert alignment.station_end == pytest.approx(length_m, abs=1e-12)
    layout = track_mesh_layout(alignment, chunk_length_m=250.0, spacing_m=SPACING_M)
    assert layout.chunk_count == chunks
    s_lo, s_hi = layout.station_range(chunks - 1)
    assert s_hi == alignment.station_end
    assert s_hi - s_lo == pytest.approx(last_m, abs=1e-9)
    baked = bake_track_mesh(alignment, chunk_length_m=250.0, spacing_m=SPACING_M)
    assert len(baked) == chunks * len(SURFACES)
    assert all(len(chunk.indices) > 0 for chunk in baked), [(c.chunk_index, c.surface) for c in baked]
    assert _assert_each_chunk_alone_matches(alignment, 250.0, SPACING_M) == chunks


# --- item 2: the layout bakes no geometry, and its counts are exact ----------------------------------------


def test_layout_counts_station_ranges_and_tile_origins_equal_the_bake(kralupy, synthetic_alignments):
    for alignment in (kralupy.alignment, *synthetic_alignments.values()):
        layout = track_mesh_layout(alignment)
        baked = bake_track_mesh(alignment)
        for chunk in baked:
            counts = {surface: (v, i) for surface, v, i in layout.surface_counts(chunk.chunk_index)}
            assert counts[chunk.surface] == (len(chunk.vertices), len(chunk.indices))
            assert layout.station_range(chunk.chunk_index) == (chunk.station_start, chunk.station_end)
            assert layout.tile_origins[chunk.chunk_index].tobytes() == chunk.tile_origin.tobytes()


@pytest.fixture
def sweeps(monkeypatch) -> list[int]:
    """Counts every profile sweep `coypu_io_mesh.track` makes: the one place it bakes geometry."""
    calls: list[int] = []
    real = track.sweep_profile

    def counted(profile, fr):
        calls.append(len(fr))
        return real(profile, fr)

    monkeypatch.setattr(track, "sweep_profile", counted)
    return calls


def test_the_layout_sweeps_no_profile(kralupy, sweeps):
    layout = track_mesh_layout(kralupy.alignment)
    assert layout.chunk_count == 73
    assert sweeps == []
    bake_track_chunks(layout, [0])
    assert len(sweeps) == len(SURFACES)  # the spy sees a bake


# --- the wire method, in process ----------------------------------------------------------------------------


async def _call(session: Session, method: str, params: dict[str, Any] | None = None):
    outcome = handlers.DISPATCH[method](session, params)
    if inspect.isawaitable(outcome):
        outcome = await outcome
    return outcome


async def _kralupy_design(session: Session) -> tuple[str, str]:
    """A project with Kralupy imported and a design derived from it: the alignment id and the design id."""
    await _call(session, "project.new", {"crs": "EPSG:5514"})
    await _call(session, "import.coypu", {"path": str(KRALUPY_COYPU)})
    project = session.project
    assert project is not None
    alignment_id = next(iter(project.alignments))
    derived, _ = await _call(session, "design.derive", {"alignment_id": alignment_id})
    assert derived["stored"] is True, derived["report"]
    return alignment_id, derived["design_id"]


def _session() -> Session:
    return Session(session_id="t185", expected_token=None, hello_received=True)


def _blob_bytes(blobs: dict[str, np.ndarray]) -> dict[str, bytes]:
    return {name: array.tobytes() for name, array in blobs.items()}


def _default_track(alignment) -> TrackRange:
    """The one range of a track with no section, which the wire method draws (T-279)."""
    return default_range(alignment.station_start, alignment.station_end, alignment.mode.value)


def _expected_blobs(session: Session, design_id: str, chunk_index: int) -> dict[str, bytes]:
    """The chunk baked fresh from the design the project holds now, with no cache."""
    project = session.project
    assert project is not None
    alignment = evaluate(project.design_entry(design_id).design)
    blobs = {}
    for chunk in _reference_bake(alignment, 250.0, 1.0, sleepers=_default_track(alignment)):
        if chunk.chunk_index != chunk_index:
            continue
        suffix = f"{chunk.chunk_index}_{chunk.surface}"
        for name in BLOB_FIELDS:
            blobs[f"{name}_{suffix}"] = getattr(chunk, name).tobytes()
    return blobs


def _move_pi_1(design_id: str, e: float, n: float) -> dict[str, Any]:
    """A move_pi of PI 1 to (e, n), keeping the chainage, as the editor's drag commits it."""
    return {
        "design_id": design_id,
        "edit": {"kind": "move_pi", "index": 1, "e": e, "n": n},
        "keep_chainage": True,
    }


def _pi_1(session: Session, design_id: str) -> tuple[float, float]:
    project = session.project
    assert project is not None
    pi = project.design_entry(design_id).design.pis[1]
    return pi.e, pi.n


async def test_a_stale_chunk_is_never_served_after_an_edit_or_an_undo():
    """Item 4: the chunk under the edit, and the chunk list, after an edit and after its undo, are the ones
    a fresh bake of the design gives; the first fetch after the undo is served from the cache."""
    session = _session()
    _, design_id = await _kralupy_design(session)
    params = {"alignment_id": design_id, "chunk_index": 0}
    meta_params = {"alignment_id": design_id, "metadata_only": True}

    meta_before, _ = await _call(session, "alignment.track_mesh", meta_params)
    _, before = await _call(session, "alignment.track_mesh", params)
    assert _blob_bytes(before) == _expected_blobs(session, design_id, 0)

    e, n = _pi_1(session, design_id)
    edited, _ = await _call(session, "design.edit", _move_pi_1(design_id, e - 40.0, n))
    assert edited["span"]["after_start"] <= 250.0
    _, after_edit = await _call(session, "alignment.track_mesh", params)
    assert _blob_bytes(after_edit) == _expected_blobs(session, design_id, 0)
    assert _blob_bytes(after_edit) != _blob_bytes(before)
    meta_edit, _ = await _call(session, "alignment.track_mesh", meta_params)
    assert meta_edit != meta_before

    await _call(session, "history.undo")
    project = session.project
    assert project is not None
    held = project.track_meshes.chunk_count()
    _, after_undo = await _call(session, "alignment.track_mesh", params)
    assert project.track_meshes.chunk_count() == held  # served from the cache, not baked again
    assert _blob_bytes(after_undo) == _blob_bytes(before) == _expected_blobs(session, design_id, 0)
    meta_undo, _ = await _call(session, "alignment.track_mesh", meta_params)
    assert meta_undo == meta_before

    await _call(session, "history.redo")
    _, after_redo = await _call(session, "alignment.track_mesh", params)
    assert _blob_bytes(after_redo) == _blob_bytes(after_edit)


async def test_an_import_replaced_under_the_same_id_is_never_served_stale():
    """Item 4 for an import: its key is its content, so a different alignment under the same id is baked
    afresh, and the same content under a new object finds the chunks it had."""
    session = _session()
    await _call(session, "project.new", {"crs": "EPSG:5514"})
    project = session.project
    assert project is not None
    original = clothoid_alignment()
    project.alignments["a"] = AlignmentEntry(original)
    params = {"alignment_id": "a", "chunk_index": 0}
    _, first = await _call(session, "alignment.track_mesh", params)

    shifted = replace(original, cant=replace(original.cant, cant_mm=np.array([0.0, 40.0])))
    project.alignments["a"] = AlignmentEntry(shifted)
    _, second = await _call(session, "alignment.track_mesh", params)
    assert _blob_bytes(second) != _blob_bytes(first)
    expected = {
        f"{name}_0_{chunk.surface}": getattr(chunk, name).tobytes()
        for chunk in _reference_bake(shifted, 250.0, 1.0, sleepers=_default_track(shifted))
        if chunk.chunk_index == 0
        for name in BLOB_FIELDS
    }
    assert _blob_bytes(second) == expected

    project.alignments["a"] = AlignmentEntry(replace(original))
    held = project.track_meshes.chunk_count()
    _, third = await _call(session, "alignment.track_mesh", params)
    assert project.track_meshes.chunk_count() == held
    assert _blob_bytes(third) == _blob_bytes(first)


async def test_the_chunk_list_bakes_no_geometry(sweeps):
    """Item 2: `metadata_only` lists every chunk with exact counts and sweeps no profile; a chunk request
    then sweeps exactly its three surfaces."""
    session = _session()
    _, design_id = await _kralupy_design(session)
    listed, blobs = await _call(
        session, "alignment.track_mesh", {"alignment_id": design_id, "metadata_only": True}
    )
    assert blobs == {}
    assert sweeps == []
    assert len(listed["chunks"]) == 73 * len(SURFACES)

    picked, picked_blobs = await _call(
        session, "alignment.track_mesh", {"alignment_id": design_id, "chunk_indices": [4, 9]}
    )
    assert len(sweeps) == 2 * len(SURFACES)
    by_key = {(c["chunk_index"], c["surface"]): c for c in listed["chunks"]}
    for info in picked["chunks"]:
        assert by_key[(info["chunk_index"], info["surface"])] == info
        suffix = f"{info['chunk_index']}_{info['surface']}"
        assert picked_blobs[f"vertices_{suffix}"].shape == (info["vertex_count"], 3)
        assert picked_blobs[f"indices_{suffix}"].shape == (info["index_count"],)


async def test_chunk_indices_returns_those_chunks_ascending_and_equal_to_single_pages():
    """Item 3: one request for several chunks gives each chunk's entries and blobs exactly as its own page
    does, ascending and without repeats."""
    session = _session()
    await _call(session, "project.new", {"crs": "EPSG:5514"})
    await _call(session, "import.coypu", {"path": str(KRALUPY_COYPU)})
    project = session.project
    assert project is not None
    alignment_id = next(iter(project.alignments))

    many, many_blobs = await _call(
        session, "alignment.track_mesh", {"alignment_id": alignment_id, "chunk_indices": [11, 3, 11, 0]}
    )
    assert [c["chunk_index"] for c in many["chunks"]] == [0, 0, 0, 3, 3, 3, 11, 11, 11]
    single_infos: list[dict[str, Any]] = []
    single_blobs: dict[str, bytes] = {}
    for index in (0, 3, 11):
        fresh = Session(session_id="fresh", expected_token=None, hello_received=True, project=project)
        project.track_meshes = TrackMeshCache()
        page, blobs = await _call(
            fresh, "alignment.track_mesh", {"alignment_id": alignment_id, "chunk_index": index}
        )
        single_infos.extend(page["chunks"])
        single_blobs.update(_blob_bytes(blobs))
    assert list(many["chunks"]) == single_infos
    assert _blob_bytes(many_blobs) == single_blobs

    empty, empty_blobs = await _call(
        session, "alignment.track_mesh", {"alignment_id": alignment_id, "chunk_indices": []}
    )
    assert list(empty["chunks"]) == [] and empty_blobs == {}


async def test_an_unknown_chunk_index_is_refused_and_named():
    session = _session()
    await _call(session, "project.new", {"crs": "EPSG:5514"})
    session.project.alignments["a"] = AlignmentEntry(clothoid_alignment())
    for params, named in (
        ({"alignment_id": "a", "chunk_indices": [0, 999, -2]}, "-2, 999"),
        ({"alignment_id": "a", "chunk_index": 57}, "57"),
    ):
        with pytest.raises(ProtocolError) as refused:
            await _call(session, "alignment.track_mesh", params)
        assert refused.value.code.value == "E_NOT_FOUND"
        assert f"chunk_index {named}" in refused.value.message
    with pytest.raises(ProtocolError) as both:
        await _call(
            session, "alignment.track_mesh", {"alignment_id": "a", "chunk_index": 0, "chunk_indices": [1]}
        )
    assert both.value.code.value == "E_BAD_PARAMS"


# --- the cache ----------------------------------------------------------------------------------------------


def test_the_cache_is_keyed_by_chunk_length_spacing_and_base_point():
    base = (0.0, 0.0, 0.0)
    keys = {
        layout_key("design:x", 250.0, 1.0, base),
        layout_key("design:y", 250.0, 1.0, base),
        layout_key("design:x", 100.0, 1.0, base),
        layout_key("design:x", 250.0, 2.0, base),
        layout_key("design:x", 250.0, 1.0, (100.0, 0.0, 0.0)),
    }
    assert len(keys) == 5


async def test_a_new_base_point_is_never_served_an_old_tile_origin():
    session = _session()
    await _call(session, "project.new", {"crs": "EPSG:5514"})
    project = session.project
    project.alignments["a"] = AlignmentEntry(clothoid_alignment())
    params = {"alignment_id": "a", "metadata_only": True}
    first, _ = await _call(session, "alignment.track_mesh", params)
    project.base_point = BasePoint(100.0, 0.0, 0.0)
    second, _ = await _call(session, "alignment.track_mesh", params)
    layout = track_mesh_layout(clothoid_alignment())
    expected = points_to_godot(layout.tile_origins, project.base_point, dtype=np.float64)
    assert [tuple(c["tile_origin"]) for c in second["chunks"][:: len(SURFACES)]] == [
        tuple(o) for o in expected
    ]
    assert first != second


def test_the_cache_drops_the_least_recently_used_chunks_beyond_its_bytes():
    cache = TrackMeshCache(chunk_bytes=3 * 1024)
    key = layout_key("design:x", 250.0, 1.0, (0.0, 0.0, 0.0))
    built: list[int] = []

    def blob(index: int):
        def build():
            built.append(index)
            return {f"b{index}": np.zeros(1024, dtype=np.uint8)}

        return build

    for index in range(3):
        cache.chunk(key, index, blob(index))
    cache.chunk(key, 0, blob(0))  # chunk 0 is now the newest
    cache.chunk(key, 3, blob(3))  # chunk 1, the least recently used, is dropped
    assert cache.chunk_count() == 3 and cache.held_bytes() == 3 * 1024
    cache.chunk(key, 0, blob(0))
    cache.chunk(key, 1, blob(1))
    assert built == [0, 1, 2, 3, 1]


# --- the budgets (Kralupy, a design under edit, 20 edits each way) --------------------------------------


def _span_chunks(listed: list[dict[str, Any]], span: dict[str, Any]) -> list[int]:
    low, high = span["after_start"], span["after_end"]
    return sorted(
        {c["chunk_index"] for c in listed if c["station_end"] >= low and c["station_start"] <= high}
    )


def _report(label: str, values: list[float]) -> str:
    return f"{label}: median {statistics.median(values):.2f} ms, max {max(values):.2f} ms"


async def test_track_mesh_budgets_in_process():
    """After each edit the chunk list is under 10 ms, the span's chunks in one request under 150 ms and one
    chunk outside the span under 30 ms (medians of 20; nothing is served from the cache)."""
    session = _session()
    _, design_id = await _kralupy_design(session)
    listing_ms: list[float] = []
    span_ms: list[float] = []
    one_ms: list[float] = []
    span_sizes: list[int] = []
    e, n = _pi_1(session, design_id)
    for step in range(BUDGET_STEPS):
        edited, _ = await _call(session, "design.edit", _move_pi_1(design_id, e - (4.0 + 0.1 * step), n))
        started = time.perf_counter()
        listed, _ = await _call(
            session, "alignment.track_mesh", {"alignment_id": design_id, "metadata_only": True}
        )
        listing_ms.append((time.perf_counter() - started) * 1000.0)
        chosen = _span_chunks(listed["chunks"], edited["span"])
        span_sizes.append(len(chosen))
        started = time.perf_counter()
        await _call(session, "alignment.track_mesh", {"alignment_id": design_id, "chunk_indices": chosen})
        span_ms.append((time.perf_counter() - started) * 1000.0)
        started = time.perf_counter()
        await _call(session, "alignment.track_mesh", {"alignment_id": design_id, "chunk_index": 40})
        one_ms.append((time.perf_counter() - started) * 1000.0)
    print(_report("chunk list in process", listing_ms))
    print(_report(f"span of {max(span_sizes)} chunks in process", span_ms))
    print(_report("one chunk in process", one_ms))
    assert min(span_sizes) >= 12
    assert statistics.median(listing_ms) < CHUNK_LIST_BUDGET_MS
    assert statistics.median(span_ms) < SPAN_CHUNKS_BUDGET_MS
    assert statistics.median(one_ms) < ONE_CHUNK_BUDGET_MS


DOUBLE_LIST_AND_SPAN_MS = 1300.0
DOUBLE_ALL_CHUNKS_MS = 3500.0
DOUBLE_AGAIN_MS = 400.0
DOUBLE_SPAN = list(range(20, 28))


async def test_track_mesh_budgets_of_a_double_track_on_its_sections_beds():
    """Both tracks of the Czech double on Kralupy, 146 chunks (T-320): the list and 8 chunks after an edit of
    a radius (the median of 3 edits; the list looks for the bed's changes along the whole track), all the
    chunks, and all of them again from the cache, which has to hold them."""
    session = _session()

    async def ok(method: str, **params: Any) -> dict[str, Any]:
        return (await _call(session, method, params))[0]

    _, design_id = await _kralupy_design(session)
    other = (await ok("design.add_parallel", reference_id=design_id, side=1, rule={"d": 4.75}))["design_id"]
    rows = (await ok("section.list"))["sections"]
    ref = next(row["section_ref"] for row in rows if row["name"] == "heavy_rail_ballasted_double")
    ref = (await ok("section.duplicate", section_ref=ref))["section_ref"]
    text = CZ_DOUBLE.read_text(encoding="utf-8")
    ref = (await ok("section.replace_text", section_ref=ref, text=text))["section_ref"]
    project = session.project
    assert project is not None
    line = evaluate(project.design_entry(design_id).design)
    region = {"station_from": line.station_start, "station_to": line.station_end, "section_ref": ref}
    region["bindings"] = {"other_track": other}
    await ok("section.assign", design_id=design_id, regions=[region])

    async def every_chunk() -> tuple[float, int]:
        started, count = time.perf_counter(), 0
        for track_id in (design_id, other):
            listed = await ok("alignment.track_mesh", alignment_id=track_id, metadata_only=True)
            for index in range(1 + max(chunk["chunk_index"] for chunk in listed["chunks"])):
                await ok("alignment.track_mesh", alignment_id=track_id, chunk_index=index)
                count += 1
        return (time.perf_counter() - started) * 1000.0, count

    pis = (await ok("design.get", design_id=design_id))["pis"]
    index, radius = next((i, pi["radius"]) for i, pi in enumerate(pis) if pi["radius"])
    edited_ms = []
    with measuring():
        for step in range(3):
            edit = {"kind": "set_radius", "index": index, "radius": radius * (0.99 - 0.01 * step)}
            await ok("design.edit", design_id=design_id, edit=edit)
            started = time.perf_counter()
            await ok("alignment.track_mesh", alignment_id=design_id, metadata_only=True)
            await ok("alignment.track_mesh", alignment_id=design_id, chunk_indices=DOUBLE_SPAN)
            edited_ms.append((time.perf_counter() - started) * 1000.0)
        all_ms, count = await every_chunk()
        again_ms, _ = await every_chunk()
    print(_report("double: list and 8 chunks after an edit", edited_ms))
    print(f"double: {count} chunks {all_ms:.0f} ms, again {again_ms:.0f} ms")
    assert count == 146
    assert project.track_meshes.chunk_count() >= count
    scale = timing_scale()
    assert statistics.median(edited_ms) < DOUBLE_LIST_AND_SPAN_MS * scale
    assert all_ms < DOUBLE_ALL_CHUNKS_MS * scale
    assert again_ms < DOUBLE_AGAIN_MS * scale


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def test_track_mesh_budgets_over_ipc(server_url):
    """The same budgets over a loopback WebSocket, the reply read whole: the median of 20 within each budget,
    and 18 of the 20 within 1.5 times it (`timing_budget`)."""
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        derived = await client.ok(
            "d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]}
        )
        design_id = derived["design_id"]
        listing_ms: list[float] = []
        span_ms: list[float] = []
        one_ms: list[float] = []
        span_sizes: list[int] = []
        pi = (await client.ok("get", "design.get", {"design_id": design_id}))["pis"][1]
        with measuring():
            for step in range(BUDGET_STEPS):
                moved = _move_pi_1(design_id, pi["e"] - (4.0 + 0.1 * step), pi["n"])
                edited = await client.ok(f"e{step}", "design.edit", moved)
                started = time.perf_counter()
                listed = await client.ok(
                    f"l{step}", "alignment.track_mesh", {"alignment_id": design_id, "metadata_only": True}
                )
                listing_ms.append((time.perf_counter() - started) * 1000.0)
                chosen = _span_chunks(listed["chunks"], edited["span"])
                span_sizes.append(len(chosen))
                started = time.perf_counter()
                reply, blobs = await client.call(
                    f"s{step}", "alignment.track_mesh", {"alignment_id": design_id, "chunk_indices": chosen}
                )
                span_ms.append((time.perf_counter() - started) * 1000.0)
                assert reply.type == "res", reply.error
                assert len(blobs) == len(chosen) * len(SURFACES) * len(BLOB_FIELDS)
                started = time.perf_counter()
                await client.ok(
                    f"o{step}", "alignment.track_mesh", {"alignment_id": design_id, "chunk_index": 40}
                )
                one_ms.append((time.perf_counter() - started) * 1000.0)
    print(_report("chunk list over IPC", listing_ms))
    print(_report(f"span of {max(span_sizes)} chunks over IPC", span_ms))
    print(_report("one chunk over IPC", one_ms))
    assert min(span_sizes) >= 12
    assert_within_budget(listing_ms, CHUNK_LIST_BUDGET_MS, "chunk list over IPC")
    assert_within_budget(span_ms, SPAN_CHUNKS_BUDGET_MS, "span's chunks over IPC")
    assert_within_budget(one_ms, ONE_CHUNK_BUDGET_MS, "one chunk over IPC")
