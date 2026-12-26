"""The engine sources a project keeps (T-170 B2c): COYPU's own inputs that its imports read, for
`kinematics.compute`.

They are the LandXML text each imported alignment was read from, with the alignment's index in it, the raw
rows of each COYPU vehicle by the trainset made for it with the vehicle's index in its archive, the
settings of the last imported `.coypu` archive, its stop rows in km with the project stops they became, and
the cells of each archive's scenario matrix by the alignment it made, and the tier and the stopping pattern
of each run an archive saved (T-255). The project file holds them in
one `entity` row of kind `engine_sources`, written by the import that kept them and undone with it. Each
text, and the rest of the inputs as one JSON document, is a `|u1` blob named by its content, like a source's
stored products (T-181): a change set names them and never carries them.

A text stands for its alignment as the import made it: `alignment_key` is the content key of that alignment,
so an edit of the alignment's geometry no longer matches it, and an undo back to the imported state matches it
again. The name is not part of the key: a rename changes no geometry, and the text stays the alignment's. An
imported alignment whose text is not kept has the reason why instead.

The record is read tolerantly: a record this version cannot read opens with `damage` set and nothing kept, so
a compute falls back to the writer's text and says why. It never refuses the file.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from coypu_document import codec
from coypu_kernel.geometry.alignment import Alignment
from coypu_kinematics.run import Stop
from coypu_kinematics.vehicle import CoypuVehicleRows

KIND = "engine_sources"
ROW_ID = "engine_sources"
CODEC = 1
"""The version of the record's form. A record of another version opens as damaged: its texts are not used."""

SAVED_BEFORE = "saved_before"
SEVERAL_ALIGNMENTS = "several_alignments"
OPTIMISED = "optimised"
TOO_LARGE = "too_large"
OTHER_UNIT = "other_unit"  # its file is not in metres, which COYPU would read as metres (T-309)
OVER_BUDGET = "over_budget"
DAMAGED = "damaged"
REASONS = frozenset(
    {SAVED_BEFORE, SEVERAL_ALIGNMENTS, OPTIMISED, TOO_LARGE, OVER_BUDGET, DAMAGED, OTHER_UNIT}
)
"""Why an imported alignment has no kept text: the reason keys a record holds, and `SAVED_BEFORE` for an
alignment the record does not name (a project saved before this task)."""

_VEHICLE_FIELDS = (
    "name",
    "train_param",
    "train_res",
    "train_trac",
    "max_speed_kmh",
    "brake_decel_ms2",
    "max_cant_deficiency_mm",
    "initial_speed_kmh",
    "final_speed_kmh",
    "comparable_to_coypu",
    "speed_limit_plot",
)


@dataclass(frozen=True)
class KeptSourceText:
    """The LandXML text an imported alignment was read from (T-170 B2, contract 2): the bytes the import read,
    the alignment's index among the file's alignments, and `alignment_key`, the content key of the alignment
    the import made from it."""

    text: bytes
    index: int
    alignment_key: str


@dataclass(frozen=True)
class StoredEngineSources:
    """The project's engine sources as the file holds them. `unkept` names, by alignment, why an imported
    alignment's text is not kept. `damage` is set when the record could not be read; nothing is kept then."""

    texts: Mapping[str, KeptSourceText] = field(default_factory=dict)
    unkept: Mapping[str, str] = field(default_factory=dict)
    vehicle_rows: Mapping[str, CoypuVehicleRows] = field(default_factory=dict)
    settings: Mapping[str, Any] | None = None
    stop_rows: tuple[tuple[Any, ...], ...] | None = None
    stops: tuple[Stop, ...] | None = None
    damage: str | None = None
    vehicle_indices: Mapping[str, int] = field(default_factory=dict)
    scenarios: Mapping[str, tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    run_identities: Mapping[str, tuple[str | None, str | None]] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not (
            self.texts
            or self.unkept
            or self.vehicle_rows
            or self.settings is not None
            or self.stop_rows is not None
            or self.stops is not None
            or self.vehicle_indices
            or self.scenarios
            or self.run_identities
        )


class EngineSourcesError(ValueError):
    """A record this version cannot read."""


def alignment_key(alignment: Alignment) -> str:
    """The content key of an alignment: the SHA-256 of its encoding in the project file, whose arrays and
    nested objects are named by their content (ADR 0013 §1), with the name left blank. Alignments equal but
    for their names, before a save and after a reopen, have the same key."""
    encoded, _blobs = codec.encode(replace(alignment, name=""), split=True)
    text = json.dumps(encoded, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _bytes_blob(data: bytes) -> np.ndarray:
    return np.frombuffer(data, dtype=np.uint8)


def _vehicle_json(rows: CoypuVehicleRows) -> dict[str, Any]:
    return {name: getattr(rows, name) for name in _VEHICLE_FIELDS}


def _tuple_or_none(value: Any) -> tuple | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise EngineSourcesError("a vehicle's rows are not lists")
    return tuple(value)


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EngineSourcesError("a vehicle's value is not a number")
    return float(value)


def _vehicle(value: Any) -> CoypuVehicleRows:
    """The rows `_vehicle_json` wrote, with each tuple a tuple again, so the rows equal the ones kept, and so
    does their `repr`, which the compute's input key reads."""
    if not isinstance(value, dict) or set(value) != set(_VEHICLE_FIELDS):
        raise EngineSourcesError("a vehicle's rows do not have their fields")
    name = value["name"]
    train_param = value["train_param"]
    trac = value["train_trac"]
    plot = value["speed_limit_plot"]
    if not isinstance(name, str) or not isinstance(train_param, list):
        raise EngineSourcesError("a vehicle's name or parameters are not valid")
    if trac is not None and not (isinstance(trac, list) and all(isinstance(row, list) for row in trac)):
        raise EngineSourcesError("a vehicle's traction rows are not valid")
    if plot is not None and not (isinstance(plot, list) and all(isinstance(key, str) for key in plot)):
        raise EngineSourcesError("a vehicle's speed profile names are not valid")
    if not isinstance(value["comparable_to_coypu"], bool):
        raise EngineSourcesError("a vehicle's comparable flag is not valid")
    return CoypuVehicleRows(
        name=name,
        train_param=tuple(train_param),
        train_res=_tuple_or_none(value["train_res"]),
        train_trac=None if trac is None else tuple(tuple(row) for row in trac),
        max_speed_kmh=_number(value["max_speed_kmh"]),
        brake_decel_ms2=_number(value["brake_decel_ms2"]),
        max_cant_deficiency_mm=_number(value["max_cant_deficiency_mm"]),
        initial_speed_kmh=_number(value["initial_speed_kmh"]),
        final_speed_kmh=_number(value["final_speed_kmh"]),
        comparable_to_coypu=value["comparable_to_coypu"],
        speed_limit_plot=None if plot is None else tuple(plot),
    )


def _inputs_json(stored: StoredEngineSources) -> dict[str, Any] | None:
    rows = stored.vehicle_rows or stored.vehicle_indices or stored.scenarios or stored.run_identities
    if not rows and stored.settings is None and stored.stop_rows is None and stored.stops is None:
        return None
    stops, stop_blobs = codec.encode(stored.stops)
    if stop_blobs:
        raise TypeError("the kept stops hold no arrays")
    inputs: dict[str, Any] = {
        "settings": None if stored.settings is None else dict(stored.settings),
        "stop_rows": None if stored.stop_rows is None else [list(row) for row in stored.stop_rows],
        "stops": stops,
        "vehicles": {trainset_id: _vehicle_json(rows) for trainset_id, rows in stored.vehicle_rows.items()},
    }
    # written only when there are any, so a record without them reads as it did before T-255
    if stored.vehicle_indices:
        inputs["vehicle_indices"] = dict(stored.vehicle_indices)
    if stored.scenarios:
        inputs["scenarios"] = {
            alignment_id: [dict(cell) for cell in cells] for alignment_id, cells in stored.scenarios.items()
        }
    if stored.run_identities:
        inputs["run_identities"] = {run_id: list(pair) for run_id, pair in stored.run_identities.items()}
    return inputs


def encode(stored: StoredEngineSources) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """The row's `data` and its blobs, by id. Each text is a blob, and so are the other inputs, as one JSON
    document; the row names them with `codec.BLOB_KEY`, so an open reads and checks them with the row."""
    blobs: dict[str, np.ndarray] = {}

    def blob(data: bytes) -> dict[str, str]:
        arr = _bytes_blob(data)
        blob_id = codec.array_id(arr)
        blobs[blob_id] = arr
        return {codec.BLOB_KEY: blob_id}

    texts = {
        alignment_id: {"text": blob(kept.text), "index": kept.index, "alignment": kept.alignment_key}
        for alignment_id, kept in stored.texts.items()
    }
    inputs = _inputs_json(stored)
    data = {
        "codec": CODEC,
        "texts": texts,
        "unkept": dict(stored.unkept),
        "inputs": None
        if inputs is None
        else blob(json.dumps(inputs, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
    }
    return data, blobs


def _blob_bytes(ref: Any, blobs: Mapping[str, np.ndarray]) -> bytes:
    if not (isinstance(ref, dict) and set(ref) == {codec.BLOB_KEY} and isinstance(ref[codec.BLOB_KEY], str)):
        raise EngineSourcesError("a reference to a kept blob is not valid")
    arr = blobs.get(ref[codec.BLOB_KEY])
    if arr is None or arr.dtype != np.uint8 or arr.ndim != 1:
        raise EngineSourcesError("a kept blob is missing or is not bytes")
    return np.ascontiguousarray(arr).tobytes()


def _texts(value: Any, blobs: Mapping[str, np.ndarray]) -> dict[str, KeptSourceText]:
    if not isinstance(value, dict):
        raise EngineSourcesError("the kept texts are not valid")
    texts: dict[str, KeptSourceText] = {}
    for alignment_id, item in value.items():
        if not (isinstance(item, dict) and set(item) == {"text", "index", "alignment"}):
            raise EngineSourcesError("a kept text does not have its fields")
        index = item["index"]
        key = item["alignment"]
        if type(index) is not int or index < 0 or not isinstance(key, str) or len(key) != 64:
            raise EngineSourcesError("a kept text's index or alignment key is not valid")
        texts[alignment_id] = KeptSourceText(_blob_bytes(item["text"], blobs), index, key)
    return texts


def _unkept(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or not all(reason in REASONS for reason in value.values()):
        raise EngineSourcesError("the reasons for the texts not kept are not valid")
    return dict(value)


def _stop_rows(value: Any) -> tuple[tuple[Any, ...], ...] | None:
    if value is None:
        return None
    if not (isinstance(value, list) and all(isinstance(row, list) for row in value)):
        raise EngineSourcesError("the kept stop rows are not valid")
    return tuple(tuple(row) for row in value)


_REQUIRED_INPUTS = frozenset({"settings", "stop_rows", "stops", "vehicles"})
_KNOWN_INPUTS = _REQUIRED_INPUTS | {"vehicle_indices", "scenarios", "run_identities"}


def _later_inputs_valid(inputs: dict[str, Any]) -> bool:
    """Whether the inputs T-255 added, when a record has them, have their form: the vehicle indices by
    trainset, the scenario cells by alignment, and the tier and the pattern by imported run."""
    indices = inputs.get("vehicle_indices", {})
    scenarios = inputs.get("scenarios", {})
    identities = inputs.get("run_identities", {})
    return (
        isinstance(identities, dict)
        and all(
            isinstance(pair, list) and len(pair) == 2 and all(v is None or isinstance(v, str) for v in pair)
            for pair in identities.values()
        )
        and isinstance(indices, dict)
        and all(type(index) is int and index >= 0 for index in indices.values())
        and isinstance(scenarios, dict)
        and all(
            isinstance(cells, list) and all(isinstance(cell, dict) for cell in cells)
            for cells in scenarios.values()
        )
    )


def _inputs(ref: Any, blobs: Mapping[str, np.ndarray]) -> dict[str, Any]:
    if ref is None:
        return {}
    try:
        inputs = json.loads(_blob_bytes(ref, blobs).decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise EngineSourcesError("the kept inputs are not valid JSON") from exc
    if not (
        isinstance(inputs, dict)
        and _REQUIRED_INPUTS <= set(inputs) <= _KNOWN_INPUTS
        and _later_inputs_valid(inputs)
    ):
        raise EngineSourcesError("the kept inputs do not have their fields")
    if inputs["settings"] is not None and not isinstance(inputs["settings"], dict):
        raise EngineSourcesError("the kept settings are not valid")
    if not isinstance(inputs["vehicles"], dict):
        raise EngineSourcesError("the kept vehicles are not valid")
    return inputs


def decode(data: Any, blobs: Mapping[str, np.ndarray]) -> StoredEngineSources:
    """The record of a row's `data`. A record this version cannot read is returned damaged, never raised."""
    try:
        if not isinstance(data, dict) or set(data) != {"codec", "texts", "unkept", "inputs"}:
            raise EngineSourcesError("the record does not have its fields")
        if data["codec"] != CODEC:
            raise EngineSourcesError(f"the record's form {data['codec']!r} is not one this version reads")
        texts = _texts(data["texts"], blobs)
        unkept = _unkept(data["unkept"])
        inputs = _inputs(data["inputs"], blobs)
        try:
            stops = codec.decode(tuple[Stop, ...] | None, inputs.get("stops"), {})
        except (codec.CodecError, TypeError, KeyError, ValueError) as exc:
            raise EngineSourcesError("the kept stops are not valid") from exc
        return StoredEngineSources(
            texts=texts,
            unkept=unkept,
            vehicle_rows={
                trainset_id: _vehicle(rows) for trainset_id, rows in inputs.get("vehicles", {}).items()
            },
            settings=inputs.get("settings"),
            stop_rows=_stop_rows(inputs.get("stop_rows")),
            stops=stops,
            vehicle_indices=dict(inputs.get("vehicle_indices", {})),
            scenarios={key: tuple(cells) for key, cells in inputs.get("scenarios", {}).items()},
            run_identities={
                key: (pair[0], pair[1]) for key, pair in inputs.get("run_identities", {}).items()
            },
        )
    except EngineSourcesError as exc:
        return StoredEngineSources(damage=str(exc))
