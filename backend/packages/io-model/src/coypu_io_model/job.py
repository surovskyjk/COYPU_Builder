"""The import of one model file, the target the server runs in its killable worker (T-192, T-163).

`import_blob` reads the file by its suffix, maps it to the project's z-up metres and returns the mesh blob's
bytes, the one value that crosses the worker's pipe. A refusal is raised as a `ValueError` whose text is the
refusal's key, arguments and sentence (`errors.refusal_text`), so the parent gives the client the same key.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final

from coypu_io_model import axes, errors, gltf, ifc_elements, mesh_blob, obj
from coypu_io_model.errors import ModelError
from coypu_io_model.mesh import ModelMesh
from coypu_kernel.cancel import CancelToken

FORMATS: Final = {".gltf": "gltf", ".glb": "gltf", ".obj": "obj", ".ifc": "ifc"}
DEFAULT_UP: Final = {"gltf": "y", "obj": "y", "ifc": "z"}


def format_of(path: Path) -> str:
    found = FORMATS.get(Path(path).suffix.lower())
    if found is None:
        raise ModelError(
            errors.FORMAT,
            f"'{Path(path).name}' is not a model this import reads (glTF, GLB, OBJ or IFC)",
            suffix=Path(path).suffix.lower()[:16],
        )
    return found


def read_model(
    path: Path,
    up_axis: str | None = None,
    unit: float | None = None,
    ifc_guid: str | None = None,
    ifc_classes: Sequence[str] = (),
    token: CancelToken | None = None,
) -> ModelMesh:
    """The model in the project's z-up metres. `up_axis` and `unit` override the format's own (glTF: y up,
    metres; OBJ: y up, metres; IFC: z up, metres)."""
    path = Path(path)
    kind = format_of(path)
    up = axes.check_up_axis(DEFAULT_UP[kind] if up_axis is None else up_axis)
    scale = axes.check_unit(1.0 if unit is None else unit)
    if kind == "gltf":
        source = gltf.read_gltf(path, token)
    elif kind == "obj":
        source = obj.read_obj(path, token)
    else:
        elements = ifc_elements.read_ifc_elements(
            path, ifc_guid, tuple(ifc_classes) or ifc_elements.DEFAULT_CLASSES, token
        )
        source = ifc_elements.join_elements(elements)
    return axes.to_project(source, up, scale)


def import_blob(
    path: str,
    up_axis: str | None = None,
    unit: float | None = None,
    ifc_guid: str | None = None,
    ifc_classes: tuple[str, ...] = (),
) -> bytes:
    """The mesh blob of the model at `path`. Every refusal is a `ValueError` carrying its key."""
    try:
        return mesh_blob.encode(read_model(Path(path), up_axis, unit, ifc_guid, ifc_classes))
    except ModelError as exc:
        raise ValueError(errors.refusal_text(exc)) from None
