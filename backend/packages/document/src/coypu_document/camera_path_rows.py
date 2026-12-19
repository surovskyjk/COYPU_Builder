"""The `camera_path` design rows (T-235 Part B, ADR 0025 §4, ADR 0014 §5).

A camera path is a design row of a variant: an `entity` row of the kind `camera_path` with a variant, a
lineage and the status `new`. Its `data` is canonical JSON (sorted keys, no NaN), so the same path always
gives the same bytes and an undo restores its row byte for byte:

    {"spec": <the checked spec, coypu_design.camera_path.spec_data>, "track_is_design": <bool>}

`track_is_design` says whether an `along_track` path rides an alignment design (a design row of the same
variant) rather than an imported alignment. A variant copy moves a path that rides a design onto the copy of
that design (`design_tables.copy_id`), and leaves a path on an imported alignment, or on a run, as it is.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any, Final

from coypu_design.camera_path import ALONG_TRACK, CameraPathSpec, spec_data, spec_of
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable
from coypu_document.message_keys import MESSAGES
from coypu_kernel.messages import keyed

KIND: Final = "camera_path"
KINDS: Final = frozenset({KIND})


@dataclass(frozen=True)
class CameraPathRecord:
    spec: CameraPathSpec
    track_is_design: bool = False


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def record_text(record: CameraPathRecord) -> str:
    return canonical({"spec": spec_data(record.spec), "track_is_design": record.track_is_design})


def record_of(data: str) -> CameraPathRecord:
    """The record a row's `data` holds. A row that is not a camera path record is refused with a keyed
    `MessageError` (a `ValueError`); a text that is not JSON raises `ValueError` too."""
    raw = json.loads(data)
    if not isinstance(raw, dict) or not isinstance(raw.get("track_is_design", False), bool):
        raise keyed(MESSAGES, "camera_path.row_shape")
    return CameraPathRecord(spec=spec_of(raw.get("spec")), track_is_design=bool(raw.get("track_is_design")))


def copy_camera_path_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of a path in another variant: a path that rides an alignment design rides the copy of that
    design, which the same variant copy makes."""
    record = record_of(row.data)
    track = record.spec.along_track
    if record.spec.kind != ALONG_TRACK or track is None or not record.track_is_design:
        return replace(row, id=new_id, variant_id=variant_id)
    moved = replace(track, alignment_id=design_tables.copy_id(variant_id, track.alignment_id))
    data = record_text(replace(record, spec=replace(record.spec, along_track=moved)))
    return replace(row, id=new_id, variant_id=variant_id, data=data)


CAMERA_PATH_TABLE: Final = DesignTable(
    name=KIND,
    kinds=KINDS,
    copy_row=copy_camera_path_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(KINDS),
)

if all(table.name != CAMERA_PATH_TABLE.name for table in design_tables.registered()):
    design_tables.register(CAMERA_PATH_TABLE)
