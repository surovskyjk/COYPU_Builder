"""T-236 criterion 6: the offline render's family table (`coypu_io_render/materials.json`) and the client's
presentation look (`presentation_materials.json`, T-234) name the same families, with the same name patterns
and the same fallback, so a material is the same family on screen and in a render. The render's noise strength
is the look's variation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coypu_io_mesh.gltf_scene import SceneMaterial
from coypu_io_render import families
from coypu_io_render.job import MaterialParams

ROOT = Path(__file__).resolve().parents[2]
CLIENT_TABLE = ROOT / "client" / "addons" / "coypu_viewport" / "view_looks" / "presentation_materials.json"


@pytest.fixture(scope="module")
def client() -> dict:
    return json.loads(CLIENT_TABLE.read_bytes())


def test_the_two_tables_name_the_same_families(client):
    assert set(families.family_names()) == set(client["families"])


def test_each_family_has_the_same_patterns_and_its_variation_as_noise(client):
    table = families.table()
    for name, entry in client["families"].items():
        ours = table["families"][name]
        assert ours["patterns"] == entry["patterns"], name
        assert ours["noise_strength"] == entry["variation"], name
        assert ours["noise_scale"] > 0.0, name
    assert table["fallback"] == client["fallback"]
    assert table["schema"] == "coypu/render_families/1"


@pytest.mark.parametrize(
    ("material", "family"),
    [
        ("TrackMaterial_Rail_Placeholder", "rail_steel"),
        ("TrackMaterial_Sleeper_Placeholder", "timber"),
        ("CorridorMaterial_ballast_Current", "ballast"),
        ("ObjectMaterial_steel", "steel"),
        ("ObjectMaterial_signal_head", "steel"),
        ("building_wall", "concrete"),
        ("building_roof", "asphalt"),
        ("canopy_edge", "grass"),
        ("watercourse", "water"),
        ("TerrainMaterial_Neutral", None),
        ("ObjectMaterial_insulator", None),
        ("ObjectMaterial_Default", None),
    ],
)
def test_a_material_name_finds_its_family(material, family):
    assert families.family_of(material) == family


def test_a_scene_material_keeps_its_colour_and_takes_its_familys_noise():
    steel = SceneMaterial("ObjectMaterial_steel", (0.5, 0.5, 0.5, 1.0), metallic=0.2, roughness=0.6)
    plain = SceneMaterial("TerrainMaterial_Neutral", (0.4, 0.5, 0.4, 1.0))
    table = families.material_table([steel, plain])
    assert table["ObjectMaterial_steel"] == MaterialParams(
        base_colour=(0.5, 0.5, 0.5, 1.0),
        roughness=0.6,
        metallic=0.2,
        family="steel",
        noise_scale=families.table()["families"]["steel"]["noise_scale"],
        noise_strength=families.table()["families"]["steel"]["noise_strength"],
    )
    assert table["TerrainMaterial_Neutral"].family is None
    assert table["TerrainMaterial_Neutral"].noise_strength == 0.0
