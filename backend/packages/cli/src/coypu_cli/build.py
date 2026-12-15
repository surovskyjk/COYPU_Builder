"""`build`: run a build recipe (`coypu/build/1`) headless and write the project file it describes
(ADR 0028 §2).

Exit codes: 0 done; 1 a step failed; 2 a usage or file error; 3 an export's validation failed. Progress
lines go to stderr; `--json` prints the report (or the failure) as JSON on stdout.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from coypu_kernel.cancel import Cancelled
from coypu_server.inproc import InProcessError
from coypu_server.recipes.runner import (
    PROJECT_SUFFIX,
    BuildError,
    ExportError,
    OutputError,
    run_recipe,
)
from coypu_server.recipes.schema import InvalidRecipe, RecipeError

EXIT_DONE = 0
EXIT_STEP_FAILED = 1
EXIT_USAGE = 2
EXIT_EXPORT_FAILED = 3


def add_build_parser(sub: Any) -> None:
    build = sub.add_parser("build", help="build a project from a recipe (coypu/build/1), headless")
    build.add_argument("recipe", help="the recipe file")
    build.add_argument("-o", "--output", required=True, help=f"the project file to write ({PROJECT_SUFFIX})")
    build.add_argument(
        "--id-seed",
        default=None,
        metavar="SEED|random",
        help="the seed of the ids; default: the recipe's text, so one recipe always builds the same ids",
    )
    build.add_argument("--time", default=None, metavar="ISO", help="fix the dates the document holds")
    build.add_argument(
        "--keep-partial", action="store_true", help="when a step fails, write the project as it stood"
    )
    build.add_argument("--force", action="store_true", help="replace an existing output file")
    build.add_argument("--json", action="store_true", help="print the report as JSON on stdout")


def _moment(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise OutputError("build.time", {"text": text}) from None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _report(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")


def run_build(args: argparse.Namespace) -> int:
    try:
        report = run_recipe(
            Path(args.recipe),
            Path(args.output),
            seed=args.id_seed,
            clock=_moment(args.time),
            keep_partial=args.keep_partial,
            force=args.force,
            progress=_progress,
        )
    except (InvalidRecipe, RecipeError, OutputError, OSError, UnicodeDecodeError) as error:
        return _fail(args, EXIT_USAGE, error)
    except (BuildError, InProcessError, Cancelled) as error:
        return _fail(args, EXIT_STEP_FAILED, error)
    except ExportError as error:
        return _fail(args, EXIT_EXPORT_FAILED, error)
    _report(report.as_dict(), args.json)
    return EXIT_DONE


def _fail(args: argparse.Namespace, code: int, error: BaseException) -> int:
    message = str(error) if not hasattr(error, "message") else error.message
    sys.stderr.write(f"build failed: {message}\n")
    _report({"ok": False, "exit": code, "message": message}, args.json)
    return code


def _progress(line: str) -> None:
    sys.stderr.write(line + "\n")
    sys.stderr.flush()
