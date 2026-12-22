"""T-247: the IFC export's stage table, its face sets, and its budget on Kralupy.

The export child times its stages (contract 3) and writes them to its own log, which `COYPU_IFC_STAGE_LOG`
names; the job's report carries none of it. A face set is two entities, its points and its indices each set
from an array (contract 2). The budget (acceptance 1 and 3) is the Kralupy export with Part A's elements, as
a job: three samples whose median is within 45 s and whose every stage is within 1.5 times its share, and a
run before them that traces the parent's allocations, in which the parent's and the child's peak memory above
idle are within 1.6 GB. Every file is within 105 MB. It is a timing test, marked `slow`, and it is run under
the machine lock.
"""

from __future__ import annotations

import asyncio
import json
import math
import statistics
import time
import tracemalloc
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from coypu_io_ifc import payload, stages
from coypu_io_ifc.elements_track import box_mesh, face_set
from coypu_io_ifc.export import ExportOptions, export_job
from coypu_io_ifc.view import BoxPose, EntityInfo, ProjectInfo, TrackPiece, VariantInfo, WorldMesh
from coypu_kernel.cancel import CancelToken
from timing_budget import assert_median_within_budget, measuring, timing_scale

ifcopenshell = pytest.importorskip("ifcopenshell")

TIME = "2026-12-15T10:00:00"
TRACK = "0a1b2c3d-0000-4000-8000-0000000000b1"
BASE = (-745000.0, -1036000.0, 180.0)

BUDGET_MS = 45_000.0
"""Part A's share of ADR 0024 §12's export budget (T-224 acceptance 8)."""
MEMORY_BUDGET_BYTES = 1.6e9
FILE_LIMIT_BYTES = 105e6
SAMPLES = 3
STAGE_TAIL = 1.5
SHARES_S = {
    "read": 3.0,
    "build/main/rails": 1.0,
    "entities/main/rails": 3.5,
    "build/main/corridor": 16.0,
    "entities/main/corridor": 0.5,
    "build/parallel/rails": 1.0,
    "entities/parallel/rails": 1.5,
    "build/parallel/corridor": 2.0,
    "entities/parallel/corridor": 0.5,
    "alignments": 0.5,
    "junctions": 0.5,
    "write": 9.0,
    "rest": 6.0,
}
"""Each stage's share of the budget (s), by the stage's name with the track's id read as its role: `main`, the
longer Kralupy track, or `parallel`. `rest` is the time outside the child's stages: the parent's snapshot and
payload, the child's start, and the spatial structure. The first track's rails also pay for the first use of
the meshing modules, and which track is first depends on its id."""
PART_B_STAGES = ("objects", "structures", "quantities")
"""T-224 B's stages, timed against the whole export's budget in `test_ifc_elements_structures`. Part A's
sample is the job's time less theirs."""


# --- the stage clock ----------------------------------------------------------------------------------------


def test_the_shares_make_the_budget():
    assert math.isclose(sum(SHARES_S.values()), BUDGET_MS / 1000.0)


def test_a_timed_generator_charges_each_item_to_its_stage_and_the_consumer_to_none(monkeypatch):
    ticks = iter(range(100))
    monkeypatch.setattr(stages.time, "perf_counter", lambda: float(next(ticks)))

    def made():
        yield "a"
        yield "b"

    clock = stages.StageClock()
    seen = []
    for item in clock.timed("build", made()):
        seen.append(item)
        next(ticks)  # the consumer's own work takes a tick, which is not the build's
    assert seen == ["a", "b"]
    assert clock.seconds == {"build": 3.0}


def test_a_stage_adds_up_over_its_runs(monkeypatch):
    ticks = iter([0.0, 2.0, 5.0, 6.5])
    monkeypatch.setattr(stages.time, "perf_counter", lambda: next(ticks))
    clock = stages.StageClock()
    for _ in range(2):
        with clock.stage("write"):
            pass
    assert clock.seconds == {"write": 3.5}


# --- the child's own log ------------------------------------------------------------------------------------


def _box(centre: tuple[float, float, float]) -> WorldMesh:
    vertices, triangles = box_mesh((0.5, 1.0, 0.25))
    return WorldMesh(vertices + np.asarray(centre), triangles.astype(np.int32))


def _rail_pieces() -> list[TrackPiece]:
    start = np.array([BASE[0] + 10.0, BASE[1] + 20.0, BASE[2]])
    pose = BoxPose(
        origin=start + np.array([0.0, 0.3, -0.2]),
        along=np.array([1.0, 0.0, 0.0]),
        across=np.array([0.0, 1.0, 0.0]),
        up=np.array([0.0, 0.0, 1.0]),
        width_m=0.26,
        length_m=2.6,
        height_m=0.2,
    )
    rails = (("rail_left", _box(tuple(start + 0.75))), ("rail_right", _box(tuple(start - 0.75))))
    return [TrackPiece("0.0.0", 0.0, 50.0, start, rails=rails, sleepers=(pose,))]


def _corridor_pieces() -> list[TrackPiece]:
    start = np.array([BASE[0] + 10.0, BASE[1] + 20.0, BASE[2]])
    return [TrackPiece("0.0.0", 0.0, 50.0, start, courses=(("ballast", _box(tuple(start))),))]


class _View:
    """One track with a rail piece and a corridor piece."""

    def project(self) -> ProjectInfo:
        return ProjectInfo("0a1b2c3d-0000-4000-8000-000000000001", "Fixture", "EPSG:5514", "Bpv", BASE)

    def variant(self) -> VariantInfo:
        return VariantInfo("v-base", "Base")

    def cursor_revision(self) -> int:
        return 3

    def entities(self) -> tuple[EntityInfo, ...]:
        return (
            EntityInfo(
                TRACK,
                "alignment_design",
                "track",
                "Main line",
                mode="heavy_rail",
                track_pieces=partial(_rail_pieces),
                corridor_pieces=partial(_corridor_pieces),
            ),
        )

    def stages(self) -> tuple[()]:
        return ()

    def terrain_tiles(self, buffer_m: float) -> None:
        return None


def _run_job(tmp_path: Path) -> dict:
    snapshot = tmp_path / "snapshot.bin"
    payload.write(_View(), snapshot, lambda obj: False, CancelToken())
    out = tmp_path / "out.ifc"
    options = ExportOptions(time=TIME, sleepers="instances")
    return json.loads(export_job(str(snapshot), str(out), str(tmp_path / "out.ifc.tmp"), options))


def test_the_export_job_writes_its_stage_table_to_its_own_log_and_none_of_it_into_its_report(
    tmp_path, monkeypatch
):
    log = tmp_path / "stages.json"
    monkeypatch.setenv(stages.STAGE_LOG_VARIABLE, str(log))
    report = _run_job(tmp_path)
    assert set(report) == {"summary"}
    assert set(report["summary"]) == {
        "path",
        "bytes",
        "products",
        "unmapped",
        "deferred",
        "warnings",
        "notes",  # T-265: the infos of the export's report
        "cursor_revision",
    }
    table = json.loads(log.read_bytes())
    assert set(table) == {"stages", "idle_bytes", "peak_bytes"}
    names = [name for name, _seconds in table["stages"]]
    assert names == [
        "read",
        f"build/{TRACK}/rails",
        f"entities/{TRACK}/rails",
        f"build/{TRACK}/corridor",
        f"entities/{TRACK}/corridor",
        "write",
    ]
    assert all(math.isfinite(seconds) and seconds >= 0.0 for _name, seconds in table["stages"])
    if table["peak_bytes"] is not None and table["idle_bytes"] is not None:
        assert table["peak_bytes"] >= table["idle_bytes"] > 0


def test_without_the_variable_the_export_job_writes_no_log(tmp_path, monkeypatch):
    monkeypatch.delenv(stages.STAGE_LOG_VARIABLE, raising=False)
    before = set(tmp_path.iterdir())
    report = _run_job(tmp_path)
    assert "summary" in report
    added = {path.name for path in set(tmp_path.iterdir()) - before}
    assert added == {"snapshot.bin", "out.ifc"}


# --- the face sets ------------------------------------------------------------------------------------------


def test_a_face_set_is_two_entities_whose_lists_are_its_arrays_and_its_file_text_is_unchanged(monkeypatch):
    rng = np.random.default_rng(247)
    vertices = rng.normal(size=(500, 3)) * 1000.0
    triangles = rng.integers(0, 500, size=(900, 3))
    fast = ifcopenshell.file(schema="IFC4X3_ADD2")
    calls: list[str] = []
    create = fast.create_entity

    def counted(kind, *args, **kwargs):
        calls.append(kind)
        return create(kind, *args, **kwargs)

    monkeypatch.setattr(fast, "create_entity", counted)
    faces = face_set(fast, vertices, triangles, True)
    assert calls == ["IfcCartesianPointList3D", "IfcTriangulatedFaceSet"]
    assert np.array_equal(np.array(faces.Coordinates.CoordList), vertices)
    assert np.array_equal(np.array(faces.CoordIndex), triangles + 1)
    assert faces.Closed is True
    plain = ifcopenshell.file(schema="IFC4X3_ADD2")
    coords = plain.create_entity("IfcCartesianPointList3D", CoordList=vertices.tolist())
    plain.create_entity(
        "IfcTriangulatedFaceSet", Coordinates=coords, Closed=True, CoordIndex=(triangles + 1).tolist()
    )
    assert [entity.to_string() for entity in fast] == [entity.to_string() for entity in plain]


# --- the budget on Kralupy (acceptance 1 to 3) ------------------------------------------------------------


def _role_name(name: str, roles: dict[str, str]) -> str:
    parts = name.split("/")
    if len(parts) == 3:
        parts[1] = roles[parts[1]]
    return "/".join(parts)


@pytest.mark.slow
def test_the_kralupy_export_as_a_job_is_within_its_budget_and_each_stage_within_its_share(
    tmp_path_factory, monkeypatch
):
    from coypu_server import ifc_views
    from coypu_server.ifc_view import snapshot_of
    from quantity_support import build_kralupy

    model = build_kralupy(tmp_path_factory.mktemp("speed_model"))
    try:
        view = snapshot_of(model.project, None)
        tracks = sorted(
            (item for item in view.entities() if item.alignment is not None),
            key=lambda item: item.alignment.station_end - item.alignment.station_start,
        )
        assert len(tracks) == 2
        roles = {tracks[0].id: "parallel", tracks[1].id: "main"}
        monkeypatch.setattr(ifc_views, "_require_project", lambda session: model.project)
        out_dir = tmp_path_factory.mktemp("speed_out")
        times_ms: list[float] = []
        memory: list[float] = []
        tables: list[dict[str, float]] = []
        # the first run is the memory sample: the parent's allocations are traced, which slows the parent, so
        # its time is not one of the samples
        for sample in range(SAMPLES + 1):
            traced = sample == 0
            log = out_dir / f"stages_{sample}.json"
            out = out_dir / f"kralupy_{sample}.ifc"
            monkeypatch.setenv(stages.STAGE_LOG_VARIABLE, str(log))
            params = {"path": str(out), "options": {"time": TIME, "sleepers": "instances"}}
            session = SimpleNamespace(gate=asyncio.Semaphore(1))
            if traced:
                tracemalloc.start()
            try:
                with measuring():
                    started = time.perf_counter()
                    result, _blobs = asyncio.run(ifc_views.handle_ifc_export(session, params))
                    elapsed = time.perf_counter() - started
                parent_peak = tracemalloc.get_traced_memory()[1] if traced else 0
            finally:
                if traced:
                    tracemalloc.stop()
            table = json.loads(log.read_bytes())
            assert table["peak_bytes"] is not None and table["idle_bytes"] is not None
            child = table["peak_bytes"] - table["idle_bytes"]
            size = out.stat().st_size
            assert result["bytes"] == size
            kind = "memory" if traced else "time"
            print(
                f"\nsample {sample} ({kind}): {elapsed:.1f} s, {size / 1e6:.1f} MB, child peak "
                f"{table['peak_bytes'] / 2**20:.0f} MiB, idle {table['idle_bytes'] / 2**20:.0f} MiB, parent "
                f"traced peak {parent_peak / 2**20:.0f} MiB"
            )
            assert size <= FILE_LIMIT_BYTES
            out.unlink()
            if traced:
                memory.append(parent_peak + child)
                continue
            memory.append(child)
            part_b = sum(seconds for name, seconds in table["stages"] if name in PART_B_STAGES)
            times_ms.append((elapsed - part_b) * 1000.0)
            named = {
                _role_name(name, roles): seconds
                for name, seconds in table["stages"]
                if name not in PART_B_STAGES
            }
            named["rest"] = elapsed - sum(seconds for _name, seconds in table["stages"])
            tables.append(named)
    finally:
        model.close()
    scale = timing_scale()
    over = []
    print(f"\n{'stage':28s} {'median s':>9s} {'share s':>8s}")
    for name in sorted({name for table in tables for name in table}):
        median = statistics.median(table.get(name, 0.0) for table in tables)
        share = SHARES_S.get(name)
        print(f"{name:28s} {median:9.2f} {share if share is not None else float('nan'):8.2f}")
        if share is None or median > STAGE_TAIL * share * scale:
            over.append((name, round(median, 2), share))
    assert not over, f"stages without a share or over {STAGE_TAIL} times it: {over}"
    assert max(memory) <= MEMORY_BUDGET_BYTES, [round(value / 2**20) for value in memory]
    assert_median_within_budget(times_ms, BUDGET_MS, "the Kralupy IFC export as a job")
