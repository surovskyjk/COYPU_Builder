"""The keyed sentences of io-mesh's glTF writer (ADR 0019, T-228). Each key is a stable dotted name, its
template holds the English, and its `{name}` fields are the named arguments. A key is never reused for another
meaning."""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "gltf.bad_frame": "mesh {key} has the unknown frame {frame}; use local or base",
    "gltf.no_triangles": "mesh {key} has no triangles",
    "gltf.bad_indices": "mesh {key} has indices that are not triples of vertices",
    "gltf.index_range": "mesh {key} has an index outside its {count} vertices",
    "gltf.material_count": "mesh {key} gives {materials} materials for {triangles} triangles",
    "gltf.material_range": "mesh {key} names a material outside the scene's table",
    "gltf.normals_shape": "mesh {key} has normals that do not match its positions",
    "gltf.uvs_shape": "mesh {key} has texture coordinates that do not match its positions",
    "gltf.not_finite": "mesh {key} has a position that is not finite",
    "gltf.vertex_range": "mesh {key} has a vertex {distance} m from its origin, more than {limit} m",
    "gltf.base_transform": "node {node} holds the base-frame mesh {key} with a rotation or a scale",
    "gltf.transform_not_finite": "node {node} has a transform that is not finite",
    "gltf.unit_rotation": "node {node} has a rotation that is not a unit quaternion",
    "gltf.camera_range": "camera {camera} needs 0 < near < far and a field of view under 180 degrees",
    "gltf.negative_lux": "light {light} has a negative illuminance",
}
