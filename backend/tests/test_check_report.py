"""T-293 parts 1, 3 and 4: `checks.report` against the issue list, the workbook and the PDF of
`checks.export_report` in both languages, and the CLI's `check`.

The project is the captures' own (`tools/write_building_rules_sample.py`), which breaks three building rules
under the bundled packs. openpyxl reads the workbook back, and `pdf_probe` reads the PDF.
"""

from __future__ import annotations

import importlib.util
import json
import re
import threading
from pathlib import Path
from typing import Any

import pytest

import pdf_probe
from coypu_cli.__main__ import main
from coypu_design.checks.outcomes import RuleOutcome
from coypu_design.rules.schema import LIMITS
from coypu_drafting.text import FaceMetrics
from coypu_io_drawings import table_pdf
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_reports import check_labels, check_report, check_xlsx
from coypu_kernel.cancel import Cancelled
from coypu_server import check_report as server_report
from coypu_server.session import Session
from fixtures.synthetic.placement import ok, refused

openpyxl = pytest.importorskip("openpyxl")
pytest.importorskip("reportlab")

LANGUAGES = ("en", "cs")
SECTIONS = {
    "en": ["Alignment and speed", "Clearance and spacing", "Clashes", "Earthworks and drainage"],
    "cs": ["Trasa a rychlost", "Průjezdný průřez a vzdálenosti", "Kolize", "Zemní práce a odvodnění"],
}


@pytest.fixture(scope="module")
async def project_file(tmp_path_factory) -> Path:
    path = Path(__file__).resolve().parents[2] / "tools" / "write_building_rules_sample.py"
    spec = importlib.util.spec_from_file_location("write_building_rules_sample", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return Path(await module.write(tmp_path_factory.mktemp("sample")))


async def opened(project_file: Path, *, run: bool = True) -> Session:
    session = Session(session_id="report", expected_token=None, hello_received=True)
    await ok(session, "project.open", {"path": str(project_file), "read_only": True})
    if run:
        await ok(session, "checks.run")
    return session


# --- checks.report ----------------------------------------------------------------------------------------


async def test_the_report_counts_the_issues_of_the_issue_list(project_file):
    session = await opened(project_file)
    report = await ok(session, "checks.report")
    issues = (await ok(session, "checks.issues"))["issues"]
    assert report["issue_count"] == len(issues) == sum(row["issues"] for row in report["rows"]) == 3
    by_id = {issue["id"]: issue for issue in issues}
    broken = [row for row in report["rows"] if row["result"] == "issue"]
    assert {row["issue_id"] for row in broken} == set(by_id)
    for row in broken:
        issue = by_id[row["issue_id"]]
        assert (row["check"], row["rule"], row["severity"]) == (
            issue["check"],
            issue["rule"],
            issue["severity"],
        )
        assert (row["value"], row["limit"], row["unit"]) == (issue["value"], issue["limit"], issue["unit"])
        assert (row["s_from"], row["s_to"]) == (issue["s_from"], issue["s_to"])
        assert (row["source"], row["typical"]) == (issue["source"], issue["typical"])
        assert row["design_id"] == issue["args"]["design"] and row["design_name"]
    counts = [report[key] for key in ("passed", "with_issues", "not_checked")]
    assert sum(counts) == len(report["rows"]) and counts[1] == 3 and counts[0] > 0
    assert report["stale"] is False and len(report["rules_date"]) == 10
    assert [pack["mode"] for pack in report["packs"]] == ["heavy_rail"]
    assert list(report["modes_without_pack"]) == ["road_service"]


async def test_without_a_run_the_report_is_empty_and_the_export_is_refused(project_file, tmp_path):
    session = await opened(project_file, run=False)
    report = await ok(session, "checks.report")
    assert (len(report["rows"]), report["revision"], report["stale"]) == (0, None, True)
    error = await refused(session, "checks.export_report", {"path": str(tmp_path / "r.pdf")})
    assert error.key == "check_report.no_run"
    assert list(tmp_path.iterdir()) == []


async def test_a_report_older_than_the_project_says_so(project_file, tmp_path):
    session = Session(session_id="stale", expected_token=None, hello_received=True)
    copy = tmp_path / "copy.coypub"
    copy.write_bytes(project_file.read_bytes())
    await ok(session, "project.open", {"path": str(copy)})
    await ok(session, "checks.run")
    await ok(session, "project.set_setting", {"key": "rules.date", "value": "2020-01-01"})
    report = await ok(session, "checks.report")
    assert report["stale"] is True and report["rules_date"] != "2020-01-01"
    out = tmp_path / "stale.xlsx"
    reply = await ok(session, "checks.export_report", {"path": str(out)})
    assert reply["stale"] is True
    assert [item["key"] for item in reply["warning_refs"]] == ["check_report.stale"]
    summary = openpyxl.load_workbook(out)["Summary"]
    assert summary["A2"].value == check_labels.EN["summary.stale"]
    await ok(session, "checks.run")
    assert (await ok(session, "checks.report"))["rules_date"] == "2020-01-01"


# --- the workbook -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_workbook_reads_back_as_the_report(project_file, tmp_path, language):
    session = await opened(project_file)
    out = tmp_path / "report.xlsx"
    reply = await ok(session, "checks.export_report", {"path": str(out), "language": language})
    assert (reply["format"], reply["bytes"], reply["pages"]) == ("xlsx", out.stat().st_size, None)
    book = openpyxl.load_workbook(out)
    table = check_labels.TABLES[language]
    assert book.sheetnames == [table["sheet.summary"], *SECTIONS[language]]
    report = await ok(session, "checks.report")
    names = [table[f"column.{key}"] for key, _width in check_xlsx.COLUMNS]
    lines: list[dict[str, Any]] = []
    for sheet in book.worksheets[1:]:
        header, *rest = sheet.iter_rows(values_only=True)
        assert list(header) == names
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref.startswith("A1:")
        lines += [dict(zip(names, values, strict=True)) for values in rest]
    assert len(lines) == len(report["rows"]) == reply["rows"]
    families = list(dict.fromkeys(row["family"] for row in report["rows"]))
    ordered = [row for family in families for row in report["rows"] if row["family"] == family]
    for line, row in zip(lines, ordered, strict=True):
        assert line[table["column.result"]] == table[f"result.{row['result']}"]
        assert line[table["column.check"]] == table[f"check.{row['check']}"]
        assert line[table["column.limit"]] == row["limit"]
        assert line[table["column.value"]] == row["value"]
        assert line[table["column.from"]] == row["s_from"]
        assert line[table["column.issues"]] == row["issues"]
        assert (line[table["column.source"]] or "") == row["source"]
        assert (line[table["column.typical"]] == table["yes"]) is row["typical"]
    facts = {
        name: value for name, value in book.worksheets[0].iter_rows(min_row=2, max_col=2, values_only=True)
    }
    assert facts[table["summary.project"]] == "building_rules"
    assert facts[table["summary.issues"]] == 3
    assert facts[table["summary.rules_date"]] == report["rules_date"]
    pack = report["packs"][0]
    mode = table["mode.heavy_rail"]
    assert facts[table["summary.pack"].format(mode=mode)] == pack["name"]
    assert facts[table["summary.hash"].format(mode=mode)] == pack["hash"]


# --- the PDF ----------------------------------------------------------------------------------------------


def _shown(data: bytes) -> list[list[str]]:
    """The texts of each page; reportlab keeps an ASCII character's code, and another reads as `?`."""
    return [
        [
            "".join(chr(code) if 32 <= code < 127 else "?" for code in item.codes)
            for item in page.drawing().texts
        ]
        for page in pdf_probe.read_pdf(data).pages
    ]


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_pdf_has_the_rows_the_title_data_and_its_page_numbers(
    project_file, tmp_path, language, monkeypatch
):
    session = Session(session_id="pdf", expected_token=None, hello_received=True)
    copy = tmp_path / "report_line.coypub"
    copy.write_bytes(project_file.read_bytes())
    await ok(session, "project.open", {"path": str(copy)})
    await ok(session, "sheet_set.create", {"name": "Set", "fields": {"drawn_by": "A. Tester"}})
    await ok(session, "checks.run")
    plain = table_pdf.table_pdf
    monkeypatch.setattr(table_pdf, "table_pdf", lambda *args, **kw: plain(*args, **kw, compress=False))
    out = tmp_path / "report.pdf"
    reply = await ok(session, "checks.export_report", {"path": str(out), "language": language})
    data = out.read_bytes()
    pages = _shown(data)
    assert reply["pages"] == len(pages) >= 2
    for page in pdf_probe.read_pdf(data).pages:
        assert page.media_box_mm[2:] == pytest.approx((297.0, 210.0), abs=0.1)
    table = check_labels.TABLES[language]
    for number, texts in enumerate(pages, start=1):
        assert table["page"].format(page=number, pages=len(pages)) in texts
        assert table["column.issues"] in texts  # the header row is on every page
    first = pages[0]
    assert "A. Tester" in first and "report_line" in first
    report = await ok(session, "checks.report")
    every = "".join("".join(texts) for texts in pages)
    readable = re.sub(r"[^ -~]|\?", "", every)
    for row in report["rows"]:
        name = row["rule"]
        if row["limit_name"] and not name.startswith("gauges."):
            name = check_labels.limit_name(language, row["limit_name"])
            assert name != row["limit_name"], "an entry of the pack is named in words (T-305)"
        words = [re.sub(r"[^ -~]", "", word) for word in name.split()]  # the probe reads no Czech letter
        assert all(word in readable for word in words), name  # a long name wraps in its column
    worst = {"en": "0.3 m", "cs": "0,3 m"}[language]  # the platform's height, in the language's number form
    assert any(worst in texts for texts in pages)


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_word_of_the_pdfs_header_is_broken(language):
    bold = load_font_metrics().faces[table_pdf.BOLD]
    total = sum(share for _key, share, _right in server_report.PDF_COLUMNS)
    for key, share, _right in server_report.PDF_COLUMNS:
        label = check_labels.TABLES[language][f"column.{key}"]
        room = table_pdf.WIDTH_MM * share / total - 2 * table_pdf.PAD_MM
        assert " ".join(table_pdf.wrap(bold, label, room)) == label


def test_two_writes_with_one_time_give_equal_bytes():
    from datetime import UTC, datetime

    document = _document([("a", "b")])
    moment = datetime(2026, 1, 2, tzinfo=UTC)
    assert table_pdf.table_pdf(document, time=moment) == table_pdf.table_pdf(document, time=moment)


def _document(rows: list[tuple[str, ...]], **fields: Any) -> table_pdf.TableDocument:
    columns = tuple(table_pdf.TableColumn(f"C{index}", 1.0) for index in range(len(rows[0])))
    cells = tuple(
        table_pdf.TableRow(group=row[0][1:]) if row[0].startswith("#") else table_pdf.TableRow(row)
        for row in rows
    )
    return table_pdf.TableDocument(
        "Title", (("Fact", "value"),), columns, cells, "Page {page} of {pages}", **fields
    )


def _face() -> FaceMetrics:
    return load_font_metrics().faces["regular"]


@pytest.mark.parametrize(
    "text", ["a few words that wrap at their spaces", "one.key_that/has-no.space_and_is_long", "x" * 80, ""]
)
def test_a_wrapped_text_fits_its_column_and_loses_nothing(text):
    lines = table_pdf.wrap(_face(), text, 20.0)
    assert all(table_pdf._width_mm(_face(), line, table_pdf.BODY_PT) <= 20.0 for line in lines)
    assert "".join(lines).replace(" ", "") == text.replace(" ", "")


def test_every_row_is_on_a_page_and_no_heading_ends_one():
    rows = [item for index in range(60) for item in (("#Group", "", ""), (f"r{index}", "word " * 40, ""))]
    pages = table_pdf.layout(_document(rows), load_font_metrics())
    assert len(pages) > 1
    assert sum(len(page.blocks) for page in pages) == len(rows)
    room = table_pdf.PAGE_MM[1] - 2 * table_pdf.MARGIN_MM - table_pdf.FOOTER_MM
    for page in pages:
        assert not page.blocks[-1].row.group
        assert sum(block.height for block in page.blocks) <= room


def test_a_row_taller_than_a_page_is_cut_into_parts():
    pages = table_pdf.layout(_document([("word " * 2000, "x")]), load_font_metrics())
    assert len(pages) > 1
    words = sum(len(line.split()) for page in pages for block in page.blocks for line in block.lines[0])
    assert words == 2000


# --- the content ------------------------------------------------------------------------------------------


def _outcome(**fields: Any) -> RuleOutcome:
    return RuleOutcome(**{"check": "radius.min", "family": "alignment", "mode": "heavy_rail", **fields})


@pytest.mark.parametrize(
    ("name", "value", "unit", "english", "czech"),
    [
        ("cut_slope.max", 0.8, "", "1:1.25", "1:1,25"),
        ("radius.min", 300.0, "m", "300 m", "300 m"),
        ("crossing.angle.min", 80.5376, "°", "80.54°", "80,54°"),
        ("cant.max", 72.275, "mm", "72.3 mm", "72,3 mm"),
        ("gradient.max", None, "‰", "", ""),
    ],
)
def test_a_quantity_is_written_with_its_unit_in_the_reports_language(name, value, unit, english, czech):
    assert check_report.quantity_text(name, value, unit, "en") == english
    assert check_report.quantity_text(name, value, unit, "cs") == czech


def test_a_row_says_what_it_applies_to_and_what_was_left_out():
    info = check_report.CheckReportInfo("P", "", "", 1, False, names={"leg": "Leg 1"})
    row = _outcome(
        result="passed", name="radius.min", rule="bands.80.radius.min", v_max_kmh=80.0, category="siding",
        valid_from="2027-01-01", left_out=("leg", "x"), left_out_reason="junction_geometry",
        source_note="a note",
    )  # fmt: skip
    (section,) = check_report.build_report([row], info, "en").sections
    (line,) = section.lines
    assert line.applies == "up to 80 km/h, category siding, from 2027-01-01"
    assert line.remark == "not checked for Leg 1, x: set by the junction's own geometry; a note"


def test_a_check_without_a_label_is_written_by_its_id():
    info = check_report.CheckReportInfo("P", "", "", 1, False)
    report = check_report.build_report(
        [_outcome(result="passed", check="new.check", family="new")], info, "cs"
    )
    assert (report.sections[0].title, report.sections[0].lines[0].check) == ("new", "new.check")


def test_both_languages_have_the_same_labels_and_every_check_has_one():
    from string import Formatter

    from coypu_design.checks.outcomes import REASONS, RESULTS
    from coypu_design.checks.registry import checks

    assert set(check_labels.EN) == set(check_labels.CS)
    for key, text in check_labels.EN.items():
        names = {name for _text, name, _spec, _conv in Formatter().parse(text) if name}
        assert names == {name for _t, name, _s, _c in Formatter().parse(check_labels.CS[key]) if name}, key
    kinds = [f"check.{check.id}" for check in checks()] + [f"family.{check.family}" for check in checks()]
    kinds += [f"reason.{item}" for item in REASONS] + [f"result.{item}" for item in RESULTS]
    assert set(kinds) <= set(check_labels.EN)


def test_every_pack_entry_a_check_reads_has_a_name_in_both_languages():
    """T-305: an outcome names an entry of the pack; the entries only a layout rule reads have no name."""
    layout_only = ("catenary.", "signals.", "platform.edge_offset_m", "platform.height_", "crossing.barrier_")
    names = [name for name in LIMITS if not name.startswith(layout_only)]
    assert len(names) > 40
    for language in ("en", "cs"):
        assert [name for name in names if check_labels.limit_name(language, name) == name] == []
    assert check_labels.limit_name("en", "radius.at_platform.min") == "Radius along a platform"
    assert check_labels.limit_name("cs", "cables.cover.min") == "Nejmenší krytí kabelu"
    assert check_labels.limit_name("en", "") == ""


def test_a_sheets_name_is_one_a_workbook_takes():
    taken: set[str] = set()
    first = check_xlsx.sheet_name("A/B: " + "long " * 10, taken)
    second = check_xlsx.sheet_name("A/B: " + "long " * 10, taken)
    assert len(first) <= 31 and len(second) <= 31 and first != second
    assert not set("[]:*?/\\") & set(first)


# --- the file's rules -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "fields", "key"),
    [
        ("r.csv", {}, "check_report.bad_format"),
        ("r.xlsx", {"format": "pdf"}, "report.path_suffix"),
        ("r.pdf", {"language": "de"}, "report.bad_language"),
        ("no/r.pdf", {}, "report.no_folder"),
    ],
)
async def test_a_bad_target_is_refused(project_file, tmp_path, name, fields, key):
    session = await opened(project_file)
    error = await refused(session, "checks.export_report", {"path": str(tmp_path / name), **fields})
    assert error.key == key


async def test_an_existing_file_is_kept_without_overwrite(project_file, tmp_path):
    session = await opened(project_file)
    out = tmp_path / "r.pdf"
    out.write_bytes(b"mine")
    error = await refused(session, "checks.export_report", {"path": str(out)})
    assert error.key == "report.overwrite_refused" and out.read_bytes() == b"mine"
    await ok(session, "checks.export_report", {"path": str(out), "overwrite": True})
    assert out.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("suffix", ["xlsx", "pdf"])
async def test_a_cancelled_export_leaves_no_file(project_file, tmp_path, monkeypatch, suffix):
    session = await opened(project_file)
    calls = threading.Event()

    def stop() -> None:
        if calls.is_set():
            raise Cancelled
        calls.set()

    monkeypatch.setattr(server_report, "check_job", stop)
    with pytest.raises(Cancelled):
        await server_report.handle_checks_export_report(session, {"path": str(tmp_path / f"r.{suffix}")})
    assert list(tmp_path.iterdir()) == []


# --- the CLI ----------------------------------------------------------------------------------------------


def test_the_cli_prints_the_rows_and_writes_the_file(project_file, tmp_path, capsys):
    out = tmp_path / "cli.xlsx"
    assert main(["check", str(project_file), "--report", str(out), "--no-corridors"]) == 0
    printed = capsys.readouterr()
    header, *lines = printed.out.splitlines()
    assert header.split("\t")[0] == "result"
    assert lines[-2].endswith("3 issues") and lines[-1].startswith(str(out))
    assert "road_service" in printed.err
    book = openpyxl.load_workbook(out)
    assert len(lines) - 2 == sum(sheet.max_row - 1 for sheet in book.worksheets[1:])
    assert any(line.startswith("issue\t1\theavy_rail\tplatform.edge_height") for line in lines)
    assert any("[typical]" in line for line in lines)


def test_the_cli_builds_the_corridors_the_earthworks_rules_read(project_file, capsys):
    assert main(["check", str(project_file), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["report"]["rows"]
    assert not [row for row in rows if row["reason"] == "corridor_not_built"]
    assert [row["result"] for row in rows if row["check"] == "ballast.crown"] == ["passed"]


def test_the_clis_exit_codes(project_file, tmp_path, capsys):
    common = ["check", str(project_file), "--no-corridors"]
    assert main([*common, "--fail-on-issues"]) == 3
    assert main([*common, "--report", str(tmp_path / "r.csv")]) == 2
    existing = tmp_path / "r.pdf"
    existing.write_bytes(b"x")
    capsys.readouterr()
    assert main([*common, "--report", str(existing)]) == 2
    assert "use --force" in capsys.readouterr().err
    assert main(["check", str(tmp_path / "none.coypub")]) == 2
    capsys.readouterr()
