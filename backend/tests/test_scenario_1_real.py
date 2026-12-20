"""Scenario 1 on real terrain (T-241 criterion 12): the recipe with the synthetic ground replaced by the two
provider imports of `real_terrain.yaml`, built by the CLI. Every export goes to
`${COYPU_DATA}/Scenarios/scenario_1/exports/`, and the build's time and its checks are printed for the report:
an error the checks give here is a finding, not a failure of the test.

It downloads the providers' files into their cache, so it is marked `network` and runs only by hand, on the
data machine: `uv run pytest -m network tests/test_scenario_1_real.py -s` with `COYPU_DATA` set. Without
`COYPU_DATA` it is skipped."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from pathlib import Path

import pytest

from coypu_server.inproc import InProcessSession
from fixtures.scenarios.assemble import EXPORTS_FOLDER, assemble_scenario
from test_scenario_1 import (
    BASE,
    EXPORT_KINDS,
    NAME,
    TIME,
    VARIANT_B,
    _cli_build,
    _derived,
    _designs,
)

pytestmark = pytest.mark.network

SCENARIOS_FOLDER = "Scenarios"
DEADLINE_S = 3600  # the downloads come first; the hang guard, unscaled


def test_scenario_1_builds_on_provider_terrain() -> None:
    data = os.environ.get("COYPU_DATA")
    if not data:
        pytest.skip("COYPU_DATA is not set: the real-terrain build runs on the data machine")
    target = Path(data) / SCENARIOS_FOLDER
    target.mkdir(parents=True, exist_ok=True)
    recipe = assemble_scenario(NAME, target, real=True)
    out = recipe.parent / f"{NAME}.coypub"
    result, seconds = _cli_build(recipe, out, "--time", TIME, "--json", "--force", deadline_s=DEADLINE_S)
    print(f"the CLI build on real terrain: exit {result.returncode} in {seconds:.1f} s")
    assert result.returncode == 0, (result.stdout[-2000:], result.stderr[-4000:])
    report = json.loads(result.stdout)
    assert [item["kind"] for item in report["exports"]] == EXPORT_KINDS
    for item in report["exports"]:
        assert Path(item["path"]).is_relative_to(recipe.parent / EXPORTS_FOLDER)
        print(f"export {item['kind']}: {item['path']} {item['result'].get('warnings', [])}")
    session = InProcessSession()
    try:
        session.open_project(str(out))
        variants = {item["name"]: item["id"] for item in session.call("variant.list", {})["variants"]}
        start = time.perf_counter()
        for name in (VARIANT_B, BASE):
            session.call("variant.activate", {"id": variants[name]})
            _derived(session, _designs(session)[0])
        checks = session.call("checks.run", {})
        issues = session.call("checks.issues", {})["issues"]
        print(f"the derived data and the checks in {time.perf_counter() - start:.1f} s")
    finally:
        session.close()
    print(f"checks: {checks['counts_by_severity']}")
    for (severity, check), count in sorted(Counter((i["severity"], i["check"]) for i in issues).items()):
        print(f"  {severity} {check}: {count}")
