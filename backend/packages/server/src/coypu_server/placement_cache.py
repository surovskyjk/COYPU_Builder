"""The placement caches of a project (T-191, ADR 0022 §7): parsed definitions by SHA-256, flattened
definitions by their inputs, and instance meshes by mesh key, least recently used first. Beside each mesh key
it keeps the item's local bounds (T-203): one box per primitive in the item's frame, which the gauge and clash
checks place by each object's pose.

A mesh key is the SHA-256 of an item's hash and the SI value of each of its parameters, so the same item with
the same parameters is meshed once, however many objects show it, and an undo that restores a parameter finds
its mesh again. The key is kept with its inputs, so `object.mesh` can build a mesh that was evicted. Meshes
are built on worker threads too, so every access holds the lock.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping
from dataclasses import dataclass, field

import numpy as np

from coypu_design.checks.objects import LocalBox, item_bounds, points_bounds
from coypu_design.placement.assembly import Definitions, Flattened
from coypu_design.placement.item import Item, ParamValue, Primitive
from coypu_design.placement.pose import as_matrix
from coypu_design.placement.primitives import item_mesh
from coypu_design.placement.snap import Seed, seed_of
from coypu_io_model.mesh_blob import MeshBlob
from coypu_kernel.geometry.alignment import Alignment

MESH_BYTES = 128 * 1024 * 1024
BOUNDS = 4096
MODEL_BYTES = 256 * 1024 * 1024
FLATTENED = 512
DEFINITIONS = 1024

Parameters = tuple[tuple[str, ParamValue], ...]
FlatKey = tuple[str, Parameters, tuple[tuple[str, str], ...]]


def mesh_key(item_hash: str, parameters: Parameters) -> str:
    """The key of an item's mesh for its parameters (every number SI, a text as it is, sorted by name)."""
    values = [[name, v if isinstance(v, str) else float(v)] for name, v in sorted(parameters)]
    text = json.dumps([item_hash, values])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, eq=False)
class MeshArrays:
    """One instance mesh as the wire carries it, in the item's frame. `colors` holds the base colour of each
    material an imported model defines (T-192)."""

    item_hash: str
    positions: np.ndarray  # (n, 3) <f4
    normals: np.ndarray  # (n, 3) <f4
    indices: np.ndarray  # (m,) <u4
    material: np.ndarray  # (m / 3,) <u2
    materials: tuple[str, ...]
    colors: Mapping[str, tuple[float, float, float, float]] = field(default_factory=dict)

    @property
    def nbytes(self) -> int:
        return int(self.positions.nbytes + self.normals.nbytes + self.indices.nbytes + self.material.nbytes)


ModelLoader = Callable[[str], MeshBlob]
"""The mesh blob of an imported model by its SHA-256 (T-192); raises `ProtocolError` when it is missing."""


def _model_part(primitive: Primitive, blob: MeshBlob) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A model's float32 positions and normals in the item's frame, and its triangles wound clockwise from
    outside, as the primitives' are. A model with the identity transform is served exactly as its blob holds
    it."""
    matrix = as_matrix(primitive.transform)
    triangles = blob.indices[:, [0, 2, 1]]
    if np.array_equal(matrix, np.eye(4)):
        return blob.positions, blob.normals, triangles
    rotation = matrix[:3, :3]
    positions = blob.positions.astype(np.float64) @ rotation.T + matrix[:3, 3]
    normals = blob.normals.astype(np.float64) @ np.linalg.inv(rotation)
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, length, out=np.zeros_like(normals), where=length > 0.0)
    if np.linalg.det(rotation) < 0.0:
        triangles = blob.indices
    return positions.astype("<f4"), normals.astype("<f4"), triangles


def mesh_arrays(item: Item, parameters: Parameters, models: ModelLoader | None = None) -> MeshArrays:
    """An item's mesh: its primitives, then each imported model its geometry names (T-192)."""
    resolved = item.resolve(dict(parameters))
    mesh = item_mesh(resolved)
    positions = [np.asarray(mesh.positions, dtype="<f4")]
    normals = [np.asarray(mesh.normals, dtype="<f4")]
    triangles = [np.asarray(mesh.triangles, dtype=np.int64).reshape(-1, 3)]
    material = [np.asarray(mesh.material, dtype=np.int64)]
    materials = list(mesh.materials)
    colors: dict[str, tuple[float, float, float, float]] = {}
    offset = len(mesh.positions)
    for primitive in resolved.primitives:
        if primitive.kind != "model" or models is None:
            continue
        blob = models(primitive.sha256)
        pos, nrm, tri = _model_part(primitive, blob)
        slots = []
        for entry in blob.materials:
            if entry.name not in materials:
                materials.append(entry.name)
            colors.setdefault(entry.name, entry.rgba)
            slots.append(materials.index(entry.name))
        positions.append(pos)
        normals.append(nrm)
        triangles.append(np.asarray(tri, dtype=np.int64) + offset)
        material.append(np.asarray(slots, dtype=np.int64)[blob.material_index])
        offset += len(pos)
    return MeshArrays(
        item.sha256,
        np.ascontiguousarray(np.vstack(positions), dtype="<f4"),
        np.ascontiguousarray(np.vstack(normals), dtype="<f4"),
        np.ascontiguousarray(np.vstack(triangles).reshape(-1), dtype="<u4"),
        np.ascontiguousarray(np.concatenate(material), dtype="<u2"),
        tuple(materials),
        colors,
    )


def local_bounds(
    item: Item, parameters: Parameters, models: ModelLoader | None = None
) -> tuple[LocalBox, ...]:
    """An item's bounds for its parameters: one box per primitive in the item's frame. A procedural
    primitive's come from its resolved values (`checks.objects.item_bounds`); an imported model's from its
    blob's positions, in the frame its transform places (none when its blob cannot be read)."""
    resolved = item.resolve(dict(parameters))
    found = list(item_bounds(resolved))
    for primitive in resolved.primitives:
        if primitive.kind != "model" or models is None:
            continue
        blob = models(primitive.sha256)
        bounds = points_bounds(np.asarray(blob.positions, dtype=np.float64), primitive.transform)
        if bounds is not None:
            found.append(bounds)
    return tuple(found)


class PlacementCache:
    def __init__(self, mesh_bytes: int = MESH_BYTES) -> None:
        self.lock = threading.Lock()
        self._mesh_bytes = mesh_bytes
        self._definitions: OrderedDict[str, Definitions] = OrderedDict()
        self._flattened: OrderedDict[FlatKey, Flattened] = OrderedDict()
        self._meshes: OrderedDict[str, MeshArrays] = OrderedDict()
        # Each mesh key's item bounds (T-203), least recently used first
        self._bounds: OrderedDict[str, tuple[LocalBox, ...]] = OrderedDict()
        self._held = 0
        self._inputs: dict[str, tuple[str, Parameters]] = {}
        # Imported models' mesh blobs by SHA-256 (T-192), least recently used first
        self._models: OrderedDict[str, MeshBlob] = OrderedDict()
        self._model_bytes = 0
        # A track's snapping samples by design id, with the alignment they were taken from
        self._seeds: dict[str, tuple[Alignment, Seed]] = {}
        # What a name resolves to, by the name, the recorded refs and the project's definitions
        self._placeables: OrderedDict[Hashable, object] = OrderedDict()
        self.built = 0  # meshes built, for the tests of the cache
        # The newest `object.preview` sequence number: a preview a newer one supersedes is dropped (T-191)
        self.preview_seq = 0
        # The newest `generator.preview` sequence number, coalesced the same way under the same lock (T-193)
        self.generator_seq = 0
        # The newest `assembly.preview` sequence number, coalesced the same way under the same lock (T-194)
        self.assembly_seq = 0
        self.preview_lock = asyncio.Lock()

    def definition(self, sha256: str, parse: Callable[[], Definitions]) -> Definitions:
        with self.lock:
            found = self._definitions.get(sha256)
            if found is not None:
                self._definitions.move_to_end(sha256)
                return found
        parsed = parse()
        with self.lock:
            self._definitions[sha256] = parsed
            while len(self._definitions) > DEFINITIONS:
                self._definitions.popitem(last=False)
        return parsed

    def flattened(self, key: FlatKey, build: Callable[[], Flattened]) -> Flattened:
        with self.lock:
            found = self._flattened.get(key)
            if found is not None:
                self._flattened.move_to_end(key)
                return found
        flat = build()
        with self.lock:
            self._flattened[key] = flat
            while len(self._flattened) > FLATTENED:
                self._flattened.popitem(last=False)
        return flat

    def seed(self, design_id: str, alignment: Alignment) -> Seed:
        """The snapping samples of a design's alignment; taken again when the alignment is a new one."""
        with self.lock:
            found = self._seeds.get(design_id)
            if found is not None and found[0] is alignment:
                return found[1]
        seed = seed_of(alignment)
        with self.lock:
            self._seeds[design_id] = (alignment, seed)
        return seed

    def placeable[T](self, key: Hashable, build: Callable[[], T]) -> T:
        with self.lock:
            found = self._placeables.get(key)
            if found is not None:
                self._placeables.move_to_end(key)
                return found  # type: ignore[return-value]
        built = build()
        with self.lock:
            self._placeables[key] = built
            while len(self._placeables) > FLATTENED:
                self._placeables.popitem(last=False)
        return built

    def keep_model(self, blob: MeshBlob) -> MeshBlob:
        """Holds a model's blob, dropping the least recently used ones over `MODEL_BYTES` (never the last)."""
        with self.lock:
            if blob.sha256 not in self._models:
                self._models[blob.sha256] = blob
                self._model_bytes += len(blob.data)
            self._models.move_to_end(blob.sha256)
            while self._model_bytes > MODEL_BYTES and len(self._models) > 1:
                _, dropped = self._models.popitem(last=False)
                self._model_bytes -= len(dropped.data)
            return self._models.get(blob.sha256, blob)

    def model(self, sha256: str, load: Callable[[], MeshBlob]) -> MeshBlob:
        with self.lock:
            found = self._models.get(sha256)
            if found is not None:
                self._models.move_to_end(sha256)
                return found
        return self.keep_model(load())

    def key_for(self, item_hash: str, parameters: Parameters) -> str:
        key = mesh_key(item_hash, parameters)
        with self.lock:
            self._inputs.setdefault(key, (item_hash, parameters))
        return key

    def inputs(self, key: str) -> tuple[str, Parameters] | None:
        with self.lock:
            return self._inputs.get(key)

    def mesh(
        self, key: str, item: Item, parameters: Parameters, models: ModelLoader | None = None
    ) -> MeshArrays:
        with self.lock:
            found = self._meshes.get(key)
            if found is not None:
                self._meshes.move_to_end(key)
                return found
        arrays = mesh_arrays(item, parameters, models)
        with self.lock:
            if key not in self._meshes:
                self._meshes[key] = arrays
                self._held += arrays.nbytes
                self.built += 1
            while self._held > self._mesh_bytes and len(self._meshes) > 1:
                _, dropped = self._meshes.popitem(last=False)
                self._held -= dropped.nbytes
            return self._meshes.get(key, arrays)

    def bounds(
        self, key: str, item: Item, parameters: Parameters, models: ModelLoader | None = None
    ) -> tuple[LocalBox, ...]:
        """The item's local bounds for its parameters, kept by mesh key beside its mesh (T-203)."""
        with self.lock:
            found = self._bounds.get(key)
            if found is not None:
                self._bounds.move_to_end(key)
                return found
        bounds = local_bounds(item, parameters, models)
        with self.lock:
            self._bounds[key] = bounds
            while len(self._bounds) > BOUNDS:
                self._bounds.popitem(last=False)
        return bounds
