"""The readers of a `reality_mesh` source (T-319): `.obj` with its materials and pictures, and `.glb`.

Both give one object per file, a `RealityMesh` record, and leave the triangles in this computer's cache of
display tiles (`build.ensure_tiles`). The files a mesh needs, its companions, lie beside it in its folder.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis.realitymesh import glb_mesh, obj_mesh
from coypu_io_gis.realitymesh.build import GLB, OBJ, UP_AXIS, ensure_tiles, tiles_key
from coypu_io_gis.realitymesh.placing import (
    INSERTION,
    METADATA,
    landing,
    local_system,
    offset_beside,
    place_of,
)
from coypu_io_gis.realitymesh.raw import turned
from coypu_io_gis.realitymesh.store import TileStore
from coypu_io_gis.sources.registry import (
    CrsTransform,
    ImportedObject,
    InspectReport,
    SourcePlace,
    content_digest,
)
from coypu_io_gis.sources.runner import note, resolve_transform
from coypu_io_gis.sources.warned import reported, warned
from coypu_io_gis.tile_cache import Stamps, stamps
from coypu_kernel.crs import ProjectCRS
from coypu_model.realitymesh import RealityMesh
from coypu_model.sources import ImportSettings, SourceKind

OBJ_FORMAT_ID = "obj-mesh"
GLB_FORMAT_ID = "glb-mesh"
FORMS = {OBJ_FORMAT_ID: OBJ, GLB_FORMAT_ID: GLB}
_SNIFF_BYTES = 65_536
_OBJ_WORDS = (b"v", b"vt", b"vn", b"f", b"mtllib", b"usemtl", b"o", b"g", b"s")
UNREAD = (
    "vertical_crs",
    "display_resolution_m",
    "surface_model",
    "layers",
    "height_attribute",
    "floors_attribute",
    "near_band_m",
    "tree_spacing_m",
    "opacity",
    "point_classes",
    "nodata",
)


@dataclass(frozen=True)
class _Files:
    """The mesh and its companions, each with its digest, and their bytes together."""

    listed: tuple[tuple[str, str], ...]
    size: int
    seen: Stamps  # from before the files were hashed

    @property
    def digest(self) -> str:
        return hashlib.sha256("".join(digest for _name, digest in self.listed).encode("ascii")).hexdigest()


class _MeshReader:
    format_id: str
    READING_VERSION = 2  # what this reader makes of a file; bump it when that changes (T-181)
    UNREAD_SETTINGS = UNREAD
    kinds = frozenset({SourceKind.REALITY_MESH})
    suffixes: tuple[str, ...]
    native_order = "EN"

    def _parts(self, path: Path) -> tuple[Path, ...]:
        raise NotImplementedError

    def _glance(self, path: Path) -> tuple[tuple[np.ndarray, np.ndarray], dict[str, int]]:
        raise NotImplementedError

    def companions(self, path: Path) -> tuple[Path, ...]:
        """The files beside the mesh that change how it is read: its materials, its pictures and the file with
        its offset."""
        path = Path(path)
        offset = offset_beside(path)
        return (*self._parts(path), *(() if offset is None else (offset.path,)))

    def _files(self, path: Path) -> _Files:
        members = [path, *self.companions(path)]
        seen = stamps(members)
        return _Files(
            tuple(
                (member.name.lower() if at else "", content_digest(member))
                for at, member in enumerate(members)
            ),
            sum(member.stat().st_size for member in members),
            seen,
        )

    def _still(self, path: Path, files: _Files) -> bool:
        """Whether the mesh has the companions it had, and each is the file that `files` hashed."""
        try:
            return stamps([path, *self.companions(path)]) == files.seen
        except (OSError, ValueError):
            return False

    def inspect(self, path: Path) -> InspectReport:
        path = Path(path)
        offset = offset_beside(path)
        (low, high), counts = self._glance(path)
        middle = turned(np.array([(low + high) / 2]), UP_AXIS[FORMS[self.format_id]])[0]
        place = place_of(offset, middle.tolist())
        crs = None if offset is None else offset.crs
        warnings = [] if place.how == INSERTION or crs is not None else [warned("realitymesh.crs_unnamed")]
        local = local_system(path)
        if offset is None and local is not None:
            warnings.append(warned("realitymesh.local_system", name=METADATA, crs=local))
        return InspectReport(
            format_id=self.format_id,
            kind=SourceKind.REALITY_MESH,
            declared_crs=crs,
            extent=None,
            counts=counts,
            suggested=ImportSettings(horizontal_crs=crs),
            licence_hint=None,
            place=place,
            **reported(warnings),
        )

    def placed(self, path: Path, settings: ImportSettings, project_crs: ProjectCRS) -> SourcePlace:
        """How `settings` place the mesh, and where: the point `inspect` cannot know, since it follows the
        unit, the up axis, the coordinate order and the insertion point. In the import's horizontal system."""
        path = Path(path)
        (low, high), _counts = self._glance(path)
        axis = settings.up_axis or UP_AXIS[FORMS[self.format_id]]
        middle = turned(np.array([(low + high) / 2]), axis)[0]
        offset = offset_beside(path)
        place = place_of(offset, middle.tolist(), settings.linear_unit_m)
        declared = None if offset is None else offset.crs
        if settings.horizontal_crs is None and declared is None:
            return place
        transform = resolve_transform(settings, declared, project_crs, None, native_order=self.native_order)
        return landing(place, offset, settings, transform, path.name, middle)

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        path = Path(path)
        files = self._files(path)
        key = tiles_key(files.listed, settings, transform, clip_polygon)
        form = FORMS[self.format_id]
        found = ensure_tiles(
            path,
            path.name,
            form,
            key,
            files.size,
            settings,
            transform,
            clip_polygon,
            lambda: self._still(path, files),
        )
        if found is None:
            note(warned("realitymesh.outside_clip", name=path.stem))
            return
        yield ImportedObject(path.stem, files.digest, found.mesh)


class ObjMeshReader(_MeshReader):
    """An `.obj` file with its `.mtl` libraries and pictures."""

    format_id = OBJ_FORMAT_ID
    suffixes = (".obj",)

    def _parts(self, path: Path) -> tuple[Path, ...]:
        return obj_mesh.companions_of(path)

    def _glance(self, path: Path) -> tuple[tuple[np.ndarray, np.ndarray], dict[str, int]]:
        seen = obj_mesh.glance(path)
        return seen.bounds, seen.counts

    def sniff(self, path: Path) -> bool:
        path = Path(path)
        if path.suffix.lower() != ".obj":
            return False
        with path.open("rb") as handle:
            head = handle.read(_SNIFF_BYTES)
        lines = [line.split(None, 1) for line in head.splitlines()[:-1] or [head]]
        words = [line[0] for line in lines if line and not line[0].startswith(b"#")]
        return bool(words) and words[0] in _OBJ_WORDS


class GlbMeshReader(_MeshReader):
    """A `.glb` file, which holds its pictures itself."""

    format_id = GLB_FORMAT_ID
    suffixes = (".glb",)

    def _parts(self, path: Path) -> tuple[Path, ...]:
        return ()

    def _glance(self, path: Path) -> tuple[tuple[np.ndarray, np.ndarray], dict[str, int]]:
        return glb_mesh.glance(path)

    def sniff(self, path: Path) -> bool:
        with Path(path).open("rb") as handle:
            return handle.read(4) == b"glTF"


def remake_tiles(
    paths: Sequence[Path],
    content_hash: str,
    mesh: RealityMesh,
    format_id: str,
    settings: ImportSettings,
    transform: CrsTransform,
    clip_polygon: object | None,
) -> TileStore | None:
    """The display tiles of a mesh that this computer's cache does not hold, made again from its source's
    files. They keep the name the project knows them by. None when no file is the one the mesh was read from:
    a linked file may have changed since. The rest is as `ensure_tiles`."""
    reader = ObjMeshReader() if format_id == OBJ_FORMAT_ID else GlbMeshReader()
    for path in paths:
        files = reader._files(path)
        if files.digest == content_hash:
            form = FORMS[format_id]
            return ensure_tiles(
                path,
                path.name,
                form,
                mesh.key,
                files.size,
                settings,
                transform,
                clip_polygon,
                lambda at=path, was=files: reader._still(at, was),
            )
    return None
