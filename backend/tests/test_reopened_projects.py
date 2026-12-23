"""A project opened again gives the results it gave before (T-302): the earthworks, the quantities and the
checks, not only the rows.

The project of these tests is a rail track on the synthetic sheet service (a provider terrain clipped to a
box), with a turnout, a bridge and a row of catenary masts. A coarse terrain 40 m higher lies under the
sheets, so a volume computed on the wrong ground shows at once."""

from __future__ import annotations

import math
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from coypu_document import cache as provider_cache
from coypu_io_gis import cuzk_atom
from coypu_io_gis.cuzk_atom import CuzkDataset
from coypu_io_gis.sources import registry
from coypu_server.inproc import InProcessSession
from e2e.steps import write_synthetic_ground
from fixtures.synthetic import cuzk_service
from fixtures.synthetic.terrain import surface
from quantity_support import SECTION_SINGLE, section_sha

CRS = "EPSG:5514"
WEST, NORTH = -745700.0, -1025500.0  # the track's start, inside the sheets
LENGTH_M = 400.0
BOX = (WEST - 80.0, NORTH - 80.0, WEST + LENGTH_M + 80.0, NORTH + 80.0)
PROVIDER = "cuzk-dmr5g"
QUERY = {"clip": {"type": "bbox", "min_e": BOX[0], "min_n": BOX[1], "max_e": BOX[2], "max_n": BOX[3]}}
TERRAIN, LANDSCAPE = "detailed terrain", "coarse landscape"
LANDSCAPE_ABOVE_M = 40.0
NEW_HEIGHTS_M = 5.0  # how much higher the service's next edition of the sheets is
REL = 1e-9
FAMILY = "heavy_rail_turnout_r300_1in9"
KEY = "corridor.terrain_not_available"


@pytest.fixture
def service(monkeypatch) -> Iterator[cuzk_service.SheetFeeds]:
    monkeypatch.setitem(
        cuzk_atom.SERVICE_FEEDS, CuzkDataset.DMR5G, cuzk_atom.SERVICE_FEEDS[CuzkDataset.DMR5G]
    )
    monkeypatch.setattr(cuzk_atom, "ALLOWED_SCHEMES", cuzk_atom.ALLOWED_SCHEMES)
    monkeypatch.setattr(cuzk_atom, "ALLOWED_HOSTS", cuzk_atom.ALLOWED_HOSTS)
    _forget_the_cache()
    with cuzk_service.synthetic_sheet_service(BOX) as served:
        cuzk_atom.use_test_sheet_feeds(served.url)
        yield served
    _forget_the_cache()


def _forget_the_cache() -> None:
    """As on another computer: no sheet is in the provider's cache."""
    shutil.rmtree(provider_cache.provider_cache_dir(PROVIDER), ignore_errors=True)
    registry.PARSE_CACHE.clear()


def _publish_next_edition(service: cuzk_service.SheetFeeds, monkeypatch) -> None:
    """The service publishes the same sheets again, `NEW_HEIGHTS_M` higher; its log starts empty."""
    plain = cuzk_service._laz_bytes

    def higher(points: np.ndarray) -> bytes:
        return plain(points + np.array([0.0, 0.0, NEW_HEIGHTS_M]))

    monkeypatch.setattr(cuzk_service, "_laz_bytes", higher)
    bodies = {
        code: cuzk_service._scenario_zip(code, outline, seed)
        for seed, (code, outline) in enumerate(service.sheets.items(), 1)
    }
    cuzk_service._publish(service.state, bodies, outlines=service.sheets)
    service.state.log.clear()


def _build(folder: Path) -> tuple[Path, dict[str, Any]]:
    """The project, saved, and its results in the session that made it."""
    session = InProcessSession()
    try:
        session.new_project(crs=CRS, base_point=(WEST, NORTH, 178.0))
        landscape = write_synthetic_ground(
            folder / "landscape.xml", BOX, height=lambda e, n: surface(e, n) + LANDSCAPE_ABOVE_M
        )
        session.call(
            "import.run",
            {
                "path": str(landscape),
                "kind": "terrain",
                "format_id": "landxml-surface",
                "settings": {"horizontal_crs": CRS},
                "name": LANDSCAPE,
            },
        )
        session.call(
            "import.run",
            {
                "provider": PROVIDER,
                "query": QUERY,
                "kind": "terrain",
                "settings": {"horizontal_crs": CRS, "vertical_crs": "EPSG:5705"},
                "name": TERRAIN,
            },
        )
        ground = float(surface(np.array([WEST]), np.array([NORTH]))[0])
        track = session.call(
            "design.create",
            {
                "name": "Track",
                "mode": "heavy_rail",
                "pis": [{"e": WEST, "n": NORTH}, {"e": WEST + LENGTH_M, "n": NORTH}],
                "vpis": [
                    {"station": 0.0, "height": ground - 2.0},
                    {"station": LENGTH_M, "height": ground + 6.0},
                ],
            },
        )["design_id"]
        region = {"station_from": 0.0, "station_to": LENGTH_M, "section_ref": section_sha(SECTION_SINGLE)}
        session.call("section.assign", {"design_id": track, "regions": [region]})
        placement = {"main": track, "station": 60.0, "hand": "left"}
        session.call("junction.place", {"family": FAMILY, "placement": placement})
        session.call(
            "structure.place",
            {"alignment_id": track, "s_from": 300.0, "s_to": 380.0, "family": "bridge_beam_spans_max30"},
        )
        masts = {"kind": "array", "alignment": track, "s_from": 150.0, "s_to": 290.0, "spacing": 35.0}
        session.call("generator.create", {"kind": "array", "ref": "catenary_mast_h", "spec": masts})
        target = folder / "project.coypub"
        session.save_as(str(target))
        return target, _results(session)
    finally:
        session.close()


def _track(session: InProcessSession) -> str:
    (found,) = [
        item["alignment_id"]
        for item in session.call("alignment.list", {})["alignments"]
        if item["name"] == "Track"
    ]
    return found


def _results(session: InProcessSession) -> dict[str, Any]:
    """What the project computes: nothing of it is in the file."""
    track = _track(session)
    session.call("corridor.build", {"design_id": track, "spacing_m": 5.0})
    volumes = session.call("corridor.volumes", {"design_id": track})
    session.call("quantities.compute", {})
    quantities = session.call("quantities.get", {})
    checks = session.call("checks.run", {})
    return {
        "stale": volumes["stale"],
        "reason": volumes["stale_reason"],
        "volumes": {key: volumes["volumes"][key] for key in ("cut_m3", "fill_m3", "topsoil_m3")},
        "totals": {item["code"]: item["value"] for item in quantities["total"]},
        "not_measured": [(item["key"], item["reason"]) for item in quantities["not_measured"]],
        "checks": checks["counts_by_severity"],
    }


def _opened(path: Path) -> InProcessSession:
    registry.PARSE_CACHE.clear()  # a fresh process has parsed nothing
    session = InProcessSession()
    try:
        session.open_project(str(path))
    except BaseException:
        session.close()
        raise
    return session


def _terrain(session: InProcessSession) -> dict[str, Any]:
    (found,) = [item for item in session.call("source.list", {})["sources"] if item["name"] == TERRAIN]
    return found


def _assert_same(found: dict[str, Any], expected: dict[str, Any]) -> None:
    for group in ("volumes", "totals"):
        assert found[group].keys() == expected[group].keys()
        for name, value in expected[group].items():
            assert math.isclose(found[group][name], value, rel_tol=REL, abs_tol=1e-9), (group, name)
    for name in ("stale", "reason", "not_measured", "checks"):
        assert found[name] == expected[name], name


def test_a_project_opened_again_gives_the_same_results(service, tmp_path):
    path, first = _build(tmp_path)
    assert first["volumes"]["cut_m3"] > 0.0 and first["volumes"]["fill_m3"] > 0.0
    assert first["stale"] is False and first["reason"] is None
    assert {"track.length", "earthworks.cut", "earthworks.fill"} <= first["totals"].keys()
    assert any(code.startswith("item.catenary_mast_h") for code in first["totals"])
    session = _opened(path)
    try:
        assert not [w for source in session.project.sources.values() for w in source.warnings]
        _assert_same(_results(session), first)
    finally:
        session.close()


def test_sheets_published_again_do_not_replace_the_ones_the_project_was_made_with(
    service, monkeypatch, tmp_path
):
    """The cache holds the sheets the import read, so the open reads them and asks the service nothing."""
    path, first = _build(tmp_path)
    _publish_next_edition(service, monkeypatch)
    session = _opened(path)
    try:
        assert service.state.log == []
        assert _terrain(session)["available"] is True
        _assert_same(_results(session), first)
    finally:
        session.close()


def test_no_volume_is_computed_on_a_terrain_the_project_was_not_made_with(service, monkeypatch, tmp_path):
    """On another computer the service gives other heights: the terrain is not available and says why, no
    earthworks come from the landscape under it, and a save keeps it so. A re-import takes the new heights."""
    path, first = _build(tmp_path)
    _forget_the_cache()
    _publish_next_edition(service, monkeypatch)
    session = _opened(path)
    try:
        for attempt in ("opened", "saved and opened again"):
            terrain = _terrain(session)
            assert terrain["available"] is False, attempt
            assert "other heights than the ones this project was made with" in terrain["unavailable_reason"]
            found = _results(session)
            assert found["stale"] is True, attempt
            assert found["reason"]["key"] == KEY and TERRAIN in found["reason"]["message"]
            assert found["volumes"] == {"cut_m3": 0.0, "fill_m3": 0.0, "topsoil_m3": 0.0}
            assert found["totals"].get("earthworks.cut", 0.0) == 0.0
            assert found["totals"]["track.length"] == pytest.approx(first["totals"]["track.length"])
            assert (f"{_track(session)}/earthworks", "no_terrain") in found["not_measured"]
            profile = session.call("alignment.ground_profile", {"alignment_id": _track(session)})
            assert profile["cut_volume_m3"] == 0.0 and profile["fill_volume_m3"] == 0.0
            assert TERRAIN in profile["warnings"][0]
            if attempt == "opened":
                again = tmp_path / "again.coypub"
                session.save_as(str(again))
                session.close()
                session = _opened(again)
        session.call(
            "import.run",
            {
                "provider": PROVIDER,
                "query": QUERY,
                "kind": "terrain",
                "settings": {"horizontal_crs": CRS, "vertical_crs": "EPSG:5705"},
                "reimport_of": _terrain(session)["id"],
            },
        )
        found = _results(session)
        assert _terrain(session)["available"] is True
        assert found["stale"] is False and found["reason"] is None
        assert found["volumes"]["cut_m3"] > first["volumes"]["cut_m3"]
    finally:
        session.close()


def test_a_hidden_terrain_that_is_not_available_leaves_the_other_terrain_in_use(
    service, monkeypatch, tmp_path
):
    """Hiding it is the user's own choice: the volumes are then those of the landscape."""
    path, first = _build(tmp_path)
    _forget_the_cache()
    _publish_next_edition(service, monkeypatch)
    session = _opened(path)
    try:
        assert _results(session)["reason"] is not None
        session.call("source.update", {"source_id": _terrain(session)["id"], "shown": False})
        found = _results(session)
        assert found["stale"] is False and found["reason"] is None
        assert found["volumes"]["cut_m3"] > 5.0 * first["volumes"]["cut_m3"]
    finally:
        session.close()
