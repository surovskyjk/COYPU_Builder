"""T-224 B, contract 6 and acceptance 6 and 9: the structures and systems of the IFC export, and the budget of
the whole export.

The Kralupy model of `ifc_b_support` is exported through `ifc.export`, so the structures stand on the terrain:
a bridge with three piers, a tunnel, a culvert, a wall, the catenary array, the catenary and the platform laid
out by rule. Validation layers 1 and 2 find nothing in the file. The budget (acceptance 9) is a timing test,
marked `slow`, run under the machine lock.
"""

from __future__ import annotations

import json
import os
import statistics
import time
import tracemalloc
import uuid

import pytest

from coypu_io_ifc import stages
from coypu_io_ifc.elements_structures import (
    bridge_element_path,
    bridge_part_path,
    lining_path,
    tunnel_element_path,
)
from coypu_io_ifc.guid import global_id, global_id_for_path
from coypu_io_ifc.validate import SCHEMA_LAYER, STRUCTURAL_LAYER, validate
from coypu_server import handlers
from coypu_server.structure_scene import structures_of
from coypu_server.structure_views import layout_of, placed_one
from ifc_b_support import build, export_file
from timing_budget import assert_median_within_budget, measuring, timing_scale

ifcopenshell = pytest.importorskip("ifcopenshell")
element_util = pytest.importorskip("ifcopenshell.util.element")


@pytest.fixture(scope="module")
def kralupy(tmp_path_factory):
    built = build(tmp_path_factory.mktemp("structures_model"), seeded=20)
    try:
        out = tmp_path_factory.mktemp("structures_export") / "kralupy_structures.ifc"
        reply = export_file(built, out)
        assert reply["deferred"] == [] and reply["unmapped"] == []
        yield built, out, ifcopenshell.open(str(out))
    finally:
        built.close()


def _namespace(built) -> str:
    return str(uuid.UUID(built.project.project_id))


def _track_part(built, file):
    return file.by_guid(
        global_id_for_path(_namespace(built), f"part/track/{uuid.UUID(built.model.design_id)}")
    )


def test_layers_1_and_2_find_nothing(kralupy):
    _built, out, _file = kralupy
    report = validate(out)
    found = [(item.layer, item.key, item.message) for item in report.findings]
    assert not [item for item in found if item[0] in (SCHEMA_LAYER, STRUCTURAL_LAYER)], found[:10]


def test_a_bridge_has_its_parts_and_one_element_per_pier_abutment_and_foundation(kralupy):
    built, _out, file = kralupy
    structure = built.structures["bridge"]
    bridge = file.by_guid(global_id(structure))
    assert bridge.is_a("IfcBridge")
    assert element_util.get_aggregate(bridge).is_a("IfcSite")
    row = built.project.design[structure]
    (record,) = [record for found, record in structures_of(built.project) if found.id == row.id]
    heights = handlers._bare_ground(built.project.terrain_cache().stack)
    layout = layout_of(placed_one(built.project, row, record, heights), heights)
    assert layout is not None and len(layout.piers) == 3
    counts = {"deck": 1, "pier": 3, "abutment": 2, "foundation": 3}
    classes = {
        "deck": ("IfcSlab", None),
        "pier": ("IfcColumn", "PIERSTEM"),
        "abutment": ("IfcWall", None),
        "foundation": ("IfcFooting", None),
    }
    parts = {part.PredefinedType: part for part in element_util.get_parts(bridge)}
    assert set(parts) == {"DECK", "PIER", "ABUTMENT", "FOUNDATION"}
    for name, count in counts.items():
        part = parts[name.upper()]
        assert part.GlobalId == global_id_for_path(_namespace(built), bridge_part_path(structure, name))
        elements = element_util.get_decomposition(part)
        assert len(elements) == count, name
        expected = {
            global_id_for_path(_namespace(built), bridge_element_path(structure, name, index))
            for index in range(count)
        }
        assert {element.GlobalId for element in elements} == expected
        for element in elements:
            assert (element.is_a(), getattr(element, "PredefinedType", None)) == classes[name]
            assert element.Representation is not None
    reference = element_util.get_psets(bridge)["COYPU_Design"]["ReferenceTrack"]
    assert reference == global_id(built.model.design_id)


def test_a_tunnel_is_a_part_of_its_facility_with_its_lining_by_piece(kralupy):
    built, _out, file = kralupy
    structure = built.structures["tunnel"]
    tunnel = file.by_guid(global_id(structure))
    assert (tunnel.is_a(), tunnel.PredefinedType, tunnel.ObjectType) == (
        "IfcRailwayPart",
        "USERDEFINED",
        "TUNNEL",
    )
    assert element_util.get_aggregate(tunnel).is_a("IfcRailway")
    held = element_util.get_decomposition(tunnel)
    # the lining's pieces are plain IfcBuiltElement; an IfcWall is an IfcBuiltElement too
    lining = [item for item in held if item.is_a() == "IfcBuiltElement"]
    assert len(lining) == 3  # 570 m between the headwalls in pieces of at most 250 m
    expected = {
        global_id_for_path(_namespace(built), lining_path(structure, str(index))) for index in range(3)
    }
    assert {item.GlobalId for item in lining} == expected
    assert all(item.ObjectType == "TUNNEL_LINING" for item in lining)
    # T-257: a headwall and two wing walls at each portal, beside the lining
    walls = {item.GlobalId: item for item in held if item.is_a("IfcWall")}
    keys = ("headwall.0", "headwall.1", "wing.0.L", "wing.0.R", "wing.1.L", "wing.1.R")
    paths = {global_id_for_path(_namespace(built), tunnel_element_path(structure, key)): key for key in keys}
    assert set(walls) == set(paths)
    for gid, key in paths.items():
        wall = walls[gid]
        assert wall.PredefinedType == "USERDEFINED"
        assert wall.ObjectType == ("HEADWALL" if key.startswith("headwall") else "WINGWALL")
    assert len(held) == len(lining) + len(walls)


def test_a_culvert_and_a_wall_are_in_their_tracks_part(kralupy):
    built, _out, file = kralupy
    track = _track_part(built, file)
    culvert = file.by_guid(global_id(built.structures["culvert"]))
    wall = file.by_guid(global_id(built.structures["retaining"]))
    assert (culvert.is_a(), culvert.PredefinedType) == ("IfcPipeSegment", "CULVERT")
    assert (wall.is_a(), wall.PredefinedType) == ("IfcWall", "RETAININGWALL")
    assert element_util.get_container(culvert) == track
    assert element_util.get_container(wall) == track


def test_the_systems_export_with_their_classes(kralupy):
    """The catenary array (masts), the catenary laid out by rule (mast assemblies and contact wires) and the
    platform (its sections)."""
    _built, _out, file = kralupy
    found = {(item.is_a(), getattr(item, "PredefinedType", None)) for item in file.by_type("IfcElement")}
    for expected in (
        ("IfcColumn", "COLUMN"),
        ("IfcElementAssembly", "MAST"),
        ("IfcCableSegment", "CONTACTWIRESEGMENT"),
        ("IfcSlab", None),
        ("IfcFooting", None),
    ):
        assert expected in found, expected


# --- acceptance 9: the whole export's budget ----------------------------------------------------------------

BUDGET_MS = 60_000.0
"""ADR 0024 §12's export budget for the Kralupy elements (T-224 acceptance 9)."""
PART_A_BUDGET_MS = 45_000.0
MEMORY_BUDGET_BYTES = 2e9
SAMPLES = 3
STAGE_TAIL = 1.5
PART_B_SHARES_S = {"objects": 1.0, "structures": 0.5, "quantities": 4.0}
"""T-224 B's stages and their shares (s). The rest of the 15 s above Part A's share is the parent's: the
objects' poses and meshes, the structures' layouts and the quantities' facts are taken with the snapshot."""


@pytest.mark.slow
def test_the_kralupy_export_with_its_objects_and_structures_is_within_its_budget(tmp_path_factory):
    built = build(tmp_path_factory.mktemp("budget_model"))
    out_dir = tmp_path_factory.mktemp("budget_out")
    times_ms: list[float] = []
    part_a_ms: list[float] = []
    memory: list[float] = []
    tables: list[dict[str, float]] = []
    previous = os.environ.get(stages.STAGE_LOG_VARIABLE)
    try:
        for sample in range(SAMPLES + 1):
            traced = sample == 0
            log = out_dir / f"stages_{sample}.json"
            out = out_dir / f"kralupy_{sample}.ifc"
            os.environ[stages.STAGE_LOG_VARIABLE] = str(log)
            if traced:
                tracemalloc.start()
            try:
                with measuring():
                    started = time.perf_counter()
                    export_file(built, out, options={"sleepers": "instances"})
                    elapsed = time.perf_counter() - started
                parent_peak = tracemalloc.get_traced_memory()[1] if traced else 0
            finally:
                if traced:
                    tracemalloc.stop()
            table = json.loads(log.read_bytes())
            child = table["peak_bytes"] - table["idle_bytes"]
            named = dict(table["stages"])
            part_b = sum(named.get(name, 0.0) for name in PART_B_SHARES_S)
            print(
                f"\nsample {sample}: {elapsed:.1f} s, Part B stages {part_b:.1f} s, "
                f"{out.stat().st_size / 1e6:.1f} MB, child peak {child / 2**20:.0f} MiB, "
                f"parent traced peak {parent_peak / 2**20:.0f} MiB"
            )
            out.unlink()
            if traced:
                memory.append(parent_peak + child)
                continue
            memory.append(child)
            times_ms.append(elapsed * 1000.0)
            part_a_ms.append((elapsed - part_b) * 1000.0)
            tables.append(named)
    finally:
        built.close()
        if previous is None:
            os.environ.pop(stages.STAGE_LOG_VARIABLE, None)
        else:
            os.environ[stages.STAGE_LOG_VARIABLE] = previous
    scale = timing_scale()
    over = []
    for name, share in PART_B_SHARES_S.items():
        median = statistics.median(table.get(name, 0.0) for table in tables)
        print(f"{name:12s} {median:7.2f} s, share {share:5.2f} s")
        if median > STAGE_TAIL * share * scale:
            over.append((name, round(median, 2), share))
    assert not over, f"T-224 B stages over {STAGE_TAIL} times their share: {over}"
    assert max(memory) <= MEMORY_BUDGET_BYTES, [round(value / 2**20) for value in memory]
    assert_median_within_budget(part_a_ms, PART_A_BUDGET_MS, "Part A of the Kralupy IFC export")
    assert_median_within_budget(times_ms, BUDGET_MS, "the Kralupy IFC export with T-224 B's elements")
