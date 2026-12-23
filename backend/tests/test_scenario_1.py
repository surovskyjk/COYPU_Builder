"""Scenario 1, doubling a stretch of line (T-241 part A): the recipe of `fixtures/scenarios/scenario_1` built
by the CLI, timed, and every acceptance criterion of part A checked on what it wrote.

The CLI builds the assembled recipe twice, each in a folder of its own, with the default seed and the same
`--time`. The first build's project is opened in process, and what it does not save (the corridors, the
quantity results, the checks and the computed runs) is computed again at its final revision, as the recipe's
last steps computed it. The reduced recipe (blocks 1, 2, 0 and 11: the existing line and its kinematics) and
the negative controls are built in process with `run_recipe`, the CLI's own runner.

`--update-expected` writes `expected.json` from the build instead of comparing with it."""

from __future__ import annotations

import base64
import dataclasses
import json
import math
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import ezdxf
import numpy as np
import pytest

import pdf_probe
from coypu_document.canonical import dump
from coypu_drafting.sets import BuiltinSetDefinitions, load_drawing_set, plan_set
from coypu_io_drawings.catalogue import builtin_definitions
from coypu_io_drawings.dxf import VIEWPORT_LAYER
from coypu_io_drawings.fonts import load_font_metrics
from coypu_io_ifc.validate import validate
from coypu_io_model.gltf import read_gltf, split_glb
from coypu_server import computed_runs
from coypu_server.drawing_context import set_view, sheet_of_row
from coypu_server.drawing_export import TABLE_PREFIX, export_state, label_counts
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.recipes.runner import BuildError, run_recipe
from coypu_server.recipes.schema import parse_recipe
from fixtures.scenarios.assemble import EXPORTS_FOLDER, SCENARIOS, assemble_scenario
from quantity_support import exported_totals
from test_drawing_set_scenario import COINCIDENT_M
from timing_budget import assert_within_budget, measuring

pytestmark = pytest.mark.scenario

BACKEND = Path(__file__).resolve().parents[1]
NAME = "scenario_1"
EXPECTED = SCENARIOS / NAME / "expected.json"
TIME = "2026-12-19T12:00:00"
BUILD_DEADLINE_S = 1800  # the hang guard of one CLI build, unscaled
BUILD_LIMIT_S = {"pc": 300.0, "ci": 720.0}  # criterion 1: 5 min on the target PC, 12 min on a CI runner
MAIN, SECOND, SIDING = "Track 1", "Track 2", "Siding"
BASE, VARIANT_B = "Base", "Variant B"
EXTENT = (13_200.0, 17_400.0)  # the second track's extent on the existing design
RANGE = (13_000.0, 17_600.0)  # the extent and 200 m at each end
CORRIDOR_SPACING_M = 5.0
SECOND_STOP = 15_749.015  # the stop's station on the second track, mid-platform (the README)
SECOND_SYMBOL = "second"  # the recipe's name for the second track's step
CROSSOVERS = (13_300.0, 17_300.0)
MOVED_CROSSOVER = 13_150.0  # 50 m beyond the extent's start
STAGES = ("Stage 1", "Stage 2")
REL = 1e-6  # expected.json's totals
SUM_REL = 1e-9  # ADR 0027: a total is the sum of its parts
LENGTH_M = 1e-9
MODEL_MM = 1e-3
PAPER_MM = 0.01
TIME_S = 1e-6
STOP_M = 1.0
UNPLACED_BAR = 0.05  # criterion 6, amended 2026-12-19: the share of distinct labels
DETAIL_SCALE = 500  # T-263: the station detail's scale, the next preferred one after 1:200 at which it fits
MISSING = "drawing.titleblock_missing_set"  # T-268: the export's, one per set and field
CENT = Decimal("0.01")
SECTION_SERIES = "cross_section"
CLOCK = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)  # `--time`, for the builds in process
EXPORT_KINDS = ["ifc", *["report"] * 3, *["drawings"] * 3, "gltf", "bcf", "landxml"]


def _cli_build(
    recipe: Path, out: Path, *extra: str, deadline_s: float = BUILD_DEADLINE_S
) -> tuple[subprocess.CompletedProcess[str], float]:
    start = time.perf_counter()
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", "build", str(recipe), "-o", str(out), *extra],
        capture_output=True,
        text=True,
        timeout=deadline_s,
        check=False,
        cwd=BACKEND,
    )
    return result, time.perf_counter() - start


@dataclass
class Built:
    folder: Path
    recipe: Path
    out: Path
    report: dict[str, Any]
    seconds: float

    @property
    def exports(self) -> Path:
        return self.recipe.parent / EXPORTS_FOLDER

    def export(self, kind: str, suffix: str = "") -> dict[str, Any]:
        return next(
            item["result"]
            for item in self.report["exports"]
            if item["kind"] == kind and item["path"].endswith(suffix)
        )


def _build_by_cli(folder: Path) -> Built:
    recipe = assemble_scenario(NAME, folder)
    out = folder / f"{NAME}.coypub"
    with measuring():
        result, seconds = _cli_build(recipe, out, "--time", TIME, "--json")
    assert result.returncode == 0, (result.stdout[-2000:], result.stderr[-4000:])
    return Built(folder, recipe, out, json.loads(result.stdout), seconds)


@pytest.fixture(scope="module")
def first(tmp_path_factory: pytest.TempPathFactory) -> Built:
    return _build_by_cli(tmp_path_factory.mktemp("scenario_1_first"))


@pytest.fixture(scope="module")
def second_build(tmp_path_factory: pytest.TempPathFactory, first: Built) -> Built:
    return _build_by_cli(tmp_path_factory.mktemp("scenario_1_second"))


# --- the built project, opened ------------------------------------------------------------------------------


@dataclass
class Opened:
    session: InProcessSession
    folder: Path
    variants: dict[str, str]
    designs: dict[str, dict[str, str]]  # variant name -> design name -> id
    lengths: dict[str, float]  # the base variant's design id -> its LRS length
    checks: dict[str, Any]
    sheet_ids: list[str] = field(default_factory=list)

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.session.call(method, params or {})

    @property
    def project(self) -> Any:
        return self.session.project

    def design(self, name: str, variant: str = BASE) -> str:
        return self.designs[variant][name]


def _designs(session: InProcessSession) -> tuple[dict[str, str], dict[str, float]]:
    found: dict[str, str] = {}
    lengths: dict[str, float] = {}
    for alignment in session.call("alignment.list", {})["alignments"]:
        if alignment["design"]:
            found.setdefault(alignment["name"], alignment["alignment_id"])
            lengths[alignment["alignment_id"]] = alignment["length"]
    return found, lengths


def _derived(session: InProcessSession, design_ids: dict[str, str]) -> None:
    """What the recipe's last steps computed for the active variant: its corridors and its quantities."""
    session.call(
        "corridor.build",
        {
            "design_id": design_ids[MAIN],
            "station_from": RANGE[0],
            "station_to": RANGE[1],
            "spacing_m": CORRIDOR_SPACING_M,
        },
    )
    session.call("corridor.build", {"design_id": design_ids[SIDING], "spacing_m": CORRIDOR_SPACING_M})
    session.call("quantities.compute", {})


def _recipe_stops(recipe: Path) -> list[dict[str, Any]]:
    """The stops of the recipe's run on the second track: a computed run is derived data, not saved, so the
    reopened project computes it again with them."""
    parsed = parse_recipe(recipe.read_bytes().decode("utf-8"), source=recipe.name, folder=recipe.parent)
    (stops,) = [
        step.params["stops"]
        for step in parsed.steps
        if step.method == "kinematics.compute"
        and step.params["alignment_id"] == f"${SECOND_SYMBOL}.design_id"
    ]
    return list(stops)


@pytest.fixture(scope="module")
def opened(first: Built, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Opened]:
    session = InProcessSession()
    try:
        session.open_project(str(first.out))
        variants = {item["name"]: item["id"] for item in session.call("variant.list", {})["variants"]}
        designs: dict[str, dict[str, str]] = {}
        lengths: dict[str, float] = {}
        for name in (VARIANT_B, BASE):
            session.call("variant.activate", {"id": variants[name]})
            designs[name], found = _designs(session)
            if name == BASE:
                lengths = found
            _derived(session, designs[name])
        checks = session.call("checks.run", {})
        session.call("kinematics.compute", {"alignment_id": designs[BASE][MAIN], "mode": "design"})
        session.call(
            "kinematics.compute",
            {"alignment_id": designs[BASE][SECOND], "mode": "design", "stops": _recipe_stops(first.recipe)},
        )
        sets = session.call("sheet_set.list", {})["sets"]
        sheet_ids = [sheet["id"] for item in sets for sheet in item["sheets"]]
        yield Opened(
            session,
            tmp_path_factory.mktemp("scenario_1_opened"),
            variants,
            designs,
            lengths,
            checks,
            sheet_ids,
        )
    finally:
        session.close()


# --- expected.json ------------------------------------------------------------------------------------------


def _ifc_products(path: Path) -> Counter[str]:
    import ifcopenshell

    file = ifcopenshell.open(str(path))
    return Counter(
        f"{product.is_a()}/{getattr(product, 'PredefinedType', None)}"
        for product in file.by_type("IfcProduct")
        if not product.is_a("IfcAlignmentSegment")
    )


def _total(result: dict[str, Any], code: str) -> float:
    return next((item["value"] for item in result["total"] if item["code"] == code), 0.0)


def _objects(opened: Opened) -> tuple[Counter[str], Counter[str]]:
    """The placed objects and the generated ones, each by its item's (or assembly's) name."""
    listed = opened.call("object.list")
    items = {item["sha256"]: item["name"] for item in opened.call("catalogue.list")["entries"]}
    placed: Counter[str] = Counter()
    generated: Counter[str] = Counter()
    for item in listed["objects"]:
        (placed if item["generator"] is None else generated)[items.get(item["ref"], item["ref"])] += 1
    return placed, generated


def _measured(first: Built, opened: Opened) -> dict[str, Any]:
    base, variant_b = opened.variants[BASE], opened.variants[VARIANT_B]
    quantities = opened.call("quantities.get", {"variant": base})
    estimate_a = opened.call("estimate.get", {"variant": base})
    estimate_b = opened.call("estimate.get", {"variant": variant_b})
    compared = opened.call(
        "quantities.compare", {"variant_a": base, "variant_b": variant_b, "with_amounts": True}
    )
    second = opened.call(
        "quantities.get",
        {"variant": base, "filters": [{"key": "track", "values": [opened.design(SECOND)]}]},
    )
    placed, generated = _objects(opened)
    return {
        "counts": {
            "designs": sum(1 for item in opened.call("alignment.list")["alignments"] if item["design"]),
            "junctions": len(opened.call("junction.list")["junctions"]),
            "structures": len(opened.call("structure.list")["structures"]),
            "objects_by_item": dict(sorted(placed.items())),
            "generated_by_item": dict(sorted(generated.items())),
            "sheets": len(opened.sheet_ids),
            "unplaced_labels": first.export("drawings", ".pdf")["unplaced"],
            "ifc_products": dict(sorted(_ifc_products(first.exports / f"{NAME}.ifc").items())),
            "checks": {key: opened.checks["counts_by_severity"][key] for key in ("error", "warning", "info")},
        },
        "totals": {
            "second_track_length_m": _total(second, "track.length"),
            "cut_m3": _total(quantities, "earthworks.cut"),
            "fill_m3": _total(quantities, "earthworks.fill"),
        },
        "money": {
            "estimate_base": estimate_a["total"],
            "estimate_variant_b": estimate_b["total"],
            "comparison_delta": compared["amount_total_difference"],
        },
    }


def _write_expected(measured: dict[str, Any]) -> None:
    with open(EXPECTED, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(measured, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


@pytest.fixture(scope="module")
def measured(first: Built, opened: Opened) -> dict[str, Any]:
    return _measured(first, opened)


def test_every_count_and_total_matches_expected(request, measured):
    """Criterion 2: counts exactly, totals within 1e-6 relative, money to the cent."""
    if request.config.getoption("--update-expected"):
        _write_expected(measured)
    expected = json.loads(EXPECTED.read_bytes())
    assert measured["counts"] == expected["counts"]
    assert measured["totals"].keys() == expected["totals"].keys()
    for key, value in expected["totals"].items():
        assert math.isclose(measured["totals"][key], value, rel_tol=REL), (
            key,
            measured["totals"][key],
            value,
        )
    assert measured["money"].keys() == expected["money"].keys()
    for key, value in expected["money"].items():
        assert Decimal(measured["money"][key]).quantize(CENT) == Decimal(value).quantize(CENT), key


def test_the_reopened_project_measures_what_its_build_measured(first, opened):
    """T-302: the build's process wrote the quantities it computed; the same project, opened in this process
    and its corridors built again, gives every one of them."""
    exported = exported_totals(first.exports / "quantities.csv")
    again = {
        item["code"]: item["value"]
        for item in opened.call("quantities.get", {"variant": opened.variants[BASE]})["total"]
    }
    assert again.keys() == exported.keys()
    assert exported["earthworks.fill"] > 0.0
    for code, value in exported.items():
        assert math.isclose(again[code], value, rel_tol=REL), code
    assert not [w for source in opened.project.sources.values() for w in source.raised_on_open]


# --- criterion 1: the CLI build -----------------------------------------------------------------------------


def test_the_cli_builds_the_recipe_within_its_limit(first, second_build):
    limit = BUILD_LIMIT_S["ci" if os.environ.get("CI") else "pc"]
    print(f"CLI builds: {first.seconds:.1f} s and {second_build.seconds:.1f} s, limit {limit:g} s")
    assert first.report["seed"] == "recipe"
    assert [item["kind"] for item in first.report["exports"]] == EXPORT_KINDS
    assert_within_budget([first.seconds * 1000.0], limit * 1000.0, "scenario 1's CLI build", inclusive=True)


# --- criterion 3: the checks --------------------------------------------------------------------------------

TABLE_ROW = re.compile(r"^\| `(?P<check>[a-z_.]+)` \| (?P<count>\d+) \|", re.MULTILINE)


def _issues(opened: Opened) -> list[dict[str, Any]]:
    return opened.call("checks.issues")["issues"]


def _readme_checks(heading: str) -> dict[str, int]:
    """The checks a table of the README's "The checks" lists under `heading`, with their counts."""
    readme = (SCENARIOS / NAME / "README.md").read_bytes().decode("utf-8")
    section = readme.split("\n## The checks\n", 1)[1].split("\n## ", 1)[0]
    table = section.split(f"\n### {heading}\n", 1)[1].split("\n### ", 1)[0]
    return {match["check"]: int(match["count"]) for match in TABLE_ROW.finditer(table)}


def test_the_checks_warnings_are_the_existing_lines_conditions_the_readme_lists(opened):
    """Criterion 3: the warnings are exactly the README's list, and each is a condition of the existing line
    (`existing: true`, ADR 0021 §2, 2026-12-20); there is no info."""
    issues = _issues(opened)
    by_severity = Counter(issue["severity"] for issue in issues)
    warnings = [issue for issue in issues if issue["severity"] == "warning"]
    print(f"checks: {dict(by_severity)}; warnings by check: {dict(Counter(i['check'] for i in warnings))}")
    listed = _readme_checks("Warnings")
    assert listed, "the README lists no warning"
    assert dict(Counter(issue["check"] for issue in warnings)) == listed
    assert all(issue["args"].get("existing") for issue in warnings)
    existing = {designs[MAIN] for designs in opened.designs.values()}  # the existing design in each variant
    assert all(len(issue["objects"]) == 1 and issue["objects"][0] in existing for issue in warnings)
    assert by_severity["info"] == 0


def test_the_final_checks_have_zero_errors(opened):
    """Criterion 3 as the spec words it: the final run has no error, with the limits unchanged."""
    errors = [issue for issue in _issues(opened) if issue["severity"] == "error"]
    assert errors == []
    assert opened.checks["counts_by_severity"]["error"] == 0


# --- criterion 4: the quantities ----------------------------------------------------------------------------


def test_the_second_tracks_length_is_its_lrs_length(opened):
    second = opened.design(SECOND)
    result = opened.call(
        "quantities.get",
        {"filters": [{"key": "track", "values": [second]}], "include_records": True},
    )
    lengths = [
        record["value"]
        for record in result["records"]
        if record["code"] == "track.length" and record["entity_id"] == second
    ]
    assert len(lengths) == 1
    assert abs(lengths[0] - opened.lengths[second]) <= LENGTH_M
    assert abs(opened.lengths[second] - (EXTENT[1] - EXTENT[0])) < 1.0


def test_every_total_is_the_sum_of_its_parts(opened):
    for variant in (BASE, VARIANT_B):
        result = opened.call(
            "quantities.get",
            {"variant": opened.variants[variant], "group_by": ["track"], "include_records": True},
        )
        assert result["stale"] is False
        by_code: dict[tuple[str, str], list[float]] = defaultdict(list)
        for record in result["records"]:
            by_code[(record["code"], record["dimension"])].append(record["value"])
        grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
        for group in result["groups"]:
            for item in group["sums"]:
                grouped[(item["code"], item["dimension"])].append(item["value"])
        assert {(item["code"], item["dimension"]) for item in result["total"]} == set(by_code)
        for item in result["total"]:
            key = (item["code"], item["dimension"])
            assert math.isclose(item["value"], math.fsum(by_code[key]), rel_tol=SUM_REL, abs_tol=1e-12), key
            assert math.isclose(item["value"], math.fsum(grouped[key]), rel_tol=SUM_REL, abs_tol=1e-12), key


def test_the_estimate_is_the_sum_of_its_lines_and_prices_everything(opened):
    for variant in (BASE, VARIANT_B):
        estimate = opened.call("estimate.get", {"variant": opened.variants[variant]})
        assert estimate["stale"] is False
        lines = sum((Decimal(line["amount"]) for line in estimate["lines"]), Decimal(0))
        assert Decimal(estimate["priced_total"]).quantize(CENT) == lines.quantize(CENT)
        adjustments = sum((Decimal(item["amount"]) for item in estimate["adjustments"]), Decimal(0))
        assert Decimal(estimate["total"]).quantize(CENT) == (lines + adjustments).quantize(CENT)
        assert estimate["unpriced"] == [], estimate["unpriced"]
        assert estimate["unpriced_counts"] == []


def test_the_existing_line_and_bridge_are_existing_and_not_priced(opened):
    main = opened.design(MAIN)
    structures = {item["name"]: item for item in opened.call("structure.list")["structures"]}
    old_bridge = structures["Existing bridge"]
    assert old_bridge["status"] == "existing" and structures["New bridge"]["status"] == "new"
    result = opened.call("quantities.get", {"include_records": True})
    records = [record for record in result["records"] if record["entity_id"] in {main, old_bridge["id"]}]
    assert {record["entity_id"] for record in records} == {main, old_bridge["id"]}
    assert {record["status"] for record in records} == {"existing"}
    estimate = opened.call("estimate.get", {"group_by": ["status"]})
    assert "existing" not in {line["labels"][0] for line in estimate["lines"]}
    skipped = {item["status"]: item["count"] for item in estimate["skipped"]}
    existing = sum(1 for record in result["records"] if record["status"] == "existing")
    assert skipped == {"existing": existing}


# --- criterion 5: the variant comparison --------------------------------------------------------------------


def _lineages(opened: Opened) -> dict[str, str]:
    """Each entity id of the two variants -> its lineage."""
    compared = opened.call("variant.compare", {"a": opened.variants[BASE], "b": opened.variants[VARIANT_B]})
    found: dict[str, str] = {}
    for item in compared["objects"]:
        for key in ("a_id", "b_id"):
            if item[key] is not None:
                found[item[key]] = item["lineage"]
    return found


def _platform_and_bridge_lineages(opened: Opened) -> tuple[set[str], set[str]]:
    lineages = _lineages(opened)
    platforms: set[str] = set()
    bridges: set[str] = set()
    for variant in (VARIANT_B, BASE):
        opened.call("variant.activate", {"id": opened.variants[variant]})
        listed = opened.call("object.list")
        generators = {item["id"] for item in listed["generators"] if item["name"].startswith("Platform ")}
        platforms |= {lineages[item["id"]] for item in listed["objects"] if item["generator"] in generators}
        bridges |= {
            lineages[item["id"]]
            for item in opened.call("structure.list")["structures"]
            if item["name"] == "New bridge"
        }
    return platforms, bridges


def test_the_comparison_changes_only_the_platforms_and_the_bridge(opened):
    """Criterion 5: the comparison's changed pairs are the platforms' (moved: each old one gone, each new one
    added) and the new bridge's (one span longer), and its cost delta is the estimates' difference."""
    base, variant_b = opened.variants[BASE], opened.variants[VARIANT_B]
    compared = opened.call(
        "quantities.compare", {"variant_a": base, "variant_b": variant_b, "with_amounts": True}
    )
    assert compared["stale"] is False
    changed = {
        row["lineage"] for group in compared["groups"] for row in group["rows"] if row["difference"] != 0.0
    }
    platforms, bridges = _platform_and_bridge_lineages(opened)
    assert len(platforms) == 4 and len(bridges) == 1
    assert changed == platforms | bridges
    estimate_a = Decimal(opened.call("estimate.get", {"variant": base})["total"])
    estimate_b = Decimal(opened.call("estimate.get", {"variant": variant_b})["total"])
    delta = Decimal(compared["amount_total_difference"])
    print(f"estimates: {estimate_a} and {estimate_b}; the comparison's delta {delta}")
    assert delta.quantize(CENT) == (estimate_b - estimate_a).quantize(CENT)


# --- criterion 6: the drawings ------------------------------------------------------------------------------


def _records(opened: Opened) -> list[Any]:
    return [sheet_of_row(opened.project, sheet_id)[1] for sheet_id in opened.sheet_ids]


def test_the_set_has_the_sheets_of_contract_4(opened):
    records = _records(opened)
    kinds = [record.viewports[0].kind for record in records]
    print(f"{len(records)} sheets: {dict(Counter(kinds))}")
    assert 15 <= len(records)
    assert kinds[0] == "legend" and kinds[-1] == "schematic"
    plans = [record.viewports[0] for record in records if kinds[records.index(record)] == "plan"]
    strips = [viewport for viewport in plans if viewport.stage is None]
    staged = [viewport for viewport in plans if viewport.stage is not None]
    assert {viewport.scale_n for viewport in strips} == {1000}
    assert strips[0].target.s_from == pytest.approx(RANGE[0]) and strips[-1].target.s_to == pytest.approx(
        RANGE[1]
    )
    assert [viewport.scale_n for viewport in staged] == [5000, 5000]
    stage_ids = [item["id"] for item in opened.call("stage.list")["stages"]]
    assert [(viewport.stage.stage_id, viewport.stage.mode) for viewport in staged] == [
        (stage, "up_to") for stage in stage_ids
    ]
    profiles = [record.viewports[0] for record in records if record.viewports[0].kind == "profile"]
    assert 4 <= len(profiles) <= 6
    assert {(viewport.scale_n, viewport.vertical_n) for viewport in profiles} == {(1000, 100)}
    assert all(len(dict(viewport.options)["bands"].split(",")) == 7 for viewport in profiles)
    for before, after in zip(profiles, profiles[1:], strict=False):
        assert before.target.s_to == pytest.approx(after.target.s_from)
    assert profiles[0].target.s_from == pytest.approx(RANGE[0])
    assert profiles[-1].target.s_to == pytest.approx(RANGE[1])
    sections = [
        viewport for record in records for viewport in record.viewports if viewport.kind == SECTION_SERIES
    ]
    assert sections and {viewport.scale_n for viewport in sections} == {100}
    stations = {round(station, 3) for viewport in sections for station in viewport.target.stations}
    hundreds = {float(station) for station in range(int(RANGE[0]), int(RANGE[1]) + 1, 100)}
    bridge = next(
        item for item in opened.call("structure.list")["structures"] if item["name"] == "Existing bridge"
    )
    assert hundreds | {bridge["s_from"], bridge["s_to"]} <= stations
    details = [record.viewports[0] for record in records if record.viewports[0].kind == "detail"]
    # T-263, contract 7: the station's detail does not fit A1 at the series' 1:200, so it takes the next
    # preferred scale at which it fits.
    print(f"the station detail's scale: 1:{[viewport.scale_n for viewport in details]}")
    assert [viewport.scale_n for viewport in details] == [DETAIL_SCALE]


def test_the_station_detail_takes_the_next_preferred_scale_that_fits_with_an_info_issue(opened):
    """T-263, criterion 7: the scenario's detail series planned again on its design; the cluster is too large
    for the series' 1:200 and fits at the scale it is drawn at, and the plan says so with an info issue."""
    definition = load_drawing_set(
        (SCENARIOS / NAME / "drawing_set.yaml").read_bytes().decode("utf-8"), source="drawing_set.yaml"
    )
    project = opened.project
    variant_id = project.active_variant_id()
    view = set_view(project, variant_id, opened.design(MAIN), terrain=project.terrain_cache())
    (series,) = [item for item in definition.series if item.kind == "detail"]
    only = dataclasses.replace(definition, series=(series,))
    plan = plan_set(
        view,
        only,
        opened.design(MAIN),
        *RANGE,
        BuiltinSetDefinitions(builtin_definitions()),
        load_font_metrics(),
    )
    (sheet,) = plan.sheets
    viewport = sheet.viewports[0]
    assert viewport.scale_n == DETAIL_SCALE
    issues = [(issue.key, dict(issue.args)) for issue in plan.issues]
    assert ("drawing.detail_rescaled", {"label": "A", "wanted": 200, "scale": DETAIL_SCALE}) in issues
    assert "drawing.detail_too_large" not in {key for key, _args in issues}


def _inflate(stream: pdf_probe.Stream) -> None:
    """A stream's ASCII85 and Flate filters undone in place; a stream with any other filter is kept."""
    filters = stream.dictionary.get("Filter")
    names = [filters] if isinstance(filters, pdf_probe.Name) else list(filters or [])
    if not names or any(name.text not in ("FlateDecode", "ASCII85Decode") for name in names):
        return
    data = stream.data
    for name in names:
        if name.text == "ASCII85Decode":
            data = base64.a85decode(re.sub(rb"\s", b"", data).removeprefix(b"<~").removesuffix(b"~>"))
        else:
            data = zlib.decompressobj().decompress(data)
    stream.data = data
    del stream.dictionary["Filter"]


def _inflated(data: bytes) -> pdf_probe.PdfDocument:
    """The build's PDF read by `pdf_probe`, its Flate streams inflated first (the probe reads uncompressed
    output); the fonts' ToUnicode maps are kept to decode the texts."""

    class Inflated(pdf_probe.PdfDocument):
        def __init__(self) -> None:
            self.objects = pdf_probe._read_objects(data)
            for item in self.objects.values():
                if isinstance(item, pdf_probe.Stream):
                    _inflate(item)
            self.trailer = pdf_probe._read_trailer(data)
            self.info = {}
            self.maps: dict[str, dict[int, str]] = {}
            self.pages = tuple(self._pages())

        def _font(self, resource: str, font: dict[str, Any]) -> pdf_probe.PdfFont:
            found = super()._font(resource, font)
            mapping: dict[int, str] = {}
            if "ToUnicode" in font:
                cmap = pdf_probe._stream_data(pdf_probe._resolve(font["ToUnicode"], self.objects))
                for section in re.findall(rb"beginbfchar(.*?)endbfchar", cmap, re.S):
                    for code, target in pdf_probe.BFCHAR.findall(section):
                        mapping[int(code, 16)] = bytes.fromhex(target.decode()).decode("utf-16-be")
            self.maps[found.base_font] = mapping
            return found

    return Inflated()


def _page_texts(document: Any, page: Any) -> list[str]:
    return [
        "".join(document.maps[show.font.base_font].get(code, "?") for code in show.codes)
        for show in page.drawing().texts
    ]


def test_each_pdf_page_carries_the_title_block_with_its_sheet_number(first, opened):
    records = _records(opened)
    document = _inflated((first.exports / "drawings.pdf").read_bytes())
    assert len(document.pages) == len(records) == first.export("drawings", ".pdf")["sheets"]
    (sheet_set,) = opened.call("sheet_set.list")["sets"]
    numbers = [sheet["number"] for sheet in sheet_set["sheets"]]
    assert numbers == list(range(1, len(records) + 1))
    for page, number in zip(document.pages, numbers, strict=True):
        texts = _page_texts(document, page)
        title_block = {
            NAME,
            sheet_set["name"],
            BASE,
            f"{number}/{len(numbers)}",
        }  # the template's fields, the sheet's number of the set's count among them
        assert title_block <= set(texts), (number, sorted(title_block - set(texts)), texts[:20])


@pytest.fixture(scope="module")
def dxf(first: Built) -> Any:
    return ezdxf.readfile(first.exports / "drawings.dxf")


def _crossover_centres(opened: Opened) -> list[np.ndarray]:
    """Each crossover's centre: the middle of its connecting leg's two ends (its first and last PI)."""
    junctions = {
        item["placement"]["station"]: item
        for item in opened.call("junction.list")["junctions"]
        if item["kind"] == "crossover"
    }
    centres = []
    for station in CROSSOVERS:
        leg = opened.call("design.get", {"design_id": junctions[station]["legs"]["connecting"]})
        ends = np.array(
            [[leg["pis"][0]["e"], leg["pis"][0]["n"]], [leg["pis"][-1]["e"], leg["pis"][-1]["n"]]]
        )
        centres.append(ends)
    return centres


def _paper(viewport: Any, point: np.ndarray) -> np.ndarray:
    """A model point on the paper of a DXF viewport: DCS = R(+twist) . WCS, centred and scaled."""
    twist = math.radians(viewport.dxf.view_twist_angle)
    cos, sin = math.cos(twist), math.sin(twist)
    display = np.array([cos * point[0] - sin * point[1], sin * point[0] + cos * point[1]])
    centre = np.array((viewport.dxf.view_center_point.x, viewport.dxf.view_center_point.y))
    scale = viewport.dxf.height / viewport.dxf.view_height
    return np.array((viewport.dxf.center.x, viewport.dxf.center.y)) + (display - centre) * scale


def test_the_dxf_is_in_metres_and_measures_the_crossovers_at_scale(opened, dxf):
    assert dxf.header["$INSUNITS"] == 6
    vertices = np.array(
        [
            (x, y)
            for entity in dxf.modelspace().query("LWPOLYLINE[layer=='track.axis']")
            for x, y, *_rest in entity.get_points()
        ]
    )
    found = []
    for ends in _crossover_centres(opened):
        nearest = []
        for end in ends:
            distances = np.hypot(*(vertices - end).T)
            assert distances.min() <= MODEL_MM, end
            nearest.append(vertices[int(np.argmin(distances))])
        found.append((np.mean(ends, axis=0), np.mean(nearest, axis=0)))
    (domain_a, model_a), (domain_b, model_b) = found
    distance = float(np.hypot(*(domain_b - domain_a)))
    measured = float(np.hypot(*(model_b - model_a)))
    print(f"crossover centres {distance:.4f} m apart; {measured:.4f} m in model space")
    assert abs(measured - distance) <= MODEL_MM
    checked = 0
    for record in _records(opened):
        viewport = record.viewports[0]
        if viewport.kind != "plan":
            continue
        layout = dxf.layouts.get(record.fields["sheet.code"])
        for entity in layout.query("VIEWPORT"):
            if entity.dxf.layer != VIEWPORT_LAYER:
                continue
            paper = [_paper(entity, point) for point in (model_a, model_b)]
            x, y = entity.dxf.center.x, entity.dxf.center.y
            half = (entity.dxf.width / 2.0, entity.dxf.height / 2.0)
            if not all(abs(p[0] - x) <= half[0] and abs(p[1] - y) <= half[1] for p in paper):
                continue
            on_paper = float(np.hypot(*(paper[1] - paper[0])))
            assert abs(on_paper - measured * 1000.0 / viewport.scale_n) <= PAPER_MM, record.title
            checked += 1
    print(f"the distance measured on paper in {checked} plan viewports")
    assert checked >= 2  # the two stage plans hold both crossovers


def test_every_svg_parses(first):
    files = first.export("drawings", ".svg")["files"]
    assert len(files) == first.export("drawings", ".svg")["sheets"]
    for path in files:
        assert ET.fromstring(Path(path).read_bytes()).tag.endswith("svg")


def _coincident(opened: Opened, composed: dict[str, Any]) -> int:
    """`test_drawing_set_scenario._coincident` on this set: the unplaced section-table points that coincide
    with a placed point of the same station (a cess edge under its formation edge)."""
    project = opened.project
    view = set_view(
        project, project.active_variant_id(), opened.design(MAIN), terrain=project.terrain_cache()
    )
    track = view.section_track(opened.design(MAIN))
    from coypu_drafting.views.cross_section import sections_at

    found = 0
    for sheet in composed.values():
        placed: set[tuple[int, int]] = set()
        for item in sheet.paper_items:
            key = getattr(item, "key", None) or ""
            if key.startswith(TABLE_PREFIX) and key.endswith(":offset"):
                _prefix, mm, index, _row = key.split(":")
                placed.add((int(mm), int(index)))
        groups: dict[tuple[int, str], int] = defaultdict(int)
        for label in sheet.unplaced:
            if label.key and label.key.startswith(TABLE_PREFIX):
                _prefix, mm, code = label.key.split(":")
                groups[(int(mm), code)] += 1
        for (mm, code), count in groups.items():
            (section,) = sections_at(track, np.array([mm / 1000.0]))
            drawn = [index for (at, index) in placed if at == mm and index < len(section.code)]
            left_out = [
                index
                for index, name in enumerate(section.code)
                if name == code and index not in drawn and math.isfinite(float(section.offset[index]))
            ]
            same = sum(
                1
                for index in left_out
                if any(
                    abs(float(section.offset[index]) - float(section.offset[other])) <= COINCIDENT_M
                    and abs(float(section.height[index]) - float(section.height[other])) <= COINCIDENT_M
                    for other in drawn
                )
            )
            found += min(same, count)
    return found


@dataclass(frozen=True)
class Labels:
    placed: int
    unplaced: int
    coincident: int
    by_kind: dict[str, tuple[int, int]]

    @property
    def share(self) -> float:
        return self.unplaced / (self.placed + self.unplaced)

    @property
    def distinct(self) -> float:
        return (self.unplaced - self.coincident) / (self.placed + self.unplaced - self.coincident)


@pytest.fixture(scope="module")
def labels(first: Built, opened: Opened) -> Labels:
    """The set composed again in process (the export's cache), its labels counted as T-220 criterion 8 counts
    them, by the kind of each sheet's first viewport."""
    path = str(opened.folder / "set.pdf")
    reply = opened.call(
        "drawing.export", {"sheet_ids": opened.sheet_ids, "format": "pdf", "path": path, "time": TIME}
    )
    state = export_state(opened.project, opened.sheet_ids)
    composed = {sheet_id: state.sheets[sheet_id].cached for sheet_id in opened.sheet_ids}
    by_kind: dict[str, tuple[int, int]] = {}
    for record, sheet_id in zip(_records(opened), opened.sheet_ids, strict=True):
        kind = record.viewports[0].kind
        placed, unplaced = label_counts(composed[sheet_id])
        before = by_kind.get(kind, (0, 0))
        by_kind[kind] = (before[0] + placed, before[1] + unplaced)
    found = Labels(
        sum(placed for placed, _unplaced in by_kind.values()),
        sum(unplaced for _placed, unplaced in by_kind.values()),
        _coincident(opened, composed),
        by_kind,
    )
    assert found.unplaced == reply["unplaced"] == first.export("drawings", ".pdf")["unplaced"]
    return found


def test_the_share_of_unplaced_labels_is_reported(labels):
    """Criterion 6: the shares go in the report; each sheet kind's placed and unplaced labels with them."""
    print(
        f"labels: {labels.placed} placed, {labels.unplaced} unplaced ({labels.share:.1%}); "
        f"{labels.coincident} of them coincide with a placed point, so "
        f"{labels.unplaced - labels.coincident} distinct labels "
        f"unplaced ({labels.distinct:.1%}); placed and unplaced by sheet kind: {labels.by_kind}"
    )
    assert labels.placed > 0 and 0.0 <= labels.distinct <= labels.share


def test_the_share_of_distinct_unplaced_labels_is_under_five_percent(labels):
    """Criterion 6's bar (amended 2026-12-19: distinct labels). It holds since T-253: the point table lists
    the codes the style names, and a run of short elements has one label."""
    assert labels.distinct < UNPLACED_BAR


# --- criterion 7: IFC ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ifc(first: Built) -> Any:
    import ifcopenshell

    return ifcopenshell.open(str(first.exports / f"{NAME}.ifc"))


def test_the_ifc_passes_the_three_validation_layers(first):
    """The build validated its export with the alignments it wrote (exit 0, not 3); validated again here,
    layers 1 and 2 and the alignments' round trip."""
    report = validate(first.exports / f"{NAME}.ifc")
    assert report.findings == (), report.findings[:10]
    assert first.export("ifc")["deferred"] == []


def test_the_ifc_export_names_the_drawings_once_as_a_note_not_as_unmapped(first):
    """T-265, criterion 5: the sheets and the sheet sets are no unmapped warning; one info note says they go
    to PDF and DXF."""
    exported = first.export("ifc")
    assert not {"sheet", "sheet_set"} & {item["kind"] for item in exported["unmapped"]}, exported["unmapped"]
    unmapped = [ref for ref in exported["warning_refs"] if ref["key"] == "ifc.unmapped"]
    assert not [ref for ref in unmapped if ref["args"]["kind"] in ("sheet", "sheet_set")], unmapped
    (note,) = [ref for ref in exported["note_refs"] if ref["key"] == "ifc.drawings_skipped"]
    assert note["args"]["count"] > 0
    assert note["message"] in exported["notes"]


def _psets(product: Any) -> dict[str, dict[str, Any]]:
    import ifcopenshell.util.element

    return ifcopenshell.util.element.get_psets(product)


def test_the_ifc_holds_the_railway_the_alignments_the_bridges_and_the_schedule(ifc):
    assert len(ifc.by_type("IfcRailway")) == 1
    names = Counter(alignment.Name for alignment in ifc.by_type("IfcAlignment"))
    assert {MAIN, SECOND, SIDING} <= set(names), names
    bridges = {bridge.Name: bridge for bridge in ifc.by_type("IfcBridge")}
    assert set(bridges) == {"Existing bridge", "New bridge"}
    for name, status in (("Existing bridge", "existing"), ("New bridge", "new")):
        statuses = {str(values.get("Status")).lower() for values in _psets(bridges[name]).values()}
        assert status in statuses, (name, statuses)
    (schedule,) = ifc.by_type("IfcWorkSchedule")
    tasks = ifc.by_type("IfcTask")
    nested = [
        relation.RelatedObjects
        for relation in ifc.by_type("IfcRelNests")
        if relation.RelatingObject.is_a("IfcTask")
    ]
    assert len(nested) == 1
    assert [task.Name for task in nested[0]] == list(STAGES)
    assert len(tasks) == 3  # the summary task and one per stage
    assert schedule.PredefinedType == "PLANNED"


IFC_TIME_STAMP = re.compile(rb"(FILE_NAME\('[^']*',)'[^']*'")


def test_two_cli_builds_give_the_same_ifc_but_for_the_time_stamp(first, second_build):
    one = (first.exports / f"{NAME}.ifc").read_bytes()
    two = (second_build.exports / f"{NAME}.ifc").read_bytes()
    assert IFC_TIME_STAMP.search(one) is not None
    assert IFC_TIME_STAMP.sub(rb"\1''", one) == IFC_TIME_STAMP.sub(rb"\1''", two)
    import ifcopenshell

    ids = [
        sorted(product.GlobalId for product in ifcopenshell.open(str(path)).by_type("IfcRoot"))
        for path in (first.exports / f"{NAME}.ifc", second_build.exports / f"{NAME}.ifc")
    ]
    assert ids[0] == ids[1]


# --- criterion 8: kinematics --------------------------------------------------------------------------------


def _run_key(project: Any, summary: dict[str, Any]) -> tuple[str, str, int]:
    """A run by its trainset's vehicle and name and its direction: a trainset's id differs between builds."""
    trainset = project.trainsets[summary["trainset_id"]]
    return (trainset.spec_key, trainset.name, summary["direction"])


def _computed(opened: Opened, design: str) -> dict[tuple[str, str, int], Any]:
    runs = {}
    for summary in opened.call("run.list")["runs"]:
        if summary["origin"] == "computed" and summary["alignment_id"] == design:
            assert summary["revision"] == opened.project.revision and summary["stale"] is False
            run, _computed_set = computed_runs.computed_run(opened.project, summary["run_id"])
            runs[_run_key(opened.project, summary)] = run
    return runs


def test_both_runs_exist_and_the_second_track_stops_at_its_station(first, opened):
    assert [stop["station_m"] for stop in _recipe_stops(first.recipe)] == [SECOND_STOP]
    assert _computed(opened, opened.design(MAIN))
    runs = _computed(opened, opened.design(SECOND))
    assert runs
    for key, run in runs.items():
        stations = np.asarray(run.station_m)
        speeds = np.asarray(run.speed_ms)
        ends = (stations.min(), stations.max())
        standing = stations[
            (speeds == 0.0) & (np.abs(stations - ends[0]) > STOP_M) & (np.abs(stations - ends[1]) > STOP_M)
        ]
        assert standing.size > 0, key
        assert np.all(np.abs(standing - SECOND_STOP) <= STOP_M), (key, standing.min(), standing.max())


def _reduced(text: str) -> str:
    """Blocks 1, 2 and 0 (all before block 3) and block 11's run on the existing design."""
    head = text[: text.index("  # block 3:")]
    start = text.index("  # block 11:")
    end = text.index("  - kinematics.compute:\n      alignment_id: $second")
    return head + text[start:end] + "exports: []\n"


@pytest.fixture(scope="module")
def reduced(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("scenario_1_reduced")
    recipe = assemble_scenario(NAME, folder)
    recipe.write_bytes(_reduced(recipe.read_bytes().decode("utf-8")).encode("utf-8"))
    return recipe


def test_the_existing_designs_run_is_the_reduced_builds(opened, reduced):
    out = reduced.parent.parent / "reduced.coypub"
    run_recipe(reduced, out, clock=CLOCK)
    session = InProcessSession()
    try:
        session.open_project(str(out))
        designs, _lengths = _designs(session)
        assert set(designs) == {MAIN}
        session.call("kinematics.compute", {"alignment_id": designs[MAIN], "mode": "design"})
        alone = {}
        for summary in session.call("run.list", {})["runs"]:
            if summary["origin"] == "computed":
                run, _set = computed_runs.computed_run(session.project, summary["run_id"])
                alone[_run_key(session.project, summary)] = run
    finally:
        session.close()
    full = _computed(opened, opened.design(MAIN))
    assert alone.keys() == full.keys() and alone
    for key, run in full.items():
        other = alone[key]
        assert np.array_equal(np.asarray(run.station_m), np.asarray(other.station_m)), key
        assert np.max(np.abs(np.asarray(run.time_s) - np.asarray(other.time_s))) <= TIME_S, key


# --- criterion 9: glTF --------------------------------------------------------------------------------------


def test_the_gltf_reads_back_with_one_node_per_exported_entity(first, opened, ifc):
    path = first.exports / f"{NAME}.glb"
    reply = first.export("gltf")
    assert read_gltf(path).triangle_count >= reply["triangles"]  # the reader counts each instance
    document, _binary = split_glb(path.read_bytes())
    assert len(document["nodes"]) == reply["nodes"]
    nodes = document["nodes"]
    layer_of: dict[int, str] = {}
    for index, node in enumerate(nodes):
        if "layer" in node.get("extras", {}):
            stack = [index]
            while stack:
                at = stack.pop()
                layer_of[at] = node["extras"]["layer"]
                stack.extend(nodes[at].get("children", []))
    entities = [node["extras"] for node in nodes if node.get("extras", {}).get("global_id")]
    by_layer = Counter(
        (layer_of.get(index), node["extras"]["id"])
        for index, node in enumerate(nodes)
        if node.get("extras", {}).get("global_id")
    )
    assert all(count == 1 for count in by_layer.values()), [key for key, n in by_layer.items() if n > 1]
    ids = {entity["id"] for entity in entities}
    objects = {item["id"] for item in opened.call("object.list")["objects"]}
    structures = {item["id"] for item in opened.call("structure.list")["structures"]}
    junctions = {item["id"] for item in opened.call("junction.list")["junctions"]}
    assert objects | structures | junctions <= ids
    # every entity node names its IFC product by GlobalId, but a generator's system node: the IFC export
    # writes a generator's objects, not the generator (a finding of T-241)
    written = {item.GlobalId for item in ifc.by_type("IfcRoot")}
    missing = Counter(entity["kind"] for entity in entities if entity["global_id"] not in written)
    print(f"glTF: {len(entities)} entity nodes, {len(nodes)} nodes in all; not in the IFC: {dict(missing)}")
    assert set(missing) <= {"generator"}


# --- criterion 10: the canonical dumps ----------------------------------------------------------------------


def test_two_cli_builds_give_byte_identical_canonical_dumps(first, second_build):
    assert dump(first.out) == dump(second_build.out)


# --- criterion 11: the negative controls --------------------------------------------------------------------


def test_a_price_item_removed_gives_an_unpriced_line(opened):
    text = (SCENARIOS / NAME / "prices.yaml").read_bytes().decode("utf-8")
    item = re.search(r"  - code: IT-SHELTER\n(    .*\n)+", text)
    assert item is not None
    cursor = opened.call("history.list")["cursor"]
    imported = opened.call("pricelist.import", {"text": text.replace(item.group(0), "")})
    opened.call("pricelist.set_active", {"hash": imported["hash"]})
    try:
        unpriced = opened.call("estimate.get")["unpriced"]
    finally:
        opened.call("history.goto", {"seq": cursor})
    assert [entry["code"] for entry in unpriced] == ["item.shelter_simple.count"]
    estimate = opened.call("estimate.get")
    assert estimate["unpriced"] == [] and estimate["stale"] is False


def _pdf_issues(opened: Opened, name: str, sheet_ids: list[str] | None = None) -> tuple[list[dict], Path]:
    path = opened.folder / name
    reply = opened.call(
        "drawing.export",
        {"sheet_ids": sheet_ids or opened.sheet_ids, "format": "pdf", "path": str(path), "time": TIME},
    )
    return list(reply["issues"]), path


def _missing(issues: list[dict]) -> list[dict]:
    return [dict(issue["args"]) for issue in issues if issue["key"] == MISSING]


def test_the_title_block_filled_once_for_the_set_reaches_every_sheet_and_a_sheets_own_value_wins(opened):
    """T-263, criteria 1 and 7: the set's title block filled once (synthetic values) leaves no missing field
    and no title cut; one field emptied is one issue naming it and the set's sheets; a sheet's own value is
    the one its PDF page prints. The history is put back at the end, but the project's revision moves on, so
    this test comes after every test that compares a run's revision with the project's."""
    (sheet_set,) = opened.call("sheet_set.list")["sets"]
    count = len(sheet_set["sheets"])
    assert count == 26
    cursor = opened.call("history.list")["cursor"]
    try:
        before, _path = _pdf_issues(opened, "title_block_before.pdf")
        missing = _missing(before)
        fields = [item["field"] for item in missing]
        assert fields and len(fields) == len(set(fields))  # one issue per field of the set
        assert {(item["sheets"], item["set"]) for item in missing} == {(count, sheet_set["name"])}
        assert "sheet.code" not in fields  # the generated sheets have their codes
        values = {
            field: "2026-12-19" if field == "sheet.date" else f"T{index}"
            for index, field in enumerate(fields)
        }
        opened.call("sheet_set.set_title_block", {"sheet_set_id": sheet_set["id"], "title_block": values})
        applied = [entry for entry in opened.call("history.list")["entries"] if entry["applied"]]
        assert applied[-1]["label"] == "Fill a sheet set's title block"  # one entry: the one before is not
        assert applied[-2]["seq"] == cursor
        filled, _path = _pdf_issues(opened, "title_block_filled.pdf")
        assert _missing(filled) == []
        cut = [
            issue
            for issue in filled
            if issue["key"] in ("drawing.text_cut", "drawing.text_too_long")
            and issue["args"].get("field") == "sheet.title"
        ]
        assert cut == []
        emptied = next(field for field in fields if field != "sheet.date")
        opened.call(
            "sheet_set.set_title_block", {"sheet_set_id": sheet_set["id"], "title_block": {emptied: ""}}
        )
        one, _path = _pdf_issues(opened, "title_block_one_empty.pdf")
        assert [(item["field"], item["sheets"]) for item in _missing(one)] == [(emptied, count)]
        opened.call(
            "sheet_set.set_title_block",
            {"sheet_set_id": sheet_set["id"], "title_block": {emptied: "Set value"}},
        )
        first_id, second_id = opened.sheet_ids[:2]
        own_fields = {**sheet_of_row(opened.project, first_id)[1].fields, emptied: "Own value"}
        opened.call("sheet.set", {"sheet_id": first_id, "fields": own_fields})
        _issues, path = _pdf_issues(opened, "title_block_own.pdf", [first_id, second_id])
        document = _inflated(path.read_bytes())
        first_page, second_page = (set(_page_texts(document, page)) for page in document.pages)
        assert "Own value" in first_page and "Set value" not in first_page
        assert "Set value" in second_page and "Own value" not in second_page
    finally:
        opened.call("history.goto", {"seq": cursor})


def test_a_crossover_beyond_the_extent_stops_the_build_at_its_step(tmp_path):
    recipe = assemble_scenario(NAME, tmp_path)
    text = recipe.read_bytes().decode("utf-8")
    placed = f"        station: {CROSSOVERS[0]}\n"
    assert text.count(placed) == 1
    recipe.write_bytes(text.replace(placed, f"        station: {MOVED_CROSSOVER}\n").encode("utf-8"))
    with pytest.raises(BuildError) as raised:
        run_recipe(recipe, tmp_path / "moved.coypub", clock=CLOCK)
    assert raised.value.step is not None and raised.value.step.method == "junction.place"
    cause = raised.value.__cause__
    assert isinstance(cause, InProcessError)
    assert cause.key == "junction.outside_track", (cause.key, cause.message)
    assert not (tmp_path / "moved.coypub").exists()


def test_a_random_id_seed_gives_different_dumps(reduced, tmp_path):
    """The full recipe names an id by its index (`$turnout#2`), which a random seed refuses
    (`recipe.symbol_needs_seed`), so the control builds the reduced recipe."""
    seeded = [tmp_path / "seeded_a.coypub", tmp_path / "seeded_b.coypub"]
    for out in seeded:
        run_recipe(reduced, out, clock=CLOCK)
    randomised = tmp_path / "random.coypub"
    run_recipe(reduced, randomised, seed="random", clock=CLOCK)
    assert dump(seeded[0]) == dump(seeded[1])
    assert dump(seeded[0]) != dump(randomised)
