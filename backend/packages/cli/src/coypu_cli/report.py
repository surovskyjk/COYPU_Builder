"""`report`: write the quantity and cost report of an existing project file (T-213, ADR 0027 §8).

The project is opened read-only unless `--variant` activates a variant, which needs its lock, as `export`
does. `quantities.compute` runs in process for the active variant, the estimate is priced with the project's
active list, and `report.export` writes the file or files, the same method the app calls.

Exit codes: 0 done; 1 the project did not open or the session failed; 2 a usage or file error, a write failure
included.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from coypu_protocol.messages import ErrorCode
from coypu_server.inproc import InProcessError, InProcessSession

EXIT_DONE = 0
EXIT_SESSION_FAILED = 1
EXIT_USAGE = 2
FORMATS = ("csv", "xlsx")
LANGUAGES = ("en", "cs")
FILE_ERRORS = frozenset({ErrorCode.BAD_PARAMS.value})
FILE_KEYS = frozenset({"report.cannot_write"})


def add_report_parser(sub: Any) -> None:
    report = sub.add_parser("report", help="write the quantity and cost report of a project file, read-only")
    report.add_argument("project", help="the project file (.coypub)")
    report.add_argument(
        "--out", required=True, metavar="PATH", help="a .xlsx or .csv file, or an existing folder for CSV"
    )
    report.add_argument(
        "--format", choices=FORMATS, default=None, help="default: xlsx for a .xlsx path, csv otherwise"
    )
    report.add_argument(
        "--sections",
        nargs="+",
        default=None,
        metavar="SECTION",
        help="summary, quantities, estimate, unpriced, compare, records (default: quantities estimate)",
    )
    report.add_argument(
        "--variant",
        default=None,
        metavar="ID",
        help="activate this variant first (the project is then locked)",
    )
    report.add_argument(
        "--group-by",
        nargs="+",
        default=[],
        metavar="KEY",
        help="the grouping keys, as quantities.get takes them",
    )
    report.add_argument(
        "--compare-with", default=None, metavar="ID", help="the variant of the compare section"
    )
    report.add_argument("--language", choices=LANGUAGES, default="en", help="the labels' language")
    report.add_argument("--force", action="store_true", help="replace existing output files")
    report.add_argument("--json", action="store_true", help="print the result as JSON on stdout")


def _fail(args: argparse.Namespace, code: int, message: str) -> int:
    sys.stderr.write(f"report failed: {message}\n")
    if args.json:
        sys.stdout.write(json.dumps({"ok": False, "exit": code, "message": message}, sort_keys=True) + "\n")
    return code


def _format(args: argparse.Namespace, out: Path) -> str:
    if args.format is not None:
        return args.format
    return "xlsx" if out.suffix.lower() == ".xlsx" else "csv"


def _params(args: argparse.Namespace, out: Path) -> dict[str, Any]:
    params: dict[str, Any] = {
        "path": str(out),
        "format": _format(args, out),
        "group_by": list(args.group_by),
        "language": args.language,
        "overwrite": bool(args.force),
    }
    if args.sections is not None:
        params["sections"] = list(args.sections)
    if args.compare_with is not None:
        params["compare_with"] = args.compare_with
    return params


def run_report(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if not project.is_file():
        return _fail(args, EXIT_USAGE, f"no such project file: {project}")
    out = Path(args.out).resolve()
    session = InProcessSession()
    try:
        try:
            session.open_project(str(project), read_only=args.variant is None)
            if args.variant is not None:
                session.call("variant.activate", {"id": args.variant})
            session.call("quantities.compute", {})
        except InProcessError as error:
            return _fail(args, EXIT_SESSION_FAILED, error.message)
        try:
            reply = session.call("report.export", _params(args, out))
        except InProcessError as error:
            usage = error.code in FILE_ERRORS or error.key in FILE_KEYS
            return _fail(args, EXIT_USAGE if usage else EXIT_SESSION_FAILED, error.message)
    finally:
        session.close()
    if args.json:
        sys.stdout.write(json.dumps({"ok": True, "report": reply}, sort_keys=True, ensure_ascii=False) + "\n")
    else:
        for item in reply["files"]:
            sys.stdout.write(f"{item['path']} ({item['bytes']} bytes)\n")
        for warning in reply.get("warnings", []):
            sys.stderr.write(f"warning: {warning}\n")
    return EXIT_DONE
