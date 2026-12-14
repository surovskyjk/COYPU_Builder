"""The exit rehearsal's timing summary: the medians of the timed requests, printed after the run.

Nothing here asserts a time (criterion 6). The budgets are ADR 0013 sections 6 and 7; the README sets the
table beside them."""

from __future__ import annotations

import statistics
from collections import defaultdict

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
