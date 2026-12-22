"""Starts the synthetic cadastre for a capture (T-259, the `cadastre_synthetic` capture scenario): the
loopback WMS and WFS of `backend/tests/fixtures/synthetic/cadastre_service.py`, in a process of its own,
detached from this one, so it outlives the script and serves the app the capture starts.

Its URL is written to `cadastre.url` in the output folder: the value of the test-only hook
`COYPU_TEST_CADASTRE_SERVICE` that `tools/capture.ps1` sets for the app. The service ends by itself once
`cadastre.url` is gone (the capture removes the folder) or after an hour. Nothing leaves the machine. Run
through the backend's environment:

    uv run --directory backend python -X utf8 ../tools/write_cadastre_sample.py <out_dir>

The output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
BACKEND = REPOSITORY / "backend"
SERVICE = BACKEND / "tests" / "fixtures" / "synthetic" / "cadastre_service.py"

URL_FILE = "cadastre.url"
STOP = "cadastre.stop"
SERVICE_START_S = 60  # the service's start: the hang guard
SERVICE_LIFETIME_S = 3600  # the longest the service outlives the script


def start(out_dir: Path) -> str:
    """Starts the service detached and returns its URL once it has written it."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [sys.executable, "-X", "utf8", str(SERVICE), str(out_dir / URL_FILE), "--stop", str(out_dir / STOP)]
        + ["--lifetime-s", str(SERVICE_LIFETIME_S)],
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
        if (out_dir / URL_FILE).is_file():
            return (out_dir / URL_FILE).read_bytes().decode("ascii").strip()
        time.sleep(0.2)
    (out_dir / STOP).write_bytes(b"")
    raise TimeoutError(f"the synthetic cadastre did not start within {SERVICE_START_S} s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start the synthetic cadastre for a capture.")
    parser.add_argument("out_dir", type=Path, help="the folder to write the URL into; created when missing")
    args = parser.parse_args(argv)
    out_dir = args.out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_cadastre_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        start(out_dir)
    except TimeoutError as error:
        print(f"write_cadastre_sample: {error}", file=sys.stderr)
        return 1
    print(f"write_cadastre_sample: the synthetic cadastre runs; its URL is in {URL_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
