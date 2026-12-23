"""Writes the project the street signs capture opens (T-287): `street_signs.coypub`.

Everything is synthetic, in local metres about a base point: a double-track tram line with a stop and a curve,
a street that crosses it with its road signs, and every item of the bundled pack `cz_street` in two rows. The
project is built through the backend's own commands in this process, with the pack imported as the Library
imports it. Run through the backend's environment:

    uv run --no-sync --directory backend python -X utf8 ../tools/write_street_signs_sample.py <out_dir>

`tools/capture.ps1` calls it for a scenario that opens `${COYPU_CAPTURE_SAMPLES}/street_signs.coypub`. The
output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

from coypu_design.placement.item import load_item
from coypu_design.placement.primitives import item_mesh
from coypu_server.inproc import InProcessSession

REPOSITORY = Path(__file__).resolve().parents[1]
SAMPLE = "street_signs.coypub"
PACK = "cz_street"
E0, N0, H0 = -745000.0, -1025000.0, 200.0
TRAM = "light_rail_tram"
ROAD = "trolleybus"
CROSSING_S = 100.0
STOP = (180.0, 220.0)
STREET_SOUTH = 60.0  # the street's length south of the line, so its station at the line
ITEMS = REPOSITORY / "backend" / "packages" / "design" / "src" / "coypu_design" / "packs" / PACK / "items"
WALL_TOPS_M = (3.4, 1.9, 0.4, -1.1)  # the height of the items' tops in each row of the wall
WALL_WIDTH_M = 10.0
WALL_GAP_M = 0.35


class Sample:
    def __init__(self, session: InProcessSession) -> None:
        self.session = session

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        return self.session.call(method, params)

    def design(self, name: str, mode: str, points: list[tuple[float, float, float | None]]) -> str:
        """A design from local east, north and radius, level at the project's height."""
        length = math.dist(points[0][:2], points[-1][:2])
        pis = [{"e": E0 + e, "n": N0 + n, "radius": radius} for e, n, radius in points]
        vpis = [{"station": 0.0, "height": H0}, {"station": 0.5 * length, "height": H0}]
        return self.call("design.create", name=name, mode=mode, pis=pis, vpis=vpis)["design_id"]

    def section(self, design: str, name: str) -> None:
        sections = {item["name"]: item["section_ref"] for item in self.call("section.list")["sections"]}
        end = next(
            item["station_end"]
            for item in self.call("project.get")["alignments"]
            if item["alignment_id"] == design
        )
        region = {"station_from": 0.0, "station_to": end, "section_ref": sections[name]}
        self.call("section.assign", design_id=design, regions=[region])

    def place(self, item: str, design: str, s: float, y: float, *, back: bool = False, **extra: Any) -> None:
        """An item beside `design`: facing the traffic along its stations, or against them with `back`."""
        turn = math.pi if back else 0.0
        placement = {"kind": "lrs", "alignment_id": design, "s": s, "y": y, "heading_offset": turn}
        placement["z"] = extra.pop("z", 0.0)
        self.call("object.place", ref=item, placement=placement, parameters=extra)

    def rule(self, rule: str, name: str, tracks: list[tuple[str, float, float]], side: int, **inputs: Any):
        ranges = [{"design": design, "s_from": a, "s_to": b} for design, a, b in tracks]
        spec = {"kind": "rule", "rule": rule, "inputs": {"tracks": ranges, "side": side, **inputs}}
        self.call("generator.create", kind="rule", ref="", spec=spec, name=name)


def build(sample: Sample) -> None:
    base = {"easting": E0, "northing": N0, "height": H0}
    sample.call("project.new", crs="EPSG:5514", base_point=base, template="tram")
    packs = {item["name"]: item["path"] for item in sample.call("catalogue.bundled_packs")["packs"]}
    sample.call("catalogue.import_pack", path=packs[PACK])
    for rules in sample.call("rules.list")["packs"]:
        for mode in (TRAM, ROAD):
            if rules["source"] == "builtin" and mode in rules["modes"]:
                sample.call("rules.set_active", mode=mode, hash=rules["hash"])

    right = sample.design("Track 1", TRAM, [(0.0, 0.0, None), (290.0, 0.0, 60.0), (420.0, 90.0, None)])
    ends = {"kind": "clothoid", "length": 15.0}
    transition = {"kind": "set_transition", "index": 1, "entry": ends, "exit": ends}
    sample.call("design.edit", design_id=right, edit=transition)
    sample.call("design.set_line_speed", design_id=right, line_speed_kmh=50.0)
    left = sample.call("design.add_parallel", reference_id=right, side=1, name="Track 2")["design_id"]
    street = sample.design(
        "Mill Street",
        ROAD,
        [(CROSSING_S, -STREET_SOUTH, None), (CROSSING_S, 70.0, None)],
    )
    sample.section(right, "tram_embedded")
    sample.section(left, "tram_embedded")
    sample.section(street, "trolleybus_road")

    platform = (
        REPOSITORY / "backend/tests/fixtures/scenarios/scenario_2/rules/tram_platform.yaml"
    ).read_text(encoding="utf-8")
    sample.call("catalogue.import", text=platform)
    sample.rule("tram_platform", "Náměstí", [(right, *STOP)], -1)
    sample.rule(
        "tram_platform",
        "Náměstí 2",
        [(left, *STOP)],
        1,
    )
    sample.rule("cz_tram_signs", "Signs", [(right, 0.0, 330.0)], -1)
    sample.place("cz_tram_stop_post", right, STOP[0] + 1.0, -2.6, z=0.3, text="Náměstí", lines="1  7  22")
    sample.place("cz_tram_signal_stop", right, CROSSING_S - 9.0, -2.2)

    for track in (right, left):
        crossing = {"main": track, "station": CROSSING_S, "second": street}
        sample.call("junction.place", family="tram_street_crossing", placement=crossing)
    for design in (right, left, street):
        sample.call("corridor.build", design_id=design, spacing_m=5.0)

    # the street's signs, each on the right of the traffic it faces; the last number is metres before the line
    signs = (
        ("cz_sign_b20a_speed_limit", 15.0, {"text": "30"}),
        ("cz_sign_p4_give_way", 13.0, {}),
        ("cz_sign_a25_tram", 11.0, {}),
        ("cz_sign_ip6_pedestrian_crossing", 9.0, {}),
        ("cz_sign_a32b_warning_cross_tracks", 7.0, {}),
    )
    for back, sign in ((False, 1.0), (True, -1.0)):
        for item, before, values in signs:
            sample.place(item, street, STREET_SOUTH - sign * before, -sign * 4.5, back=back, **values)
    wall(sample)


def wall(sample: Sample) -> None:
    """Every item of the pack, face on, in rows with their tops level; a higher row stands farther back.
    The design starts at the wall, so nothing lies between the wall and a camera before it."""
    base = sample.design("All signs", ROAD, [(0.0, -150.0, None), (30.0, -150.0, None)])
    row, used = 0, 0.0
    for path in sorted(ITEMS.glob("*.yaml")):
        item = load_item(path.read_text(encoding="utf-8"), source=path.name)
        points = item_mesh(item.resolve()).positions
        low, high = points.min(axis=0), points.max(axis=0)
        width = float(high[1] - low[1]) + WALL_GAP_M
        if used + width > WALL_WIDTH_M:
            row, used = row + 1, 0.0
        across = 0.5 * WALL_WIDTH_M - used - 0.5 * width - 0.5 * float(low[1] + high[1])
        rise = WALL_TOPS_M[row] - float(high[2])
        sample.place(path.stem, base, 0.2 * (len(WALL_TOPS_M) - row), across, z=rise)
        used += width


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the street signs project.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_street_signs_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    session = InProcessSession()
    try:
        build(Sample(session))
        session.call("project.save", {"path": str(out_dir / SAMPLE)})
    finally:
        session.close()
    print(f"write_street_signs_sample: wrote {SAMPLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
