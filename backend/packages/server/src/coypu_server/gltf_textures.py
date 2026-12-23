"""The project's own materials in the glTF export (T-278 contract item 6).

The table of `shared/materials.json` names each material of the client. Where the project draws a definition
in place of one, the export's material of that name takes the definition's factors and images. The images need
coordinates in the file, and two mappings give them. `surface` runs along the offset and the station the track
and the corridor carry in metres, and `item` is laid here on an item's triangles, each projected along the
axis of the item it faces most (`box_mapped`). A `world` mapping has no coordinates in the file: such a
material with a colour image is left out, so what it covers keeps the colour it was made with. One without
images gives its factors under any mapping."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace

import numpy as np

from coypu_design.materials import Material
from coypu_document import settings as project_settings
from coypu_io_mesh import gltf_scene as gltf
from coypu_server import material_views
from coypu_server.session import ProjectState

OBJECT_PREFIX = "ObjectMaterial_"
ALL_PARTS = "*"
CORRIDOR_ELSE: Mapping[str, str] = {
    "top": "grass",
    "slope": "grass",
    "berm": "grass",
    "ditch": "grass",
    "formation": "gravel",
}
"""The common name of a corridor's surface, as `TexturedMaterials` of the client has it."""


def names_of(name: str) -> tuple[str, ...]:
    """The project's names for the client material `name`, the specific one first; none for a material nothing
    stands in for. The client's `TexturedMaterials.names_of` answers the same."""
    if name.startswith(OBJECT_PREFIX):
        return (name.removeprefix(OBJECT_PREFIX),)
    if name.startswith("TrackMaterial_"):
        part = name.removeprefix("TrackMaterial_").split("_")[0].lower()
        return (part, "asphalt") if part == "road" else (part,)
    if name.startswith("CorridorMaterial_") and name.endswith("_Current"):
        code = name.removeprefix("CorridorMaterial_").removesuffix("_Current")
        return (code, CORRIDOR_ELSE[code]) if code in CORRIDOR_ELSE else (code,)
    return ()


def linear(value: float) -> float:
    """An sRGB value from 0 to 1 as glTF's linear one."""
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


class StandIns:
    """The definitions the project draws in place of its materials, as the export's materials."""

    def __init__(self, project: ProjectState, table: Mapping[str, gltf.SceneMaterial]) -> None:
        self._materials = {
            sha: material for sha, (_record, material) in material_views.materials_of(project).items()
        }
        self._overrides = project_settings.materials_map(project.settings)
        self._images: dict[str, gltf.SceneImage] = {}
        self._working = project.working
        self._table = dict(table)

    def table(self) -> dict[str, gltf.SceneMaterial]:
        """The table with each overridden material replaced. An override of a name the table does not hold is
        an item's or an imported model's own."""
        made = dict(self._table)
        names = [*self._table, *(OBJECT_PREFIX + name for name in self._overrides)]
        for name in names:
            sha = next((self._overrides[key] for key in names_of(name) if key in self._overrides), None)
            stand_in = None if sha is None else self.material(name, sha)
            if stand_in is not None:
                made[name] = stand_in
        return made

    def of_object(self, part: str, own: Mapping[str, str]) -> gltf.SceneMaterial | None:
        """The material of an object's `part` by its own materials `own`; None where they give it none. Its
        name ends in the definition's, so the offline renderer does not take it for the shared one."""
        sha = own.get(part, own.get(ALL_PARTS))
        made = None if sha is None else self.material(OBJECT_PREFIX + part, sha)
        if sha is None or made is None:
            return None
        return replace(made, name=f"{made.name} {self._materials[sha].name}")

    def material(self, name: str, sha: str) -> gltf.SceneMaterial | None:
        """The definition `sha` as the material `name`; None when the file cannot show its images there."""
        found = self._materials.get(sha)
        if found is None:
            return None
        on_item = name.startswith(OBJECT_PREFIX)
        placed = found.mapping == "surface" or (on_item and found.mapping == "item")
        if found.images and not placed:
            return None
        red, green, blue = (linear(value) for value in found.base_colour)
        return gltf.SceneMaterial(
            name=name,
            base_colour=(red, green, blue, found.opacity),
            metallic=found.metallic,
            roughness=found.roughness,
            emissive=tuple(min(value * found.glow, 1.0) for value in (red, green, blue)),  # type: ignore[arg-type]
            images=self._read(found),
            image_size=found.size_m,
        )

    def _read(self, material: Material) -> dict[str, gltf.SceneImage]:
        read = {}
        for role in material.images:
            sha = material.image_sha(role)
            if sha is None or self._working is None:
                continue
            if sha not in self._images:
                found = material_views.read_image(self._working, sha)
                if found is None:
                    continue
                self._images[sha] = gltf.SceneImage(sha, found[1].media_type, found[0])
            read[role] = self._images[sha]
        return read


def box_mapped(mesh: gltf.SceneMesh, textured: Iterable[int]) -> gltf.SceneMesh:
    """`mesh` with coordinates in metres on the triangles whose material is in `textured`: each is projected
    along the axis of the item's frame (x forward, y left, z up) it faces most, with the image upright on its
    sides, as the client's shader does where one axis prevails. Neighbours may be projected along two axes, so
    those triangles get vertices of their own. The mesh itself when none is textured."""
    chosen = np.isin(mesh.material, np.fromiter(textured, dtype=np.int64))
    if not chosen.any():
        return mesh
    positions = np.asarray(mesh.positions, dtype=np.float64)
    normals = np.asarray(mesh.normals, dtype=np.float64)
    corners = positions[mesh.indices[chosen]]  # triangles x 3 x 3
    facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    axis = np.abs(facing).argmax(axis=1)
    x, y, z = corners[..., 0], corners[..., 1], corners[..., 2]
    along = np.where(axis[:, None] == 0, -y, x)
    down = np.where(axis[:, None] == 2, -y, -z)
    first = len(positions)
    count = int(chosen.sum())
    indices = np.array(mesh.indices, dtype=np.int64)
    indices[chosen] = first + np.arange(3 * count).reshape(count, 3)
    uvs = np.concatenate([np.zeros((first, 2)), np.stack([along, down], axis=-1).reshape(-1, 2)])
    return replace(
        mesh,
        positions=np.concatenate([positions, corners.reshape(-1, 3)]),
        normals=np.concatenate([normals, normals[np.asarray(mesh.indices)[chosen]].reshape(-1, 3)]),
        indices=indices,
        uvs=uvs,
    )
