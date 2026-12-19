"""The presentation material table against the built-in catalogues (T-234, criterion 4).

Every material name the backend and the client build with is either matched by a family of
`presentation_materials.json`, the way `PresentationMaterials.for_name` matches it (families in table order,
then the patterns of the family; `*` is a wildcard), or is on the table's explicit fallback list.
The names come from the catalogue YAML, the junction, track, context and water constants, and the client's
context material keys.
The corridor surfaces (`top`, `slope`, and the other link codes) carry no material name of their own,
so they are not listed here.
"""

from __future__ import annotations

import fnmatch
import json
import re
from pathlib import Path

import pytest
import yaml

from coypu_io_mesh import buildings, junction_mesh, models, track, vegetation, water

REPO = Path(__file__).resolve().parents[2]
TABLE = REPO / "client" / "addons" / "coypu_viewport" / "view_looks" / "presentation_materials.json"
CATALOGUE = REPO / "backend" / "packages" / "design" / "src" / "coypu_design" / "placement" / "catalogue"
CONTEXT_MATERIALS = (
    REPO / "client" / "addons" / "coypu_viewport" / "scene" / "context" / "context_materials.gd"
)


def _table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def _catalogue_materials() -> set[str]:
    names: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "material" and isinstance(value, str):
                    names.add(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for path in sorted(CATALOGUE.glob("*.yaml")):
        walk(yaml.safe_load(path.read_text(encoding="utf-8")))
    return names


def _built_in_names() -> dict[str, set[str]]:
    context = set(re.findall(r'"(tree_[a-z_]+|shrub)"', CONTEXT_MATERIALS.read_text(encoding="utf-8")))
    return {
        "catalogue": _catalogue_materials(),
        "junction": set(junction_mesh.MATERIALS),
        "track": set(track.RAIL_SURFACES) | {"ballast"},
        "context": {
            buildings.WALL_MATERIAL,
            buildings.ROOF_MATERIAL,
            vegetation.CANOPY_TOP,
            vegetation.CANOPY_EDGE,
            vegetation.CANOPY_MATERIAL,
            vegetation.EDGE_MATERIAL,
            water.WATER_MATERIAL,
            water.WATERCOURSE_MATERIAL,
        }
        | context,
    }


def _family_of(name: str, table: dict) -> str | None:
    """`PresentationMaterials.family_of`: the first family in table order with a pattern that matches."""
    for family, entry in table["families"].items():
        for pattern in entry["patterns"]:
            if fnmatch.fnmatchcase(name, pattern):
                return family
    return None


def test_the_catalogues_are_read_and_are_not_empty():
    names = _built_in_names()
    assert set(names) == {"catalogue", "junction", "track", "context"}
    assert "steel" in names["catalogue"]
    assert "bearer" in names["junction"]
    assert "rail_left" in names["track"]
    assert "building_roof" in names["context"]


@pytest.mark.parametrize("source", ["catalogue", "junction", "track", "context"])
def test_every_built_in_name_maps_to_a_family_or_is_on_the_fallback_list(source: str):
    table = _table()
    fallback = table["fallback"]
    unmapped = sorted(
        name
        for name in _built_in_names()[source]
        if _family_of(name, table) is None and not any(fnmatch.fnmatchcase(name, p) for p in fallback)
    )
    assert unmapped == [], f"{source}: names with neither a family nor a fallback: {unmapped}"


def test_the_family_index_order_matches_the_shader_index():
    families = list(_table()["families"].items())
    assert [entry["index"] for _, entry in families] == list(range(len(families)))


def test_every_family_has_a_pattern_and_a_colour_in_range():
    for family, entry in _table()["families"].items():
        assert entry["patterns"], family
        assert len(entry["albedo"]) == 3 and all(0.0 <= c <= 1.0 for c in entry["albedo"]), family
        assert 0.0 <= entry["roughness"] <= 1.0 and 0.0 <= entry["metallic"] <= 1.0, family


def test_the_explicit_fallback_names_keep_their_engineering_material():
    table = _table()
    for name in ("rubber", "insulator", "tree_broadleaf", "tree_conifer"):
        assert any(fnmatch.fnmatchcase(name, p) for p in table["fallback"]), name
        assert _family_of(name, table) is None, name


def test_every_ifc_model_family_maps_to_a_procedural_family_and_the_client_test_lists_them():
    """T-245, criterion 5: each material key of `coypu_io_mesh.models.FAMILIES` resolves to a family, never to
    the fallback, and the client's test lists exactly these keys."""
    table = _table()
    keys = [key for _name, key in models.FAMILIES]
    assert {key: _family_of(key, table) for key in keys} == {
        "ifc_wall": "concrete",
        "ifc_slab": "concrete",
        "ifc_column": "concrete",
        "ifc_railing": "steel",
        "ifc_geographic": "grass",
        "ifc_other": "concrete",
    }
    client_test = REPO / "client" / "tests" / "unit" / "test_presentation_materials.gd"
    listed = re.search(r"const MODEL_FAMILY_KEYS := \[([^\]]*)\]", client_test.read_text(encoding="utf-8"))
    assert listed is not None
    assert re.findall(r'"([a-z_]+)"', listed.group(1)) == keys
