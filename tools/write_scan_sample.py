"""Writes the project the scan's capture opens (T-314): `station_scan.coypub`.

Everything is synthetic: a straight heavy-rail track with its corridor, and a laser scan of it with a
platform, a shelter and a contact wire (`tests/fixtures/synthetic/scan.py`). The scanned track lies 40 mm to
the left of the design and 25 mm under it, so the cross-section has something to show. Run through the
backend's environment:

    uv run --no-sync --directory backend python -X utf8 ../tools/write_scan_sample.py <out_dir>

`tools/capture.ps1` calls it for a scenario that opens `${COYPU_CAPTURE_SAMPLES}/station_scan.coypub`. The
output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from coypu_server.inproc import InProcessSession
from write_street_signs_sample import E0, H0, N0, REPOSITORY, Sample

sys.path.insert(0, str(REPOSITORY / "backend" / "tests"))
from fixtures.synthetic.scan import RAIL_TOP_Z, station_scan, write_las  # noqa: E402

SAMPLE = "station_scan.coypub"
RAIL = "heavy_rail"
POINTS = 4_000_000
LEFT_M, UNDER_M = 0.040, 0.025
SCAN_FROM_M, SCAN_LENGTH_M = 50.0, 100.0


def build(sample: Sample, folder: Path) -> None:
    base = {"easting": E0, "northing": N0, "height": H0}
    sample.call("project.new", crs="EPSG:5514", base_point=base)
    track = sample.design("Track 1", RAIL, [(0.0, 0.0, None), (200.0, 0.0, None)])
    sample.section(track, "heavy_rail_ballasted_single")
    sample.call("corridor.build", design_id=track, spacing_m=5.0)
    origin = (E0 + SCAN_FROM_M, N0 + LEFT_M, H0 - UNDER_M - RAIL_TOP_Z)
    scan = folder / "Platform 1.laz"
    write_las(scan, [station_scan(POINTS, origin=origin, length=SCAN_LENGTH_M)])
    settings = {"horizontal_crs": "EPSG:5514"}
    sample.call("import.run", path=str(scan), kind="pointcloud", settings=settings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the project with a scan.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    out_dir = parser.parse_args(argv).out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_scan_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    session = InProcessSession()
    try:
        build(Sample(session), out_dir)
        session.call("project.save", {"path": str(out_dir / SAMPLE)})
    finally:
        session.close()
    print(f"write_scan_sample: wrote {SAMPLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
