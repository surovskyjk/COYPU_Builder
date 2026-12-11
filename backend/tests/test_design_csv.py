"""T-176, criteria 3 and 4, and the CSV mutants of criterion 7: the PI and VPI CSV of a design.

A design written to CSV and read back is equal, field by field, and so it is with `;` separators and `,`
decimals, with a BOM and with CRLF line ends. Both Křovák token conventions read to the same (E, N). Each
refused line is reported as `file:line: message` and the file gives no rows; a file past either cap is refused
within a second. A missing value takes the existing design's value, then the template's default."""

from __future__ import annotations

import math
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_design.alignment.start import CurveDefaults
from coypu_io_landxml import design_csv
from coypu_io_landxml.design_csv import DesignCsvError, PiRow, VpiRow
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.modes import Mode

ORIGIN = (-743210.123456789, -1043567.987654321)
KINDS = ("clothoid", "bloss", "cubic_parabola", "clothoid")
CAP_SECONDS = 1.0


def _design() -> AlignmentDesign:
    """Five legs of about 800 m in Křovák coordinates, with every transition kind, values of many digits, two
    curves with cant and a profile with a vertical curve."""
    e, n = ORIGIN
    pis = [PI(e, n, None)]
    heading = 0.3
    turns = (0.25, -0.3, 0.28, -0.22)
    for k in range(4):
        e += 800.0137 * math.cos(heading)
        n += 800.0137 * math.sin(heading)
        heading += turns[k]
        pis.append(
            PI(
                e,
                n,
                600.0 + k * 37.123456789,
                TransitionSpec(KINDS[k], 50.0 + k * 3.3333333333),
                TransitionSpec(KINDS[(k + 1) % 4], 45.1 + k / 7.0),
            )
        )
    e += 800.0137 * math.cos(heading)
    n += 800.0137 * math.sin(heading)
    pis.append(PI(e, n, None))
    vpis = (VPI(0.0, 210.123456789), VPI(1500.333333333, 214.7777777777, 8000.123), VPI(3500.5, 209.1))
    cant = (CurveCant(1, 80.5), CurveCant(3, 100.25))
    return AlignmentDesign(
        id="csv", name="csv", mode=Mode.HEAVY_RAIL, station_start=0.0, pis=tuple(pis), vpis=vpis, cant=cant
    )


@pytest.fixture(scope="module")
def krovak() -> ProjectCRS:
    return ProjectCRS("EPSG:5514")


def _read_back(pis_path: Path, vpis_path: Path, crs: ProjectCRS | None) -> AlignmentDesign:
    design = _design()
    pis, cant = design_csv.pis_from_rows(design_csv.read_pis_csv(pis_path, crs=crs))
    vpis = design_csv.vpis_from_rows(design_csv.read_vpis_csv(vpis_path))
    return replace(design, pis=pis, vpis=vpis, cant=cant)


def _write(path: Path, text: str, *, bom: bool = False, crlf: bool = False) -> Path:
    body = text.replace("\n", "\r\n") if crlf else text
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + body.encode("utf-8"))
    return path


def _semicolons(text: str) -> str:
    """The same file with `;` separators and `,` decimals, declared in a comment line."""
    lines = ["# decimal=,"]
    for line in text.split("\n"):
        if not line or line.startswith("#"):
            lines.append(line)
            continue
        lines.append(";".join(cell.replace(".", ",") for cell in line.split(",")))
    return "\n".join(lines)


def _exported(tmp_path: Path, crs: ProjectCRS | None) -> tuple[Path, Path]:
    pis_path, vpis_path = tmp_path / "pis.csv", tmp_path / "vpis.csv"
    design_csv.write_pis_csv(pis_path, _design(), crs=crs)
    design_csv.write_vpis_csv(vpis_path, _design())
    return pis_path, vpis_path


def _refusal(path: Path, *, crs: ProjectCRS | None = None, vpis: bool = False) -> tuple[str, ...]:
    with pytest.raises(DesignCsvError) as caught:
        if vpis:
            design_csv.read_vpis_csv(path)
        else:
            design_csv.read_pis_csv(path, crs=crs)
    return caught.value.lines


# --- criterion 3: the round trip --------------------------------------------------------------------------


def test_the_design_is_feasible():
    evaluate_full(_design())


def test_a_design_written_and_read_back_is_equal_field_by_field(tmp_path, krovak):
    original = _design()
    pis_path, vpis_path = _exported(tmp_path, krovak)
    back = _read_back(pis_path, vpis_path, krovak)
    for k, (a, b) in enumerate(zip(original.pis, back.pis, strict=True)):
        assert (a.e, a.n, a.radius, a.entry, a.exit, a.locks) == (
            b.e,
            b.n,
            b.radius,
            b.entry,
            b.exit,
            b.locks,
        ), k
    assert back.vpis == original.vpis
    assert back.cant == original.cant
    assert back == original


def test_the_written_file_is_lf_utf8_with_dot_decimals(tmp_path, krovak):
    pis_path, vpis_path = _exported(tmp_path, krovak)
    for path in (pis_path, vpis_path):
        data = path.read_bytes()
        assert b"\r" not in data
        assert not data.startswith(b"\xef\xbb\xbf")
        assert data.endswith(b"\n")
    lines = pis_path.read_bytes().decode("utf-8").split("\n")
    assert lines[1] == "# order=EN sign=negative"
    assert lines[2] == ",".join(design_csv.PI_COLUMNS)
    assert lines[3].split(",")[1] == repr(ORIGIN[0])
    assert lines[3].split(",")[2] == repr(ORIGIN[1])


@pytest.mark.parametrize(("bom", "crlf"), [(False, False), (True, False), (False, True), (True, True)])
def test_semicolons_and_comma_decimals_with_a_bom_and_crlf_read_to_the_same_design(
    tmp_path, krovak, bom, crlf
):
    pis_path, vpis_path = _exported(tmp_path, krovak)
    pis_semi = _write(
        tmp_path / "pis_semi.csv", _semicolons(pis_path.read_bytes().decode()), bom=bom, crlf=crlf
    )
    vpis_semi = _write(
        tmp_path / "vpis_semi.csv", _semicolons(vpis_path.read_bytes().decode()), bom=bom, crlf=crlf
    )
    assert b";" in pis_semi.read_bytes()
    assert _read_back(pis_semi, vpis_semi, krovak) == _design()


def test_semicolon_separators_with_dot_decimals_are_detected_from_the_header(tmp_path, krovak):
    pis_path, _ = _exported(tmp_path, krovak)
    text = "\n".join(
        line if line.startswith("#") else line.replace(",", ";")
        for line in pis_path.read_bytes().decode().split("\n")
    )
    rows = design_csv.read_pis_csv(_write(tmp_path / "semi.csv", text), crs=krovak)
    assert design_csv.pis_from_rows(rows)[0] == _design().pis


def test_the_separator_is_detected_from_the_header_line():
    assert design_csv.detect_delimiter("id;e;n") == ";"
    assert design_csv.detect_delimiter("id,e,n") == ","


def test_the_ne_order_round_trips(tmp_path, krovak):
    path = tmp_path / "ne.csv"
    design_csv.write_pis_csv(path, _design(), crs=krovak, order="NE")
    first = path.read_bytes().decode().split("\n")[3].split(",")
    assert (first[1], first[2]) == (repr(ORIGIN[1]), repr(ORIGIN[0]))
    assert design_csv.pis_from_rows(design_csv.read_pis_csv(path, crs=krovak))[0] == _design().pis


def test_both_krovak_token_conventions_read_to_the_same_e_n(tmp_path, krovak):
    points = [(-743210.5, -1043567.25), (-742400.125, -1043100.0), (-741800.75, -1043650.5)]
    header = "id,e,n\n"
    negative = header + "".join(f"P{i},{e!r},{n!r}\n" for i, (e, n) in enumerate(points))
    positive = header + "".join(f"P{i},{-e!r},{-n!r}\n" for i, (e, n) in enumerate(points))
    swapped = "# order=NE\n" + header + "".join(f"P{i},{-n!r},{-e!r}\n" for i, (e, n) in enumerate(points))
    read = [
        design_csv.read_pis_csv(_write(tmp_path / f"{name}.csv", text), crs=krovak)
        for name, text in (("negative", negative), ("positive", positive), ("swapped", swapped))
    ]
    for rows in read:
        assert [(row.e, row.n) for row in rows] == points


def test_an_explicit_sign_overrides_the_value_rule(tmp_path, krovak):
    text = "# sign=negative\nid,e,n\nA,10.5,20.25\nB,30.0,40.0\n"
    rows = design_csv.read_pis_csv(_write(tmp_path / "small.csv", text), crs=krovak)
    assert [(row.e, row.n) for row in rows] == [(10.5, 20.25), (30.0, 40.0)]
    text = "# sign=positive\nid,e,n\nA,10.5,20.25\nB,30.0,40.0\n"
    rows = design_csv.read_pis_csv(_write(tmp_path / "forced.csv", text), crs=krovak)
    assert [(row.e, row.n) for row in rows] == [(-10.5, -20.25), (-30.0, -40.0)]


def test_the_native_order_follows_the_crs_axes():
    assert design_csv.native_order(ProjectCRS("EPSG:5514")) == "EN"
    assert design_csv.native_order(ProjectCRS("EPSG:5513")) == "NE"
    assert design_csv.native_order(ProjectCRS("EPSG:32633")) == "EN"
    assert design_csv.native_order(None) == "EN"


def test_a_utm_crs_reads_e_as_east_and_an_ne_comment_swaps_the_columns(tmp_path):
    rows = design_csv.read_pis_csv(
        _write(tmp_path / "x.csv", "e,n\n100.0,-5.0\n200.0,-6.0\n"), crs=ProjectCRS("EPSG:32633")
    )
    assert [(row.e, row.n) for row in rows] == [(100.0, -5.0), (200.0, -6.0)]
    text = "# order=NE\ne,n\n100.0,-5.0\n200.0,-6.0\n"
    rows = design_csv.read_pis_csv(_write(tmp_path / "y.csv", text), crs=ProjectCRS("EPSG:32633"))
    assert [(row.e, row.n) for row in rows] == [(-5.0, 100.0), (-6.0, 200.0)]


# --- defaults ----------------------------------------------------------------------------------------------


def _rule(radius: float) -> float:
    return max(10.0, 0.1 * radius)


DEFAULTS = CurveDefaults(
    radius_m=150.0, transition="bloss", transition_length=_rule, vertical_radius_m=2500.0
)


def test_a_missing_radius_and_transitions_take_the_template_defaults(tmp_path):
    text = "e,n,radius\n0.0,0.0,\n500.0,10.0,\n900.0,300.0,300.0\n1400.0,320.0,\n"
    rows = design_csv.read_pis_csv(_write(tmp_path / "d.csv", text))
    pis, cant = design_csv.pis_from_rows(rows, defaults=DEFAULTS)
    assert pis[1].radius == DEFAULTS.radius_m
    assert pis[1].entry == TransitionSpec("bloss", _rule(DEFAULTS.radius_m))
    assert pis[1].exit == TransitionSpec("bloss", _rule(DEFAULTS.radius_m))
    assert pis[2].radius == 300.0
    assert pis[2].entry == TransitionSpec("bloss", _rule(300.0))
    assert pis[0].radius is None and pis[-1].radius is None
    assert cant == ()


def test_a_missing_value_takes_the_existing_design_first(tmp_path, krovak):
    existing = _design()
    pis_path, _ = _exported(tmp_path, krovak)
    text = pis_path.read_bytes().decode()
    lines = text.split("\n")
    cells = lines[4].split(",")  # PI1
    cells[3:9] = ["", "", "", "", "", ""]
    lines[4] = ",".join(cells)
    rows = design_csv.read_pis_csv(_write(tmp_path / "blank.csv", "\n".join(lines)), crs=krovak)
    pis, cant = design_csv.pis_from_rows(rows, defaults=DEFAULTS, existing=existing)
    assert pis == existing.pis
    assert cant == existing.cant


def test_an_inner_vpi_without_a_radius_takes_the_default(tmp_path):
    text = "station,height,radius\n0.0,100.0,\n500.0,105.0,\n1000.0,101.0,\n"
    rows = design_csv.read_vpis_csv(_write(tmp_path / "v.csv", text))
    vpis = design_csv.vpis_from_rows(rows, defaults=DEFAULTS)
    assert [vpi.radius for vpi in vpis] == [None, DEFAULTS.vertical_radius_m, None]


# --- criterion 4: refusals ---------------------------------------------------------------------------------


def _pis_text(*lines: str) -> str:
    return "id,e,n,radius,l_in,l_out,kind_in,kind_out,cant_mm\n" + "".join(line + "\n" for line in lines)


START = "A,0.0,0.0,,,,,,"
END = "Z,2000.0,0.0,,,,,,"


@pytest.mark.parametrize(
    ("body", "line", "needle"),
    [
        ((START, "B,east,10.0,300,,,,,", END), 3, "e 'east' is not a number"),
        ((START, "A,500.0,10.0,300,,,,,", END), 3, "the id 'A' is already used on line 2"),
        (("A,0.0,0.0,300,,,,,", "B,500.0,10.0,300,,,,,", END), 2, "the start point carries no curve"),
        ((START, "B,500.0,10.0,300,,,spiral,,", END), 3, "kind_in 'spiral' is not a transition kind"),
        ((START, "B,500.0,10.0,300,,,,,-20", END), 3, "cant_mm -20.0 is negative"),
        ((START, "B,500.0,10.0,300,,,,,", "Z,2000.0,0.0,250,,,,,"), 4, "the end point carries no curve"),
        ((START, "B,500.0,10.0", END), 3, "the line has 3 fields; the header has 9"),
        ((START, "B,500.0,inf,300,,,,,", END), 3, "is not a number"),
        ((START, "B,500.0,,300,,,,,", END), 3, "n is empty"),
        ((START, "B,500.0,10.0,-300,,,,,", END), 3, "radius -300.0 must be positive"),
        ((START, "B,500.0,10.0,300,-40,,,,", END), 3, "l_in -40.0 must not be negative"),
    ],
)
def test_each_refused_line_is_named_and_the_file_gives_no_rows(tmp_path, body, line, needle):
    lines = _refusal(_write(tmp_path / "bad.csv", _pis_text(*body)))
    matching = [text for text in lines if needle in text]
    assert matching, lines
    assert matching[0].startswith(f"bad.csv:{line}: ")


def test_every_refused_line_is_reported_in_file_order(tmp_path):
    text = _pis_text(START, "B,x,10.0,300,,,,,", "C,600.0,y,300,,,,,", "D,700.0,20.0,300,,,cubic,,", END)
    lines = _refusal(_write(tmp_path / "many.csv", text))
    assert [text.split(": ")[0] for text in lines] == ["many.csv:3", "many.csv:4", "many.csv:5"]


def test_header_refusals(tmp_path):
    assert _refusal(_write(tmp_path / "h1.csv", "id,e,north\n"))[0].startswith(
        "h1.csv:1: unknown column 'north'"
    )
    assert "no 'n' column" in _refusal(_write(tmp_path / "h2.csv", "id,e\n1,2\n"))[0]
    lines = _refusal(_write(tmp_path / "h3.csv", "# decimal=,\nid,e,n\n"))
    assert lines[0].startswith("h3.csv:2: a ',' decimal needs ';' separators")
    lines = _refusal(_write(tmp_path / "h4.csv", "# colour=red\nid,e,n\n"))
    assert lines[0].startswith("h4.csv:1: unknown option 'colour'")
    lines = _refusal(_write(tmp_path / "h5.csv", "id,e,n\nA,1.0,2.0\n# order=NE\nB,3.0,4.0\n"))
    assert lines[0].startswith("h5.csv:3: an option goes before the header line")
    lines = _refusal(_write(tmp_path / "h6.csv", "# sign=positive\nid,e,n\nA,1.0,2.0\nB,3.0,4.0\n"))
    assert "Křovák" in lines[0]


def test_a_comma_decimal_in_a_comma_file_and_a_dot_in_a_comma_decimal_file_are_refused(tmp_path):
    lines = _refusal(_write(tmp_path / "c1.csv", 'id,e,n\nA,"1,5",2.0\nB,3.0,4.0\n'))
    assert lines[0].startswith("c1.csv:2: e '1,5' has a ','")
    lines = _refusal(_write(tmp_path / "c2.csv", "# decimal=,\nid;e;n\nA;1.5;2,0\nB;3,0;4,0\n"))
    assert lines[0].startswith("c2.csv:3: e '1.5' has a '.'")


def test_vpi_refusals(tmp_path):
    text = "id,station,height,radius\nV0,0.0,100.0,500\nV1,abc,101.0,\nV1,900.0,99.0,\n"
    lines = _refusal(_write(tmp_path / "v.csv", text), vpis=True)
    assert any(item.startswith("v.csv:3: station 'abc' is not a number") for item in lines), lines
    assert any(item.startswith("v.csv:4: the id 'V1' is already used on line 3") for item in lines), lines
    lines = _refusal(
        _write(tmp_path / "v2.csv", "id,station,height,radius\nV0,0.0,100.0,500\nV1,9.0,1.0,\n"), vpis=True
    )
    assert lines[0].startswith("v2.csv:2: the first VPI carries no curve")


def test_a_file_that_is_not_utf8_is_refused_with_its_line(tmp_path):
    path = tmp_path / "latin.csv"
    path.write_bytes(b"id,e,n\nA,1.0,2.0\nB\xe9,3.0,4.0\n")
    assert _refusal(path)[0].startswith("latin.csv:3: the text is not UTF-8")


def test_a_file_past_the_size_cap_is_refused_within_a_second(tmp_path):
    path = tmp_path / "huge.csv"
    with path.open("wb") as handle:
        handle.write(b"id,e,n\n")
        handle.write(b"#" * design_csv.MAX_BYTES)
    started = time.perf_counter()
    lines = _refusal(path)
    elapsed = time.perf_counter() - started
    assert elapsed < CAP_SECONDS, f"the bound is {CAP_SECONDS} s; this took {elapsed:.3f} s"
    assert lines[0].startswith("huge.csv:1: the file is ") and "over the cap" in lines[0]


def test_a_file_past_the_line_cap_is_refused_within_a_second(tmp_path):
    path = tmp_path / "long.csv"
    path.write_bytes(b"id,e,n\n" + b"A,1.0,2.0\n" * design_csv.MAX_LINES)
    started = time.perf_counter()
    lines = _refusal(path)
    elapsed = time.perf_counter() - started
    assert elapsed < CAP_SECONDS, f"the bound is {CAP_SECONDS} s; this took {elapsed:.3f} s"
    assert lines[0].startswith(f"long.csv:{design_csv.MAX_LINES + 1}: the file has over")


def test_a_message_shows_fifty_refused_lines_and_counts_the_rest(tmp_path):
    body = [START] + [f"P{i},bad,0.0,,,,,," for i in range(120)] + [END]
    with pytest.raises(DesignCsvError) as caught:
        design_csv.read_pis_csv(_write(tmp_path / "noisy.csv", _pis_text(*body)))
    assert len(caught.value.lines) >= 120
    shown = str(caught.value).split("\n")
    assert len(shown) == design_csv.SHOWN_LINES + 1
    assert shown[-1] == f"and {len(caught.value.lines) - design_csv.SHOWN_LINES} more refused lines"


def test_rows_keep_their_line_numbers_and_ids(tmp_path):
    text = "# a note\n\nid,e,n\nA,1.0,2.0\n\n# between\nB,3.0,4.0\n"
    rows = design_csv.read_pis_csv(_write(tmp_path / "lines.csv", text))
    assert rows == (PiRow(4, "A", 1.0, 2.0), PiRow(7, "B", 3.0, 4.0))
    vtext = "station,height\n0.0,1.0\n10.0,2.0\n"
    assert design_csv.read_vpis_csv(_write(tmp_path / "v.csv", vtext)) == (
        VpiRow(2, None, 0.0, 1.0),
        VpiRow(3, None, 10.0, 2.0),
    )


def test_many_digit_values_survive_the_round_trip(tmp_path):
    values = np.random.default_rng(176).uniform(-1.1e6, -7.0e5, size=(40, 2))
    design = replace(_design(), pis=tuple(PI(float(e), float(n), None) for e, n in values), cant=())
    path = tmp_path / "digits.csv"
    design_csv.write_pis_csv(path, design)
    pis, _ = design_csv.pis_from_rows(design_csv.read_pis_csv(path))
    assert [(pi.e, pi.n) for pi in pis] == [(float(e), float(n)) for e, n in values]


def test_the_export_warns_about_what_a_csv_cannot_hold(tmp_path):
    design = _design()
    pis = list(design.pis)
    pis[2] = replace(pis[2], locks=frozenset({"radius"}))
    cant = (CurveCant(1, 80.5, (30.0, "linear"), (None, None)),)
    design = replace(design, pis=tuple(pis), cant=cant)
    pis_warnings = design_csv.write_pis_csv(tmp_path / "w.csv", design)
    assert any("cant ramps of PI 1" in text for text in pis_warnings)
    assert any("locks of PI 2" in text for text in pis_warnings)
    assert design_csv.write_vpis_csv(tmp_path / "wv.csv", design) == ()


def test_a_parabolic_label_is_written_in_a_kind_column_and_read_back(tmp_path):
    design = _design()
    vpis = list(design.vpis)
    vpis[1] = replace(vpis[1], kind="parabolic")
    design = replace(design, vpis=tuple(vpis))
    path = tmp_path / "labelled.csv"
    assert design_csv.write_vpis_csv(path, design) == ()
    lines = path.read_bytes().decode("utf-8").split("\n")
    assert lines[1] == ",".join((*design_csv.VPI_COLUMNS, design_csv.VPI_KIND_COLUMN))
    assert design_csv.vpis_from_rows(design_csv.read_vpis_csv(path)) == design.vpis
    plain = tmp_path / "plain.csv"
    design_csv.write_vpis_csv(plain, _design())
    assert plain.read_bytes().decode("utf-8").split("\n")[1] == ",".join(design_csv.VPI_COLUMNS)


def test_an_unknown_vertical_curve_kind_is_refused(tmp_path):
    text = "station,height,radius,kind\n0.0,1.0,,\n50.0,2.0,900,clothoid\n100.0,1.0,,\n"
    lines = _refusal(_write(tmp_path / "k.csv", text), vpis=True)
    assert lines[0].startswith("k.csv:3: kind 'clothoid' is not a vertical curve kind")
