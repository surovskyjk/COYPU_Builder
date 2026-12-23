"""Writes the synthetic project the building rules' capture opens (T-285): `building_rules.coypub`.

The project is built through the backend's own protocol, in this process, from made-up geometry: a rail design
of 700 m with a curve, a low platform by a rule of its own, and a road across the rail. The pack is
the active one of heavy rail, and three of its building rules are broken on purpose: the grade in the station,
the height of the platform's edge and the protection of the level crossing. Run through the backend's
environment:

    uv run --directory backend python -X utf8 ../tools/write_building_rules_sample.py <out_dir>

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

from coypu_server.errors import ProtocolError  # noqa: E402
from fixtures.synthetic.placement import ok  # noqa: E402
from fixtures.synthetic.systems import ORIGIN, new_project, rule_params  # noqa: E402

SAMPLE = "building_rules.coypub"
PACK = "cz_rail"
SECTION = "cz_hr_single_60e2_b91s1"
STATION = (100.0, 380.0)
PLATFORM = (150.0, 300.0)
END_M = 690.0
CROSSING_E = 470.0


PLATFORM_RULE = """schema: coypu/layout/1
name: old_low_platform
description: A side platform lower than the pack asks for, made up for this sample.
kind: platform
mode: heavy_rail
parameters:
  width: 3 m
  edge_offset: 1.69 m
  height_above_rail: 0.3 m
places:
  section: platform_section
limits:
  - platform.edge_offset_m
  - platform.height_above_rail_m
licence: CC0-1.0
attribution: COYPU Builder project
"""


async def _design(session: Any, name: str, mode: str, points: list, heights: list) -> str:
    e0, n0 = ORIGIN
    params = {
        "name": name,
        "mode": mode,
        "pis": [{"e": e0 + e, "n": n0 + n, "radius": radius} for e, n, radius in points],
        "vpis": [{"station": station, "height": height} for station, height in heights],
    }
    return (await ok(session, "design.create", params))["design_id"]


async def write(out_dir: Path) -> Path:
    path = out_dir / SAMPLE
    session = await new_project()
    packs = (await ok(session, "catalogue.bundled_packs"))["packs"]
    folder = next(item["path"] for item in packs if item["name"] == PACK)
    await ok(session, "catalogue.import_pack", {"path": folder, "activate": True})
    rail = await _design(
        session,
        "Station track",
        "heavy_rail",
        [(0.0, 0.0, None), (550.0, 0.0, 800.0), (700.0, 30.0, None)],
        [(0.0, 200.0), (400.0, 202.0), (END_M, 202.0)],
    )
    await _design(
        session,
        "Village road",
        "road_service",
        [(CROSSING_E - 10.0, -60.0, None), (CROSSING_E + 10.0, 60.0, None)],
        [(0.0, 202.0), (110.0, 202.0)],
    )
    await ok(session, "design.set_line_speed", {"design_id": rail, "line_speed_kmh": 70.0})
    await ok(
        session,
        "design.set_track_use",
        {"design_id": rail, "category": "regional", "station_ranges": [list(STATION)]},
    )
    listed = (await ok(session, "section.list"))["sections"]
    section = next(item["section_ref"] for item in listed if item["name"] == SECTION)
    await ok(
        session,
        "section.assign",
        {"design_id": rail, "regions": [{"station_from": 0.0, "station_to": END_M, "section_ref": section}]},
    )
    await ok(session, "catalogue.import", {"text": PLATFORM_RULE})
    await ok(session, "generator.create", rule_params("old_low_platform", [(rail, *PLATFORM)]))
    await ok(session, "project.save", {"path": str(path)})
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic project of the building rules.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_building_rules_sample: the folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        path = asyncio.run(write(out_dir))
    except ProtocolError as error:
        print(f"write_building_rules_sample: {error}", file=sys.stderr)
        return 1
    print(f"write_building_rules_sample: wrote {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
