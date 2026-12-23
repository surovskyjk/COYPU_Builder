"""Every layout rule the app ships places something with the shipped rule pack of its mode (T-297, the audit
of 2026-12-23: a tram signs rule read a limit the tram pack left out, so nobody could place it)."""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_params import load as load_definition
from coypu_server.inproc import InProcessSession

PACKAGE = Path(__file__).resolve().parents[1] / "packages" / "design" / "src" / "coypu_design"
E0, N0 = -740000.0, -1040000.0
LENGTH_M = 1100.0
FAMILY = "heavy_rail_turnout_r300_1in9"
RULES_OF_MODE = {"heavy_rail": "cz_rail", "light_rail_tram": "cz_tram", "trolleybus": "cz_trolleybus"}
BUILT_IN = sorted((PACKAGE / "systems" / "catalogue").glob("*.yaml"))
PACKED = sorted((PACKAGE / "packs").glob("*/layouts/*.yaml"))


def line(session: InProcessSession, name: str, mode: str, points, radius: float | None = None) -> str:
    pis = [{"e": E0 + x, "n": N0 + y} for x, y in points]
    if radius is not None:
        pis[1]["radius"] = radius
    vpis = [{"station": 0.0, "height": 200.0}, {"station": LENGTH_M, "height": 200.0}]
    made = session.call("design.create", {"name": name, "mode": mode, "pis": pis, "vpis": vpis})
    return made["design_id"]


def test_every_folder_of_rules_is_read():
    assert len(BUILT_IN) >= 8
    assert {path.stem for path in PACKED} >= {"cz_tram_signs", "cz_line_signs", "cz_catenary"}


@pytest.mark.parametrize("path", [*BUILT_IN, *PACKED], ids=lambda path: path.stem)
def test_a_shipped_rule_places_with_the_shipped_pack_of_its_mode(path):
    rule = load_definition(path.read_text(encoding="utf-8"), source=path.name).data
    mode, kind = rule["mode"], rule["kind"]
    session = InProcessSession()
    try:
        session.new_project(crs="EPSG:5514", base_point=(E0, N0, 200.0))
        folders = {
            pack["name"]: pack["path"] for pack in session.call("catalogue.bundled_packs", {})["packs"]
        }
        needed = {RULES_OF_MODE[mode], *([path.parent.parent.name] if path in PACKED else [])}
        for name in sorted(needed):
            session.call("catalogue.import_pack", {"path": folders[name], "activate": True})
        bend = [(0.0, 0.0), (600.0, 0.0), (1150.0, 200.0)]
        track = line(session, "Track", mode, bend, radius=300.0)
        inputs: dict = {"tracks": [{"design": track, "s_from": 0.0, "s_to": 500.0}], "side": 1}
        if kind == "crossing":
            inputs["road"] = line(session, "Road", "road_service", [(200.0, -200.0), (200.0, 900.0)])
            inputs["tracks"][0].update(s_from=195.0, s_to=205.0)
        if kind == "signals":
            placement = {"main": track, "station": 450.0, "hand": "left"}
            session.call("junction.place", {"family": FAMILY, "placement": placement})
        if kind == "signs":
            inputs["tracks"][0]["s_to"] = LENGTH_M
            session.call("design.set_line_speed", {"design_id": track, "line_speed_kmh": 60.0})
        if kind == "platform_furniture":
            platform = {"kind": "rule", "rule": "example_platform", "inputs": inputs}
            session.call("generator.create", {"kind": "rule", "ref": "", "spec": platform})
        spec = {"kind": "rule", "rule": rule["name"], "inputs": inputs}
        made = session.call("generator.create", {"kind": "rule", "ref": "", "spec": spec})
        assert made["created"] > 0, made["not_placed"]
    finally:
        session.close()
