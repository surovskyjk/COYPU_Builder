"""Writes the project the capture of several trains opens (T-295): `run_plans.coypub`.

It is the street signs project (`write_street_signs_sample.py`) with one tram and one run each way, which stop
at the platforms. The built-in vehicles have no driving data, so the engines cannot run them: the two runs are
made here from round values, with constant acceleration to a constant speed, and are stored as an import
stores a run. They are not a simulation. Run through the backend's environment:

    uv run --no-sync --directory backend python -X utf8 ../tools/write_run_plans_sample.py <out_dir>

`tools/capture.ps1` calls it for a scenario that opens `${COYPU_CAPTURE_SAMPLES}/run_plans.coypub`. The output
folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from coypu_document import recorder
from coypu_kernel.ids import new_id
from coypu_kinematics.run import KinematicsRun, RunDirection, Stop
from coypu_server import design_commands
from coypu_server.handlers import _record_command
from coypu_server.inproc import InProcessSession
from coypu_server.session import RunEntry
from write_street_signs_sample import REPOSITORY, STOP, Sample, build

SAMPLE = "run_plans.coypub"
VEHICLE = "tram_lowfloor_generic"
STOP_NAME = "Náměstí"
SPEED_MS = 10.0
ACCEL_MS2 = 1.0
DWELL_S = 20.0
STEP_S = 0.25


def leg(length_m: float) -> tuple[np.ndarray, np.ndarray]:
    """The distance and the speed every `STEP_S` from a start to a stop `length_m` farther."""
    ramp_s = SPEED_MS / ACCEL_MS2
    total_s = length_m / SPEED_MS + ramp_s
    time = np.arange(0.0, total_s, STEP_S)
    speed = np.minimum(SPEED_MS, ACCEL_MS2 * np.minimum(time, total_s - time))
    up = 0.5 * ACCEL_MS2 * np.minimum(time, ramp_s) ** 2
    even = SPEED_MS * np.clip(time - ramp_s, 0.0, None)
    down = 0.5 * ACCEL_MS2 * np.clip(time - (total_s - ramp_s), 0.0, None) ** 2
    return up + even - down, speed


def tram_run(start: float, stop: float, end: float) -> KinematicsRun:
    """A run from the station `start` to `end` with a dwell at `stop`."""
    way = RunDirection.FORWARD if end > start else RunDirection.REVERSE
    first, first_speed = leg(abs(stop - start))
    second, second_speed = leg(abs(end - stop))
    rest = np.zeros(round(DWELL_S / STEP_S))
    gone = np.concatenate((first, rest + abs(stop - start), second + abs(stop - start), [abs(end - start)]))
    speed = np.concatenate((first_speed, rest, second_speed, [0.0]))
    return KinematicsRun(
        station_m=start + int(way) * gone,
        time_s=np.arange(len(gone)) * STEP_S,
        speed_ms=speed,
        accel_ms2=np.gradient(speed, STEP_S),
        direction=way,
        stops=(Stop(station_m=stop, dwell_s=DWELL_S, name=STOP_NAME, stop_id="square"),),
        name="Line 1" if way is RunDirection.FORWARD else "Line 1 back",
    )


def add_runs(session: InProcessSession) -> None:
    project = session.project
    tram = session.call("trainset.create", {"spec_key": VEHICLE, "name": "Tram"})
    tracks = {item["name"]: item for item in session.call("project.get")["alignments"]}
    near, far = tracks["Track 1"], tracks["Track 2"]
    room = tram["length_m"] + 5.0  # the whole tram stands on the track at both ends
    runs = {
        near["alignment_id"]: tram_run(room, STOP[1] - 4.0, near["station_end"] - 5.0),
        far["alignment_id"]: tram_run(far["station_end"] - room, STOP[0] + 4.0, 5.0),
    }
    keys = set()
    for alignment_id, run in runs.items():
        run_id = str(new_id())
        key = design_commands.active_entry(project, alignment_id).key
        project.runs[run_id] = RunEntry(run, "coypu", alignment_id, tram["trainset_id"], key)
        keys.add((recorder.ENTITY, run_id))
    session._run(_record_command(session._session, project, "import.kinematics", {}, "Runs", keys))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the project of the several trains capture.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    out_dir = parser.parse_args(argv).out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_run_plans_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    session = InProcessSession()
    try:
        build(Sample(session))
        add_runs(session)
        session.call("project.save", {"path": str(out_dir / SAMPLE)})
    finally:
        session.close()
    print(f"write_run_plans_sample: wrote {SAMPLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
