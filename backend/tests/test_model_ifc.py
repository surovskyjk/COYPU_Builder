"""T-192, criterion 3: IFC elements through the optional ifcopenshell.

The test authors a small IFC4 file with ifcopenshell's own API: a 5 m long, 3 m high, 0.2 m thick wall at the
origin and a 0.4 m by 0.3 m column 4 m high at x = 10 m, in metres. It skips when the `ifc` extra is not
installed; `test_without_ifcopenshell_the_reader_refuses_with_its_key` runs either way.
"""

from __future__ import annotations

import builtins
from pathlib import Path

import numpy as np
import pytest

from coypu_io_model import errors, ifc_elements, job, mesh_blob
from coypu_io_model.errors import ModelError

TOLERANCE = 1e-6
WALL = {"length": 5.0, "height": 3.0, "thickness": 0.2}
COLUMN = {"x": 0.4, "y": 0.3, "depth": 4.0, "at": (10.0, 0.0, 0.0)}


def author_ifc(path: Path) -> dict[str, str]:
    """Writes the wall and the column; returns their GUIDs by class."""
    pytest.importorskip("ifcopenshell")
    import ifcopenshell
    import ifcopenshell.api

    run = ifcopenshell.api.run
    f = ifcopenshell.file(schema="IFC4")
    project = run("root.create_entity", f, ifc_class="IfcProject", name="Test project")
    metre = run("unit.add_si_unit", f, unit_type="LENGTHUNIT")
    run("unit.assign_unit", f, units=[metre])
    model = run("context.add_context", f, context_type="Model")
    body = run(
        "context.add_context",
        f,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model,
    )
    site = run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    run("aggregate.assign_object", f, relating_object=project, products=[site])

    wall = run("root.create_entity", f, ifc_class="IfcWall", name="Wall")
    shape = run(
        "geometry.add_wall_representation",
        f,
        context=body,
        length=WALL["length"],
        height=WALL["height"],
        thickness=WALL["thickness"],
    )
    run("geometry.assign_representation", f, product=wall, representation=shape)
    run("geometry.edit_object_placement", f, product=wall, matrix=np.eye(4))

    column = run("root.create_entity", f, ifc_class="IfcColumn", name="Column")
    profile = f.create_entity(
        "IfcRectangleProfileDef", ProfileType="AREA", XDim=COLUMN["x"], YDim=COLUMN["y"]
    )
    shape = run(
        "geometry.add_profile_representation", f, context=body, profile=profile, depth=COLUMN["depth"]
    )
    run("geometry.assign_representation", f, product=column, representation=shape)
    placement = np.eye(4)
    placement[:3, 3] = COLUMN["at"]
    run("geometry.edit_object_placement", f, product=column, matrix=placement)
    run("spatial.assign_container", f, relating_structure=site, products=[wall, column])
    f.write(str(path))
    return {"IfcWall": wall.GlobalId, "IfcColumn": column.GlobalId}


def test_a_wall_and_a_column_import_as_two_meshes_with_their_guids_classes_and_bounds(tmp_path):
    path = tmp_path / "two.ifc"
    guids = author_ifc(path)
    elements = ifc_elements.read_ifc_elements(path)
    assert [(e.ifc_class, e.guid) for e in elements] == [
        ("IfcWall", guids["IfcWall"]),
        ("IfcColumn", guids["IfcColumn"]),
    ]
    wall, column = (e.mesh.positions for e in elements)
    np.testing.assert_allclose(
        np.ptp(wall, axis=0), (WALL["length"], WALL["thickness"], WALL["height"]), atol=TOLERANCE
    )
    np.testing.assert_allclose(wall.min(axis=0)[[0, 2]], (0.0, 0.0), atol=TOLERANCE)
    np.testing.assert_allclose(
        np.ptp(column, axis=0), (COLUMN["x"], COLUMN["y"], COLUMN["depth"]), atol=TOLERANCE
    )
    np.testing.assert_allclose(
        (column.min(axis=0) + column.max(axis=0)) / 2,
        (COLUMN["at"][0], COLUMN["at"][1], COLUMN["depth"] / 2),
        atol=TOLERANCE,
    )


def test_the_imported_blob_names_each_element_and_keeps_ifcs_z_up(tmp_path):
    path = tmp_path / "two.ifc"
    guids = author_ifc(path)
    blob = mesh_blob.decode(job.import_blob(str(path)))
    assert ifc_elements.element_names(blob.materials) == (
        (guids["IfcWall"], "IfcWall"),
        (guids["IfcColumn"], "IfcColumn"),
    )
    np.testing.assert_allclose(blob.bounds[1][2], COLUMN["depth"], atol=TOLERANCE)


def test_one_element_by_guid_and_a_chosen_class(tmp_path):
    path = tmp_path / "two.ifc"
    guids = author_ifc(path)
    only = ifc_elements.read_ifc_elements(path, guid=guids["IfcColumn"])
    assert [(e.ifc_class, e.guid) for e in only] == [("IfcColumn", guids["IfcColumn"])]
    walls = ifc_elements.read_ifc_elements(path, classes=("IfcWall",))
    assert [e.ifc_class for e in walls] == ["IfcWall"]
    with pytest.raises(ModelError) as caught:
        ifc_elements.read_ifc_elements(path, guid="0" * 22)
    assert caught.value.key == errors.IFC_ELEMENT


def test_without_ifcopenshell_the_reader_refuses_with_its_key(monkeypatch, tmp_path):
    real_import = builtins.__import__

    def no_ifc(name, *args, **kwargs):
        if name == "ifcopenshell" or name.startswith("ifcopenshell."):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_ifc)
    path = tmp_path / "any.ifc"
    path.write_bytes(b"ISO-10303-21;\nEND-ISO-10303-21;\n")
    with pytest.raises(ModelError) as caught:
        ifc_elements.read_ifc_elements(path)
    assert caught.value.key == errors.IFC_UNAVAILABLE
