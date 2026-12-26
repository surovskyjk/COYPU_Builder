"""T-309 acceptance 3: the map's scale at three places against a second computation, and the setting-out table
of a curve worked out by hand, in the reply and in the three files read back. The height systems' names."""

from __future__ import annotations

import csv
import io
import math
import re

import openpyxl
import pytest

import pdf_probe
from accuracy import krovak
from accuracy.check import within
from coypu_io_drawings import table_pdf
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.heights import usual_difference
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused

RADIUS_BESSEL = 6_380_703.6  # the mean radius of curvature at 49.5°, a second value from outside the product
E0, N0 = -742_318.274, -1_026_954.913
R, TURN, LEG = 300.0, math.radians(60.0), 400.0


@pytest.mark.parametrize(
    ("place", "lon", "lat", "h"),
    [("Kralupy", 14.31, 50.24, 180.0), ("Ostrava", 18.26, 49.83, 220.0), ("Zlin", 17.67, 49.22, 230.0)],
)
async def test_the_map_scale_is_the_second_computations(place, lon, lat, h):
    session = Session(session_id="scale", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    e, n = krovak.grid(lon, lat)
    reply = await ok(session, "project.map_scale", {"e": e, "n": n, "h": h})
    plane = 1e6 * (krovak.scale(lon, lat) - 1.0)
    height = -1e6 * h / (RADIUS_BESSEL + h)
    within(f"{place}: the projection", abs(reply["projection_mm_per_km"] - plane), 0.5, "mm/km")
    within(f"{place}: the height", abs(reply["height_mm_per_km"] - height), 0.5, "mm/km")
    both = (1.0 + plane / 1e6) * (1.0 + height / 1e6) - 1.0
    within(f"{place}: both", abs(reply["combined_mm_per_km"] - 1e6 * both), 0.5, "mm/km")
    assert reply["height_system"] == "Bpv" and not reply["height_system_set"]


async def curve_session() -> tuple[Session, str]:
    """East 400 m, then a curve of R 300 m to the left through 60°, on a level profile with no transition."""
    session = Session(session_id="setting_out", expected_token=None, hello_received=True)
    base = {"easting": E0, "northing": N0, "height": 200.0}
    await ok(session, "project.new", {"crs": "EPSG:5514", "base_point": base})
    none = {"kind": "none", "length": 0.0}
    corner = {"e": E0 + LEG, "n": N0, "radius": R, "entry": none, "exit": none}
    end = {"e": E0 + LEG + LEG * math.cos(TURN), "n": N0 + LEG * math.sin(TURN)}
    created = await ok(
        session,
        "design.create",
        {
            "name": "Curve",
            "pis": [{"e": E0, "n": N0}, corner, end],
            "vpis": [{"station": 0.0, "height": 210.0}, {"station": 700.0, "height": 217.0}],
        },
    )
    return session, created["design_id"]


def by_hand(station: float) -> tuple[float, float, float]:
    """E, N and the bearing in gon, from the tangent T = R·tan 30° and the arc's centre."""
    tangent = R * math.tan(TURN / 2.0)
    begin, end = LEG - tangent, LEG - tangent + R * TURN
    if station <= begin:
        return E0 + station, N0, 100.0
    if station <= end:
        turn = (station - begin) / R
        return (
            E0 + begin + R * math.sin(turn),
            N0 + R * (1.0 - math.cos(turn)),
            100.0 - 200.0 * turn / math.pi,
        )
    past = tangent + station - end
    return E0 + LEG + past * math.cos(TURN), N0 + past * math.sin(TURN), 100.0 - 200.0 * TURN / math.pi


async def test_the_table_of_a_curve_is_the_one_worked_out_by_hand():
    session, design = await curve_session()
    request = {"design_id": design, "interval_m": 25.0, "lines": ["axis"], "offsets": [2.5]}
    reply = await ok(session, "design.setting_out", request)
    axis, side = reply["lines"]
    names = [kind for point in axis["points"] for kind in point["kinds"] if kind != "point"]
    assert names == ["start", "tc", "ct", "end"]
    worst = turned = 0.0
    for point, beside in zip(axis["points"], side["points"], strict=True):
        e, n, bearing = by_hand(point["station"])
        worst = max(worst, math.hypot(point["e"] - e, point["n"] - n))
        across = math.radians(
            0.9 * bearing
        )  # the left of a bearing b clockwise from north is (-cos b, sin b)
        e, n = e - 2.5 * math.cos(across), n + 2.5 * math.sin(across)
        worst = max(worst, math.hypot(beside["e"] - e, beside["n"] - n))
        worst = max(worst, abs(point["h"] - 210.0 - 0.01 * point["station"]))
        turned = max(turned, abs(point["bearing_gon"] - bearing))
    within("the setting-out table", 1e3 * worst, 0.1)
    within("the table's bearings", turned, 1e-6, "gon")
    at_curve = next(point for point in axis["points"] if "tc" in point["kinds"])
    assert at_curve["radius_m"] == pytest.approx(300.0) and at_curve["grade_permille"] == pytest.approx(10.0)


@pytest.mark.parametrize("order", ["EN", "YX"])
async def test_the_files_read_back_are_the_table(tmp_path, order, monkeypatch):
    plain = table_pdf.table_pdf
    monkeypatch.setattr(table_pdf, "table_pdf", lambda *args, **kw: plain(*args, **kw, compress=False))
    session, design = await curve_session()
    request = {"design_id": design, "interval_m": 25.0, "order": order, "decimals": 4}
    held = {}
    for suffix in ("csv", "xlsx", "pdf"):
        path = tmp_path / f"table.{suffix}"
        reply = await ok(session, "design.export_setting_out", {**request, "path": str(path)})
        assert reply["rows"] == 34  # every 25 m to 750, the arc's two ends and the end
        held[suffix] = path.read_bytes()
    text = held["csv"].decode("utf-8-sig")
    lines = list(csv.reader(io.StringIO(text)))
    assert re.search(r"1\d\d\.\d mm per km shorter on the map than on the ground", text)
    start = next(k for k, line in enumerate(lines) if len(line) > 6)
    written = lines[start + 1 :]
    worst = 0.0
    for line in written:
        e, n, bearing = by_hand(float(line[3]))
        sign = 1.0 if order == "EN" else -1.0
        worst = max(worst, abs(float(line[4]) - sign * e), abs(float(line[5]) - sign * n))
        expected = bearing if order == "EN" else (bearing + 200.0) % 400.0
        assert abs(float(line[7]) - expected) <= 1e-5
    within(f"the file's coordinates, {order}", 1e3 * worst, 0.1)
    sheet = openpyxl.load_workbook(io.BytesIO(held["xlsx"])).worksheets[0]
    cells = [row for row in sheet.iter_rows(values_only=True) if isinstance(row[1], int)]
    assert [f"{row[4]:.4f}" for row in cells] == [line[4] for line in written]
    paper = {
        "".join(chr(code) for code in text.codes)
        for page in pdf_probe.read_pdf(held["pdf"]).pages
        for text in page.drawing().texts
    }
    assert all(line[4] in paper and line[5] in paper for line in written)


async def test_the_height_system_reaches_the_files_and_a_name_replaces_the_implied_one(tmp_path):
    session, design = await curve_session()
    path = tmp_path / "axis.xml"
    await ok(session, "design.export_landxml", {"design_ids": [design], "path": str(path)})
    assert 'verticalDatum="Bpv"' in path.read_text("utf-8")
    await ok(session, "project.set_setting", {"key": "heights.system", "value": " EVRF2007 "})
    reply = await ok(session, "design.setting_out", {"design_id": design, "points": "main"})
    assert reply["height_system"] == "EVRF2007"
    await refused(session, "project.set_setting", {"key": "heights.system", "value": ""})


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"points": "all"}, "setting_out.bad_points"),
        ({"lines": ["roof"]}, "setting_out.bad_line"),
        ({"lines": []}, "setting_out.no_line"),
        ({"interval_m": 0.0}, "setting_out.bad_interval"),
        ({"offsets": [float("nan")]}, "setting_out.bad_offsets"),
        ({"design_id": "none"}, "setting_out.unknown_design"),
    ],
)
async def test_a_wrong_choice_is_refused_with_its_key(change, key):
    session, design = await curve_session()
    error = await refused(session, "design.setting_out", {"design_id": design, **change})
    assert error.key == key


async def test_y_and_x_are_refused_outside_the_krovak_grid(tmp_path):
    """The table has no second meaning for "both positive" on another grid: it wrote -E and -N there."""
    session = Session(session_id="utm", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:32633"})
    pis = [{"e": 458_000.0, "n": 5_545_000.0}, {"e": 459_000.0, "n": 5_545_000.0}]
    vpis = [{"station": 0.0, "height": 210.0}, {"station": 1000.0, "height": 217.0}]
    created = await ok(session, "design.create", {"name": "Line", "pis": pis, "vpis": vpis})
    path = tmp_path / "table.csv"
    request = {"design_id": created["design_id"], "path": str(path)}
    error = await refused(session, "design.export_setting_out", {**request, "order": "YX"})
    assert error.key == "setting_out.order_not_krovak" and not path.exists()
    assert "Křovák" in error.message and "choose E, N" in error.message
    await ok(session, "design.export_setting_out", {**request, "order": "EN"})
    assert path.exists()


def test_a_height_above_the_ellipsoid_is_known_to_be_far_from_a_levelled_one():
    assert usual_difference("WGS 84", "Bpv") == (42.0, 48.0)
    assert usual_difference("Bpv", "WGS 84") == (-48.0, -42.0)
    assert usual_difference("a local bench mark", "Bpv") is None
    assert ProjectCRS("EPSG:5514").is_projected
