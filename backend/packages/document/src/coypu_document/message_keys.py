"""The keyed sentences of coypu_document (ADR 0019, T-210): the refusals of its rows and of a project setting.

Each key is a stable dotted name and its template holds the English of the sentence; `{name}` fields are the
named arguments, with raw values. The server sends them on the wire through
`coypu_server.message_keys.refusal`.
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "setting.unknown_key": "'{name}' is not a project setting",
    "setting.bad_value": "the project setting '{name}' takes {expected}",
    "sheet.row_shape": "the sheet row is not valid: {what}",
    # T-285: a design row's track category and station ranges
    "design.category_shape": "the track category must be a text",
    "design.station_range_shape": "a station range must hold its start and its end",
    "design.station_ranges_order": "the station ranges must run upwards and not overlap",
    "review.record": "a review topic is not a record",
    "review.bad_id": "a review topic's id is not a UUID",
    "review.bad_origin": "'{origin}' is not a topic origin",
    "review.lists": "a topic's viewpoints and comments are not lists",
    "review.not_text": "'{name}' is not text",
    "review.not_finite": "'{name}' is not a finite number",
    "review.not_list": "'{name}' is not a list",
    "review.not_vector": "'{name}' is not three numbers",
    "review.not_record": "{what} is not a record",
    "review.camera_kind": "'{kind}' is not a camera kind",
    "review.bad_sha": "a snapshot is not a SHA-256",
    # T-235 B: the camera path rows
    "cable.row_shape": "a cable row's '{name}' is not what it must hold",
    "drainage.row_shape": "a drainage row's '{name}' is not what it must hold",
    "camera_path.row_shape": "a camera path row holds no camera path record",
    # T-275: the place label rows
    "place_label.row_shape": "a place label row holds no place label record",
    # T-312: a linked file (ADR 0032)
    "reference.cannot_hold": "'{name}' is a type of file the project cannot hold",
    "reference.changed_while_read": (
        "'{name}' changed while it was read, so nothing was taken from it: try again once it is not being "
        "written"
    ),
}
