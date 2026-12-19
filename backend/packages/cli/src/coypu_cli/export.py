"""`export`: write the exports of an existing project file, through the same export functions the recipe
uses (ADR 0028 §2). The project is opened read-only unless `--variant` activates a variant, which needs its
lock.

Exit codes as `build`: 0 done; 1 the project did not open or an export's session failed; 2 a usage or file
error; 3 an export's validation failed. Each export named by an option (`--landxml PATH`) is a row of the
export table.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from coypu_protocol.messages import ErrorCode
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.recipes.exports import EXPORTS, ExportOptionsError, ExportValidationError, options_of

EXIT_DONE = 0
EXIT_SESSION_FAILED = 1
EXIT_USAGE = 2
EXIT_EXPORT_FAILED = 3


def add_export_parser(sub: Any) -> None:
    export = sub.add_parser("export", help="write the exports of an existing project file, read-only")
    export.add_argument("project", help="the project file (.coypub)")
    export.add_argument(
        "--variant",
        default=None,
        metavar="ID",
        help="activate this variant first (the project is then locked)",
    )
    export.add_argument(
        "--design",
        action="append",
        default=[],
        metavar="ID",
        help="a design id for the exports that take designs",
    )
    for kind in EXPORTS:
        export.add_argument(
            f"--{kind}", default=None, metavar="PATH", help=f"write the {kind} export to PATH"
        )
    export.add_argument("--force", action="store_true", help="replace existing output files")
    export.add_argument("--json", action="store_true", help="print the report as JSON on stdout")


def _requested(args: argparse.Namespace) -> list[tuple[str, str]]:
    return [(kind, getattr(args, kind)) for kind in EXPORTS if getattr(args, kind) is not None]


def _options(kind: str, path: str, designs: list[str], variant: str | None = None) -> dict[str, Any]:
    raw: dict[str, Any] = {"path": path}
    fields = EXPORTS[kind].options.__struct_fields__
    if "design_ids" in fields:
        raw["design_ids"] = designs
    if variant is not None and "variant" in fields:  # an export of a variant writes the one activated
        raw["variant"] = variant
    return raw


def _fail(args: argparse.Namespace, code: int, message: str) -> int:
    sys.stderr.write(f"export failed: {message}\n")
    if args.json:
        sys.stdout.write(json.dumps({"ok": False, "exit": code, "message": message}, sort_keys=True) + "\n")
    return code


def run_export(args: argparse.Namespace) -> int:
    requested = _requested(args)
    if not requested:
        return _fail(args, EXIT_USAGE, "name at least one export, such as --landxml PATH")
    project = Path(args.project).resolve()
    if not project.is_file():
        return _fail(args, EXIT_USAGE, f"no such project file: {project}")
    outputs = [(kind, Path(path).resolve()) for kind, path in requested]
    for _kind, target in outputs:
        if target.exists() and not args.force:
            return _fail(args, EXIT_USAGE, f"'{target}' exists; give --force to replace it")
        if not target.parent.is_dir():
            return _fail(args, EXIT_USAGE, f"the folder of '{target}' does not exist")
    session = InProcessSession()
    results: list[dict[str, Any]] = []
    try:
        session.open_project(str(project), read_only=args.variant is None)
        if args.variant is not None:
            session.call("variant.activate", {"id": args.variant})
        for kind, target in outputs:
            try:
                options = options_of(kind, _options(kind, str(target), list(args.design), args.variant))
            except ExportOptionsError as error:
                return _fail(
                    args, EXIT_EXPORT_FAILED, f"the options of export '{kind}' are not valid: {error}"
                )
            try:
                reply = EXPORTS[kind].run(session, options)
            except InProcessError as error:
                code = EXIT_EXPORT_FAILED if error.code == ErrorCode.BAD_PARAMS.value else EXIT_SESSION_FAILED
                return _fail(args, code, error.message)
            except ExportValidationError as error:
                return _fail(args, EXIT_EXPORT_FAILED, error.message)
            results.append({"kind": kind, "path": str(target), "result": reply})
    except InProcessError as error:
        return _fail(args, EXIT_SESSION_FAILED, error.message)
    finally:
        session.close()
    if args.json:
        sys.stdout.write(
            json.dumps({"ok": True, "exports": results}, sort_keys=True, ensure_ascii=False) + "\n"
        )
    return EXIT_DONE
