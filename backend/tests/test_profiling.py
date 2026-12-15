"""The request profiles of T-208 Part A: off by default, and a second request in flight is not profiled."""

from __future__ import annotations

from coypu_server import profiling


def test_profiling_is_off_without_the_folder(monkeypatch) -> None:
    monkeypatch.delenv(profiling.ENV_DIR, raising=False)
    assert profiling.begin("design.edit") is None


def test_a_second_request_in_flight_runs_unprofiled(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(profiling.ENV_DIR, str(tmp_path))
    monkeypatch.setenv(profiling.ENV_OVER_MS, "0")
    first = profiling.begin("corridor.build")
    assert first is not None
    try:
        assert profiling.begin("design.edit") is None
    finally:
        profiling.end(first)
    written = [path.name for path in tmp_path.iterdir()]
    assert len(written) == 1 and written[0].endswith("-corridor.build.txt")
