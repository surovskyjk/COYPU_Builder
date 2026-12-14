"""Writes the two projects the exit tour capture opens (T-204, the `exit_tour_*` scenarios):

- `exit_station.coypub`: the Kralupy station of the Phase 3 rehearsal: the Kralupy import, its derived main
  track and a parallel track 4 m to the left, the four junctions, the example rule packs, a signal post by
  station, and a fence and a bench by world coordinates beside it;
- `exit_tram.coypub`: the blank tram project of P3-6: a double tram track, a turnout with its branch, a
  trolleybus cross street and link, and the trolleybus wires.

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

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "backend" / "tests"))

from coypu_mcp.link import BackendError  # noqa: E402
from e2e import steps  # noqa: E402
from e2e.test_exit_phase3 import (  # noqa: E402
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


async def build_station(path: Path) -> None:
    state = Station(workdir=path.parent, path=path)
    await _ready(state)
    try:
        wire = state.wire
        assert wire is not None
        await _activate_example_packs(wire)
        await _place_objects(wire, state.main, await steps.get_design(wire, state.main))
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
    return paths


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
