"""Scenario 2, a tram line from a blank project (T-242): the recipe of `fixtures/scenarios/scenario_2` built
by the CLI, timed, and every acceptance criterion checked on what it wrote.

The recipe's terrain comes from the `cuzk-dmr5g` provider. Here the provider reads the synthetic sheet
service (`fixtures/synthetic/cuzk_service.py`), started for the scenario's box for this module's lifetime and
named to every backend by the test-only hook `COYPU_TEST_SHEET_FEEDS`; this process's provider is pointed at
it too, and put back when the module ends. The CLI builds the assembled recipe twice, each in a folder of its
own, with the default seed and the same `--time`. The first build's project is opened in process, and what it
does not save (the corridors, the quantity results and the checks) is computed again at its final revision,
as the recipe's last steps computed it.

`--update-expected` writes `expected.json` from the build instead of comparing with it."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import ezdxf
import numpy as np
import pytest

from coypu_design.checks.outcomes import rules_of
from coypu_design.checks.registry import checks
from coypu_document.canonical import dump
from coypu_io_drawings.dxf import VIEWPORT_LAYER
from coypu_io_gis import cuzk_atom
from coypu_io_gis.cuzk_atom import CuzkDataset
from coypu_io_ifc.validate import validate
from coypu_io_model.gltf import read_gltf, split_glb
from coypu_kernel.crs import points_to_godot
from coypu_kernel.lrs import frames, project_xy
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, unpack_blob
from coypu_protocol.messages import Envelope
from coypu_server import app
from coypu_server.check_view import pack_by_hash
from coypu_server.drawing_context import sheet_of_row
from coypu_server.handlers import _alignment_of
from coypu_server.inproc import ORIGIN, InProcessSession
from coypu_server.paved_widths import GAP_JOIN_M
from fixtures.scenarios.assemble import (
    EXPORTS_FOLDER,
    SCENARIO_2,
    SCENARIO_2_BOX,
    SCENARIOS,
    assemble_scenario,
)
from fixtures.synthetic.cuzk_service import SheetFeeds, synthetic_sheet_service
from fixtures.synthetic.terrain import surface
from quantity_support import exported_totals
from timing_budget import assert_within_budget, measuring

pytestmark = pytest.mark.scenario

BACKEND = Path(__file__).resolve().parents[1]
NAME = "scenario_2"
EXPECTED = SCENARIOS / NAME / "expected.json"
TIME = "2026-12-21T12:00:00"
BUILD_DEADLINE_S = 1800  # the hang guard of one CLI build, unscaled
BUILD_LIMIT_S = {"pc": 180.0, "ci": 480.0}  # criterion 1: 3 min on the target PC, 8 min on a CI runner
TRACK_1, TRACK_2, BRANCH = "Track 1", "Track 2", "Branch"
STREET, LINK, SERVICE = "Cross street", "Trolleybus link", "Service road"
DESIGNS = (TRACK_1, TRACK_2, BRANCH, STREET, LINK, SERVICE)
MODES = {
    TRACK_1: "light_rail_tram",
    TRACK_2: "light_rail_tram",
    BRANCH: "light_rail_tram",
    STREET: "trolleybus",
    LINK: "trolleybus",
    SERVICE: "road_service",
}
TURNOUT, CROSSING = "tram_turnout_r50_1in5", "tram_branch_crossing"
STREET_CROSSING = "tram_street_crossing"  # T-270: where each track of the tram line crosses the cross street
STREET_RAILS_HALF_M = 0.5 * 1.435 + 0.06  # the family's half gauge and rail head (tram_street_crossing.yaml)
GAP_MM = 5.0  # the gap's half length against the straight-track formula: the tracks curve a little there
CORRIDOR_SPACING_M = 5.0
STAGES = ("Stage 1", "Stage 2")
STAGE_2 = {LINK, SERVICE}  # the designs Stage 2 builds; every other design is Stage 1's
PROVIDER_LICENCE, PROVIDER_ATTRIBUTION = "CC BY 4.0", "© ČÚZK"
GROUND_STEP_M = 10.0
GROUND_TOLERANCE_M = 0.05  # criterion 3: the error of the 2 m sheets
LEG_END_M = 1e-3  # criterion 5: the branch's start on the leg's end
REL = 1e-6  # expected.json's totals
SUM_REL = 1e-9  # ADR 0027: a total is the sum of its parts
FLOAT32_M = 1e-3  # a wire position, float32, within a few kilometres of the base point
LRS_M = 1e-6
MODEL_MM = 1e-3
PAPER_MM = 0.01
CENT = Decimal("0.01")
SECTION_SPACING_M = 50.0
SPACING_CHECK, SPACING_LIMIT_M = "track_spacing.min", 2.8
EXPORT_KINDS = ["ifc", "report", "report", "drawings", "drawings", "gltf"]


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


@pytest.fixture(scope="module")
def feeds() -> Iterator[SheetFeeds]:
    """The sheet service for the scenario's box, named by the hook for every backend this module starts, and
    this process's provider pointed at it; both put back when the module ends."""
    with pytest.MonkeyPatch.context() as patch, synthetic_sheet_service(SCENARIO_2.sheets) as served:
        patch.setitem(cuzk_atom.SERVICE_FEEDS, CuzkDataset.DMR5G, cuzk_atom.SERVICE_FEEDS[CuzkDataset.DMR5G])
        patch.setattr(cuzk_atom, "ALLOWED_SCHEMES", cuzk_atom.ALLOWED_SCHEMES)
        patch.setattr(cuzk_atom, "ALLOWED_HOSTS", cuzk_atom.ALLOWED_HOSTS)
        for key, value in served.environment().items():
            patch.setenv(key, value)
        cuzk_atom.use_test_sheet_feeds(served.url)
        yield served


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
def first(feeds: SheetFeeds, tmp_path_factory: pytest.TempPathFactory) -> Built:
    return _build_by_cli(tmp_path_factory.mktemp("scenario_2_first"))


@pytest.fixture(scope="module")
def second_build(tmp_path_factory: pytest.TempPathFactory, first: Built) -> Built:
    return _build_by_cli(tmp_path_factory.mktemp("scenario_2_second"))


# --- the built project, opened ------------------------------------------------------------------------------


@dataclass
class Opened:
    session: InProcessSession
    designs: dict[str, str]  # design name -> id
    lengths: dict[str, float]  # design id -> its LRS length
    checks: dict[str, Any]
    sheet_ids: list[str] = field(default_factory=list)

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.session.call(method, params or {})

    @property
    def project(self) -> Any:
        return self.session.project

    def alignment(self, name: str) -> Any:
        return _alignment_of(self.project, self.designs[name])

    def junction(self, family: str) -> dict[str, Any]:
        (found,) = [item for item in self.call("junction.list")["junctions"] if item["family_name"] == family]
        return found

    @property
    def leg(self) -> str:
        return self.junction(TURNOUT)["legs"]["diverging"]


def _with_blobs(opened: Opened, method: str, params: dict[str, Any]) -> tuple[dict[str, Any], dict]:
    """`method` on the opened session, with its blobs: the socket path's reply, decoded as a client does."""
    session = opened.session
    envelope = Envelope(v=PROTOCOL_VERSION, id="blobs", type="req", method=method, params=params)
    frame = session._run(app._dispatch(session._session, envelope, origin=ORIGIN))
    reply, tail = decode_frame(frame)
    assert reply.error is None, reply.error
    return dict(reply.result or {}), {ref.name: unpack_blob(tail, ref) for ref in reply.blobs}


@pytest.fixture(scope="module")
def opened(feeds: SheetFeeds, first: Built) -> Iterator[Opened]:
    session = InProcessSession()
    try:
        session.open_project(str(first.out))
        designs: dict[str, str] = {}
        lengths: dict[str, float] = {}
        for alignment in session.call("alignment.list", {})["alignments"]:
            if alignment["design"]:
                designs.setdefault(alignment["name"], alignment["alignment_id"])
                lengths[alignment["alignment_id"]] = alignment["length"]
        for name in DESIGNS:  # what the recipe's last steps computed: the corridors, then the quantities
            session.call("corridor.build", {"design_id": designs[name], "spacing_m": CORRIDOR_SPACING_M})
        session.call("quantities.compute", {})
        checks = session.call("checks.run", {})
        sets = session.call("sheet_set.list", {})["sets"]
        sheet_ids = [sheet["id"] for item in sets for sheet in item["sheets"]]
        yield Opened(session, designs, lengths, checks, sheet_ids)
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
    quantities = opened.call("quantities.get")
    estimate = opened.call("estimate.get")
    placed, generated = _objects(opened)
    return {
        "counts": {
            "designs": len(opened.lengths),
            "junctions": len(opened.call("junction.list")["junctions"]),
            "objects_by_item": dict(sorted(placed.items())),
            "generated_by_item": dict(sorted(generated.items())),
            "sheets": len(opened.sheet_ids),
            "unplaced_labels": first.export("drawings", ".pdf")["unplaced"],
            "ifc_products": dict(sorted(_ifc_products(first.exports / f"{NAME}.ifc").items())),
            "checks": {key: opened.checks["counts_by_severity"][key] for key in ("error", "warning", "info")},
        },
        "totals": {
            **{
                f"length_m.{name.lower().replace(' ', '_')}": opened.lengths[opened.designs[name]]
                for name in DESIGNS
            },
            "track_length_m": _total(quantities, "track.length"),
            "cut_m3": _total(quantities, "earthworks.cut"),
            "fill_m3": _total(quantities, "earthworks.fill"),
        },
        "money": {"estimate": estimate["total"]},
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
    again = {item["code"]: item["value"] for item in opened.call("quantities.get")["total"]}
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
    assert_within_budget([first.seconds * 1000.0], limit * 1000.0, "scenario 2's CLI build", inclusive=True)


# --- criterion 3: the terrain -------------------------------------------------------------------------------


def test_the_terrain_is_the_providers_with_its_licence_and_attribution(feeds, opened):
    """The project's one source is the provider's import, with T-133's licence and attribution; the sheets
    it read are those of the box with its margin, from the synthetic service."""
    (source,) = opened.call("source.list")["sources"]
    assert source["kind"] == "terrain" and source["name"] == "detailed terrain"
    assert (source["licence"], source["attribution"]) == (PROVIDER_LICENCE, PROVIDER_ATTRIBUTION)
    assert source["object_count"] == len(feeds.sheets)
    assert {"attribution", "licence"} <= set(source["read_only"])


def test_the_feed_url_stays_out_of_the_dumps_and_the_sources(feeds, first, second_build, opened):
    """Contract 1: the hook's URL is in no canonical dump and in no source the project lists."""
    needles = (feeds.url.encode("utf-8"), b"127.0.0.1", b"localhost")
    for built in (first, second_build):
        text = dump(built.out)
        assert not any(needle in text for needle in needles), built.out
    for source in opened.call("source.list")["sources"]:
        listed = json.dumps(opened.call("source.get", {"source_id": source["id"]}), ensure_ascii=False)
        assert not any(needle.decode() in listed for needle in needles)


def test_the_ground_profile_under_the_tram_line_is_the_surface(opened):
    """Criterion 3: the ground profile under Track 1, every 10 m, equals `terrain.surface` within 0.05 m (the
    2 m sheets' error, measured and reported)."""
    design = opened.designs[TRACK_1]
    _result, blobs = _with_blobs(
        opened, "alignment.ground_profile", {"alignment_id": design, "spacing_m": GROUND_STEP_M}
    )
    stations = np.asarray(blobs["station"], dtype=np.float64)
    assert stations[0] == 0.0 and stations[-1] == pytest.approx(opened.lengths[design])
    origin = frames(opened.alignment(TRACK_1), stations).origin
    difference = np.asarray(blobs["ground_h"]) - surface(origin[:, 0], origin[:, 1])
    worst = int(np.nanargmax(np.abs(difference)))
    print(
        f"ground profile under {TRACK_1}: {stations.size} stations, largest difference "
        f"{difference[worst]:+.4f} m at {stations[worst]:.1f} m, mean {np.mean(np.abs(difference)):.4f} m"
    )
    assert np.isfinite(difference).all()
    assert np.abs(difference).max() <= GROUND_TOLERANCE_M


# --- criterion 4: the modes ---------------------------------------------------------------------------------


def test_each_design_carries_its_mode(opened):
    modes = {name: opened.call("design.get", {"design_id": opened.designs[name]})["mode"] for name in DESIGNS}
    assert modes == MODES


@pytest.mark.parametrize("name", DESIGNS)
def test_each_designs_frame_table_and_lrs_are_the_kernels(opened, name):
    """Criterion 4: the frame table a client reads is the kernel's frames, relative to the base point in Godot
    axes, over the design's whole length; and a point of the design projects back to its station."""
    design = opened.designs[name]
    result, blobs = _with_blobs(opened, "alignment.frame_table", {"alignment_id": design, "spacing_m": 5.0})
    stations = np.asarray(blobs["station"], dtype=np.float64)
    assert result["station_start"] == 0.0
    assert result["station_end"] == pytest.approx(opened.lengths[design], abs=LRS_M)
    assert np.all(np.diff(stations) > 0.0)
    alignment = opened.alignment(name)
    origin = frames(alignment, stations).origin
    expected = points_to_godot(origin, opened.project.base_point, dtype=np.float64)
    assert np.abs(np.asarray(blobs["position"], dtype=np.float64) - expected).max() <= FLOAT32_M
    probe = np.linspace(0.0, opened.lengths[design], 23)
    back, offset = project_xy(alignment, frames(alignment, probe).origin[:, :2])
    assert np.abs(back - probe).max() <= LRS_M and np.abs(offset).max() <= LRS_M


# --- criterion 5: the street junction -----------------------------------------------------------------------


def _crossing_angle(opened: Opened) -> float:
    """The angle at the crossing's centre between Track 2 and the branch (or the leg it continues), in
    degrees: the centre is the middle of the crossing's extent on Track 2."""
    crossing = opened.junction(CROSSING)
    main = next(item for item in crossing["extent"] if item["track"] == opened.designs[TRACK_2])
    centre = 0.5 * (main["station_start"] + main["station_end"])
    track_2 = frames(opened.alignment(TRACK_2), np.array([centre]))
    point = track_2.origin[:, :2]
    best = None
    for alignment in (opened.alignment(BRANCH), _alignment_of(opened.project, opened.leg)):
        s, y = project_xy(alignment, point)
        if best is None or abs(y[0]) < abs(best[1]):
            best = (alignment, float(y[0]), float(s[0]))
    assert best is not None and abs(best[1]) <= MODEL_MM
    other = frames(best[0], np.array([best[2]]))
    t1, t2 = track_2.tangent[0, :2], other.tangent[0, :2]
    cross = abs(t1[0] * t2[1] - t1[1] * t2[0])
    return math.degrees(math.atan2(cross, abs(float(np.dot(t1, t2)))))


def test_the_turnout_and_the_crossing_solve_with_no_flag(opened):
    for family in (TURNOUT, CROSSING):
        junction = opened.junction(family)
        assert (junction["status"], junction["reason"]) == ("ok", None), junction
    turnout = opened.junction(TURNOUT)
    assert turnout["placement"]["main"] == opened.designs[TRACK_1]
    crossing = opened.junction(CROSSING)
    assert {item["track"] for item in crossing["extent"]} == {
        opened.designs[TRACK_2],
        opened.designs[BRANCH],
        opened.leg,
    }
    junction_checks = [issue for issue in _issues(opened) if issue["check"].startswith("junction.")]
    assert junction_checks == []


def _street_crossings(opened: Opened) -> list[dict[str, Any]]:
    return [
        item for item in opened.call("junction.list")["junctions"] if item["family_name"] == STREET_CROSSING
    ]


def test_each_track_crosses_the_cross_street_and_the_streets_strip_is_cut_there(opened):
    """T-270, contract 4: a street crossing on each track, with the cross street as its second track, solved
    with no flag. Each cuts the footprint of its rails along the street, `0.5 · width / tan(angle) + (gauge /
    2 + head) · sin(angle)` either side of the crossing for straight tracks. The two cuts lie 0.49 m apart, so
    the street's carriageway (`alignment.paved_widths`) has one gap over both, with no span inside it (T-272).
    """
    crossings = _street_crossings(opened)
    street = opened.designs[STREET]
    assert sorted(item["placement"]["main"] for item in crossings) == sorted(
        [opened.designs[TRACK_1], opened.designs[TRACK_2]]
    )
    widths = opened.call("alignment.paved_widths", {"alignment_id": street})
    (gap,) = widths["gaps"]
    assert sorted(gap["junction_ids"]) == sorted(item["id"] for item in crossings)
    names = {design: name for name, design in opened.designs.items()}
    cuts: list[tuple[float, float]] = []
    for item in crossings:
        assert (item["status"], item["reason"], item["placement"]["second"]) == ("ok", None, street), item
        main = item["placement"]["main"]
        (tram,) = [extent for extent in item["extent"] if extent["track"] == main]
        middle = 0.5 * (tram["station_start"] + tram["station_end"])
        on_tram = frames(opened.alignment(names[main]), np.array([middle]))
        at = float(project_xy(opened.alignment(STREET), on_tram.origin[:, :2])[0][0])
        on_street = frames(opened.alignment(STREET), np.array([at]))
        t1, t2 = on_tram.tangent[0, :2], on_street.tangent[0, :2]
        angle = math.atan2(abs(t1[0] * t2[1] - t1[1] * t2[0]), abs(float(np.dot(t1, t2))))
        width = gap["left_m"] + gap["right_m"]
        half = 0.5 * width / math.tan(angle) + STREET_RAILS_HALF_M * math.sin(angle)
        cuts.append((at - half, at + half))
        print(
            f"{names[main]} crosses the street at {at:.3f} m, {math.degrees(angle):.3f} degrees: cut "
            f"{at - half:.3f} to {at + half:.3f} m"
        )
    cuts.sort()
    print(f"the gap: {gap['station_from']:.3f} to {gap['station_to']:.3f} m, rise {gap['rise_m']}")
    assert 0.0 < cuts[1][0] - cuts[0][1] < GAP_JOIN_M
    assert gap["station_from"] == pytest.approx(cuts[0][0], abs=GAP_MM * 1e-3)
    assert gap["station_to"] == pytest.approx(cuts[1][1], abs=GAP_MM * 1e-3)
    for span in widths["spans"]:
        for gap in widths["gaps"]:
            outside = (
                span["station_to"] <= gap["station_from"] + LRS_M
                or span["station_from"] >= gap["station_to"] - LRS_M
            )
            assert outside, (span, gap)


def test_the_crossings_angle_lies_in_the_familys_range(opened):
    angle = _crossing_angle(opened)
    print(f"the crossing's angle: {angle:.3f} degrees")
    assert 15.0 <= angle <= 90.0


def test_the_branch_starts_on_the_legs_end(opened):
    leg = _alignment_of(opened.project, opened.leg)
    end = frames(leg, np.array([float(leg.horizontal.station_end)]))
    start = frames(opened.alignment(BRANCH), np.array([0.0]))
    gap = float(np.hypot(*(end.origin[0, :2] - start.origin[0, :2])))
    print(f"the branch's start lies {gap * 1000.0:.6f} mm from the leg's end")
    assert gap <= LEG_END_M
    assert abs(float(end.origin[0, 2] - start.origin[0, 2])) <= LEG_END_M
    design = opened.call("design.get", {"design_id": opened.designs[BRANCH]})
    assert design["continues"]["leg"] == opened.leg


# --- criterion 6: the checks --------------------------------------------------------------------------------

TABLE_ROW = re.compile(r"^\| `(?P<check>[a-z_.]+)` \| (?P<count>\d+) \|", re.MULTILINE)


def _issues(opened: Opened) -> list[dict[str, Any]]:
    return opened.call("checks.issues")["issues"]


def _readme_checks(heading: str) -> dict[str, int]:
    """The checks a table of the README's "The checks" lists under `heading`, with their counts."""
    readme = (SCENARIOS / NAME / "README.md").read_bytes().decode("utf-8")
    section = readme.split("\n## The checks\n", 1)[1].split("\n## ", 1)[0]
    table = section.split(f"\n### {heading}\n", 1)[1].split("\n### ", 1)[0]
    return {match["check"]: int(match["count"]) for match in TABLE_ROW.finditer(table)}


def test_the_checks_warnings_are_those_the_readme_lists(opened):
    """Criterion 6: the warnings are exactly the README's list (none), and there is no info."""
    issues = _issues(opened)
    by_severity = Counter(issue["severity"] for issue in issues)
    warnings = Counter(issue["check"] for issue in issues if issue["severity"] == "warning")
    print(f"checks: {dict(by_severity)}; warnings by check: {dict(warnings)}")
    assert dict(warnings) == _readme_checks("Warnings")
    assert by_severity["info"] == 0


def _pairs(opened: Opened, issues: list[dict[str, Any]]) -> set[frozenset[str]]:
    names = {design: name for name, design in opened.designs.items()}
    return {frozenset(names.get(item, item) for item in issue["objects"]) for issue in issues}


def test_the_check_report_counts_the_issues_and_has_every_active_rule_once(opened):
    """T-293 criterion 1: the rows' issues are the issue list's, by check and by rule; no rule is there twice;
    a value that is typical is marked, by the pack's own word."""
    report = opened.call("checks.report")
    issues = _issues(opened)
    assert report["stale"] is False and report["issue_count"] == len(issues)
    counted: Counter[tuple[str, str]] = Counter()
    for row in report["rows"]:
        counted[(row["check"], row["rule"])] += row["issues"]
    assert +counted == Counter((issue["check"], issue["rule"]) for issue in issues)
    keys = [(row["check"], row["mode"], row["rule"] or row["limit_name"]) for row in report["rows"]]
    assert len(set(keys)) == len(keys)
    packs = {pack["mode"]: pack["hash"] for pack in report["packs"]}
    assert {row["mode"] for row in report["rows"]} - {""} <= set(packs)
    compared = {name for check in checks() for name in rules_of(check)}
    compared -= {"clearance.min"}  # the limit of the outline's row, `gauges.<name>`
    # a limit of the cables has one row, of the strictest pack, whatever the number of modes (T-317)
    cabled = {name for check in checks() if check.subject == "cables" for name in rules_of(check)}
    assert Counter(
        row["limit_name"] for row in report["rows"] if row["limit_name"] in cabled
    ) == dict.fromkeys(cabled, 1)
    compared -= cabled
    for mode, digest in packs.items():
        pack = pack_by_hash(opened.session.project, digest)
        assert pack is not None
        shown = {row["rule"] for row in report["rows"] if row["mode"] == mode}
        if shown:
            assert {pack.replaced.get(name, name) for name in pack.common if name in compared} <= shown
        for row in report["rows"]:
            if row["mode"] == mode and row["rule"]:
                source = pack.source_of(row["rule"])
                assert row["typical"] is (source is not None and source.typical), row["rule"]
    results = Counter(row["result"] for row in report["rows"])
    print(f"check report: {dict(results)}, {report['issue_count']} issues")


def test_the_final_checks_have_zero_errors(opened):
    """Contract 3 as the spec words it: the final run has no error, with the limits unchanged. The crossing's
    own tracks, Track 2 with the branch and with the turnout's leg the branch continues from, are compared
    only away from the crossing (ADR 0021 §2, amended 2026-12-21; README, "Errors")."""
    issues = _issues(opened)
    errors = [issue for issue in issues if issue["severity"] == "error"]
    assert errors == []
    assert _readme_checks("Errors") == {}
    for issue in issues:
        assert issue["check"] != SPACING_CHECK or issue["limit"] == SPACING_LIMIT_M


# --- criterion 7: the quantities ----------------------------------------------------------------------------


def test_every_total_is_the_sum_of_its_parts(opened):
    result = opened.call("quantities.get", {"group_by": ["track"], "include_records": True})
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
    estimate = opened.call("estimate.get")
    assert estimate["stale"] is False
    lines = sum((Decimal(line["amount"]) for line in estimate["lines"]), Decimal(0))
    assert Decimal(estimate["priced_total"]).quantize(CENT) == lines.quantize(CENT)
    adjustments = sum((Decimal(item["amount"]) for item in estimate["adjustments"]), Decimal(0))
    assert Decimal(estimate["total"]).quantize(CENT) == (lines + adjustments).quantize(CENT)
    assert estimate["unpriced"] == [], estimate["unpriced"]
    assert estimate["unpriced_counts"] == []


def test_the_quantities_split_by_stage_add_up_to_the_whole(opened):
    """Criterion 7: each stage's sums add up to the totals, and each design's records are its stage's."""
    stages = {item["name"]: item["id"] for item in opened.call("stage.list")["stages"]}
    assert set(stages) == set(STAGES)
    result = opened.call("quantities.get", {"group_by": ["stage"], "include_records": True})
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for group in result["groups"]:
        for item in group["sums"]:
            grouped[(item["code"], item["dimension"])].append(item["value"])
    for item in result["total"]:
        key = (item["code"], item["dimension"])
        assert math.isclose(item["value"], math.fsum(grouped[key]), rel_tol=SUM_REL, abs_tol=1e-12), key
    for name in DESIGNS:
        expected = stages["Stage 2" if name in STAGE_2 else "Stage 1"]
        records = [record for record in result["records"] if record["entity_id"] == opened.designs[name]]
        assert records and {record["stage_id"] for record in records} == {expected}, name
    # T-265: a generator's stage reaches the objects it generates, so each one's records are in its
    # generator's stage and none is unassigned (README, "The blocks")
    objects = opened.call("object.list")["objects"]
    generators = {item["generator"] for item in objects if item["generator"] is not None}
    stage_of = {gid: opened.call("entity.get", {"id": gid})["stage_id"] for gid in generators}
    assert generators and set(stage_of.values()) <= set(stages.values())
    unassigned = {record["entity_id"] for record in result["records"] if record["stage_id"] is None}
    for item in objects:
        if item["generator"] is None:
            continue
        records = [record for record in result["records"] if record["entity_id"] == item["id"]]
        assert {record["stage_id"] for record in records} <= {stage_of[item["generator"]]}, item["id"]
        assert item["id"] not in unassigned
    names = {value: key for key, value in stages.items()}
    split = [(names.get(group["labels"][0]), len(group["sums"])) for group in result["groups"]]
    print(f"stage groups: {split}")


# --- criterion 8: IFC ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ifc(first: Built) -> Any:
    import ifcopenshell

    return ifcopenshell.open(str(first.exports / f"{NAME}.ifc"))


def test_the_ifc_passes_the_three_validation_layers(first):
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


def _parts(facility: Any) -> list[Any]:
    return [
        part
        for relation in facility.IsDecomposedBy
        for part in relation.RelatedObjects
        if part.is_a("IfcFacilityPart")
    ]


def test_the_ifc_holds_the_railway_the_road_the_alignments_and_the_schedule(ifc, opened):
    (railway,) = ifc.by_type("IfcRailway")
    (road,) = ifc.by_type("IfcRoad")
    rail_parts = Counter((part.Name, part.PredefinedType) for part in _parts(railway))
    leg_name = next(name for name, design in opened.designs.items() if design == opened.leg)
    for name in (TRACK_1, TRACK_2, BRANCH, leg_name):
        assert rail_parts[(name, "TRACK")] == 1, (name, rail_parts)
    # a part per junction: the turnout, the branch crossing and the two street crossings (T-270)
    assert sum(count for (_name, kind), count in rail_parts.items() if kind == "TURNOUTTRACK") == 4
    carriageways = [part.Name for part in _parts(road) if part.PredefinedType == "CARRIAGEWAY"]
    assert sorted(carriageways) == sorted([STREET, LINK, SERVICE])
    names = {alignment.Name for alignment in ifc.by_type("IfcAlignment")}
    assert set(DESIGNS) <= names, names
    (schedule,) = ifc.by_type("IfcWorkSchedule")
    nested = [
        relation.RelatedObjects
        for relation in ifc.by_type("IfcRelNests")
        if relation.RelatingObject.is_a("IfcTask")
    ]
    assert len(nested) == 1 and [task.Name for task in nested[0]] == list(STAGES)
    assert schedule.PredefinedType == "PLANNED"


IFC_TIME_STAMP = re.compile(rb"(FILE_NAME\('[^']*',)'[^']*'")


def test_two_cli_builds_give_the_same_ifc_and_global_ids(first, second_build):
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


# --- criterion 9: the drawings ------------------------------------------------------------------------------


def _records(opened: Opened) -> list[Any]:
    return [sheet_of_row(opened.project, sheet_id)[1] for sheet_id in opened.sheet_ids]


def test_the_sets_have_the_sheets_of_contract_2(opened):
    """A plan at 1:500 over the tram line, one profile per design at 1:500/1:50, cross-sections every 50 m at
    1:100, a junction detail at 1:200 and a schematic."""
    sets = {item["name"]: item for item in opened.call("sheet_set.list")["sets"]}
    by_set: dict[str, list[Any]] = {
        name: [sheet_of_row(opened.project, sheet["id"])[1] for sheet in item["sheets"]]
        for name, item in sets.items()
    }
    main = by_set.pop("Scenario 2 drawings")
    kinds = [record.viewports[0].kind for record in main]
    print(f"{len(opened.sheet_ids)} sheets; the tram line's set: {dict(Counter(kinds))}")
    assert kinds[0] == "legend" and kinds[-1] == "schematic"
    viewports = [record.viewports[0] for record in main]
    plans = [viewport for viewport in viewports if viewport.kind == "plan"]
    assert plans and {viewport.scale_n for viewport in plans} == {500}
    assert plans[0].target.s_from == pytest.approx(0.0)
    assert plans[-1].target.s_to == pytest.approx(opened.lengths[opened.designs[TRACK_1]])
    profiles = {TRACK_1: [viewport for viewport in viewports if viewport.kind == "profile"]}
    assert set(by_set) == {f"Profile of {name}" for name in DESIGNS if name != TRACK_1}
    for name, records in by_set.items():
        profiles[name.removeprefix("Profile of ")] = [record.viewports[0] for record in records]
    for name, series in profiles.items():
        assert series and {viewport.kind for viewport in series} == {"profile"}, name
        assert {(viewport.scale_n, viewport.vertical_n) for viewport in series} == {(500, 50)}, name
        assert series[0].target.s_from == pytest.approx(0.0)
        assert series[-1].target.s_to == pytest.approx(opened.lengths[opened.designs[name]], abs=1e-6)
    sections = [
        viewport for record in main for viewport in record.viewports if viewport.kind == "cross_section"
    ]
    assert sections and {viewport.scale_n for viewport in sections} == {100}
    stations = {round(station, 3) for viewport in sections for station in viewport.target.stations}
    length = opened.lengths[opened.designs[TRACK_1]]
    assert {float(s) for s in np.arange(0.0, length, SECTION_SPACING_M)} <= stations
    details = [viewport for viewport in viewports if viewport.kind == "detail"]
    assert [viewport.scale_n for viewport in details] == [200]


@pytest.fixture(scope="module")
def dxf(first: Built) -> Any:
    return ezdxf.readfile(first.exports / "drawings.dxf")


def _paper(viewport: Any, point: np.ndarray) -> np.ndarray:
    """A model point on the paper of a DXF viewport: DCS = R(+twist) . WCS, centred and scaled."""
    twist = math.radians(viewport.dxf.view_twist_angle)
    cos, sin = math.cos(twist), math.sin(twist)
    display = np.array([cos * point[0] - sin * point[1], sin * point[0] + cos * point[1]])
    centre = np.array((viewport.dxf.view_center_point.x, viewport.dxf.view_center_point.y))
    scale = viewport.dxf.height / viewport.dxf.view_height
    return np.array((viewport.dxf.center.x, viewport.dxf.center.y)) + (display - centre) * scale


def test_the_dxf_measures_the_junction_detail_at_scale(opened, dxf):
    """T-241's true-scale check on the junction detail: the turnout leg's two ends, found on the track axes
    in model space within 1 mm, lie on the detail's paper at their distance times 1:200 within 0.01 mm."""
    assert dxf.header["$INSUNITS"] == 6
    vertices = np.array(
        [
            (x, y)
            for entity in dxf.modelspace().query("LWPOLYLINE[layer=='track.axis']")
            for x, y, *_rest in entity.get_points()
        ]
    )
    leg = opened.call("design.get", {"design_id": opened.leg})
    ends = np.array([[leg["pis"][0]["e"], leg["pis"][0]["n"]], [leg["pis"][-1]["e"], leg["pis"][-1]["n"]]])
    found = []
    for end in ends:
        distances = np.hypot(*(vertices - end).T)
        assert distances.min() <= MODEL_MM, end
        found.append(vertices[int(np.argmin(distances))])
    distance = float(np.hypot(*(ends[1] - ends[0])))
    measured = float(np.hypot(*(found[1] - found[0])))
    assert abs(measured - distance) <= MODEL_MM
    (detail,) = [record for record in _records(opened) if record.viewports[0].kind == "detail"]
    layout = dxf.layouts.get(detail.fields["sheet.code"])
    checked = 0
    for entity in layout.query("VIEWPORT"):
        if entity.dxf.layer != VIEWPORT_LAYER:
            continue
        paper = [_paper(entity, point) for point in found]
        on_paper = float(np.hypot(*(paper[1] - paper[0])))
        print(f"the leg's ends {measured:.4f} m apart; {on_paper:.4f} mm on the detail's paper")
        assert abs(on_paper - measured * 1000.0 / detail.viewports[0].scale_n) <= PAPER_MM
        checked += 1
    assert checked == 1


# --- the glTF -----------------------------------------------------------------------------------------------


def test_the_gltf_reads_back(first):
    path = first.exports / f"{NAME}.glb"
    reply = first.export("gltf")
    assert read_gltf(path).triangle_count >= reply["triangles"] > 0
    document, _binary = split_glb(path.read_bytes())
    assert len(document["nodes"]) == reply["nodes"]


# --- criterion 10: the canonical dumps ----------------------------------------------------------------------


def test_two_cli_builds_give_byte_identical_canonical_dumps(first, second_build):
    assert dump(first.out) == dump(second_build.out)


def test_the_box_is_the_scenarios(feeds):
    """The service publishes the sheets of the box with its 200 m margin (README, "The box")."""
    e0, n0, e1, n1 = SCENARIO_2.sheets
    assert (e0, n0, e1, n1) == (
        SCENARIO_2_BOX[0] - 200.0,
        SCENARIO_2_BOX[1] - 200.0,
        SCENARIO_2_BOX[2] + 200.0,
        SCENARIO_2_BOX[3] + 200.0,
    )
    for left, bottom, right, top in feeds.sheets.values():
        assert left < e1 and right > e0 and bottom < n1 and top > n0
