"""T-257 criterion 6 in IFC: a noise wall, a tunnel with portals, a cut-and-cover box and an underpass,
exported through `ifc.export` from a synthetic project, read back with IfcOpenShell, written again and read
once more (the round trip).

The project is a straight east-going design of 2 000 m, level at the rail's 200 m, with the built-in
single-track section, on a synthetic ground: a level 190 m, a hill of 230 m over the tunnel and a ground of
212 m over the box. The classes are those of the mapping table's T-257 rows (`coypu_io_ifc.mapping`).
"""

from __future__ import annotations

import uuid

import numpy as np
import pytest

from coypu_io_ifc.elements_structures import TUNNEL_ELEMENT_KEYS, tunnel_element_path
from coypu_io_ifc.guid import global_id, global_id_for_path
from coypu_io_ifc.validate import SCHEMA_LAYER, STRUCTURAL_LAYER, validate
from coypu_server.inproc import InProcessSession
from e2e.steps import write_synthetic_ground

ifcopenshell = pytest.importorskip("ifcopenshell")
element_util = pytest.importorskip("ifcopenshell.util.element")

CRS = "EPSG:5514"
E0, N0 = -740000.0, -1040000.0
LENGTH = 2000.0
TIME = "2026-12-22T12:00:00"
RANGES = {
    "noise_wall_3m": (200.0, 300.0),
    "tunnel_single_track": (600.0, 900.0),
    "cut_and_cover_box": (1200.0, 1400.0),
    "underpass_box_single_track": (1700.0, 1710.0),
}


def ground(e, n):
    s = np.asarray(e, dtype=np.float64) - E0
    hill = (s > 550.0) & (s < 950.0)
    box = (s > 1150.0) & (s < 1450.0)
    return np.where(hill, 230.0, np.where(box, 212.0, 190.0))


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    folder = tmp_path_factory.mktemp("structure_forms")
    session = InProcessSession()
    try:
        session.new_project(crs=CRS, base_point=(E0, N0, 200.0))
        design = session.call(
            "design.create",
            {
                "name": "Line",
                "pis": [{"e": E0, "n": N0, "radius": None}, {"e": E0 + LENGTH, "n": N0, "radius": None}],
                "vpis": [{"station": 0.0, "height": 200.0}, {"station": LENGTH, "height": 200.0}],
            },
        )["design_id"]
        surface = write_synthetic_ground(
            folder / "ground.xml", (E0, N0 - 50.0, E0 + LENGTH, N0 + 50.0), height=ground
        )
        session.call(
            "import.run",
            {
                "path": str(surface),
                "kind": "terrain",
                "format_id": "landxml-surface",
                "settings": {"horizontal_crs": CRS},
                "name": "synthetic ground",
                "attribution": "synthetic test terrain",
                "licence": "CC0",
            },
        )
        listed = session.call("section.list", {})["sections"]
        single = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
        region = {"station_from": 0.0, "station_to": LENGTH, "section_ref": single}
        session.call("section.assign", {"design_id": design, "regions": [region]})
        ids = {
            family: session.call(
                "structure.place", {"alignment_id": design, "s_from": s0, "s_to": s1, "family": family}
            )["structure_id"]
            for family, (s0, s1) in RANGES.items()
        }
        session.call("corridor.build", {"design_id": design, "spacing_m": 5.0})
        session.settle()
        out = folder / "structure_forms.ifc"
        reply = session.call("ifc.export", {"path": str(out), "overwrite": True, "options": {"time": TIME}})
        assert reply["deferred"] == [] and reply["unmapped"] == []
        namespace = str(uuid.UUID(session.project.project_id))
        yield ids, out, namespace
    finally:
        session.close()


def by_guid(file, structure_id: str):
    return file.by_guid(global_id(structure_id))


def test_the_export_has_no_schema_or_structural_finding(exported):
    _ids, out, _namespace = exported
    found = [(item.layer, item.key, item.message) for item in validate(out).findings]
    assert not [item for item in found if item[0] in (SCHEMA_LAYER, STRUCTURAL_LAYER)], found[:10]


def test_a_noise_wall_is_a_userdefined_wall_with_its_object_type_in_its_tracks_part(exported):
    ids, out, _namespace = exported
    file = ifcopenshell.open(str(out))
    wall = by_guid(file, ids["noise_wall_3m"])
    assert (wall.is_a(), wall.PredefinedType, wall.ObjectType) == ("IfcWall", "USERDEFINED", "NOISEBARRIER")
    assert element_util.get_container(wall).is_a("IfcRailwayPart")


def _walls_and_slabs(file, part) -> dict[str, tuple[str, str | None, str | None]]:
    return {
        item.GlobalId: (item.is_a(), getattr(item, "PredefinedType", None), item.ObjectType)
        for item in element_util.get_decomposition(part)
    }


def test_a_tunnels_portal_walls_and_a_boxs_slabs_are_in_their_tunnel_part(exported):
    ids, out, namespace = exported
    file = ifcopenshell.open(str(out))

    def path_id(structure: str, key: str) -> str:
        return global_id_for_path(namespace, tunnel_element_path(structure, key))

    tunnel = by_guid(file, ids["tunnel_single_track"])
    held = _walls_and_slabs(file, tunnel)
    portals = {key: held[path_id(ids["tunnel_single_track"], key)] for key in TUNNEL_ELEMENT_KEYS[:6]}
    assert portals == {
        **{key: ("IfcWall", "USERDEFINED", "HEADWALL") for key in ("headwall.0", "headwall.1")},
        **{key: ("IfcWall", "USERDEFINED", "WINGWALL") for key in TUNNEL_ELEMENT_KEYS[2:6]},
    }
    assert sum(1 for kind, _p, o in held.values() if kind == "IfcBuiltElement" and o == "TUNNEL_LINING") == 2

    box = by_guid(file, ids["cut_and_cover_box"])
    assert (box.is_a(), box.ObjectType) == ("IfcRailwayPart", "TUNNEL")
    held = _walls_and_slabs(file, box)
    sid = ids["cut_and_cover_box"]
    assert held[path_id(sid, "roof")] == ("IfcSlab", "ROOF", None)
    assert held[path_id(sid, "floor")] == ("IfcSlab", "BASESLAB", None)
    assert held[path_id(sid, "wall.L")] == held[path_id(sid, "wall.R")] == ("IfcWall", "SOLIDWALL", None)
    assert len(held) == 4 + 6  # no lining: the box is its own
    assert not [kind for kind, _p, _o in held.values() if kind == "IfcBuiltElement"]


def test_an_underpass_is_a_bridge_with_its_deck_its_walls_and_wings_and_its_floor(exported):
    ids, out, _namespace = exported
    file = ifcopenshell.open(str(out))
    bridge = by_guid(file, ids["underpass_box_single_track"])
    assert bridge.is_a("IfcBridge")
    parts = {part.PredefinedType: part for part in element_util.get_decomposition(bridge, is_recursive=False)}
    assert set(parts) == {"DECK", "ABUTMENT", "FOUNDATION"}

    def held(part) -> list[tuple[str, str | None, str | None]]:
        return sorted(
            (item.is_a(), item.PredefinedType, item.ObjectType)
            for item in element_util.get_decomposition(part)
            if item.is_a("IfcElement")
        )

    assert held(parts["DECK"]) == [("IfcSlab", None, None)]
    assert (
        held(parts["ABUTMENT"])
        == [("IfcWall", "SOLIDWALL", None)] * 2 + [("IfcWall", "USERDEFINED", "WINGWALL")] * 4
    )
    assert held(parts["FOUNDATION"]) == [("IfcSlab", "BASESLAB", None)]


def test_the_file_reads_back_the_same_after_ifcopenshell_writes_it_again(exported, tmp_path):
    _ids, out, _namespace = exported
    first = ifcopenshell.open(str(out))
    again = tmp_path / "again.ifc"
    first.write(str(again))
    second = ifcopenshell.open(str(again))

    def products(file) -> list[tuple[str, str, str | None, str | None]]:
        return sorted(
            (p.GlobalId, p.is_a(), getattr(p, "PredefinedType", None), p.ObjectType)
            for p in file.by_type("IfcProduct")
        )

    assert products(second) == products(first)
    assert {p.is_a() for p in second.by_type("IfcWall")} == {"IfcWall"}
    assert any(p.ObjectType == "NOISEBARRIER" for p in second.by_type("IfcWall"))
