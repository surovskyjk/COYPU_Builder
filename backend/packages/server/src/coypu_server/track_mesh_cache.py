"""The baked track-mesh chunks of a project, least recently used first (T-185).

An entry is keyed by the content of the alignment it was baked from, the chunk length, the sample spacing and
the base point. The content is the design's content hash (`design_key`) for a design, and the hash of the
alignment's stored form for an import. An edit changes the content, so a chunk baked before it is never
served after it, while an undo that restores a design finds the chunks it had. The chunk layouts (the chunk
list) are kept the same way. A bake runs on a worker thread, so every access is guarded by a lock.

The station ranges the junctions on a track occupy (T-187) are part of the key: a layout is keyed by all of
them, and a chunk by those that overlap it, so placing a junction re-bakes only the chunks its extent touches.
So are the rail profiles of the track's ranges (T-279) and what its sections' beds are made from (T-320), a
chunk's those of the stretches it reaches into.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

import numpy as np

from coypu_document.codec import encode
from coypu_kernel.geometry.alignment import Alignment

CHUNK_BYTES = 128 * 1024 * 1024
"""The most the baked chunks hold: both tracks of the Kralupy double of 18 km, 146 chunks of 250 m on their
sections' beds, take 80 MB, and what an edit bakes again has to fit beside them."""
LAYOUTS = 16
CONTENT_KEYS = 32

type Ranges = tuple[tuple[float, float], ...]
type Rails = tuple[tuple[object, ...], ...]
type LayoutKey = tuple[str, float, float, tuple[float, float, float], Ranges, Rails]


def layout_key(
    content_key: str,
    chunk_length_m: float,
    spacing_m: float,
    base: tuple[float, float, float],
    excluded: Ranges = (),
    rails: Rails = (),
) -> LayoutKey:
    return (content_key, float(chunk_length_m), float(spacing_m), base, excluded, rails)


def design_content_key(key: str) -> str:
    return f"design:{key}"


def alignment_content_key(alignment: Alignment) -> str:
    """The content hash of an imported alignment: the SHA-256 of its stored form (the project codec's), its
    arrays included."""
    obj, blobs = encode(alignment)
    digest = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    for name in sorted(blobs):
        array = blobs[name]
        digest.update(f"{name}:{array.dtype.str}:{array.shape}".encode())
        digest.update(np.ascontiguousarray(array).tobytes())
    return f"alignment:{digest.hexdigest()}"


def _blob_bytes(blobs: dict[str, np.ndarray]) -> int:
    return sum(int(array.nbytes) for array in blobs.values())


class TrackMeshCache:
    """The layouts and the baked chunks of the track meshes, by `LayoutKey`, least recently used first."""

    def __init__(self, chunk_bytes: int = CHUNK_BYTES, layouts: int = LAYOUTS) -> None:
        self._chunk_limit = chunk_bytes
        self._layout_limit = layouts
        self._layouts: OrderedDict[LayoutKey, Any] = OrderedDict()
        self._chunks: OrderedDict[tuple[LayoutKey, int], dict[str, np.ndarray]] = OrderedDict()
        self._bytes = 0
        # An imported alignment's content key, by the alignment object, which the entry holds so its id is
        # never reused while the entry lives.
        self._content: OrderedDict[int, tuple[Alignment, str]] = OrderedDict()
        self._beds: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._lock = threading.Lock()

    def beds[T](self, key: tuple[Any, ...], build: Callable[[], T]) -> T:
        """The section beds of a track under `key`, read by `build` when they are not held (T-320)."""
        with self._lock:
            held = self._beds.get(key)
        if held is not None:
            return held
        built = build()
        with self._lock:
            self._beds[key] = built
            while len(self._beds) > LAYOUTS:
                self._beds.popitem(last=False)
        return built

    def content_key(self, alignment: Alignment) -> str:
        with self._lock:
            held = self._content.get(id(alignment))
            if held is not None and held[0] is alignment:
                self._content.move_to_end(id(alignment))
                return held[1]
        key = alignment_content_key(alignment)
        with self._lock:
            self._content[id(alignment)] = (alignment, key)
            self._content.move_to_end(id(alignment))
            while len(self._content) > CONTENT_KEYS:
                self._content.popitem(last=False)
        return key

    def layout[T](self, key: LayoutKey, build: Callable[[], T]) -> T:
        """The layout under `key`, built by `build` and kept when it is not held."""
        with self._lock:
            held = self._layouts.get(key)
            if held is not None:
                self._layouts.move_to_end(key)
                return held
        built = build()
        with self._lock:
            self._layouts[key] = built
            self._layouts.move_to_end(key)
            while len(self._layouts) > self._layout_limit:
                self._layouts.popitem(last=False)
        return built

    def chunk(
        self, key: LayoutKey, chunk_index: int, build: Callable[[], dict[str, np.ndarray]]
    ) -> dict[str, np.ndarray]:
        """The blobs of chunk `chunk_index` under `key`, baked by `build` and kept when they are not held."""
        entry = (key, chunk_index)
        with self._lock:
            held = self._chunks.get(entry)
            if held is not None:
                self._chunks.move_to_end(entry)
                return held
        built = build()
        with self._lock:
            previous = self._chunks.pop(entry, None)
            if previous is not None:
                self._bytes -= _blob_bytes(previous)
            self._chunks[entry] = built
            self._bytes += _blob_bytes(built)
            while self._bytes > self._chunk_limit and len(self._chunks) > 1:
                _, dropped = self._chunks.popitem(last=False)
                self._bytes -= _blob_bytes(dropped)
        return built

    def chunk_count(self) -> int:
        """How many baked chunks the cache holds (for tests and the bound)."""
        with self._lock:
            return len(self._chunks)

    def held_bytes(self) -> int:
        with self._lock:
            return self._bytes
