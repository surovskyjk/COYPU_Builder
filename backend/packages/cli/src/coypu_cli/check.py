"""`check`: run the rule checks of an existing project file and print the check report's rows (T-293).

The project is opened read-only. The corridor of every design with sections is built first, unless
`--no-corridors`, since the earthworks checks read it; `checks.run` then runs in process, and the rows are
those of `checks.report`: one for each rule, whether it passed, gave issues or could not be checked.
`--report` writes the same rows as a file with `checks.export_report`, the method the app calls.

Exit codes: 0 done, with issues or without (`--fail-on-issues` turns issues of severity error into 3); 1 the
project did not open or the session failed; 2 a usage or file error, a write failure included; 3 as above.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from coypu_protocol.messages import ErrorCode
from coypu_server.check_view import active_designs
from coypu_server.inproc import InProcessError, InProcessSession

EXIT_DONE = 0
EXIT_SESSION_FAILED = 1
EXIT_USAGE = 2
EXIT_ISSUES = 3
LANGUAGES = ("en", "cs")
SUFFIXES = (".xlsx", ".pdf")
FILE_ERRORS = frozenset({ErrorCode.BAD_PARAMS.value})
FILE_KEYS = frozenset({"report.cannot_write"})
COLUMNS = ("result", "issues", "mode", "check", "rule", "limit", "value", "place", "source")


def add_check_parser(sub: Any) -> None:
    check = sub.add_parser("check", help="run the rule checks of a project file and print each rule's result")
    check.add_argument("project", help="the project file (.coypub)")
    check.add_argument("--report", default=None, metavar="FILE", help="also write the report: .xlsx or .pdf")
    check.add_argument(
        "--language", choices=LANGUAGES, default="en", help="the language of the file's labels"
    )
    check.add_argument("--force", action="store_true", help="replace an existing report file")
    check.add_argument(
        "--no-corridors",
        action="store_true",
        help="do not build the corridors; the earthworks rules are then not checked",
    )
    check.add_argument(
        "--fail-on-issues", action="store_true", help="exit with 3 when a rule has an issue of severity error"
    )
    check.add_argument("--json", action="store_true", help="print the result as JSON on stdout")


def _fail(args: argparse.Namespace, code: int, message: str) -> int:
    sys.stderr.write(f"check failed: {message}\n")
    if args.json:
        sys.stdout.write(json.dumps({"ok": False, "exit": code, "message": message}, sort_keys=True) + "\n")
    return code


def _quantity(value: float | None, unit: str) -> str:
    if value is None:
        return "-"
    return f"{value:.6g} {unit}".rstrip()


def _place(row: dict[str, Any]) -> str:
    if row["s_from"] is None:
        return "-"
    return f"{row['design_name'] or row['design_id']} {row['s_from']:.3f}"


def row_cells(row: dict[str, Any]) -> tuple[str, ...]:
    """One row's cells in the order of `COLUMNS`; an empty one is `-`."""
    result = row["result"]
    if row["reason"]:
        result += f" ({' '.join(part for part in (row['reason'], row['missing']) if part)})"
    source = f"{row['source']} [typical]" if row["typical"] else row["source"]
    cells = (
        result,
        str(row["issues"]),
        row["mode"],
        row["check"],
        row["rule"] or row["limit_name"],
        _quantity(row["limit"], row["unit"]),
        _quantity(row["value"], row["unit"]),
        _place(row),
        source,
    )
    return tuple(cell or "-" for cell in cells)


def print_table(report: dict[str, Any]) -> None:
    """The rows as tab-separated text with a header line, then the totals."""
    sys.stdout.write("\t".join(COLUMNS) + "\n")
    for row in report["rows"]:
        sys.stdout.write("\t".join(row_cells(row)) + "\n")
    sys.stdout.write(
        f"{len(report['rows'])} rules: {report['passed']} passed, {report['with_issues']} with issues, "
        f"{report['not_checked']} not checked; {report['issue_count']} issues\n"
    )
    for mode in report["modes_without_pack"]:
        sys.stderr.write(f"warning: no rule pack is active for {mode}, so nothing of it is checked\n")


def _build_corridors(session: InProcessSession) -> None:
    """Builds the corridor of each design that has sections; one that cannot be built is named, and its
    earthworks rules are then not checked."""
    assert session.project is not None
    for design_id, entry in active_designs(session.project).items():
        if not entry.section_regions:
            continue
        try:
            session.call("corridor.build", {"design_id": design_id})
        except InProcessError as error:
            sys.stderr.write(f"warning: no corridor of {entry.design.name}: {error.message}\n")


def run_check(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if not project.is_file():
        return _fail(args, EXIT_USAGE, f"no such project file: {project}")
    target = None if args.report is None else Path(args.report).resolve()
    if target is not None and target.suffix.lower() not in SUFFIXES:
        return _fail(args, EXIT_USAGE, f"--report must end in .xlsx or .pdf, got '{args.report}'")
    session = InProcessSession()
    written: dict[str, Any] | None = None
    try:
        try:
            session.open_project(str(project), read_only=True)
            if not args.no_corridors:
                _build_corridors(session)
            session.call("checks.run", {})
            report = session.call("checks.report", {})
        except InProcessError as error:
            return _fail(args, EXIT_SESSION_FAILED, error.message)
        if target is not None:
            params = {"path": str(target), "language": args.language, "overwrite": bool(args.force)}
            try:
                written = session.call("checks.export_report", params)
            except InProcessError as error:
                message = error.message.replace("set overwrite", "use --force")
                usage = error.code in FILE_ERRORS or error.key in FILE_KEYS
                return _fail(args, EXIT_USAGE if usage else EXIT_SESSION_FAILED, message)
    finally:
        session.close()
    if args.json:
        reply = {"ok": True, "report": report, "file": written}
        sys.stdout.write(json.dumps(reply, sort_keys=True, ensure_ascii=False) + "\n")
    else:
        print_table(report)
        if written is not None:
            sys.stdout.write(f"{written['path']} ({written['bytes']} bytes)\n")
    failed = any(row["severity"] == "error" for row in report["rows"])
    return EXIT_ISSUES if args.fail_on_issues and failed else EXIT_DONE
