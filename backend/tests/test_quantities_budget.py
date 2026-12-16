"""The budgets of the quantity engine (T-211 Part B, acceptance criterion 8), measured on the Kralupy model at
the size of scenario 1: two tracks, the single- and double-track sections, a catenary array, and both
corridors swept.

The run is the work of `quantities.compute` without its wire: the facts are taken from the document and the
engine computes the records. `quantities.get` is measured through the dispatcher with two grouping keys. Both
use `tests/timing_budget.py`, so `COYPU_TIMING_SCALE` scales them. The series is taken under the machine lock.
"""

from __future__ import annotations

import time

import pytest

from coypu_design.quantities.engine import compute
from coypu_server import quantity_view
from quantity_support import build_kralupy
from timing_budget import assert_within_budget, measuring

COMPUTE_BUDGET_MS = 3000.0
GET_BUDGET_MS = 100.0
COMPUTE_SAMPLES = 5
GET_SAMPLES = 25


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    model = build_kralupy(tmp_path_factory.mktemp("budget"))
    yield model
    model.close()


def test_compute_with_the_corridor_swept_is_within_its_budget(scenario):
    project = scenario.project
    variant = project.active_variant_id()
    compute(quantity_view.snapshot(project), variant)  # the first run loads the caches the facts read
    times: list[float] = []
    with measuring():
        for _ in range(COMPUTE_SAMPLES):
            start = time.perf_counter()
            result = compute(quantity_view.snapshot(project), variant)
            times.append((time.perf_counter() - start) * 1000.0)
    assert result.records
    print(f"\nquantities.compute: median {sorted(times)[len(times) // 2]:.0f} ms over {len(times)} runs")
    assert_within_budget(
        times, COMPUTE_BUDGET_MS, "quantities.compute with the corridor swept", inclusive=True
    )


def test_get_with_two_grouping_keys_is_within_its_budget(scenario):
    scenario.call("quantities.compute", {"job_id": "budget"})
    params = {"group_by": ["track", "code"]}
    scenario.call("quantities.get", params)  # warm
    times: list[float] = []
    with measuring():
        for _ in range(GET_SAMPLES):
            start = time.perf_counter()
            reply = scenario.call("quantities.get", params)
            times.append((time.perf_counter() - start) * 1000.0)
    assert reply["count"] > 0 and reply["stale"] is False
    print(f"\nquantities.get: median {sorted(times)[len(times) // 2]:.1f} ms over {len(times)} calls")
    assert_within_budget(times, GET_BUDGET_MS, "quantities.get with two grouping keys", inclusive=True)
