"""Materials with textures (T-278): the definition `coypu/material/1`, the checks of its images and the names
a material can stand in for. Pure: the images are bytes the caller read."""

from __future__ import annotations

from coypu_design.materials.definition import (
    Material,
    MaterialDefinitionError,
    image_ref,
    load_material,
    material_text,
)
from coypu_design.materials.images import ImageInfo, inspect_image, role_of_name
from coypu_design.materials.schema import KIND, MAPPINGS, ROLES, SURFACE_NAMES

__all__ = [
    "KIND",
    "MAPPINGS",
    "ROLES",
    "SURFACE_NAMES",
    "ImageInfo",
    "Material",
    "MaterialDefinitionError",
    "image_ref",
    "inspect_image",
    "load_material",
    "material_text",
    "role_of_name",
]
