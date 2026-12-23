"""Reading and writing a `coypu/material/1` text (T-278).

`load_material` reads it through the definition language (`coypu_params`), so its caps, its banned constructs
and its schema hold. An image is a reference `texture:<sha256>` unless `files` is set, which a pack's file may
use to name an image file; the import then replaces the name. `material_text` writes the canonical text: the
fields in the schema's order, a default left out, so the same material is always the same text and the same
SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.materials.schema import KIND, MAJOR, REFERENCE, ROLES, registry
from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema

_REGISTRY: Final = LazySchema(registry)
_REFERENCE: Final = re.compile(r"texture:[0-9a-f]{64}")
WHITE: Final = (1.0, 1.0, 1.0)


class MaterialDefinitionError(DefinitionError):
    """A material refused for a reason with a key: `key` names the sentence and `message_args` its values."""

    def __init__(self, source: str, line: int, column: int, error: MessageError) -> None:
        super().__init__(source, line, column, error.message)
        self.key = error.key
        self.message_args = dict(error.message_args)


@dataclass(frozen=True)
class Material:
    """A material. `images` maps a role of `ROLES` to its reference; the base colour multiplies the colour
    image, and the roughness the roughness image. `glow` is the light the surface gives off in its own
    colour."""

    name: str
    licence: str
    source: str
    base_colour: tuple[float, float, float] = WHITE
    roughness: float = 0.9
    metallic: float = 0.0
    opacity: float = 1.0
    glow: float = 0.0
    images: Mapping[str, str] = field(default_factory=dict)
    size_m: float = 1.0
    mapping: str = "world"

    def image_sha(self, role: str) -> str | None:
        """The SHA-256 of the image of `role`, or None when the material has none."""
        reference = self.images.get(role)
        return None if reference is None else reference.removeprefix(REFERENCE)


def image_ref(sha256: str) -> str:
    """The reference, and the blob's id, of the image whose bytes hash to `sha256`."""
    return REFERENCE + sha256


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refuse(definition: Definition, path: tuple[str | int, ...], error: MessageError) -> DefinitionError:
    line, column = locate(definition.document, path)
    return MaterialDefinitionError(definition.source, line, column, error)


def load_material(text: str, *, source: str = "material", files: bool = False) -> Material:
    """The material `text` holds. Every refusal is a `DefinitionError`; one with a key is a
    `MaterialDefinitionError`."""
    definition = load(text, source=source)
    if definition.schema.kind != KIND or definition.schema.major != MAJOR:
        raise _refuse(
            definition, ("schema",), keyed(MESSAGES, "material.not_a_material", schema=str(definition.schema))
        )
    data = _REGISTRY.validate(definition)
    images = {role: str(data["images"][role]) for role in ROLES if role in data.get("images", {})}
    for role, reference in images.items():
        if not files and _REFERENCE.fullmatch(reference) is None:
            raise _refuse(
                definition, ("images", role), keyed(MESSAGES, "material.reference", reference=reference)
            )
    red, green, blue = (float(v) for v in data.get("base_colour", WHITE))
    return Material(
        name=data["name"],
        licence=data["licence"],
        source=data["source"],
        base_colour=(red, green, blue),
        roughness=float(data.get("roughness", 0.9)),
        metallic=float(data.get("metallic", 0.0)),
        opacity=float(data.get("opacity", 1.0)),
        glow=float(data.get("glow", 0.0)),
        images=images,
        size_m=float(data.get("size_m", 1.0)),
        mapping=data.get("mapping", "world"),
    )


def _scalar(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def material_text(material: Material) -> str:
    """The canonical text of `material`: every text a quoted scalar, so no value can add a key."""
    lines = [
        f"schema: coypu/{KIND}/{MAJOR}",
        f"name: {_scalar(material.name)}",
        f"base_colour: [{', '.join(_scalar(float(v)) for v in material.base_colour)}]",
        f"roughness: {_scalar(float(material.roughness))}",
        f"metallic: {_scalar(float(material.metallic))}",
        f"opacity: {_scalar(float(material.opacity))}",
        f"glow: {_scalar(float(material.glow))}",
    ]
    if material.images:
        lines.append("images:")
        lines += [f"  {role}: {_scalar(material.images[role])}" for role in ROLES if role in material.images]
    lines += [
        f"size_m: {_scalar(float(material.size_m))}",
        f"mapping: {material.mapping}",
        f"licence: {_scalar(material.licence)}",
        f"source: {_scalar(material.source)}",
    ]
    return "\n".join(lines) + "\n"
