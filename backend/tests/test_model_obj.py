"""T-192, criteria 2, 4 and 7: the OBJ reader and the up-axis and unit mapping.

The references are built here from the faces as the fixture tool writes them: a polygon (v0, v1, ..., vk)
becomes the triangles (v0, vi, vi+1). Triangles are compared with their winding (`test_model_gltf.oriented`).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from coypu_io_model import errors, job, mesh_blob, obj
from coypu_io_model.errors import ModelError
from test_model_gltf import TOLERANCE, assert_same_triangles, normals_of

MODELS = Path(__file__).parent / "fixtures" / "models"

# The cube of quad.obj, each face as written, counter-clockwise from outside
QUAD_FACES = (
    ((-0.5, -0.5, -0.5), (-0.5, 0.5, -0.5), (0.5, 0.5, -0.5), (0.5, -0.5, -0.5)),
    ((-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)),
    ((-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, -0.5, 0.5), (-0.5, -0.5, 0.5)),
    ((-0.5, 0.5, -0.5), (-0.5, 0.5, 0.5), (0.5, 0.5, 0.5), (0.5, 0.5, -0.5)),
    ((-0.5, -0.5, -0.5), (-0.5, -0.5, 0.5), (-0.5, 0.5, 0.5), (-0.5, 0.5, -0.5)),
    ((0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (0.5, 0.5, 0.5), (0.5, -0.5, 0.5)),
)
PENTAGON = tuple(
    (3.0 + math.cos(math.radians(72 * k)), math.sin(math.radians(72 * k)), 0.0) for k in range(5)
)


def fanned(polygon) -> list:
    return [(polygon[0], polygon[i], polygon[i + 1]) for i in range(1, len(polygon) - 1)]


def test_quads_and_the_pentagon_are_fanned_through_their_negative_indices():
    mesh = obj.read_obj(MODELS / "quad.obj")
    cube = [tri for face in QUAD_FACES for tri in fanned(face)]
    pentagon = fanned(PENTAGON)
    assert mesh.triangle_count == 12 + 3
    assert_same_triangles(mesh.corners(), np.array(cube + pentagon))
    # every cube triangle faces away from the centre; the pentagon faces +z
    corners = mesh.corners()
    centres = corners[:12].mean(axis=1)
    assert bool(np.all(np.einsum("ij,ij->i", normals_of(corners[:12]), centres) > 0))
    np.testing.assert_allclose(normals_of(corners[12:])[:, 2], 1.0, atol=TOLERANCE)


def test_usemtl_maps_each_face_to_its_kd_colour():
    mesh = obj.read_obj(MODELS / "quad.obj")
    assert [m.name for m in mesh.materials] == ["red", "blue"]
    np.testing.assert_allclose(mesh.materials[0].rgba, (1.0, 0.0, 0.0, 1.0))
    np.testing.assert_allclose(mesh.materials[1].rgba, (0.0, 0.0, 1.0, 0.5))
    assert mesh.material_index.tolist() == [0] * 12 + [1] * 3


def test_a_y_up_obj_stands_up_along_z():
    """y_up.obj is 4 m tall along its y: in the project it is 4 m tall along z, and 1 m deep along y."""
    mesh = job.read_model(MODELS / "y_up.obj")
    low, high = mesh.positions.min(axis=0), mesh.positions.max(axis=0)
    np.testing.assert_allclose(low, (-0.5, -0.5, 0.0), atol=TOLERANCE)
    np.testing.assert_allclose(high, (0.5, 0.5, 4.0), atol=TOLERANCE)
    blob = mesh_blob.decode(job.import_blob(str(MODELS / "y_up.obj")))
    np.testing.assert_allclose(blob.bounds[1], (0.5, 0.5, 4.0), atol=TOLERANCE)


def test_the_up_axis_and_unit_overrides_apply():
    as_z_up = job.read_model(MODELS / "y_up.obj", up_axis="z", unit=0.001)
    np.testing.assert_allclose(as_z_up.positions.max(axis=0), (0.0005, 0.004, 0.0005), atol=1e-12)
    assert as_z_up.source_units == 0.001


def test_the_y_up_map_is_a_rotation_that_keeps_the_winding():
    """(x, y, z) becomes (x, -z, y): a proper rotation, so the cube's triangles still face out."""
    mesh = job.read_model(MODELS / "quad.obj")
    corners = mesh.corners()[:12]
    assert bool(np.all(np.einsum("ij,ij->i", normals_of(corners), corners.mean(axis=1)) > 0))
    np.testing.assert_allclose(normals_of(mesh.corners()[12:])[:, 1], -1.0, atol=TOLERANCE)


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 4\n", errors.INDEX_RANGE),
        ("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 0 1 2\n", errors.INDEX_RANGE),
        ("v 0 0 0\nv 1 0 0\nf -1 -2 -3\n", errors.INDEX_RANGE),
        ("v 0 0 x\n", errors.MALFORMED),
        ("v 0 0 nan\n", errors.NOT_FINITE),
        ("# nothing\n", errors.EMPTY),
    ],
)
def test_a_bad_obj_is_refused_with_its_key(text, key):
    with pytest.raises(ModelError) as caught:
        obj.read_text(text)
    assert caught.value.key == key


def test_an_mtl_outside_the_models_folder_is_refused(tmp_path):
    folder = tmp_path / "model"
    folder.mkdir()
    (tmp_path / "outside.mtl").write_bytes(b"newmtl red\nKd 1 0 0\n")
    with pytest.raises(ModelError) as caught:
        obj.read_text("mtllib ../outside.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", folder)
    assert caught.value.key == errors.PATH_OUTSIDE


@pytest.mark.parametrize(("up_axis", "unit", "key"), [("x", None, errors.UP_AXIS), ("y", 0.0, errors.UNIT)])
def test_a_bad_up_axis_or_unit_is_refused(up_axis, unit, key):
    with pytest.raises(ModelError) as caught:
        job.read_model(MODELS / "y_up.obj", up_axis=up_axis, unit=unit)
    assert caught.value.key == key
