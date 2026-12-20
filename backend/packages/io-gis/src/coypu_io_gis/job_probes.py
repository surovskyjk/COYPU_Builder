"""Probes that the job tests run in a child process (T-151 B, F75).

These functions exist for the tests of `coypu_io_gis/jobs.py`: they give the tests a child clock, a call that
holds the GIL, a child that ends without a result, a reply sent as given, a result that cannot cross the pipe,
and a child that stays alive so a test can kill its parent. No reader uses them. Each is a module-level
function of this package, so `run_job` accepts it as a target.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


def child_clock() -> float:
    """The child's wall clock when its target runs: the probe of a job process's start time."""
    return time.time()


def hold_gil(count: int) -> int:
    """Decode a JSON array of `count` numbers in one `msgspec` call, which holds the GIL for its whole run."""
    import msgspec

    blob = json.dumps(list(range(count))).encode("ascii")
    return len(msgspec.json.decode(blob))


def large_result(size: int) -> bytes:
    """A result of `size` bytes, for the test of the result cap."""
    return bytes(size)


def exit_without_result() -> None:
    """Ends the child at once, with no result on the pipe."""
    os._exit(1)


def raw_reply(payload: bytes) -> object:
    """Sends `payload` as the child's reply, in place of the encoder's output, so a test can send a crafted
    reply through a real child (T-151 B, fix round 3)."""
    from coypu_io_gis.jobs import RawReply

    return RawReply(payload)


def return_list() -> list[int]:
    """A result of a type that cannot cross the pipe, for the test of the child's refusal of it."""
    return [1, 2, 3]


def sleep_and_report(report: str) -> None:
    """Writes this child's pid to `report`, then sleeps for a minute, so a test can kill the parent of this
    job."""
    target = Path(report)
    partial = target.with_name(target.name + ".partial")
    partial.write_text(str(os.getpid()), encoding="ascii")
    os.replace(partial, target)
    time.sleep(60.0)


def run_sleep_job(report: str) -> None:
    """A process's target: runs `sleep_and_report` as a job, so that the test can kill the process above
    it."""
    from coypu_io_gis.jobs import run_job

    run_job("coypu_io_gis.job_probes:sleep_and_report", (report,), 120.0)


HELD_READ_FOLDER = "COYPU_HELD_READ"  # the environment variable naming the folder of `held_ifc_read` (T-226)


def held_ifc_read(path: str, needs_georeference: bool, *, token: object = None) -> bytes:
    """The IFC context read held at its start (T-226): writes this child's pid to `child.pid` in the folder
    that HELD_READ_FOLDER names, waits until a `gate` file appears there (at most a minute), then reads as
    `read_job` does. A cancel test holds the read here, so the cancel never races it."""
    folder = Path(os.environ[HELD_READ_FOLDER])
    target = folder / "child.pid"
    partial = target.with_name(target.name + ".partial")
    partial.write_text(str(os.getpid()), encoding="ascii")
    os.replace(partial, target)
    deadline = time.monotonic() + 60.0
    while not (folder / "gate").exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    from coypu_io_gis.models.ifc_reader import read_job

    return read_job(path, needs_georeference, token=token)


def default_limit() -> float:
    """The seconds left on a parse token the child makes itself (`jobs.default_token`): the probe of the
    deadline a child's own reader takes (T-251)."""
    from coypu_io_gis.jobs import default_token

    remaining = default_token("probe").remaining_s()
    assert remaining is not None
    return remaining
