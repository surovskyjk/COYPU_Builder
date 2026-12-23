"""Materials with textures on the wire (T-278).

A material definition (`coypu/material/1`) holds a colour, its response to light, up to three images and the
size in metres one image covers. Its images are kept once by their content. The project maps a material name
that its items, track, corridor, roads and structures use to a definition (`material.use`), and one placed
object may take a definition of its own (`object.set_material`). Without either, everything looks as it did.

`MATERIAL_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py`
only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import BlobSpec, ErrorCode, MethodSpec, Stability


class MaterialImageDTO(msgspec.Struct, frozen=True):
    role: str  # "colour", "normal" or "roughness"
    sha256: str
    media_type: str  # "image/png" or "image/jpeg"
    width: int
    height: int
    bytes: int


class MaterialDTO(msgspec.Struct, frozen=True):
    sha256: str  # the definition's identity
    name: str
    base_colour: tuple[float, float, float]  # sRGB, 0 to 1; it multiplies the colour image
    roughness: float
    metallic: float
    opacity: float
    glow: float
    size_m: float  # the length one image covers
    mapping: str  # "world", "surface" or "item"
    licence: str
    source: str
    images: tuple[MaterialImageDTO, ...] = ()
    names: tuple[str, ...] = ()  # the material names of the project it stands in for
    objects: int = 0  # the placed objects that have it as their own, in every variant


class MaterialListResult(msgspec.Struct, frozen=True):
    materials: tuple[MaterialDTO, ...]  # by name
    overrides: dict[str, str]  # a material name to the SHA-256 of the definition that stands in for it
    names: tuple[str, ...]  # the names to offer for an override; any other name is taken too
    revision: int


class MaterialFileDTO(msgspec.Struct, frozen=True):
    role: str
    file: str  # the file's name in its folder
    media_type: str
    width: int
    height: int
    bytes: int


class MaterialInspectParams(msgspec.Struct, frozen=True):
    path: str  # an absolute path to a PNG or JPEG file, or to a folder of them


class MaterialInspectResult(msgspec.Struct, frozen=True):
    name: str  # a name for the material, from the files' names
    images: tuple[MaterialFileDTO, ...]
    ignored: tuple[str, ...] = ()  # the folder's images whose names give no role


class MaterialImportParams(msgspec.Struct, frozen=True):
    path: str
    licence: str
    source: str
    name: str = ""  # empty takes the name `material.inspect` gives; a name in use gets a number
    base_colour: tuple[float, float, float] = (1.0, 1.0, 1.0)
    roughness: float | None = None  # null: 1 with a roughness image, else 0.9
    metallic: float = 0.0
    opacity: float = 1.0
    glow: float = 0.0
    size_m: float = 1.0
    mapping: str = "world"


class MaterialImportResult(msgspec.Struct, frozen=True):
    sha256: str
    name: str
    stored: bool  # false when the project held the same material already
    revision: int


class MaterialSetParams(msgspec.Struct, frozen=True):
    sha256: str
    # each null keeps the material's own value
    name: str | None = None
    base_colour: tuple[float, float, float] | None = None
    roughness: float | None = None
    metallic: float | None = None
    opacity: float | None = None
    glow: float | None = None
    size_m: float | None = None
    mapping: str | None = None
    licence: str | None = None
    source: str | None = None
    drop_images: tuple[str, ...] = ()  # the roles whose image is removed


class MaterialSetResult(msgspec.Struct, frozen=True):
    sha256: str  # the changed definition's
    revision: int


class MaterialRemoveParams(msgspec.Struct, frozen=True):
    sha256: str


class MaterialRemoveResult(msgspec.Struct, frozen=True):
    names: tuple[str, ...]  # the names that look as they did again
    objects: int  # the objects that lost it
    revision: int


class MaterialUseParams(msgspec.Struct, frozen=True):
    name: str  # a material name, such as "ballast"
    sha256: str | None = None  # null removes the override


class MaterialUseResult(msgspec.Struct, frozen=True):
    overrides: dict[str, str]
    revision: int


class ObjectSetMaterialParams(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]
    sha256: str | None = None  # null removes the object's own
    name: str = "*"  # one of the object's material names, or "*" for all its parts


class ObjectSetMaterialResult(msgspec.Struct, frozen=True):
    ids: tuple[str, ...]  # the objects that changed
    revision: int


class MaterialImageParams(msgspec.Struct, frozen=True):
    sha256: str  # an image's, of a material of the project
    part: int = 0


class MaterialImageResult(msgspec.Struct, frozen=True):
    sha256: str
    media_type: str
    width: int
    height: int
    part: int
    parts: int  # the image's bytes come in this many parts, in order


_READ = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT)
_ERRORS = (*_READ, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

MATERIAL_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="material.list",
        summary=(
            "The project's materials with textures (T-278), by name: each definition's values, its images' "
            "sizes, the material names it stands in for and how many objects have it as their own, with the "
            "project's override map and the names to offer for one. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=MaterialListResult,
        errors=_READ,
    ),
    MethodSpec(
        name="material.inspect",
        summary=(
            "Read the images at an absolute `path` (T-278) without changing anything: a PNG or JPEG file, or "
            "a folder whose files are recognised by their endings, such as `bricks_color`, `bricks_normal` "
            "and `bricks_roughness`. Each image's role, size and dimensions, and a name for the material. An "
            "image over 4096 pixels a side or 16 MB, of another type, or broken is refused."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=MaterialInspectParams,
        result=MaterialInspectResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="material.import",
        summary=(
            "Make a material of the images `material.inspect` finds at `path` (T-278), as one undoable step. "
            "The images are stored unchanged, once by their content; the path is not kept. `size_m` is the "
            "length one image covers. `mapping` lays the images along the project's axes (`world`), along a "
            "corridor's stations and offsets (`surface`) or in an item's own frame (`item`). A licence and a "
            "source line are required."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=MaterialImportParams,
        result=MaterialImportResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="material.set",
        summary=(
            "Change a material's values (T-278); a value left out stays. The changed definition replaces the "
            "old one everywhere the project uses it, in one undo step."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=MaterialSetParams,
        result=MaterialSetResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="material.remove",
        summary=(
            "Remove a material (T-278). What used it looks as it did without it; undo brings the material "
            "and its uses back."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=MaterialRemoveParams,
        result=MaterialRemoveResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="material.use",
        summary=(
            "Let a material of the project stand in for a material name (T-278), such as `ballast`, "
            "`asphalt`, `concrete` or `sleeper`, wherever the project draws it; null removes the override."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=MaterialUseParams,
        result=MaterialUseResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="object.set_material",
        summary=(
            "Give placed objects a material of the project as their own (T-278), for all their parts or for "
            "one of their material names; it goes before the project's override. Null removes it."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=True,
        params=ObjectSetMaterialParams,
        result=ObjectSetMaterialResult,
        errors=_ERRORS,
    ),
    MethodSpec(
        name="material.image",
        summary=(
            "One part of an image's bytes, as they were imported (T-278): a PNG or a JPEG, for the client to "
            "decode. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=MaterialImageParams,
        result=MaterialImageResult,
        blobs=(BlobSpec("data", "|u1", "(n,)", "the part's bytes"),),
        errors=_ERRORS,
    ),
)
