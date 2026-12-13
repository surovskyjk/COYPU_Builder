"""The placement caches of a project (T-191, ADR 0022 §7): parsed definitions by SHA-256, flattened
definitions by their inputs, and instance meshes by mesh key, least recently used first.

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
from collections.abc import Callable, Hashable
from dataclasses import dataclass

import numpy as np

from coypu_design.placement.assembly import Definitions, Flattened
from coypu_design.placement.item import Item
from coypu_design.placement.primitives import item_mesh
from coypu_design.placement.snap import Seed, seed_of
from coypu_kernel.geometry.alignment import Alignment

MESH_BYTES = 128 * 1024 * 1024
FLATTENED = 512
DEFINITIONS = 1024

Parameters = tuple[tuple[str, float], ...]
FlatKey = tuple[str, Parameters, tuple[tuple[str, str], ...]]


def mesh_key(item_hash: str, parameters: Parameters) -> str:
    """The key of an item's mesh for its parameters (every value SI, sorted by name)."""
    text = json.dumps([item_hash, [[name, float(value)] for name, value in sorted(parameters)]])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, eq=False)
class MeshArrays:
    """One instance mesh as the wire carries it, in the item's frame."""

    item_hash: str
    positions: np.ndarray  # (n, 3) <f4
    normals: np.ndarray  # (n, 3) <f4
    indices: np.ndarray  # (m,) <u4
    material: np.ndarray  # (m / 3,) <u2
    materials: tuple[str, ...]

    @property
    def nbytes(self) -> int:
        return int(self.positions.nbytes + self.normals.nbytes + self.indices.nbytes + self.material.nbytes)


def mesh_arrays(item: Item, parameters: Parameters) -> MeshArrays:
    mesh = item_mesh(item.resolve(dict(parameters)))
    return MeshArrays(
        item.sha256,
        np.ascontiguousarray(mesh.positions, dtype="<f4"),
        np.ascontiguousarray(mesh.normals, dtype="<f4"),
        np.ascontiguousarray(mesh.triangles.reshape(-1), dtype="<u4"),
        np.ascontiguousarray(mesh.material, dtype="<u2"),
        tuple(mesh.materials),
    )


class PlacementCache:
    def __init__(self, mesh_bytes: int = MESH_BYTES) -> None:
        self.lock = threading.Lock()
        self._mesh_bytes = mesh_bytes
        self._definitions: OrderedDict[str, Definitions] = OrderedDict()
        self._flattened: OrderedDict[FlatKey, Flattened] = OrderedDict()
        self._meshes: OrderedDict[str, MeshArrays] = OrderedDict()
        self._held = 0
        self._inputs: dict[str, tuple[str, Parameters]] = {}
        # A track's snapping samples by design id, with the alignment they were taken from
        self._seeds: dict[str, tuple[Alignment, Seed]] = {}
        # What a name resolves to, by the name, the recorded refs and the project's definitions
        self._placeables: OrderedDict[Hashable, object] = OrderedDict()
        self.built = 0  # meshes built, for the tests of the cache
        # The newest `object.preview` sequence number: a preview a newer one supersedes is dropped (T-191)
        self.preview_seq = 0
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

    def key_for(self, item_hash: str, parameters: Parameters) -> str:
        key = mesh_key(item_hash, parameters)
        with self.lock:
            self._inputs.setdefault(key, (item_hash, parameters))
        return key

    def inputs(self, key: str) -> tuple[str, Parameters] | None:
        with self.lock:
            return self._inputs.get(key)

    def mesh(self, key: str, item: Item, parameters: Parameters) -> MeshArrays:
        with self.lock:
            found = self._meshes.get(key)
            if found is not None:
                self._meshes.move_to_end(key)
                return found
        arrays = mesh_arrays(item, parameters)
        with self.lock:
            if key not in self._meshes:
                self._meshes[key] = arrays
                self._held += arrays.nbytes
                self.built += 1
            while self._held > self._mesh_bytes and len(self._meshes) > 1:
                _, dropped = self._meshes.popitem(last=False)
                self._held -= dropped.nbytes
            return self._meshes.get(key, arrays)
