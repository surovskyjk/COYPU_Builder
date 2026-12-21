"""Writes scenario 1's built project (T-241 B), for the client test that reviews it and for the
tutorial's captures:

- `scenario_1/`: the scenario's folder as `assemble_scenario` makes it (the recipe, its inputs and the
  synthetic ground), with the exports the build writes into `scenario_1/exports/`, the IFC file among them;
- `scenario_1.coypub`: the project the CLI's `build` writes from that recipe, with the default seed and a
  fixed `--time`, so two runs give the same ids.

The build runs as the CLI's own process with a deadline, so a hang fails instead of waiting. Run through the
backend's environment:

    uv run --no-sync --directory backend python -X utf8 ../tools/write_scenario_1_sample.py <out_dir>

`tools/run_client_tests.py` calls it when a run selects `test_scenario_1_review.gd`, and `tools/capture.ps1`
when a scenario opens `${COYPU_CAPTURE_SAMPLES}/scenario_1.coypub`. The output folder must lie outside the
repository; the script refuses one inside it. Exit codes: 0 written; 1 the build failed or ran past its
deadline; 2 a usage error.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
BACKEND = REPOSITORY / "backend"
sys.path.insert(0, str(BACKEND / "tests"))

from fixtures.scenarios.assemble import assemble_scenario  # noqa: E402

NAME = "scenario_1"
PROJECT = f"{NAME}.coypub"
TIME = "2026-12-19T12:00:00"  # the scenario's `--time` (its README and test_scenario_1.py)
BUILD_DEADLINE_S = 900  # the hang guard of the build, unscaled
TAIL_LINES = 5

EXIT_DONE = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


class BuildFailed(Exception):
    """The CLI's build exited with an error or ran past its deadline."""


def build_command(recipe: Path, project: Path) -> list[str]:
    """The CLI's `build` of `recipe` into `project`: the default seed, the scenario's `--time`."""
    return [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "coypu_cli",
        "build",
        str(recipe),
        "-o",
        str(project),
        "--time",
        TIME,
        "--force",
    ]


def write(
    out_dir: Path,
    *,
    deadline_s: float = BUILD_DEADLINE_S,
    run: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run,
) -> Path:
    """Assembles scenario 1 into `out_dir` and builds it there with the CLI. Returns the project's path."""
    recipe = assemble_scenario(NAME, out_dir)
    project = out_dir / PROJECT
    try:
        done = run(
            build_command(recipe, project),
            cwd=str(BACKEND),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=deadline_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise BuildFailed(f"the build ran past its {deadline_s:.0f} s deadline") from None
    if done.returncode != 0:
        tail = done.stderr.decode("utf-8", errors="replace").strip().splitlines()[-TAIL_LINES:]
        raise BuildFailed(f"the build exited {done.returncode}: {' / '.join(tail)}")
    return project


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write scenario 1's built project.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_scenario_1_sample: the output folder must lie outside the repository", file=sys.stderr)
        return EXIT_USAGE
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        project = write(out_dir)
    except BuildFailed as failure:
        print(f"write_scenario_1_sample: {failure}", file=sys.stderr)
        return EXIT_FAILED
    print(f"write_scenario_1_sample: wrote {project.name} in {time.monotonic() - started:.1f} s")
    return EXIT_DONE


if __name__ == "__main__":
    sys.exit(main())
