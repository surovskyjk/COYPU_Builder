"""T-203 Part B over the wire: the full check run reads the design's current corridor build. Before
`corridor.build` a design has no corridor for the earthworks checks, after it the design has one, and a full
run is kept only while the builds it read are the same objects."""

from __future__ import annotations

from coypu_server import check_view
from test_corridor_sweep import kralupy_double_track, rolling, use_ground
from test_document_edits import Wire


async def test_the_full_run_reads_the_current_corridor_build_of_each_design(monkeypatch):
    use_ground(monkeypatch, rolling)
    wire = Wire()
    reference = await kralupy_double_track(wire.ok)
    project = wire.project
    assert check_view.session_view(project, detached=True).corridor(reference) is None
    before = check_view.corridor_signature(project)
    assert all(build is None for _design, build in before)
    reply, _blobs, _events = await wire.call(
        "corridor.build", {"design_id": reference, "spacing_m": 5.0, "job_id": "build-wire"}
    )
    assert reply.type == "res", reply.error
    built = check_view.session_view(project, detached=True).corridor(reference)
    assert built is not None
    assert len(built.sections) > 100
    after = check_view.corridor_signature(project)
    assert dict(after)[reference] is not None
    assert [build for _design, build in after if build is not None] != []
    assert any(a[1] is not b[1] for a, b in zip(before, after, strict=True))


async def test_a_corridor_rebuild_makes_the_full_run_stale_without_moving_the_revision(monkeypatch):
    use_ground(monkeypatch, rolling)
    wire = Wire()
    reference = await kralupy_double_track(wire.ok)
    await wire.ok("corridor.build", {"design_id": reference, "spacing_m": 5.0, "job_id": "build-a"})
    await wire.ok("checks.run")
    assert (await wire.ok("checks.issues"))["stale"] is False
    revision = wire.project.revision
    await wire.ok("corridor.build", {"design_id": reference, "spacing_m": 5.0, "job_id": "build-b"})
    assert wire.project.revision == revision
    assert (await wire.ok("checks.issues"))["stale"] is True
    await wire.ok("checks.run")
    assert (await wire.ok("checks.issues"))["stale"] is False
    assert wire.project.revision == revision
