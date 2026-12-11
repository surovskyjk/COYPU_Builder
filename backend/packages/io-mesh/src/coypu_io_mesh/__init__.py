"""Mesh baking. The public names load on first use: the repair worker is a child process that imports this
package, and an eager import of the sweep and track modules would bring SciPy and pyproj into its start-up
(T-163, item 8)."""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS = {
    "MeshChunk": "coypu_io_mesh.track",
    "Profile": "coypu_io_mesh.profiles",
    "ballast_profile": "coypu_io_mesh.profiles",
    "bake_track_mesh": "coypu_io_mesh.track",
    "rail_profile": "coypu_io_mesh.profiles",
    "sweep_profile": "coypu_io_mesh.sweep",
    "tube_indices": "coypu_io_mesh.sweep",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_EXPORTS})
