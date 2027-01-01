"""T-328: the cant deficiency of a train along a track, against the formula worked by hand: the function, and
over the wire the column `cant_deficiency` of `run.get` with the cant it was worked out with: the track's own,
the one designed for the run's tier when the track was brought in without any, or none."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from coypu_design.checks.speed import deficiency, deficiency_along
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment
from engine_fixtures import KRALUPY_DIR, VEHICLE_A, as_landxml, clothoid_corridor, coypu_style_rows
from test_document_edits import Wire

RADIUS_M = 300.0
CANT_MM = 100.0
SPEED_MS = 20.0  # 72 km/h


def _track(turn: int, base_mm: float) -> Alignment:
    """100 m of straight, then 200 m of a left (+1) or a right (−1) curve, all with 100 mm of cant."""
    straight = Line(0.0, 0.0, 0.0, 100.0)
    arc = CircularArc(*straight.end, straight.heading_end, 200.0, turn / RADIUS_M)
    cant = CantProfile(np.array([0.0, 300.0]), np.full(2, CANT_MM), superelevation_base_mm=base_mm)
    return Alignment(
        name="t",
        horizontal=HorizontalAlignment((straight, arc)),
        vertical=VerticalAlignment.constant(200.0, 0.0, 300.0),
        cant=cant,
    )


@pytest.mark.parametrize("turn", [1, -1])
@pytest.mark.parametrize("base_mm", [1500.0, 1065.0])
def test_a_curve_a_straight_and_a_stand_by_hand(turn, base_mm):
    track = _track(turn, base_mm)
    found = deficiency_along(
        track, np.array([50.0, 200.0, 200.0, 301.5]), np.array([SPEED_MS, SPEED_MS, 0.0, SPEED_MS])
    )
    # 11.8 · 72² / 300 = 203.9 mm balances the speed at a base of 1500 mm, and in proportion to another base
    balance = 11.8 * 72.0**2 / RADIUS_M * base_mm / 1500.0
    assert found == pytest.approx([-CANT_MM, balance - CANT_MM, -CANT_MM, balance - CANT_MM], abs=1e-6)
    assert found[1] == pytest.approx(deficiency(72.0, RADIUS_M, CANT_MM, base_mm))


# --- over the wire ------------------------------------------------------------------------------------------

LEFT_M = 505.0  # the middle of the left curve of the corridor below, radius 300 m
RIGHT_M = 1150.0  # and of its right curve, radius 400 m


async def _project(tmp_path: Path, cant: tuple[float, float]) -> tuple[Wire, str]:
    """A project with the synthetic corridor, `cant` mm in its left and in its right curve, and a vehicle."""
    corridor = clothoid_corridor()
    stations = np.array([0.0, 300.0, 380.0, 630.0, 710.0, 910.0, 1000.0, 1300.0, 1390.0, 1640.0])
    left, right = cant
    values = np.array([0.0, 0.0, left, left, 0.0, 0.0, right, right, 0.0, 0.0])
    path = tmp_path / "corridor.xml"
    path.write_bytes(as_landxml(replace(corridor, cant=CantProfile(stations, values))))
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    alignment = (await wire.ok("import.landxml", {"path": str(path)}))["alignments"][0]
    trainset = await wire.ok("trainset.create", {"spec_key": "generic_bemu", "name": "A"})
    wire.project.engine_sources.vehicle_rows[trainset["trainset_id"]] = coypu_style_rows(VEHICLE_A)
    return wire, alignment["alignment_id"]


async def _run_through(wire: Wire, alignment_id: str, tmp_path: Path, direction: int) -> str:
    """A run over the whole corridor at 72 km/h, along or against the chainage."""
    lines = ["stationM,timeS,speedMs,accelMs2,forceTracKN,forceBrakeKN,forceResKN"]
    for step in range(83):
        station = 20.0 * step if direction > 0 else 1640.0 - 20.0 * step
        lines.append(f"{station},{step},{SPEED_MS},0.0,,,")
    path = tmp_path / f"run{direction}.csv"
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    reply = await wire.ok("import.kinematics", {"path": str(path), "alignment_id": alignment_id})
    assert reply["runs"][0]["direction"] == direction
    return reply["runs"][0]["run_id"]


def _at(blobs: dict[str, np.ndarray], name: str, station: float) -> float:
    order = np.argsort(blobs["station"], kind="stable")
    return float(np.interp(station, blobs["station"][order], blobs[name][order]))


@pytest.mark.parametrize("direction", [1, -1])
async def test_the_column_takes_the_tracks_own_cant_off_in_both_turns_and_directions(tmp_path, direction):
    wire, alignment_id = await _project(tmp_path, (100.0, 60.0))
    run_id = await _run_through(wire, alignment_id, tmp_path, direction)
    got, blobs, _events = await wire.call("run.get", {"run_id": run_id})
    assert _at(blobs, "cant_deficiency", LEFT_M) == pytest.approx(11.8 * 72.0**2 / 300.0 - 100.0, abs=0.1)
    assert _at(blobs, "cant_deficiency", RIGHT_M) == pytest.approx(11.8 * 72.0**2 / 400.0 - 60.0, abs=0.1)
    assert (got.result["cant_source"], got.result["cant_tier"]) == ("track", None)
    assert "cant" not in blobs  # the frame table has the track's own


async def test_a_track_without_cant_and_without_speeds_says_so(tmp_path):
    wire, alignment_id = await _project(tmp_path, (0.0, 0.0))
    run_id = await _run_through(wire, alignment_id, tmp_path, 1)
    got, blobs, _events = await wire.call("run.get", {"run_id": run_id})
    assert _at(blobs, "cant_deficiency", LEFT_M) == pytest.approx(11.8 * 72.0**2 / 300.0, abs=0.1)
    assert (got.result["cant_source"], got.result["cant_tier"]) == ("none", None)
    assert "cant" not in blobs


async def test_a_track_without_cant_takes_the_one_designed_for_the_runs_tier_while_it_is_current(tmp_path):
    wire, alignment_id = await _project(tmp_path, (0.0, 0.0))
    imported = await _run_through(wire, alignment_id, tmp_path, -1)
    identities = wire.project.engine_sources.run_identities
    wire.project.engine_sources.run_identities = {**identities, imported: ("I130", "Os")}
    computed = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130"]})
    _got, speeds, _events = await wire.call("speeds.get", {"alignment_id": alignment_id})
    tier = next(row for row in computed["tiers"] if row["tier"] == "I130")
    part = slice(tier["offset"], tier["offset"] + tier["count"])
    for run_id in (imported, computed["runs"][0]["run_id"], computed["runs"][1]["run_id"]):
        got, blobs, _events = await wire.call("run.get", {"run_id": run_id})
        assert (got.result["cant_source"], got.result["cant_tier"]) == ("design", "I130")
        assert blobs["cant"].dtype == np.float32
        for station, radius in ((LEFT_M, 300.0), (RIGHT_M, 400.0)):
            cant = _at(blobs, "cant", station)
            assert cant == pytest.approx(
                abs(np.interp(station, speeds["station"][part], speeds["cant"][part])), abs=0.5
            )
            assert cant > 20.0
            speed_kmh = _at(blobs, "speed", station) * 3.6
            wanted = 11.8 * speed_kmh**2 / radius - cant
            assert _at(blobs, "cant_deficiency", station) == pytest.approx(wanted, abs=0.5)
    # After an edit the speeds are out of date, and their cant is not taken.
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "renamed"})
    got, blobs, _events = await wire.call("run.get", {"run_id": imported})
    assert got.result["cant_source"] == "none"
    assert "cant" not in blobs


async def test_the_designed_cant_of_another_tier_is_not_taken(tmp_path):
    wire, alignment_id = await _project(tmp_path, (0.0, 0.0))
    run_id = await _run_through(wire, alignment_id, tmp_path, 1)  # an imported run without a tier
    await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130"]})
    got = await wire.ok("run.get", {"run_id": run_id})
    assert got["cant_source"] == "none"


async def test_a_track_with_cant_keeps_its_own_beside_a_design(tmp_path):
    wire, alignment_id = await _project(tmp_path, (100.0, 0.0))
    computed = await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I130"]})
    got = await wire.ok("run.get", {"run_id": computed["runs"][0]["run_id"]})
    assert got["cant_source"] == "track"


async def test_the_kralupy_file_without_cant_has_no_deficiency_no_engine_would_permit():
    """The file holds no cant, and its runs were computed with the one designed for I150."""
    wire = Wire()
    await wire.ok("project.new", {})
    imported = await wire.ok("import.coypu", {"path": str(KRALUPY_DIR / "kralupy_neratovice_092.coypu")})
    run_id = imported["runs"][0]["run_id"]
    got, blobs, _events = await wire.call("run.get", {"run_id": run_id})
    assert got.result["cant_source"] == "none"
    assert blobs["cant_deficiency"].max() > 200.0
    alignment_id = imported["alignments"][0]["alignment_id"]
    computed = await wire.ok("kinematics.compute", {"alignment_id": alignment_id})
    for run in (run_id, computed["runs"][0]["run_id"]):
        got, blobs, _events = await wire.call("run.get", {"run_id": run})
        assert (got.result["cant_source"], got.result["cant_tier"]) == ("design", "I150")
        assert blobs["cant_deficiency"].max() < 155.0
