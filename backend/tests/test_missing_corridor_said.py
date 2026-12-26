"""A design with a section but no current corridor is said wherever its layers and earthworks are missing
(T-317, F470), and everything that stands on the ground says the same when one of two terrains is not
available (F472)."""

from __future__ import annotations

import csv

import openpyxl
import pytest

from coypu_kernel.messages import MessageError
from coypu_server import drawing_tables, quantity_jobs, sections
from coypu_server.inproc import InProcessError, InProcessSession
from e2e.steps import write_synthetic_ground
from quantity_support import SECTION_SINGLE, section_sha
from test_reopened_projects import (
    BOX,
    CRS,
    LENGTH_M,
    NORTH,
    WEST,
    _build,
    _forget_the_cache,
    _opened,
    _publish_next_edition,
    _track,
    service,  # noqa: F401  the fixture
)

HEIGHT = 200.0


@pytest.fixture
def session(tmp_path):
    found = InProcessSession()
    found.new_project(crs=CRS, base_point=(WEST, NORTH, HEIGHT))
    ground = write_synthetic_ground(tmp_path / "ground.xml", BOX, height=lambda e, n: 0.0 * e + HEIGHT)
    settings = {"horizontal_crs": CRS}
    params = {"path": str(ground), "kind": "terrain", "format_id": "landxml-surface", "settings": settings}
    found.call("import.run", {**params, "name": "ground"})
    yield found
    found.close()


def track_with_a_section(session: InProcessSession, name: str, north: float = 0.0) -> str:
    pis = [{"e": WEST, "n": NORTH + north}, {"e": WEST + LENGTH_M, "n": NORTH + north}]
    vpis = [{"station": s, "height": HEIGHT + 2.0} for s in (0.0, LENGTH_M)]
    made = session.call("design.create", {"name": name, "mode": "heavy_rail", "pis": pis, "vpis": vpis})
    region = {"station_from": 0.0, "station_to": LENGTH_M, "section_ref": section_sha(SECTION_SINGLE)}
    session.call("section.assign", {"design_id": made["design_id"], "regions": [region]})
    return made["design_id"]


def activate_rules(session: InProcessSession) -> None:
    packs = session.call("rules.list", {})["packs"]
    pack = next(item for item in packs if "heavy_rail" in item["modes"])
    session.call("rules.set_active", {"mode": "heavy_rail", "hash": pack["hash"]})


def not_measured(session: InProcessSession) -> dict[str, str]:
    return {row["key"]: row["reason"] for row in session.call("quantities.get", {})["not_measured"]}


def codes(session: InProcessSession) -> set[str]:
    return {row["code"] for row in session.call("quantities.get", {})["total"]}


def unchecked(session: InProcessSession) -> dict[str, str]:
    session.call("checks.run", {})
    rows = session.call("checks.issues", {})["not_checked"]
    return {row["check"]: row["reason"] for row in rows if row["check"].startswith("earthworks.")}


def test_the_quantities_and_the_checks_name_a_design_whose_corridor_is_not_built(session):
    built = track_with_a_section(session, "Built")
    missing = track_with_a_section(session, "Missing", 30.0)
    session.call("corridor.build", {"design_id": built})
    activate_rules(session)
    session.call("quantities.compute", {})
    assert not_measured(session) == {f"{missing}/corridor": "corridor_not_built"}
    assert "earthworks.fill" in codes(session)  # the built one is measured
    assert set(unchecked(session).values()) == {"corridor_not_built"}


def test_a_build_after_the_quantities_makes_them_stale_and_a_new_compute_holds_its_layers(session):
    """The result was kept by the history position, which a build does not move, so it stayed without the
    corridor for ever."""
    design = track_with_a_section(session, "Track")
    session.call("quantities.compute", {})
    assert not_measured(session) == {f"{design}/corridor": "corridor_not_built"}
    assert "layer.ballast.volume" not in codes(session)
    assert session.call("quantities.get", {})["stale"] is False
    session.call("corridor.build", {"design_id": design})
    assert session.call("quantities.get", {})["stale"] is True
    assert session.call("quantities.compute", {})["cached"] is False
    assert not_measured(session) == {}
    assert {"layer.ballast.volume", "earthworks.fill"} <= codes(session)
    assert session.call("quantities.get", {})["stale"] is False
    assert session.call("quantities.compute", {})["cached"] is True


def test_a_corridor_older_than_its_design_is_out_of_date_not_missing(session):
    design = track_with_a_section(session, "Track")
    session.call("corridor.build", {"design_id": design})
    assert unchecked(session).get("earthworks.cut_slope") != "corridor_stale"
    region = {"station_from": 0.0, "station_to": LENGTH_M - 50.0, "section_ref": section_sha(SECTION_SINGLE)}
    session.call("section.assign", {"design_id": design, "regions": [region]})
    session.call("quantities.compute", {})
    assert not_measured(session) == {f"{design}/corridor": "corridor_stale"}
    activate_rules(session)
    assert set(unchecked(session).values()) == {"corridor_stale"}


def test_the_reports_and_the_sheets_table_name_the_design(session, tmp_path):
    track_with_a_section(session, "Second track")
    session.call("pricelist.set_active", {"hash": session.call("pricelist.list", {})["builtin"][0]["hash"]})
    session.call("quantities.compute", {})
    session.call("report.export", {"path": str(tmp_path / "q.xlsx"), "format": "xlsx"})
    book = openpyxl.load_workbook(tmp_path / "q.xlsx")
    rows = [[cell for cell in row if cell is not None] for page in book for row in page.values]
    said = "the corridor is not built"
    assert any(row[:1] == ["Second track"] and str(row[1:]).count(said) == 1 for row in rows)
    out = tmp_path / "q.csv"
    session.call("report.export", {"path": str(out), "format": "csv"})
    lines = [row for file in tmp_path.rglob("*.csv") for row in csv.reader(file.open(encoding="utf-8-sig"))]
    assert any("Second track" in row and said in " ".join(row) for row in lines)
    result = quantity_jobs.held_now(session.project)
    assert quantity_jobs.unmeasured_corridors(session.project, result) == (
        ("Second track", "corridor_not_built"),
    )
    first = drawing_tables._quantities(session.project, session.project.active_variant_id(), "")[0]
    assert "Second track" in map(str, first.values())


def test_everything_on_the_ground_says_the_same_while_a_terrain_is_not_available(
    service,  # noqa: F811
    monkeypatch,
    tmp_path,
):
    path, _first = _build(tmp_path)
    _forget_the_cache()
    _publish_next_edition(service, monkeypatch)
    session = _opened(path)
    try:
        track = _track(session)
        project = session.project
        assert sections.known_ground(project, project.terrain.stack) is None
        why = sections.ground_unknown(project)
        assert isinstance(why, MessageError) and why.key == "ground.terrain_not_available"
        activate_rules(session)
        # a corridor, the quantities and the checks
        session.call("corridor.build", {"design_id": track, "spacing_m": 5.0})
        volumes = session.call("corridor.volumes", {"design_id": track})
        assert volumes["stale_reason"]["key"] == "corridor.terrain_not_available"
        session.call("quantities.compute", {})
        assert not_measured(session)[f"{track}/earthworks"] == "no_terrain"
        assert set(unchecked(session).values()) == {"no_terrain"}
        # a structure: its piers do not reach down to the landscape 40 m above them
        (bridge,) = session.call("structure.list", {})["structures"]
        layout = session.call("structure.get", {"id": bridge["id"]})["layout"]
        assert layout["warnings"][0]["key"] == "ground.terrain_not_available"
        # a placed object, and trees scattered on the ground
        e, n = WEST + 100.0, NORTH + 20.0
        preview = session.call(
            "object.preview",
            {
                "ref": "tree_simple",
                "pointer": {"e": e, "n": n, "h": 0.0},
                "snap": {"track": False, "height_ref": "ground"},
            },
        )
        assert preview["key"] == "ground.terrain_not_available"
        square = [[e, n], [e + 40.0, n], [e + 40.0, n + 40.0], [e, n + 40.0]]
        spec = {
            "kind": "scatter",
            "polygon": square,
            "density_per_ha": 40.0,
            "min_distance_m": 4.0,
            "seed": 7,
        }
        with pytest.raises(InProcessError) as refused:
            session.call("generator.create", {"kind": "scatter", "ref": "tree_simple", "spec": spec})
        assert refused.value.key == "ground.terrain_not_available"
    finally:
        session.close()
