"""Scenario 2 on real terrain (T-242 criterion 11): the recipe with its terrain step replaced by the two
provider imports of `real_terrain.yaml`, and no sheet service, built by the CLI. Every export goes to
`${COYPU_DATA}/Scenarios/scenario_2/exports/`, and the build's time, its sources and its checks are printed
for the report: an error the checks give here is a finding, not a failure of the test.

It downloads the providers' files into their cache, so it is marked `network` and runs only by hand, on the
data machine: `uv run pytest -m network tests/test_scenario_2_real.py -s` with `COYPU_DATA` set. Without
`COYPU_DATA` it is skipped."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from pathlib import Path

import pytest

from coypu_io_gis.cuzk_atom import TEST_SHEET_FEEDS
from coypu_server.inproc import InProcessSession
from fixtures.scenarios.assemble import EXPORTS_FOLDER, assemble_scenario
from test_scenario_2 import CORRIDOR_SPACING_M, DESIGNS, EXPORT_KINDS, NAME, TIME, _cli_build

pytestmark = pytest.mark.network

SCENARIOS_FOLDER = "Scenarios"
DEADLINE_S = 3600  # the downloads come first; the hang guard, unscaled


def test_scenario_2_builds_on_provider_terrain(monkeypatch) -> None:
    data = os.environ.get("COYPU_DATA")
    if not data:
        pytest.skip("COYPU_DATA is not set: the real-terrain build runs on the data machine")
    monkeypatch.delenv(TEST_SHEET_FEEDS, raising=False)  # the live provider, never a synthetic service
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
        for source in session.call("source.list", {})["sources"]:
            print(
                f"source {source['name']}: {source['format_id']}, {source['object_count']} files, "
                f"{source['licence']}, {source['attribution']}, fetched {source['fetched_at']}"
            )
        designs = {
            item["name"]: item["alignment_id"]
            for item in session.call("alignment.list", {})["alignments"]
            if item["design"]
        }
        start = time.perf_counter()
        for name in DESIGNS:
            session.call("corridor.build", {"design_id": designs[name], "spacing_m": CORRIDOR_SPACING_M})
        session.call("quantities.compute", {})
        checks = session.call("checks.run", {})
        issues = session.call("checks.issues", {})["issues"]
        print(f"the derived data and the checks in {time.perf_counter() - start:.1f} s")
    finally:
        session.close()
    print(f"checks: {checks['counts_by_severity']}")
    for (severity, check), count in sorted(Counter((i["severity"], i["check"]) for i in issues).items()):
        print(f"  {severity} {check}: {count}")
