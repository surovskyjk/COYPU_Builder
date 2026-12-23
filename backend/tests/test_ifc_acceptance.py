"""T-227 acceptance 1, 3 and 5: the IFC export of a project of scenario 1's size (`ifc_fixture`).

- The export has no finding in any layer, layer 3 with the alignments it wrote as the expected ones, with the
  terrain off and on. Nothing is unmapped, and the products per class equal `EXPECTED`, a table written
  from the fixture's definition; the products of the tracks' pieces, the junctions' rails and the terrain
  tiles are counted in the snapshot the export read (the pieces are the corridor's, which the definition
  fixes only through the terrain).
- The export's own validation (`ifc.validate` on the file `ifc.export` wrote) has the exported alignments
  as its expected ones (F197).
- Cross-check (marked `slow`): the export imported as IFC context in the same CRS gives one context object
  per element product with a body, and each one's mesh lies within 1e-6 m of the backend's mesh.
  `test_ifc_linear_placement.py` guards the linear placements' frame in the default run.
- Budgets (marked `slow`, run under the machine lock): the export as a job within 60 s, the validation
  within 120 s, the peak memory within 2 GB.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
import tracemalloc
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

import ifc_fixture
from coypu_io_ifc import stages
from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.validate import ALIGNMENT_LAYER, validate
from coypu_server import ifc_views
from quantity_support import CATENARY_S_FROM, CATENARY_S_TO, CATENARY_SPACING_M, CRS
from test_ifc_export_job import TIME, FixedView
from timing_budget import assert_median_within_budget, measuring, timing_scale

ifcopenshell = pytest.importorskip("ifcopenshell")

# --- the expected products, from the fixture's definition ----------------------------------------------

LARGEST_SPAN_M = 60.0
"""The example heavy-rail pack's `catenary.max_span_m`: on the fixture's straight and wide curves, each rule's
1 000 m are spanned by the fewest spans of at most this length."""
RULE_SPANS = math.ceil((ifc_fixture.CATENARY_MAIN[1] - ifc_fixture.CATENARY_MAIN[0]) / LARGEST_SPAN_M)
RULE_MASTS = 2 * (RULE_SPANS + 1)
"""Two catenary rules (the design and the parallel track), each a mast at both ends of every span."""
RULE_WIRES = 2 * RULE_SPANS
ARRAY_MASTS = round((CATENARY_S_TO - CATENARY_S_FROM) / CATENARY_SPACING_M) + 1
"""The catenary array of `quantity_support.build_kralupy`: a mast every 50 m from 3 900 m to 6 200 m."""
TRACK_OBJECTS = ifc_fixture.PLACED_OBJECTS - ifc_fixture.PLACED_OBJECTS // ifc_fixture.WORLD_SHARE
WORLD_OBJECTS = ifc_fixture.PLACED_OBJECTS // ifc_fixture.WORLD_SHARE
LEVEL_OBJECTS = (TRACK_OBJECTS + 1) // 2
"""The track objects alternate the level item (a mast) and the plane item (an edge block), from the
level one."""
PLANE_OBJECTS = TRACK_OBJECTS // 2
BRIDGE_PIERS = math.ceil((ifc_fixture.BRIDGE[2] - ifc_fixture.BRIDGE[1]) / 30.0) - 1
"""`bridge_beam_spans_max30` over 120 m: four equal spans of at most 30 m, so three piers, each on its own
foundation."""
TUNNEL_LINING = 3
"""`tunnel_single_track`: a portal at each end and the lining between them."""
PORTAL_WALLS = 6
"""`tunnel_single_track`'s portals (T-257): a headwall and two wing walls at each end."""
ALIGNMENTS = 5
"""The design, the parallel track, the service road and the diverging leg of each of the two turnouts."""
OVERRIDDEN = 1
"""One override per item (`ifc_fixture.OVERRIDES`)."""

EXPECTED: dict[tuple[str, str | None], int] = {
    ("IfcSite", None): 1,
    ("IfcRailway", None): 1,
    ("IfcRoad", None): 1,
    ("IfcRoadPart", "CARRIAGEWAY"): 1,
    ("IfcRoadPart", "ROADSIDE"): 1,
    ("IfcRailwayPart", "TRACK"): 4,
    ("IfcRailwayPart", "LINESIDE"): 2,
    ("IfcRailwayPart", "TURNOUTTRACK"): 2,
    ("IfcRailwayPart", "USERDEFINED"): 2,
    ("IfcAlignment", None): ALIGNMENTS,
    ("IfcAlignmentHorizontal", None): ALIGNMENTS,
    ("IfcAlignmentVertical", None): ALIGNMENTS,
    ("IfcReferent", "STATION"): ALIGNMENTS,
    ("IfcBridge", None): 1,
    ("IfcBridgePart", "DECK"): 1,
    ("IfcBridgePart", "PIER"): 1,
    ("IfcBridgePart", "ABUTMENT"): 1,
    ("IfcBridgePart", "FOUNDATION"): 1,
    ("IfcColumn", "PIERSTEM"): BRIDGE_PIERS,
    ("IfcWall", None): 2,
    ("IfcFooting", None): BRIDGE_PIERS,
    ("IfcBuiltElement", None): TUNNEL_LINING,
    ("IfcPipeSegment", "CULVERT"): 1,
    ("IfcWall", "RETAININGWALL"): 1,
    ("IfcWall", "USERDEFINED"): PORTAL_WALLS,
    ("IfcSlab", None): 1 + 1 + 1 + PLANE_OBJECTS - OVERRIDDEN,
    ("IfcElementAssembly", "MAST"): RULE_MASTS,
    ("IfcFooting", "PAD_FOOTING"): RULE_MASTS,
    ("IfcMember", "MEMBER"): RULE_MASTS,
    ("IfcDiscreteAccessory", "INSULATOR"): 2 * RULE_MASTS,
    ("IfcColumn", "COLUMN"): RULE_MASTS + ARRAY_MASTS + LEVEL_OBJECTS - OVERRIDDEN,
    ("IfcColumn", "STANDCOLUMN"): OVERRIDDEN,
    ("IfcCableSegment", "CONTACTWIRESEGMENT"): RULE_WIRES,
    ("IfcCableCarrierSegment", "CATENARYWIRE"): RULE_WIRES,
    ("IfcElementAssembly", "TURNOUTPANEL"): 2,
    ("IfcBuildingElementProxy", None): 2,
    ("IfcBuildingElementProxy", "ELEMENT"): OVERRIDDEN,
    ("IfcFurnishingElement", None): WORLD_OBJECTS - OVERRIDDEN,
    ("IfcKerb", "USERDEFINED"): OVERRIDDEN,
}
"""The products by class and predefined type that the definition fixes, the alignment segments aside (layer 3
compares them one by one with the alignments written):

- the site, the railway with each track's part (the design, the parallel track, the two turnout legs),
  the lineside parts of the two tracks that hold placed objects, a junction part per turnout, the tunnel's
  part and the platform's part; the service road with its carriageway and its roadside;
- an alignment with its horizontal and vertical layouts and its station referent per alignment;
- the bridge with its four parts: the deck slab, a pier stem and a foundation per pier, two abutment
  walls; the tunnel's lining pieces and its portal walls; the culvert; the retaining wall;
- the slabs: the bridge deck, the crossing deck, the platform section and the edge blocks;
- the catenary rules' mast assemblies, each a column, a pad footing, a cantilever member and two insulators,
  and a contact wire and a messenger wire per span; the array's masts and the placed masts as columns;
- a turnout panel per junction; the crossing's two barrier arms; the bollards;
- one override each: a mast as a stand column, a bollard as a proxy element, an edge block as a kerb."""


def expected_products(exported: ifc_fixture.Exported) -> Counter[tuple[str, str | None]]:
    expected: Counter[tuple[str, str | None]] = Counter(EXPECTED)
    expected.update(exported.pieces)
    return expected


def products_of(path: Path) -> Counter[tuple[str, str | None]]:
    file = ifcopenshell.open(str(path))
    return Counter(
        (product.is_a(), getattr(product, "PredefinedType", None))
        for product in file.by_type("IfcProduct")
        if not product.is_a("IfcAlignmentSegment")
    )


def findings_of(path: Path, expected: dict) -> list[tuple[int, str, str]]:
    """Every finding of the three layers, the third with `expected` as the alignments written."""
    report = validate(path, expected=expected)
    return [(item.layer, item.key, item.message) for item in report.findings]


@pytest.fixture(scope="module")
def plain(tmp_path_factory) -> ifc_fixture.Exported:
    return ifc_fixture.cached_export(tmp_path_factory)


@pytest.fixture(scope="module")
def with_terrain(tmp_path_factory) -> ifc_fixture.Exported:
    return ifc_fixture.cached_export(tmp_path_factory, terrain=True)


def test_the_export_maps_every_kind_and_defers_nothing(plain):
    assert plain.reply["unmapped"] == []
    assert plain.reply["deferred"] == []
    assert len(plain.alignments) == ALIGNMENTS


def test_the_export_has_no_finding_in_any_layer(plain):
    found = findings_of(plain.path, plain.alignments)
    assert not found, found[:10]


def test_the_products_per_class_equal_the_table(plain):
    expected = expected_products(plain)
    found = products_of(plain.path)
    assert found == expected, {
        key: (found.get(key, 0), expected.get(key, 0))
        for key in set(found) | set(expected)
        if found.get(key, 0) != expected.get(key, 0)
    }


def test_with_the_terrain_the_export_has_no_finding_and_adds_only_the_tiles(plain, with_terrain):
    assert with_terrain.reply["unmapped"] == [] and with_terrain.reply["deferred"] == []
    found = findings_of(with_terrain.path, with_terrain.alignments)
    assert not found, found[:10]
    products = products_of(with_terrain.path)
    assert products == expected_products(with_terrain)
    tiles = with_terrain.pieces[("IfcGeographicElement", "TERRAIN")] - plain.pieces.get(
        ("IfcGeographicElement", "TERRAIN"), 0
    )
    assert tiles > 0
    difference = products.copy()
    difference.subtract(products_of(plain.path))
    assert {key: count for key, count in difference.items() if count} == {
        ("IfcGeographicElement", "TERRAIN"): tiles
    }


def test_the_exports_own_validation_has_the_alignments_it_wrote(plain):
    """F197: `ifc.validate` of the file `ifc.export` wrote gives layer 3 the exported alignments."""
    remembered = ifc_views.expected_alignments(plain.path)
    assert remembered is not None
    assert sorted(remembered) == sorted(plain.alignments)


def test_a_validation_of_a_file_changed_since_its_export_has_no_expected_alignments(tmp_path):
    """F197: the remembered alignments hold for the file as the export wrote it, and for nothing else."""
    written = tmp_path / "written.ifc"
    written.write_bytes(b"ISO-10303-21;\n")
    alignments = {"0000000000000000000001": object()}
    ifc_views.remember_export(written, alignments)
    assert ifc_views.expected_alignments(written) == alignments
    assert ifc_views.expected_alignments(tmp_path / "other.ifc") is None
    written.write_bytes(b"ISO-10303-21;\nchanged\n")
    assert ifc_views.expected_alignments(written) is None


def test_a_bcf_component_of_an_object_names_its_product_in_the_export(plain):
    """F180: `review_bcf.component_global_id` gives an object the GlobalId of the product the export wrote for
    it, a track object and a world-anchored one alike."""
    file = ifcopenshell.open(str(plain.path))
    products = {item.GlobalId for item in file.by_type("IfcProduct")}
    assert len(plain.bcf_ids) == ifc_fixture.PLACED_OBJECTS
    missing = {object_id: gid for object_id, gid in plain.bcf_ids.items() if gid not in products}
    assert not missing, list(missing.items())[:5]
    assert all(ifc_views.global_id(object_id) not in products for object_id in plain.bcf_ids)


def test_the_acceptance_check_runs_layer_3_with_the_expected_alignments(plain, tmp_path):
    """The negative control of `findings_of`: an expected alignment the file lacks is a layer-3 finding."""
    clean = tmp_path / "clean.ifc"
    export(FixedView(), clean, ExportOptions(time=TIME))
    assert findings_of(clean, {}) == []
    alignment = next(iter(plain.alignments.values()))
    found = findings_of(clean, {"0000000000000000000001": alignment})
    assert [(layer, key) for layer, key, _message in found] == [(ALIGNMENT_LAYER, "ifc.alignment_roundtrip")]


# --- acceptance 5: the export read back as IFC context ---------------------------------------------

MESH_TOLERANCE_M = 1e-6


def _largest_gap(a: np.ndarray, b: np.ndarray) -> float:
    """The larger of the two directed distances between the vertex sets `a` and `b` (n, 3)."""
    from scipy.spatial import cKDTree

    return max(float(cKDTree(b).query(a)[0].max()), float(cKDTree(a).query(b)[0].max()))


@pytest.mark.slow
def test_the_export_read_as_ifc_context_gives_each_product_and_its_backend_mesh(plain, monkeypatch):
    """The parse runs in a child process, as in the app, with the deadline of the file's size (T-251
    contract 4, F248). A linear placement's directions are read in the world frame, as ifcopenshell
    evaluates them (T-251 contract 1). The failure message is the per-class table of the products over the
    tolerance and the five largest gaps; a pass prints the largest gap per class."""
    from coypu_io_gis.models import register_model_readers
    from coypu_io_gis.sources import registry
    from coypu_io_gis.sources.runner import run_import
    from coypu_kernel.crs import ProjectCRS
    from coypu_model.sources import ImportSettings, SourceKind

    monkeypatch.setattr(registry, "_READERS", {})
    register_model_readers()
    outcome = run_import(plain.path, SourceKind.MODELS, ImportSettings(), ProjectCRS(CRS), {})
    products = {record.key: outcome.payloads[record.id] for record in outcome.dataset.objects}
    file = ifcopenshell.open(str(plain.path))
    elements = [item for item in file.by_type("IfcElement") if not item.is_a("IfcFeatureElement")]
    bodied = {item.GlobalId for item in elements if item.Representation is not None}
    assert set(products) == bodied
    assert len(products) == len(bodied)
    left = Counter(item.is_a() for item in elements if item.Representation is None)
    assert set(left) <= {"IfcElementAssembly", "IfcGeographicElement"}, left
    compared = 0
    over = []
    widest: dict[str, float] = {}
    for gid, product in products.items():
        mesh = plain.meshes.get(gid)
        if mesh is None:
            continue
        gap = _largest_gap(np.asarray(product.vertices, dtype=np.float64), mesh)
        compared += 1
        widest[product.ifc_class] = max(widest.get(product.ifc_class, 0.0), gap)
        if gap > MESH_TOLERANCE_M:
            over.append((gid, product.ifc_class, gap))
    by_class = Counter(ifc_class for _gid, ifc_class, _gap in over)
    largest: dict[str, float] = {}
    for _gid, ifc_class, gap in over:
        largest[ifc_class] = max(largest.get(ifc_class, 0.0), gap)
    table = {ifc_class: (count, round(largest[ifc_class], 3)) for ifc_class, count in by_class.most_common()}
    assert not over, (
        f"over {MESH_TOLERANCE_M} m by class (count, largest gap m): {table}",
        sorted(over, key=lambda item: -item[2])[:5],
    )
    unmatched = Counter(products[gid].ifc_class for gid in set(products) - set(plain.meshes))
    print(f"\ncompared {compared} of {len(products)} context products; no backend mesh: {dict(unmatched)}")
    print(f"largest gap per class (m): { {name: f'{gap:.3e}' for name, gap in sorted(widest.items())} }")
    assert set(unmatched) <= {"IfcTrackElement"}, unmatched
    assert compared >= len(products) - sum(unmatched.values())


# --- acceptance 3: the budgets ------------------------------------------------------------------------------

EXPORT_BUDGET_MS = 60_000.0
VALIDATE_BUDGET_MS = 120_000.0
MEMORY_BUDGET_BYTES = 2 * 1024**3
SAMPLES = 3
VALIDATE_SCRIPT = (
    "import json, sys, time\n"
    "from pathlib import Path\n"
    "from coypu_io_ifc.stages import memory_bytes\n"
    "from coypu_io_ifc.validate import validate\n"
    "idle = memory_bytes()[1] or 0\n"
    "started = time.perf_counter()\n"
    "report = validate(Path(sys.argv[1]))\n"
    "spent = time.perf_counter() - started\n"
    "found = len(report.findings)\n"
    "print(json.dumps({'seconds': spent, 'peak': memory_bytes()[1], 'idle': idle, 'findings': found}))\n"
)
HANG_GUARD_S = 900.0


@pytest.mark.slow
def test_the_export_and_its_validation_are_within_their_budgets(tmp_path_factory):
    project = ifc_fixture.cached(tmp_path_factory)
    out_dir = tmp_path_factory.mktemp("acceptance_budget")
    session = ifc_fixture.open_copy(project, out_dir / "session")
    export_ms: list[float] = []
    memory: list[float] = []
    previous = os.environ.get(stages.STAGE_LOG_VARIABLE)
    out = out_dir / "budget.ifc"
    try:
        for sample in range(SAMPLES + 1):
            traced = sample == 0
            log = out_dir / f"stages_{sample}.json"
            os.environ[stages.STAGE_LOG_VARIABLE] = str(log)
            if traced:
                tracemalloc.start()
            try:
                with measuring():
                    started = time.perf_counter()
                    session.call(
                        "ifc.export",
                        {"path": str(out), "overwrite": True, "options": {"time": ifc_fixture.TIME}},
                    )
                    elapsed = time.perf_counter() - started
                parent_peak = tracemalloc.get_traced_memory()[1] if traced else 0
            finally:
                if traced:
                    tracemalloc.stop()
            table = json.loads(log.read_bytes())
            child = table["peak_bytes"] - table["idle_bytes"]
            mib = (child / 2**20, parent_peak / 2**20)
            print(f"\nexport {sample}: {elapsed:.1f} s, child {mib[0]:.0f} MiB, parent {mib[1]:.0f} MiB")
            memory.append(parent_peak + child)
            if not traced:
                export_ms.append(elapsed * 1000.0)
    finally:
        session.close()
        if previous is None:
            os.environ.pop(stages.STAGE_LOG_VARIABLE, None)
        else:
            os.environ[stages.STAGE_LOG_VARIABLE] = previous
    validate_ms: list[float] = []
    for sample in range(SAMPLES):
        run = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", VALIDATE_SCRIPT, str(out)],
            capture_output=True,
            text=True,
            timeout=HANG_GUARD_S,
            check=False,
        )
        assert run.returncode == 0, run.stderr[-2000:]
        measured = json.loads(run.stdout.strip().splitlines()[-1])
        assert measured["findings"] == 0
        print(
            f"validate sample {sample}: {measured['seconds']:.1f} s, peak {measured['peak'] / 2**20:.0f} MiB"
        )
        validate_ms.append(measured["seconds"] * 1000.0)
        memory.append(float(measured["peak"]))
    print(f"scale {timing_scale()}, peak memory {max(memory) / 2**20:.0f} MiB")
    assert max(memory) <= MEMORY_BUDGET_BYTES, [round(value / 2**20) for value in memory]
    assert_median_within_budget(export_ms, EXPORT_BUDGET_MS, "the acceptance fixture's IFC export as a job")
    assert_median_within_budget(validate_ms, VALIDATE_BUDGET_MS, "the acceptance fixture's IFC validation")
