"""`references`: the external references of an existing project file (T-312, ADR 0032).

The project is opened read-only. `list` shows each source with its storage and files, `check` looks at every
linked file and fails when one is not as recorded, and `pack` writes a folder, a ZIP or one project file that
holds everything, the same methods the app calls.

Exit codes: 0 done; 1 the project did not open or the session failed; 2 a usage or file error; 3 `check` found
a file that is not as recorded, or `pack` left a file out.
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
EXIT_NOT_AS_RECORDED = 3
FORMS = ("folder", "zip", "single")
GOOD_STATES = frozenset({"ok", "embedded"})


def add_references_parser(sub: Any) -> None:
    references = sub.add_parser("references", help="the external references of a project file, read-only")
    actions = references.add_subparsers(dest="references_command", required=True)
    for name, text in (
        ("list", "each source, its storage and its files"),
        ("check", "look at every linked file; exit 3 when one is not as recorded"),
        ("pack", "write the project with its linked files"),
    ):
        action = actions.add_parser(name, help=text)
        action.add_argument("project", help="the project file (.coypub)")
        action.add_argument("--json", action="store_true", help="print the result as JSON on stdout")
        if name == "pack":
            action.add_argument("--out", required=True, metavar="PATH", help="the folder, .zip or .coypub")
            action.add_argument(
                "--form",
                choices=FORMS,
                default=None,
                help="default: zip for a .zip path, single for a .coypub path, folder otherwise",
            )
            action.add_argument("--overwrite", action="store_true", help="replace a file that exists")


def _fail(args: argparse.Namespace, code: int, message: str) -> int:
    sys.stderr.write(f"references failed: {message}\n")
    if args.json:
        sys.stdout.write(json.dumps({"ok": False, "exit": code, "message": message}, sort_keys=True) + "\n")
    return code


def _form(args: argparse.Namespace, out: Path) -> str:
    if args.form is not None:
        return args.form
    return {".zip": "zip", ".coypub": "single"}.get(out.suffix.lower(), "folder")


def _link(file: dict[str, Any]) -> str:
    if not file["path"]:
        return "in the project" if file["state"] == "embedded" else "known only where it was linked"
    return file["path"] if file["root"] == "project" else f"{file['root']}: {file['path']}"


def _print_list(reply: dict[str, Any]) -> None:
    for item in reply["references"]:
        sys.stdout.write(f"{item['name']} ({item['format_id']}, {item['storage']}, {item['bytes']} bytes)\n")
        for file in item["files"]:
            sys.stdout.write(f"  {file['state']}: {file['name']} [{_link(file)}]\n")
    for root in reply["roots"]:
        if not root["mapped"]:
            sys.stdout.write(f"the root '{root['name']}' has no folder on this computer\n")


def _run(args: argparse.Namespace, session: InProcessSession) -> tuple[int, dict[str, Any]]:
    if args.references_command == "pack":
        out = Path(args.out).resolve()
        asked = {"path": str(out), "form": _form(args, out), "overwrite": args.overwrite}
        reply = session.call("project.pack", asked)
        return EXIT_NOT_AS_RECORDED if reply["left_out"] else EXIT_DONE, reply
    # `list` looks at the files too: a session that has just opened the project knows nothing about them
    reply = session.call("reference.check", {})
    good = all(item["state"] in GOOD_STATES for item in reply["references"])
    failed = args.references_command == "check" and not good
    return EXIT_NOT_AS_RECORDED if failed else EXIT_DONE, reply


def run_references(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    if not project.is_file():
        return _fail(args, EXIT_USAGE, f"no such project file: {project}")
    session = InProcessSession()
    try:
        try:
            session.open_project(str(project), read_only=True)
        except InProcessError as error:
            return _fail(args, EXIT_SESSION_FAILED, error.message)
        try:
            code, reply = _run(args, session)
        except InProcessError as error:
            usage = error.code == ErrorCode.BAD_PARAMS.value
            return _fail(args, EXIT_USAGE if usage else EXIT_SESSION_FAILED, error.message)
    finally:
        session.close()
    if args.json:
        answer = {"ok": code == EXIT_DONE, "exit": code, "references": reply}
        sys.stdout.write(json.dumps(answer, sort_keys=True, ensure_ascii=False) + "\n")
    elif args.references_command == "pack":
        for item in reply["files"]:
            sys.stdout.write(f"{item['path']} ({item['size']} bytes)\n")
        for item in reply["left_out"]:
            sys.stderr.write(f"left out: {item['name']}: {item['message']}\n")
    else:
        _print_list(reply)
    return code
