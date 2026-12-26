"""T-322 through the protocol: the two settings' life, every place that shows a quantity reads their value
(contracts 2, 6 and 7), and `corridor.solids` (contract 5)."""

from __future__ import annotations

import csv
import math
import re

import ifcopenshell
import openpyxl
import pytest
from ifcopenshell.util import element as element_util

from coypu_server import drawing_tables
from coypu_server.inproc import InProcessError
from quantity_support import SECTION_SINGLE, section_sha
from test_missing_corridor_said import LENGTH_M, session, track_with_a_section  # noqa: F401  the fixture

FILL, BED = "earthworks.fill", "layer.ballast.volume"
FILL_FROM, BALLAST = "measure.fill_from", "measure.ballast_sleepers"


def choose(session, key: str, value: str | None) -> None:  # noqa: F811
    session.call("project.set_setting", {"key": key, "value": value})


def measured(session, **params) -> dict:  # noqa: F811
    session.call("quantities.compute", {})
    return session.call("quantities.get", params)


def sums(answer: dict) -> dict[str, dict]:
    return {item["code"]: item for item in answer["total"]}


@pytest.fixture
def built(session):  # noqa: F811
    design = track_with_a_section(session, "Track")
    session.call("corridor.build", {"design_id": design})
    return session, design


def test_a_rule_is_an_edit_that_ages_the_quantities_and_not_the_corridor(built, tmp_path):
    session, design = built  # noqa: F811
    first = measured(session)
    assert first["rules"] == {"fill_from": "original_ground", "ballast_sleepers": "included"}
    choose(session, FILL_FROM, "stripped_ground")
    assert session.call("quantities.get", {})["stale"] is True
    assert session.call("quantities.get", {})["rules"]["fill_from"] == "original_ground"  # as it was computed
    assert session.call("corridor.volumes", {"design_id": design})["stale"] is False
    assert session.call("corridor.solids", {"design_id": design})["reason"] == ""
    second = measured(session)
    assert second["rules"]["fill_from"] == "stripped_ground"
    assert sums(second)[FILL]["value"] == sums(first)[FILL]["other"][0]["value"] > sums(first)[FILL]["value"]
    session.call("history.undo")
    assert sums(measured(session))[FILL] == sums(first)[FILL]
    session.call("history.redo")
    path = tmp_path / "saved.coypub"
    session.call("project.save", {"path": str(path)})
    session.call("project.open", {"path": str(path)})
    session.call("corridor.build", {"design_id": design})
    assert sums(measured(session))[FILL] == sums(second)[FILL]


@pytest.mark.parametrize("value", ["", "deducted", "Original_ground"])
def test_a_value_that_is_no_choice_is_refused_and_nothing_changes(built, value):
    session, _design = built  # noqa: F811
    with pytest.raises(InProcessError) as refused:
        choose(session, FILL_FROM, value)
    assert refused.value.key == "setting.bad_value"
    assert measured(session)["rules"]["fill_from"] == "original_ground"


def test_both_rules_are_one_step(built):
    session, _design = built  # noqa: F811
    first = measured(session)
    position = session.project.history_cursor
    params = {"key": FILL_FROM, "value": "stripped_ground", "also": {BALLAST: "deducted"}}
    session.call("project.set_setting", params)
    assert session.project.history_cursor == position + 1
    assert measured(session)["rules"] == {"fill_from": "stripped_ground", "ballast_sleepers": "deducted"}
    session.call("history.undo")
    assert measured(session)["rules"] == first["rules"]
    with pytest.raises(InProcessError):
        session.call("project.set_setting", {**params, "also": {BALLAST: "none"}})
    assert measured(session)["rules"] == first["rules"]  # neither is stored when one is refused


def test_a_stored_rule_this_version_does_not_know_is_the_default_with_a_warning(built, caplog):
    session, _design = built  # noqa: F811
    session.project.settings[FILL_FROM] = '"from_the_moon"'
    with caplog.at_level("WARNING"):
        answer = measured(session)
    assert answer["project_rules"]["fill_from"] == "original_ground"
    assert FILL_FROM in caplog.text


def _ifc_volumes(path) -> tuple[float, float, float, float]:
    """The bed's volume as `Volume`, `GrossVolume` and net, and the fill's `CompactedVolume`, summed."""
    file = ifcopenshell.open(str(path))
    found = [0.0, 0.0, 0.0, 0.0]
    for product in file.by_type("IfcProduct"):
        sets = element_util.get_psets(product, qtos_only=True)
        course = sets.get("Qto_CourseBaseQuantities", {})
        if "GrossVolume" in course:
            found[0] += course["Volume"]
            found[1] += course["GrossVolume"]
        found[2] += sets.get("COYPU_Quantities", {}).get(f"{BED}.net", 0.0)
        found[3] += sets.get("Qto_EarthworksFillBaseQuantities", {}).get("CompactedVolume", 0.0)
    return tuple(found)


@pytest.mark.parametrize("fill", ["original_ground", "stripped_ground"])
@pytest.mark.parametrize("bed", ["included", "deducted"])
def test_every_place_that_shows_a_quantity_reads_the_settings_value(built, tmp_path, fill, bed):
    """The panel, the CSV report, the workbook, the sheet's table, the comparison, the estimate and the IFC
    file hold the value of the setting, and those that a person reads say which rule it follows."""
    session, design = built  # noqa: F811
    both = {}
    for code, other_key in ((FILL, "fill"), (BED, "bed")):
        item = sums(measured(session))[code]
        both[other_key] = {item["basis"]: item["value"]} | {o["basis"]: o["value"] for o in item["other"]}
    assert len(set(both["fill"].values())) == len(set(both["bed"].values())) == 2
    here = session.project.active_variant_id()
    copy = session.call("variant.create", {"name": "Copy"})["id"]
    session.call("variant.activate", {"id": copy})
    (copied,) = [
        item["alignment_id"]
        for item in session.call("project.get", {})["alignments"]
        if item["alignment_id"] != design
    ]
    session.call("corridor.build", {"design_id": copied})
    session.call("quantities.compute", {})
    session.call("variant.activate", {"id": here})
    session.call("corridor.build", {"design_id": design})
    choose(session, FILL_FROM, fill)
    choose(session, BALLAST, bed)
    wanted = {FILL: both["fill"][fill], BED: both["bed"][bed]}
    session.call("pricelist.set_active", {"hash": session.call("pricelist.list", {})["builtin"][0]["hash"]})

    # the panel: the groups, the records and their other value
    answer = measured(session, group_by=["code"], include_records=True)
    assert answer["rules"] == {"fill_from": fill, "ballast_sleepers": bed}
    for code, value in wanted.items():
        assert sums(answer)[code]["value"] == value
        (record,) = [item for item in answer["records"] if item["code"] == code]
        assert record["value"] == value
        assert record["other"][0]["value"] in both["fill" if code == FILL else "bed"].values()
        assert record["other"][0]["value"] != value
    assert next(item for item in answer["records"] if item["code"] == BED)["sleepers"] == "drawn"

    # the comparison: the copy was measured by the rules of its time
    compared = session.call(
        "quantities.compare", {"variant_a": copy, "variant_b": here, "group_by": ["code"]}
    )
    assert compared["rules"] == {"fill_from": fill, "ballast_sleepers": bed}
    totals = {item["code"]: item for item in compared["total"]}
    for code, value in wanted.items():
        assert (totals[code]["a"], totals[code]["b"], totals[code]["difference"]) == (value, value, 0.0)

    # the estimate
    estimate = session.call("estimate.get", {"group_by": ["code"]})
    assert estimate["rules"] == {"fill_from": fill, "ballast_sleepers": bed}
    lines = estimate["lines"]
    for value in wanted.values():
        assert any(math.isclose(float(line["quantity"]), value, abs_tol=0.01) for line in lines), value

    # the sheet's table
    rows = drawing_tables._quantities(session.project, session.project.active_variant_id(), "")
    assert [row["item"] for row in rows[:2]] == [f"rule_{fill}", f"rule_{bed}"]
    held = {row["item"]: row["quantity"] for row in rows}
    assert {code: held[code] for code in wanted} == wanted

    # the workbook and the CSV report
    session.call("report.export", {"path": str(tmp_path / "q.xlsx"), "format": "xlsx"})
    book = openpyxl.load_workbook(tmp_path / "q.xlsx")
    cells = [row for page in book for row in page.values]
    numbers = [cell for row in cells for cell in row if isinstance(cell, float)]
    for key, value in wanted.items():
        assert any(math.isclose(number, value, abs_tol=0.01) for number in numbers), key
    session.call("report.export", {"path": str(tmp_path / "q.csv"), "format": "csv"})
    lines_csv = [
        row for file in tmp_path.rglob("*.csv") for row in csv.reader(file.open(encoding="utf-8-sig"))
    ]
    said = {
        "original_ground": "from the original ground",
        "stripped_ground": "after the topsoil is taken off",
        "included": "with the space its sleepers",
        "deducted": "without the space its sleepers",
    }
    for text_rows in (cells, lines_csv):
        joined = " ".join(str(cell) for row in text_rows for cell in row if cell is not None)
        for name in (fill, bed):
            # the workbook always says the rules; a CSV file only where one is not the default
            told = text_rows is cells or (fill, bed) != ("original_ground", "included")
            assert bool(re.search(said[name], joined, re.IGNORECASE)) == told, (name, joined[:600])

    # the IFC file
    session.call("ifc.export", {"path": str(tmp_path / "m.ifc"), "overwrite": True, "options": {}})
    volume, gross, net, compacted = _ifc_volumes(tmp_path / "m.ifc")
    assert volume == pytest.approx(wanted[BED], rel=1e-9)
    assert gross == pytest.approx(both["bed"]["included"], rel=1e-9)
    assert net == pytest.approx(both["bed"]["deducted"], rel=1e-9)
    assert compacted == pytest.approx(wanted[FILL], rel=1e-9)
    texts = set()
    for product in ifcopenshell.open(str(tmp_path / "m.ifc")).by_type("IfcProduct"):
        values = element_util.get_psets(product).get("COYPU_Measuring", {})
        texts |= {(key, value) for key, value in values.items() if key != "id"}
    assert {key for key, _text in texts} == {"CompactedVolume", "BallastVolume"} and len(texts) == 2
    for name, key in ((fill, "CompactedVolume"), (bed, "BallastVolume")):
        assert re.search(said[name].replace("its", "the"), dict(texts)[key], re.IGNORECASE)


# --- corridor.solids --------------------------------------------------------------------------------------


def test_the_solids_of_the_corridor_are_its_quantities_and_their_parts_sum(built):
    session, design = built  # noqa: F811
    answer = session.call("corridor.solids", {"design_id": design})
    assert (answer["station_from"], answer["station_to"], answer["reason"]) == (0.0, LENGTH_M, "")
    solids = {item["code"]: item for item in answer["solids"]}
    held = {item["code"]: item for item in measured(session)["total"] if item["dimension"] == "volume"}
    assert set(held) <= set(solids)
    for code, item in held.items():
        assert solids[code]["measure"]["volume_m3"] == pytest.approx(item["value"], abs=1e-9)
        assert solids[code]["measure"]["basis"] == item["basis"]
        assert [o["basis"] for o in solids[code]["other"]] == [o["basis"] for o in item["other"]]
    middle = 0.4321 * LENGTH_M
    ranges = [{"station_to": middle}, {"station_from": middle}]
    parts = [session.call("corridor.solids", {"design_id": design, **item})["solids"] for item in ranges]
    for whole, first, second in zip(answer["solids"], *parts, strict=True):
        both = first["measure"]["volume_m3"] + second["measure"]["volume_m3"]
        assert both == pytest.approx(whole["measure"]["volume_m3"], abs=1e-9)
    at = session.call("corridor.solids", {"design_id": design, "station": middle})["solids"]
    assert all(item["measure"]["area_m2"] is not None for item in at)
    choose(session, FILL_FROM, "stripped_ground")
    turned = {i["code"]: i for i in session.call("corridor.solids", {"design_id": design})["solids"]}
    assert turned[FILL]["measure"] == solids[FILL]["other"][0]


def test_the_range_is_held_to_the_corridor_and_a_bad_one_is_refused(built):
    session, design = built  # noqa: F811
    answer = session.call("corridor.solids", {"design_id": design, "station_from": -50.0, "station_to": 10.0})
    assert (answer["station_from"], answer["station_to"]) == (0.0, 10.0)
    for bad in (
        {"station_from": 20.0, "station_to": 10.0},
        {"station_from": 10.0, "station_to": 10.0},
        {"station_from": LENGTH_M + 1.0},
        {"station_to": -1.0},
        {"station": float("nan")},
    ):
        with pytest.raises(InProcessError) as refused:
            session.call("corridor.solids", {"design_id": design, **bad})
        assert refused.value.code == "E_BAD_PARAMS"


def test_a_corridor_that_is_not_current_has_no_solids_and_the_reason(session):  # noqa: F811
    design = track_with_a_section(session, "Track")
    assert session.call("corridor.solids", {"design_id": design})["reason"] == "corridor_not_built"
    session.call("corridor.build", {"design_id": design})
    assert session.call("corridor.solids", {"design_id": design})["solids"]
    region = {"station_from": 0.0, "station_to": LENGTH_M / 2.0, "section_ref": section_sha(SECTION_SINGLE)}
    session.call("section.assign", {"design_id": design, "regions": [region]})
    stale = session.call("corridor.solids", {"design_id": design})
    assert (stale["reason"], stale["solids"]) == ("corridor_stale", [])
