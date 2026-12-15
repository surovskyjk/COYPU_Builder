"""Writes the two projects the exit tour capture opens (T-204, the `exit_tour_*` scenarios):

- `exit_station.coypub`: the Kralupy station of the Phase 3 rehearsal: the Kralupy import, its derived main
  track and a parallel track 4 m to the left, the four junctions, the example rule packs, a signal post by
  station, and a fence and a bench by world coordinates beside it;
- `exit_tram.coypub`: the blank tram project of P3-6: a double tram track, a turnout with its branch, a
  trolleybus cross street and link, and the trolleybus wires;
- `exit_terrain.xml`: a synthetic ground (LandXML TIN) over the station's plan extent, with round, made-up
  heights: a plane through the design's height and round slopes. The station scenarios import it, so their
  3D shots have ground. It is not survey data.

Both are built through the rehearsal's own steps and builders (`backend/tests/e2e`), on a backend started by
this script, so the files are the ones the rehearsal checks. Run through the backend's environment:

    uv run --directory backend python -X utf8 ../tools/write_exit_tour_samples.py <out_dir>

The output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "backend" / "tests"))

from coypu_mcp.link import BackendError  # noqa: E402
from e2e import steps  # noqa: E402
from e2e.steps import (  # noqa: E402
    BENCH_OFFSET_M,
    BENCH_STATION,
    FENCE_OFFSET_M,
    FENCE_STATION,
    SIGNAL_OFFSET_M,
    SIGNAL_STATION,
    Station,
    _activate_example_packs,
    _build_tram_blank,
    _ready,
)

STATION = "exit_station.coypub"
TRAM = "exit_tram.coypub"
GROUND = "exit_terrain.xml"
# The ground's heights: round, made up. The base sits this far under the design's mean VPI height;
# the slopes are per metre.
GROUND_DROP_M = 1.5
GROUND_SLOPE_E = 0.002
GROUND_SLOPE_N = -0.001


async def _place_objects(wire: steps.Wire, main: str, design: dict) -> None:
    await wire.ok(
        "object.place",
        {
            "ref": "signal_post",
            "placement": {
                "kind": "lrs",
                "alignment_id": main,
                "s": SIGNAL_STATION,
                "y": SIGNAL_OFFSET_M,
                "z": 0.0,
            },
        },
    )
    for ref, station, offset in (
        ("fence_panel", FENCE_STATION, FENCE_OFFSET_M),
        ("bench", BENCH_STATION, BENCH_OFFSET_M),
    ):
        east, north = steps.straight_point(design, station, offset)
        await wire.ok(
            "object.place",
            {
                "ref": ref,
                "placement": {
                    "kind": "world",
                    "e": east,
                    "n": north,
                    "h": steps.height_on(design, station),
                    "yaw": steps.heading_of_straight(design, station),
                },
            },
        )


def write_round_ground(path: Path, design: dict[str, Any]) -> Path:
    """The synthetic ground of the station: a LandXML TIN over the design's plan extent and the margin the
    rehearsal's ground uses, on a grid of `steps.GROUND_CELL_M`. Each height is a plane with round slopes,
    through the design's mean VPI height less `GROUND_DROP_M`, so the track stands over the ground and the cut
    shows. The file is written in the project's CRS, LandXML's order (north, east, height)."""
    es = [pi["e"] for pi in design["pis"]]
    ns = [pi["n"] for pi in design["pis"]]
    e0, n0 = min(es) - steps.GROUND_MARGIN_M, min(ns) - steps.GROUND_MARGIN_M
    e1, n1 = max(es) + steps.GROUND_MARGIN_M, max(ns) + steps.GROUND_MARGIN_M
    heights_m = [float(vpi["height"]) for vpi in design["vpis"]]
    base = sum(heights_m) / len(heights_m) - GROUND_DROP_M
    cell = steps.GROUND_CELL_M
    columns = int((e1 - e0) // cell) + 2
    rows = int((n1 - n0) // cell) + 2
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">',
        '<Project name="Synthetic ground of the exit tour (T-207 D)" desc="Synthetic. Written by '
        'tools/write_exit_tour_samples.py. Not survey data."/>',
        '<Units><Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter"/></Units>',
        f'<CoordinateSystem name="S-JTSK / Krovak East North" epsgCode="{steps.CRS.split(":")[1]}"/>',
        '<Surfaces><Surface name="Synthetic exit tour ground"><Definition surfType="TIN"><Pnts>',
    ]
    for row in range(rows):
        north = n0 + row * cell
        for column in range(columns):
            east = e0 + column * cell
            height = base + GROUND_SLOPE_E * (east - e0) + GROUND_SLOPE_N * (north - n0)
            point_id = row * columns + column + 1
            lines.append(f'<P id="{point_id}">{north:.1f} {east:.1f} {height:.3f}</P>')
    lines.append("</Pnts><Faces>")
    for row in range(rows - 1):
        for column in range(columns - 1):
            a = row * columns + column + 1
            b, c, d = a + 1, a + columns, a + columns + 1
            lines.append(f"<F>{a} {b} {d}</F>")
            lines.append(f"<F>{a} {d} {c}</F>")
    lines.append("</Faces></Definition></Surface></Surfaces>")
    lines.append("</LandXML>")
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return path


async def build_station(path: Path) -> None:
    state = Station(workdir=path.parent, path=path)
    await _ready(state)
    try:
        wire = state.wire
        assert wire is not None
        await _activate_example_packs(wire)
        design = await steps.get_design(wire, state.main)
        await _place_objects(wire, state.main, design)
        write_round_ground(path.parent / GROUND, design)
        await steps.save_to(wire, path)
    finally:
        if state.wire is not None:
            await state.wire.close()
        if state.backend is not None:
            await state.backend.stop()


async def build_tram(path: Path) -> None:
    backend = await steps.start_backend("exit tram start")
    wire = await backend.connect()
    try:
        await _build_tram_blank(wire, {"wire": wire})
        await steps.save_to(wire, path)
    finally:
        await wire.close()
        await backend.stop()


async def write(out_dir: Path) -> list[Path]:
    paths = [out_dir / STATION, out_dir / TRAM]
    await build_station(paths[0])
    await build_tram(paths[1])
    return [*paths, out_dir / GROUND]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the two exit tour projects.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_exit_tour_samples: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        paths = asyncio.run(write(out_dir))
    except (AssertionError, BackendError) as error:
        print(f"write_exit_tour_samples: {error}", file=sys.stderr)
        return 1
    for path in paths:
        print(f"write_exit_tour_samples: wrote {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
