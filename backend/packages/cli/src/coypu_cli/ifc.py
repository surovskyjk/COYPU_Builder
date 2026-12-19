"""`ifc validate <file> [--json]`: the offline validation of an IFC file (ADR 0024 §10, T-227 contract 2).

It runs the three layers of `coypu_io_ifc.validate` (the schema's rules, the structural rules, and the read
of every alignment by the alignment reader) and prints the keyed report: one line per finding with its
layer, its key, the GlobalId it concerns and its English sentence, then the count of each key; or, with
`--json`, one JSON object with the findings, their keys and arguments, and the counts. A file has no project
beside it, so layer 3 has no expected alignments: it reports the reader's refusals.

Exit codes (ADR 0028 §2): 0 the file is valid; 3 it has findings; 2 a usage or file error (no such file, or a
file ifcopenshell cannot read); 1 the validation could not run (the backend's `ifc` extra is missing).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

EXIT_VALID = 0
EXIT_NOT_RUN = 1
EXIT_USAGE = 2
EXIT_FINDINGS = 3
NOT_RUN_KEYS = frozenset({"ifc.unavailable"})


def add_ifc_parser(sub: Any) -> None:
    ifc = sub.add_parser("ifc", help="IFC 4.3 files: validate one offline")
    actions = ifc.add_subparsers(dest="ifc_command", required=True)
    check = actions.add_parser(
        "validate", help="validate an IFC file offline: the schema, the structural rules, the alignments"
    )
    check.add_argument("file", help="the IFC file")
    check.add_argument("--json", action="store_true", help="print the report as JSON on stdout")


def _finding(item: Any) -> dict[str, Any]:
    return {
        "layer": item.layer,
        "key": item.key,
        "args": {
            name: value if isinstance(value, str | int | float) else str(value)
            for name, value in item.args.items()
        },
        "message": item.message,
        "global_id": item.global_id,
    }


def _fail(args: argparse.Namespace, code: int, key: str, message: str) -> int:
    sys.stderr.write(f"ifc validate failed: {message}\n")
    if args.json:
        reply = {"ok": False, "exit": code, "key": key, "message": message}
        sys.stdout.write(json.dumps(reply, sort_keys=True, ensure_ascii=False) + "\n")
    return code


def run_ifc(args: argparse.Namespace) -> int:
    if args.ifc_command != "validate":
        return EXIT_USAGE
    from coypu_io_ifc.validate import validate  # deferred: the CLI starts without the ifc extra
    from coypu_kernel.messages import MessageError

    path = Path(args.file).resolve()
    if not path.is_file():
        return _fail(args, EXIT_USAGE, "ifc.cannot_read", f"no such file: {path}")
    try:
        report = validate(path)
    except MessageError as exc:
        code = EXIT_NOT_RUN if exc.key in NOT_RUN_KEYS else EXIT_USAGE
        return _fail(args, code, exc.key, exc.message)
    code = EXIT_FINDINGS if report.findings else EXIT_VALID
    if args.json:
        reply = {
            "ok": code == EXIT_VALID,
            "exit": code,
            "path": str(path),
            "findings": [_finding(item) for item in report.findings],
            "counts": dict(report.counts),
        }
        sys.stdout.write(json.dumps(reply, sort_keys=True, ensure_ascii=False) + "\n")
        return code
    lines = [f"{path}: {len(report.findings)} finding(s)"]
    for item in report.findings:
        where = item.global_id or "-"
        lines.append(f"layer {item.layer}  {item.key}  {where}  {item.message}")
    for key, count in report.counts.items():
        lines.append(f"{key}: {count}")
    sys.stdout.write("\n".join(lines) + "\n")
    return code
