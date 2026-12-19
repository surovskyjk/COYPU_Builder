"""The material families of the offline render (ADR 0025 §6, T-236): `materials.json` maps a family to its
procedural noise, and a material name to its family by the presentation look's name patterns.

A backend material name such as `ObjectMaterial_steel` or `CorridorMaterial_ballast_Current` names its family
by its middle word (`steel`, `ballast`); a context name such as `building_wall` names it whole. A name no
pattern matches keeps its plain material: no family and no noise.
"""

from __future__ import annotations

import fnmatch
import json
from collections.abc import Iterable, Mapping
from functools import cache
from importlib import resources
from typing import Any, Final

from coypu_io_mesh.gltf_scene import SceneMaterial
from coypu_io_render.job import MaterialParams

TABLE: Final = "materials.json"
_PREFIXES: Final = ("ObjectMaterial_", "CorridorMaterial_", "TrackMaterial_", "TerrainMaterial_")
_SUFFIXES: Final = ("_Current", "_Placeholder")


@cache
def table() -> Mapping[str, Any]:
    """The parsed family table: `families` by name, each with `patterns`, `noise_scale` and
    `noise_strength`."""
    text = resources.files("coypu_io_render").joinpath(TABLE).read_text(encoding="utf-8")
    return json.loads(text)


def family_names() -> tuple[str, ...]:
    return tuple(table()["families"])


def core_name(name: str) -> str:
    """The part of a backend material name that names its family: `ObjectMaterial_steel` gives `steel`."""
    core = name
    for prefix in _PREFIXES:
        if core.startswith(prefix):
            core = core[len(prefix) :]
            break
    for suffix in _SUFFIXES:
        if core.endswith(suffix):
            core = core[: -len(suffix)]
            break
    return core.lower()


def family_of(name: str) -> str | None:
    """The family of the material `name`, or None when no family's pattern matches it."""
    candidates = (core_name(name), name)
    for family, entry in table()["families"].items():
        for pattern in entry["patterns"]:
            if any(fnmatch.fnmatchcase(candidate, pattern) for candidate in candidates):
                return family
    return None


def params_for(material: SceneMaterial) -> MaterialParams:
    family = family_of(material.name)
    entry = table()["families"].get(family, {}) if family is not None else {}
    return MaterialParams(
        base_colour=tuple(float(v) for v in material.base_colour),  # type: ignore[arg-type]
        roughness=float(material.roughness),
        metallic=float(material.metallic),
        family=family,
        noise_scale=float(entry.get("noise_scale", 0.0)),
        noise_strength=float(entry.get("noise_strength", 0.0)),
    )


def material_table(materials: Iterable[SceneMaterial]) -> dict[str, MaterialParams]:
    """The job's `materials`: each material's render parameters, by its name."""
    return {material.name: params_for(material) for material in materials}
