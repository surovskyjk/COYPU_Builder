"""Writes the project the tutorial of chapter 32 opens (T-242, the `tutorial_tram_*` capture scenario):
scenario 2, assembled by `assemble_scenario` and built by the CLI's `build` with its default seed, as
`scenario_2.coypub`.

The scenario's terrain comes from the `cuzk-dmr5g` provider, which a project reads again when it is opened.
So the script starts the synthetic sheet service (`backend/tests/fixtures/synthetic/cuzk_service.py`) in a
process of its own, builds against it, and leaves it running for the app the capture starts: its URL is in
`scenario_2.feeds` beside the project, the value of the test-only hook `COYPU_TEST_SHEET_FEEDS` that
`tools/capture.ps1` sets for the app. The service ends by itself once the project file is gone (the capture
removes its samples folder) or after an hour. Nothing leaves the machine. The build's provider cache lies
under the output folder, not in the user's folders. Run through the backend's environment:

    uv run --directory backend python -X utf8 ../tools/write_scenario_2_sample.py <out_dir>

The output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
BACKEND = REPOSITORY / "backend"
sys.path.insert(0, str(BACKEND / "tests"))

from coypu_io_gis.cuzk_atom import TEST_SHEET_FEEDS  # noqa: E402
from fixtures.scenarios.assemble import SCENARIO_2, assemble_scenario  # noqa: E402
from fixtures.synthetic.cuzk_service import synthetic_sheet_service  # noqa: E402

NAME = "scenario_2"
PROJECT = f"{NAME}.coypub"
FEEDS = f"{NAME}.feeds"
STOP = f"{NAME}.stop"  # written when the build fails, so the service ends at once
TIME = "2026-12-21T12:00:00"  # the scenario test's `--time`
BUILD_DEADLINE_S = 900  # the CLI build: the hang guard
SERVICE_START_S = 60  # the service's start: the hang guard
SERVICE_LIFETIME_S = 3600  # the longest the service outlives the script
POLL_S = 1.0


def serve(out_dir: Path) -> int:
    """The service for the build and the app: writes its URL to `FEEDS` and serves until the project file is
    gone, once it was written, `STOP` is written, or the lifetime ends."""
    with synthetic_sheet_service(SCENARIO_2.sheets) as feeds:
        written = out_dir / f"{FEEDS}.part"
        written.write_bytes(feeds.url.encode("utf-8"))
        written.replace(out_dir / FEEDS)
        end = time.monotonic() + SERVICE_LIFETIME_S
        project = out_dir / PROJECT
        seen = False
        while time.monotonic() < end and not (out_dir / STOP).exists() and (project.exists() or not seen):
            seen = seen or project.exists()
            time.sleep(POLL_S)
    return 0


def _start_service(out_dir: Path) -> str:
    """Starts `serve` in a process of its own, detached from this one, and returns its URL."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--serve", str(out_dir)],
        cwd=BACKEND,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        start_new_session=sys.platform != "win32",
        close_fds=True,
    )
    deadline = time.monotonic() + SERVICE_START_S
    while time.monotonic() < deadline:
        if (out_dir / FEEDS).is_file():
            return (out_dir / FEEDS).read_bytes().decode("utf-8").strip()
        time.sleep(0.2)
    raise TimeoutError(f"the sheet service did not start within {SERVICE_START_S} s")


def build(out_dir: Path) -> Path:
    url = _start_service(out_dir)
    os.environ[TEST_SHEET_FEEDS] = url  # read by `assemble_scenario`, which then starts no service of its own
    work = out_dir / f"{NAME}_recipe"
    recipe = assemble_scenario(NAME, work)
    env = {**os.environ, TEST_SHEET_FEEDS: url, "COYPU_BUILDER_HOME": str(out_dir / "home")}
    target = out_dir / PROJECT
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", "build", str(recipe), "-o", str(target)]
        + ["--time", TIME],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=BUILD_DEADLINE_S,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"the build failed (exit {result.returncode}): {result.stderr[-2000:]}")
    shutil.rmtree(work, ignore_errors=True)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write scenario 2's project for the tutorial's capture.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_scenario_2_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.serve:
        return serve(out_dir)
    try:
        target = build(out_dir)
    except (RuntimeError, TimeoutError, subprocess.TimeoutExpired) as error:
        (out_dir / PROJECT).unlink(missing_ok=True)
        (out_dir / STOP).write_bytes(b"")
        print(f"write_scenario_2_sample: {error}", file=sys.stderr)
        return 1
    print(f"write_scenario_2_sample: wrote {target.name} and {FEEDS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
