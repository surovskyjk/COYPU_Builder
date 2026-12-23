"""Writes the project the track pictures open (T-290): `track_visuals.coypub`.

Everything is synthetic, in local metres about a base point: a double tram line in a street's paving that a
trolleybus street crosses at a skew angle, and 200 m north of it a double heavy-rail line with a turnout, the
second track bound to the first one's section. The project is built through the backend's own commands in this
process. Run through the backend's environment:

    uv run --no-sync --directory backend python -X utf8 ../tools/write_track_visuals_sample.py <out_dir>

`tools/capture.ps1` calls it for a scenario that opens `${COYPU_CAPTURE_SAMPLES}/track_visuals.coypub`. The
output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

from coypu_server.inproc import InProcessSession

REPOSITORY = Path(__file__).resolve().parents[1]
SAMPLE = "track_visuals.coypub"
E0, N0, H0 = -745000.0, -1025000.0, 200.0
TRAM = "light_rail_tram"
ROAD = "trolleybus"
HEAVY = "heavy_rail"
LENGTH_M = 400.0
CROSSING_S = 200.0
STREET_LEAN = 0.3  # the street's metres east for each metre north
STREET_RISE_M = 0.04  # how far the street's profile lies over the rail heads
HEAVY_N = 200.0
TURNOUT_S = 200.0


class Sample:
    def __init__(self, session: InProcessSession) -> None:
        self.session = session

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        return self.session.call(method, params)

    def design(
        self, name: str, mode: str, start: tuple[float, float], end: tuple[float, float], rise: float = 0.0
    ) -> str:
        """A straight, level design between two points in local east and north."""
        pis = [{"e": E0 + e, "n": N0 + n} for e, n in (start, end)]
        half = 0.5 * math.dist(start, end)
        vpis = [{"station": s, "height": H0 + rise} for s in (0.0, half)]
        return self.call("design.create", name=name, mode=mode, pis=pis, vpis=vpis)["design_id"]

    def section(self, design: str, name: str, **bindings: str) -> None:
        sections = {item["name"]: item["section_ref"] for item in self.call("section.list")["sections"]}
        alignments = self.call("project.get")["alignments"]
        end = next(item["station_end"] for item in alignments if item["alignment_id"] == design)
        region = {"station_from": 0.0, "station_to": end, "section_ref": sections[name], "bindings": bindings}
        self.call("section.assign", design_id=design, regions=[region])


def build(sample: Sample) -> None:
    base = {"easting": E0, "northing": N0, "height": H0}
    sample.call("project.new", crs="EPSG:5514", base_point=base, template="tram")
    right = sample.design("Tram 1", TRAM, (0.0, 0.0), (LENGTH_M, 0.0))
    left = sample.call("design.add_parallel", reference_id=right, side=1, name="Tram 2")["design_id"]
    away = STREET_LEAN * 60.0
    ends = ((CROSSING_S - away, -60.0), (CROSSING_S + away, 60.0))
    street = sample.design("Mill Street", ROAD, *ends, rise=STREET_RISE_M)
    sample.section(right, "tram_embedded")
    sample.section(left, "tram_embedded")
    sample.section(street, "trolleybus_road")
    for track in (right, left):
        crossing = {"main": track, "station": CROSSING_S, "second": street}
        sample.call("junction.place", family="tram_street_crossing", placement=crossing)

    main = sample.design("Main 1", HEAVY, (0.0, HEAVY_N), (LENGTH_M, HEAVY_N))
    second = sample.call("design.add_parallel", reference_id=main, side=1, name="Main 2")["design_id"]
    sample.section(main, "heavy_rail_ballasted_double", other_track=second)
    turnout = {"main": main, "station": TURNOUT_S, "hand": "right", "direction": 1}
    sample.call("junction.place", family="heavy_rail_turnout_r300_1in9", placement=turnout)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the track pictures' project.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print(
            "write_track_visuals_sample: the output folder must lie outside the repository", file=sys.stderr
        )
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    session = InProcessSession()
    try:
        build(Sample(session))
        session.call("project.save", {"path": str(out_dir / SAMPLE)})
    finally:
        session.close()
    print(f"write_track_visuals_sample: wrote {SAMPLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
