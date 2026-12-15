"""The exit rehearsal's timing summary: the medians of the timed requests, printed after the run.

Nothing here asserts a time (criterion 6). The budgets are ADR 0013 sections 6 and 7; the README sets the
table beside them. The summary also names the slowest requests by step (T-208, Part A) and, when
`COYPU_PROFILE_DIR` names the folder the backends write their profiles to, prints the top functions of every
request over `SLOW_MS`."""

from __future__ import annotations

import os
import statistics
from collections import defaultdict
from pathlib import Path

from e2e import steps

KINDS = (
    ("backend.start", "backend start"),
    ("design.preview", "preview"),
    ("design.edit", "commit: design.edit"),
    ("design.create", "commit: design.create"),
    ("junction.place", "commit: junction.place"),
    ("object.place", "commit: object.place"),
    ("generator.create", "commit: generator.create"),
    ("corridor.build", "corridor build"),
    ("checks.run", "full check job"),
)
PROFILE_ENV = "COYPU_PROFILE_DIR"  # the folder the backend writes its profiles to (coypu_server.profiling)
SLOW_MS = 300.0  # a request this slow gets its profile's top functions in the summary (ADR 0013 §7)
SLOWEST = 10
PROFILE_TOP = 5  # the functions printed per profile
PROFILE_SLACK_NS = 50_000_000  # the server starts its profile after the client's clock: this much is allowed


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    if not steps.TIMINGS:
        return
    by_kind: dict[str, list[float]] = defaultdict(list)
    for timing in steps.TIMINGS:
        by_kind[timing.kind].append(timing.ms)
    terminalreporter.write_sep("-", "exit rehearsal: median wall time per kind (not asserted)")
    terminalreporter.write_line(f"{'kind':<28}{'n':>5}{'median ms':>12}{'min ms':>10}{'max ms':>10}")
    for kind, label in KINDS:
        samples = by_kind.get(kind)
        if not samples:
            continue
        terminalreporter.write_line(
            f"{label:<28}{len(samples):>5}{statistics.median(samples):>12.1f}"
            f"{min(samples):>10.1f}{max(samples):>10.1f}"
        )
    _write_slowest(terminalreporter)


def _write_slowest(terminalreporter) -> None:
    terminalreporter.write_sep("-", "exit rehearsal: the slowest timed requests, by step")
    ranked = sorted(steps.TIMINGS, key=lambda timing: timing.ms, reverse=True)[:SLOWEST]
    for timing in ranked:
        terminalreporter.write_line(f"{timing.ms:10.1f} ms  {timing.kind:<22} {timing.step}")
    folder_text = os.environ.get(PROFILE_ENV, "")
    if not folder_text:
        return
    folder = Path(folder_text)
    for timing in steps.TIMINGS:
        if timing.ms < SLOW_MS or timing.kind == "backend.start":
            continue
        terminalreporter.write_line(f"profile of {timing.ms:.1f} ms {timing.kind} ({timing.step}):")
        profile = _profile_of(folder, timing)
        if profile is None:
            terminalreporter.write_line("    no profile matched this request")
            continue
        for line in _top_rows(profile)[:PROFILE_TOP]:
            terminalreporter.write_line(f"    {line}")


def _profile_of(folder: Path, timing: steps.Timing) -> Path | None:
    """The profile the backend wrote for this request: its method, started inside the request window."""
    low = timing.started_ns - PROFILE_SLACK_NS
    high = timing.started_ns + int(timing.ms * 1_000_000) + PROFILE_SLACK_NS
    matches = []
    for path in folder.glob(f"*-{timing.kind}.txt"):
        started = path.name.split("-", 1)[0]
        if started.isdigit() and low <= int(started) <= high:
            matches.append((int(started), path))
    return min(matches)[1] if matches else None


def _top_rows(profile: Path) -> list[str]:
    """The rows of the profile's table after its header: sorted by the time in the function itself."""
    lines = profile.read_text(encoding="utf-8").splitlines()
    start = next(
        (index for index, line in enumerate(lines) if line.lstrip().startswith("ncalls")), len(lines)
    )
    return [line.strip() for line in lines[start + 1 :] if line.strip()]
