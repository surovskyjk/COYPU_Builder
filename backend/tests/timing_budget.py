"""How the timing tests judge a budget (T-200 item 6, after 40d7cbd's commit budget).

A sample measures the operation and any wait for the processor. On a machine that other processes share, a few
samples wait, and that wait is not the operation's work. So a budget is met when the median sample is within
it, and at least `WITHIN_BUDGET_SHARE` of the samples are within `TAIL_FACTOR` times it (the rule of T-188's
commit budget: median within 300 ms, 90 % within 450 ms). A long operation measured once is repeated at most
`LONG_REPEATS` times and judged by its median alone.

`COYPU_TIMING_SCALE` (an environment variable, a float, 1.0 when unset) multiplies every budget the helper
checks, for a slow or low-clock machine; CI does not set it. A value that is not a number above 0 fails the
test that reads it.

A test that takes over about 60 s keeps one representative case in the default run and marks the rest `slow`
(the conftest deselects them unless `-m slow` selects them); an integration runs `-m slow` before it lands.

The samples are taken inside `measuring()`: on Windows the process then runs above normal priority, so the
work of other processes at normal priority does not take the processor from a sample.
"""

from __future__ import annotations

import math
import os
import statistics
import sys
from collections.abc import Iterator
from contextlib import contextmanager

WITHIN_BUDGET_SHARE = 0.9
TAIL_FACTOR = 1.5
LONG_REPEATS = 5
SCALE_VARIABLE = "COYPU_TIMING_SCALE"


def timing_scale() -> float:
    """The factor of `COYPU_TIMING_SCALE` on every budget: 1.0 when unset. Raises ValueError when it is not
    a finite number above 0."""
    raw = os.environ.get(SCALE_VARIABLE)
    if raw is None or not raw.strip():
        return 1.0
    try:
        scale = float(raw)
    except ValueError:
        raise ValueError(f"{SCALE_VARIABLE}={raw!r} is not a number") from None
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError(f"{SCALE_VARIABLE}={raw!r} must be a finite number above 0")
    return scale


_ABOVE_NORMAL_PRIORITY_CLASS = 0x8000


@contextmanager
def measuring() -> Iterator[None]:
    """The process runs at above-normal priority inside the block, on Windows, and at its own priority again
    after it. Elsewhere nothing changes: a higher priority needs a privilege there."""
    if sys.platform != "win32":
        yield
        return
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetPriorityClass.argtypes = (wintypes.HANDLE,)
    kernel32.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    process = kernel32.GetCurrentProcess()
    previous = kernel32.GetPriorityClass(process)
    raised = bool(previous) and bool(kernel32.SetPriorityClass(process, _ABOVE_NORMAL_PRIORITY_CLASS))
    try:
        yield
    finally:
        if raised:
            kernel32.SetPriorityClass(process, previous)


def assert_within_budget(
    times_ms: list[float], budget_ms: float, what: str, *, inclusive: bool = False
) -> None:
    """The median of `times_ms` is within `budget_ms`, and at least `WITHIN_BUDGET_SHARE` of the samples are
    within `TAIL_FACTOR` times it; both scaled by `COYPU_TIMING_SCALE`. `inclusive` lets a value equal its
    limit, for the budgets stated as "at most"."""
    budget = budget_ms * timing_scale()
    tail = TAIL_FACTOR * budget

    def within(ms: float, limit: float) -> bool:
        return ms <= limit if inclusive else ms < limit

    median = statistics.median(times_ms)
    count = sum(1 for ms in times_ms if within(ms, tail))
    print(f"budget {what}: median {median:.2f} ms of {budget:g}, {count}/{len(times_ms)} within {tail:g} ms")
    assert within(median, budget), f"the median {what} is {median:.2f} ms, over {budget:g} ms"
    assert count >= WITHIN_BUDGET_SHARE * len(times_ms), (
        f"only {count} of {len(times_ms)} samples of {what} are within {tail:g} ms: "
        f"the slowest are {[round(ms, 2) for ms in sorted(times_ms)[-5:]]}"
    )


def assert_median_within_budget(times_ms: list[float], budget_ms: float, what: str) -> None:
    """A long operation repeated at most `LONG_REPEATS` times: its median is within `budget_ms`, scaled by
    `COYPU_TIMING_SCALE`."""
    assert len(times_ms) <= LONG_REPEATS
    budget = budget_ms * timing_scale()
    median = statistics.median(times_ms)
    print(f"budget {what}: median {median:.2f} ms of {budget:g} ({len(times_ms)} repeats)")
    assert median < budget, f"the median {what} is {median:.2f} ms, over {budget:g} ms: {times_ms}"
