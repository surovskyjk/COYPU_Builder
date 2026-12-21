"""The shared engines as one job: cant design and vehicle runs for one request, in a child process (T-170 B2).

The engines cannot be interrupted, so the server runs them through `coypu_io_gis.jobs.run_job` in a `spawn`
child, which a cancel of the job kills (contract 6, the architect's call of 2026-12-10). `compute` is the work
itself and runs in any process. `compute_packed` is the child's target: it runs `compute` and returns its
result as bytes in a fixed form, which `decode_result` reads in the parent.

The request crosses to the child through multiprocessing's own pickling, the trusted direction: the server
builds it. The reply is never unpickled. It is the magic `CBK1`, a 4-byte little-endian header length, a UTF-8
JSON header, then raw little-endian float64 sections in the order the header lists them. `decode_result`
checks every key, type, count and length before it builds a value, as `coypu_io_gis.jobs.decode_reply` does
for a parse, and refuses a reply that fails a check with `EngineReplyError`.

`engine_s` is the time the child spent in the adapter and the engines, from the LandXML parse to the last run.
The server reports it beside its own wall time, so the cost of the child (its start-up and the transfer) is
the difference.
"""

from __future__ import annotations

import json
import math
import struct
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from coypu_io_coypu.engine_adapter import (
    PUBLISHED_TIER,
    RUN_TIERS,
    build_data_storage,
    has_published_speed,
    run_cant_design,
    run_vehicles,
)
from coypu_kinematics.run import KinematicsRun, RunDirection, Stop
from coypu_kinematics.speeds import CANT_DESIGN_MODES, CANT_DESIGN_TIERS, CantSpeedResult, TierSpeeds
from coypu_kinematics.vehicle import CoypuVehicleRows

ENGINE_JOB_TARGET = "coypu_io_coypu.engine_job:compute_packed"
"""The `run_job` target of the engines. Its package is in `coypu_io_gis.jobs.JOB_PACKAGES`."""

TIER_ARRAYS = ("station_m", "speed_ms", "cant_mm", "cant_deficiency_mm")
"""The arrays of one tier, in the order they follow each other in the reply."""

RUN_ARRAYS = ("station_m", "time_s", "speed_ms", "accel_ms2")
"""The arrays every run carries, in reply order; the forces it carries follow them."""

RUN_FORCES = ("f_traction_kn", "f_braking_kn", "f_resistance_kn")
"""The optional force arrays of a run, in reply order."""

_MAGIC = b"CBK1"
_LENGTH = struct.Struct("<I")
_PRELUDE = len(_MAGIC) + _LENGTH.size
_FLOAT = np.dtype("<f8")
MAX_HEADER_BYTES = 16 * 1024 * 1024
_HEADER_KEYS = frozenset({"engine_s", "mode", "speed_warnings", "tiers", "runs", "warnings", "not_certified"})
_TIER_KEYS = frozenset({"tier", "converged", "iteration_count", "count"})
_RUN_KEYS = frozenset({"name", "tier", "direction", "vehicle_index", "warnings", "count", "forces", "stops"})
_STOP_KEYS = frozenset({"station_m", "dwell_s", "name", "stop_id", "patterns"})


class EngineReplyError(RuntimeError):
    """A child's reply that fails one of its checks. The message never carries the reply's bytes."""


@dataclass(frozen=True)
class EngineRequest:
    """Everything one compute reads, already resolved by the server: the LandXML text the adapter parses (the
    alignment at `alignment_index` in it), COYPU's vehicle rows, COYPU's stop rows (station in km, dwell in s,
    name), COYPU's settings (None for COYPU v0.4.0's defaults), the cant design mode, the tiers and the
    directions of the vehicle runs (`RunDirection` values)."""

    landxml_text: bytes
    vehicles: tuple[CoypuVehicleRows, ...]
    stops: tuple[tuple[Any, ...], ...] = ()
    settings: Mapping[str, Any] | None = None
    mode: str = "design"
    tiers: tuple[str, ...] = ("I150",)
    directions: tuple[int, ...] = (int(RunDirection.FORWARD), int(RunDirection.REVERSE))
    alignment_index: int = 0


@dataclass(frozen=True)
class EngineResult:
    """What one compute gives: every tier of the cant design, the vehicle runs in SI units, the warnings of
    the vehicles the engine refused, and the seconds the adapter and the engines took (`engine_s`).
    `run_tiers` names each run's tier, parallel to `runs`; `not_certified` the (vehicle index, tier) pairs
    the tier gate gave no run."""

    speeds: CantSpeedResult
    runs: tuple[KinematicsRun, ...]
    warnings: tuple[str, ...] = ()
    engine_s: float = 0.0
    run_tiers: tuple[str, ...] = ()
    not_certified: tuple[tuple[int, str], ...] = ()

    def run_tier(self, index: int) -> str:
        """The tier of run `index`; "" for a result made without tiers per run."""
        return self.run_tiers[index] if index < len(self.run_tiers) else ""


def compute(request: EngineRequest) -> EngineResult:
    """Runs the adapter: the input stage, the cant design of every tier, then the vehicle runs of the asked
    tiers and directions. A `ValueError` (an input the port refuses, a vehicle set the engines cannot run) is
    raised as it is."""
    started = time.perf_counter()
    storage = build_data_storage(
        request.landxml_text,
        request.vehicles,
        [list(row) for row in request.stops],
        request.settings,
        alignment_index=request.alignment_index,
    )
    speeds = run_cant_design(storage, request.mode)
    directions = [RunDirection(direction) for direction in request.directions]
    vehicle_runs = run_vehicles(storage, list(request.tiers), directions)
    return EngineResult(
        speeds=speeds,
        runs=vehicle_runs.runs,
        warnings=vehicle_runs.warnings,
        engine_s=time.perf_counter() - started,
        run_tiers=vehicle_runs.tiers,
        not_certified=vehicle_runs.not_certified,
    )


def compute_packed(request: EngineRequest) -> bytes:
    """The child's target: `compute`, encoded by `encode_result`."""
    return encode_result(compute(request))


def _section(values: np.ndarray) -> memoryview:
    array = np.ascontiguousarray(values, dtype=_FLOAT)
    return memoryview(array.reshape(-1).view(np.uint8))


def encode_result(result: EngineResult) -> bytes:
    """The reply for `result`, in the fixed form `decode_result` reads."""
    sections: list[memoryview] = []
    tiers = []
    for tier in result.speeds.tiers:
        tiers.append(
            {
                "tier": tier.tier,
                "converged": bool(tier.converged),
                "iteration_count": int(tier.iteration_count),
                "count": len(tier.station_m),
            }
        )
        sections.extend(_section(getattr(tier, name)) for name in TIER_ARRAYS)
    runs = []
    for index, run in enumerate(result.runs):
        forces = [getattr(run, name) is not None for name in RUN_FORCES]
        runs.append(
            {
                "name": run.name,
                "tier": result.run_tier(index),
                "direction": int(run.direction),
                "vehicle_index": int(run.vehicle_index),
                "warnings": [str(text) for text in run.warnings],
                "count": len(run.station_m),
                "forces": forces,
                "stops": [
                    {
                        "station_m": float(stop.station_m),
                        "dwell_s": float(stop.dwell_s),
                        "name": stop.name,
                        "stop_id": stop.stop_id,
                        "patterns": list(stop.patterns),
                    }
                    for stop in run.stops
                ],
            }
        )
        sections.extend(_section(getattr(run, name)) for name in RUN_ARRAYS)
        sections.extend(
            _section(getattr(run, name)) for name, present in zip(RUN_FORCES, forces, strict=True) if present
        )
    header = {
        "engine_s": float(result.engine_s),
        "mode": result.speeds.mode,
        "speed_warnings": [str(text) for text in result.speeds.warnings],
        "tiers": tiers,
        "runs": runs,
        "warnings": [str(text) for text in result.warnings],
        "not_certified": [[int(index), str(tier)] for index, tier in result.not_certified],
    }
    text = json.dumps(header, separators=(",", ":"), allow_nan=False).encode("ascii")
    return b"".join((_MAGIC, _LENGTH.pack(len(text)), text, *sections))


class _Reader:
    """Takes the float64 sections of a reply in order, each checked against the bytes left."""

    def __init__(self, view: memoryview, offset: int) -> None:
        self._view = view
        self._offset = offset

    def take(self, count: int) -> np.ndarray:
        nbytes = count * _FLOAT.itemsize
        if self._offset + nbytes > len(self._view):
            raise EngineReplyError("the engine job's reply ends before its arrays do")
        values = np.frombuffer(self._view[self._offset : self._offset + nbytes], dtype=_FLOAT).copy()
        self._offset += nbytes
        return values

    def finish(self) -> None:
        if self._offset != len(self._view):
            raise EngineReplyError("the engine job's reply holds bytes after its arrays")


def _refuse_constant(text: str) -> None:
    raise ValueError(f"{text} is not a JSON number")


def _malformed(what: str) -> EngineReplyError:
    return EngineReplyError(f"the engine job's reply is malformed: {what}")


def _keys(obj: object, keys: frozenset[str], what: str) -> dict[str, Any]:
    if type(obj) is not dict or set(obj) != keys:
        raise _malformed(f"{what} has the wrong fields")
    return obj


def _texts(value: object, what: str) -> tuple[str, ...]:
    if type(value) is not list or any(type(item) is not str for item in value):
        raise _malformed(f"{what} is not a list of texts")
    return tuple(value)


def _count(value: object, what: str) -> int:
    if type(value) is not int or value < 0:
        raise _malformed(f"{what} is not a count")
    return value


def _number(value: object, what: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise _malformed(f"{what} is not a finite number")
    return float(value)


def _header(payload: bytes) -> tuple[dict[str, Any], int]:
    if len(payload) < _PRELUDE or payload[: len(_MAGIC)] != _MAGIC:
        raise _malformed("it does not start with the engine job's magic")
    (length,) = _LENGTH.unpack_from(payload, len(_MAGIC))
    if length > MAX_HEADER_BYTES or _PRELUDE + length > len(payload):
        raise _malformed("its header length runs past the reply")
    try:
        header = json.loads(
            payload[_PRELUDE : _PRELUDE + length].decode("utf-8"), parse_constant=_refuse_constant
        )
    except (ValueError, RecursionError):
        raise _malformed("its header is not JSON") from None
    return _keys(header, _HEADER_KEYS, "the header"), _PRELUDE + length


def _stop(obj: object) -> Stop:
    entry = _keys(obj, _STOP_KEYS, "a stop")
    if type(entry["name"]) is not str or type(entry["stop_id"]) is not str:
        raise _malformed("a stop's name is not a text")
    return Stop(
        station_m=_number(entry["station_m"], "a stop's station"),
        dwell_s=_number(entry["dwell_s"], "a stop's dwell"),
        name=entry["name"],
        stop_id=entry["stop_id"],
        patterns=_texts(entry["patterns"], "a stop's patterns"),
    )


def decode_result(payload: bytes) -> EngineResult:
    """The result a child's reply carries. Every key, type, count and length is checked before a value is
    built from it; a reply that fails a check raises `EngineReplyError`."""
    header, offset = _header(payload)
    reader = _Reader(memoryview(payload), offset)
    mode = header["mode"]
    if type(mode) is not str or mode not in CANT_DESIGN_MODES:
        raise _malformed("its mode is unknown")
    entries = header["tiers"]
    if type(entries) is not list:
        raise _malformed("its tiers are not a list")
    tiers: list[TierSpeeds] = []
    for obj in entries:
        entry = _keys(obj, _TIER_KEYS, "a tier")
        if type(entry["tier"]) is not str or entry["tier"] not in CANT_DESIGN_TIERS:
            raise _malformed("a tier is unknown")
        if type(entry["converged"]) is not bool:
            raise _malformed("a tier's convergence is not a flag")
        count = _count(entry["count"], "a tier's length")
        arrays = {name: reader.take(count) for name in TIER_ARRAYS}
        tiers.append(
            TierSpeeds(
                tier=entry["tier"],
                converged=entry["converged"],
                iteration_count=_count(entry["iteration_count"], "a tier's iteration count"),
                **arrays,
            )
        )
    if [tier.tier for tier in tiers] != list(CANT_DESIGN_TIERS):
        raise _malformed("its tiers are not the engine's tiers in order")
    runs_obj = header["runs"]
    if type(runs_obj) is not list:
        raise _malformed("its runs are not a list")
    runs: list[KinematicsRun] = []
    run_tiers: list[str] = []
    for obj in runs_obj:
        entry = _keys(obj, _RUN_KEYS, "a run")
        if type(entry["name"]) is not str:
            raise _malformed("a run's name is not a text")
        if entry["tier"] not in ("", *RUN_TIERS):
            raise _malformed("a run's tier is unknown")
        run_tiers.append(entry["tier"])
        if type(entry["direction"]) is not int or entry["direction"] not in (1, -1):
            raise _malformed("a run's direction is not 1 or -1")
        forces = entry["forces"]
        if (
            type(forces) is not list
            or len(forces) != len(RUN_FORCES)
            or any(type(f) is not bool for f in forces)
        ):
            raise _malformed("a run's forces are not three flags")
        stops_obj = entry["stops"]
        if type(stops_obj) is not list:
            raise _malformed("a run's stops are not a list")
        count = _count(entry["count"], "a run's length")
        if count == 0:
            raise _malformed("a run has no samples")
        arrays = {name: reader.take(count) for name in RUN_ARRAYS}
        force_arrays = {
            name: reader.take(count) if present else None
            for name, present in zip(RUN_FORCES, forces, strict=True)
        }
        runs.append(
            KinematicsRun(
                **arrays,
                **force_arrays,
                direction=RunDirection(entry["direction"]),
                stops=tuple(_stop(stop) for stop in stops_obj),
                name=entry["name"],
                vehicle_index=_count(entry["vehicle_index"], "a run's vehicle index"),
                warnings=_texts(entry["warnings"], "a run's warnings"),
            )
        )
    reader.finish()
    pairs = header["not_certified"]
    if type(pairs) is not list or any(
        type(pair) is not list
        or len(pair) != 2
        or type(pair[0]) is not int
        or pair[0] < 0
        or pair[1] not in RUN_TIERS
        for pair in pairs
    ):
        raise _malformed("its uncertified pairs are not vehicle indices and tiers")
    engine_s = _number(header["engine_s"], "its engine time")
    speeds = CantSpeedResult(
        mode=mode, tiers=tuple(tiers), warnings=_texts(header["speed_warnings"], "its speed warnings")
    )
    return EngineResult(
        speeds=speeds,
        runs=tuple(runs),
        warnings=_texts(header["warnings"], "its warnings"),
        engine_s=engine_s,
        run_tiers=tuple(run_tiers),
        not_certified=tuple((pair[0], pair[1]) for pair in pairs),
    )


def request_tiers(tiers: Sequence[str] | None, settings: Mapping[str, Any] | None) -> tuple[str, ...]:
    """The tiers of a compute: those asked for, else the settings' `profileDefault` (COYPU's design tier),
    else I150. An unknown tier is a `ValueError`, and so is `TTP` when the settings carry no published line
    speed."""
    if tiers is None:
        chosen = list((settings or {}).get("profileDefault") or ["I150"])
    else:
        chosen = list(tiers)
    if not chosen:
        raise ValueError("at least one speed tier is needed")
    known = (*((PUBLISHED_TIER,) if has_published_speed(settings) else ()), *CANT_DESIGN_TIERS)
    for tier in chosen:
        if tier not in known:
            raise ValueError(f"unknown speed tier {tier!r}; expected one of {', '.join(known)}")
    return tuple(dict.fromkeys(str(tier) for tier in chosen))
