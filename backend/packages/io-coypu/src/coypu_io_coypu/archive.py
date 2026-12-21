"""Reader for COYPU's native `.coypu` project archive (ZIP: project.json, karto/dataset.json, assets/*.xml).

numpy arrays are stored as {"__ndarray__": true, "dtype": ..., "values": [...]}; everything else is JSON.
Format versions 1 and 2 are read (version 2 adds the line, the stop records and the stopping patterns, see
docs/data-contracts/coypu-kinematics.md, "Archive format versions"). Only three kinds of entry are read, and
each is size-checked from its ZIP directory entry before anything is read. Entries are inflated in chunks,
so a header that understates an entry's size cannot inflate past its limit.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import math
import zipfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_coypu.engine_defaults import DEFAULT_MAX_CANT_DEFICIENCY_MM
from coypu_kinematics.run import KinematicsRun, Stop, normalise_run
from coypu_kinematics.vehicle import CoypuVehicleRows

NDARRAY_MARKER = "__ndarray__"

SUPPORTED_FORMAT_VERSIONS = (1, 2)

PROJECT_JSON_NAME = "project.json"
KARTO_ENTRY_NAME = "karto/dataset.json"
ASSET_PREFIX = "assets/"
ASSET_SUFFIX = ".xml"

PROJECT_JSON_MAX_BYTES = 256 * 1024 * 1024
KARTO_DATASET_MAX_BYTES = 64 * 1024 * 1024
ASSETS_MAX_BYTES = 256 * 1024 * 1024

KARTO_SCHEMA_VERSION = 1

LINE_CATEGORIES = ("", "regional", "national")
PATTERN_KEYS = ("Os", "Sp", "Ex")
DEFAULT_ACTIVE_PATTERN = "Os"
DEFAULT_DWELL_S = 30.0

RUN_ARRAY_PREFIXES = {
    "station_m": "kinematicsStationM",
    "time_s": "kinematicsTimeS",
    "speed_ms": "kinematicsSpeedM",
    "accel_ms2": "kinematicsAcceleration",
    "f_trac_kn": "kinematicsForceTractionKN",
    "f_brake_kn": "kinematicsForceBrakingKN",
    "f_res_kn": "kinematicsForceResistanceKN",
    "dwell_s": "kinematicsDwellTimesS",
}
"""A saved run's arrays by Builder's name, each stored as `<prefix>_<vehicle index>` in `dataStorage`."""

PUBLISHED_SPEED_KEYS = ("stationSpeedLimits", "speedLimits")
"""The published line speed (COYPU's `TTP` tier): its stations in km and its speeds in km/h, kept in
`stopsData` (COYPU's `profile_state.PROFILE_STORAGE_KEYS["TTP"]`)."""

SCENARIO_MATRIX_KEY = "scenarioMatrix"
"""Where COYPU 0.4 keeps its scenario matrix: `calculationCache.dataStorage` (`scenario_matrix.py`)."""
SCENARIO_TIERS = {"TTP": "TTP", "100": "I100", "130": "I130", "150": "I150", "K": "K"}
"""COYPU's profile keys and Builder's tiers."""
SCENARIO_DIRECTIONS = {"forward": 1, "reverse": -1}
"""COYPU's direction keys and Builder's `RunDirection` values."""

CHAINAGE_BASELINE_KEY = "chainageMapBaselineKm"
CHAINAGE_ACTIVE_KEY = "chainageMapActiveKm"
CHAINAGE_IDENTITY_TOL_KM = 1e-6
NON_MONOTONIC_CHAINAGE_WARNING = "chainage map is not monotonic; the run is left on COYPU's active chainage"
MISMATCHED_CHAINAGE_WARNING = (
    "chainage map arrays differ in length; the run is left on COYPU's active chainage"
)
MAP_BACK_WARNING_PREFIX = "COYPU optimised this alignment after import"
OPTIMISED_CHAINAGE_WARNING = (
    f"{MAP_BACK_WARNING_PREFIX}: the embedded LandXML is the original geometry, so the "
    "run's stations were mapped from the optimised chainage back to it (largest shift {d:.2f} m). "
    "Positions follow the original track."
)


def decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        if value.get(NDARRAY_MARKER):
            return np.array(value.get("values", []), dtype=np.dtype(value.get("dtype", "float64")))
        return {k: decode_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode_value(v) for v in value]
    return value


@dataclass(frozen=True)
class CoypuLine:
    number: str = ""
    name: str = ""
    category: str = ""  # "", "regional" or "national"; anything else is kept and warned about


@dataclass(frozen=True)
class CoypuStopRecord:
    stop_id: str
    name: str
    station_km: float
    dwell_s: float
    municipality: str
    population: int | None
    patterns: tuple[str, ...]  # subset of ("Os", "Sp", "Ex"), in that order

    def to_stop(self) -> Stop:
        return Stop(
            station_m=self.station_km * 1000.0,
            dwell_s=self.dwell_s,
            name=self.name,
            stop_id=self.stop_id,
            patterns=self.patterns,
        )

    def to_json(self) -> dict[str, Any]:
        """The record as COYPU's `stopRecords` hold it, with the fields the engines' stops are made of."""
        return {
            "stopId": self.stop_id,
            "stopName": self.name,
            "stationingKm": self.station_km,
            "dwellTimeS": self.dwell_s,
            **{f"stopIn{key}": key in self.patterns for key in PATTERN_KEYS},
        }


def pattern_stop_rows(records: Sequence[Any], pattern: str) -> tuple[tuple[Any, ...], ...]:
    """COYPU's stop rows of one pattern, `[station km, dwell s, name]`, in the records' stored order
    (`stops_model.patternTrainStops`). `records` are `stopRecords` dicts; one without a usable station is left
    out, and one without a dwell takes the default, as the import reads them."""
    parsed, _skipped = _stop_records(records)
    return tuple(
        (record.station_km, record.dwell_s, record.name) for record in parsed if pattern in record.patterns
    )


@dataclass(frozen=True)
class CoypuScenarioCell:
    """One cell of COYPU 0.4's scenario matrix (`scenario_matrix.summarizeCell`): a vehicle of the archive by
    its index, a stopping pattern, a tier and a direction, with COYPU's outcome and summary times. The tier
    and the direction are Builder's (`SCENARIO_TIERS`, `SCENARIO_DIRECTIONS`); a time COYPU did not give is
    None."""

    vehicle_index: int
    vehicle_name: str
    pattern: str
    tier: str
    direction: int
    status: str
    raw_total_run_s: float | None
    raw_origin_dest_s: float | None
    origin_stop_id: str | None
    destination_stop_id: str | None

    def to_json(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class CoypuProject:
    format_version: int
    metadata: dict[str, Any]
    landxml: dict[str, Any]  # parsed geometry arrays (stations in km, coordinates raw tokens)
    landxml_derived: dict[str, Any]  # cant/speed results from the geometry engine
    data_storage: dict[str, Any]  # kinematics arrays: kinematicsStationM_{i}, kinematicsTimeS_{i}, ...
    settings: dict[str, Any]  # vehicles, stops, norm tables
    stops: list[Any]
    source_segments: list[dict[str, Any]]
    raw_assets: dict[str, str] = field(default_factory=dict)
    line: CoypuLine = CoypuLine()
    stop_records: tuple[CoypuStopRecord, ...] = ()
    active_stop_pattern: str = DEFAULT_ACTIVE_PATTERN
    run_reversed: bool = False
    direction_labels: tuple[dict[str, str], ...] = ()
    karto: dict[str, Any] | None = None
    warnings: tuple[str, ...] = ()
    published_speed: tuple[tuple[float, ...], tuple[float, ...]] | None = None  # (stations km, speeds km/h)
    scenario_cells: tuple[CoypuScenarioCell, ...] = ()

    @property
    def epsg(self) -> int | None:
        value = str(self.metadata.get("epsgCode", "")) or ""
        digits = "".join(ch for ch in value if ch.isdigit())
        return int(digits) if digits else None

    @property
    def vehicle_count(self) -> int:
        return int(self.data_storage.get("num_vehicles", len(self.settings.get("vehicles", [])) or 0))

    @property
    def chainage_map(self) -> tuple[np.ndarray, np.ndarray] | None:
        """(baseline_km, active_km) when the map must be applied to the runs, None otherwise."""
        return _applicable_chainage(_chainage_arrays(self.landxml_derived, self.landxml))

    def vehicle_settings(self) -> tuple[dict[str, Any], ...]:
        """The archive's vehicles as the engines see them: `settingsData.vehicles`, else COYPU's one legacy
        vehicle made of the settings' own keys (`scenario_matrix.matrixVehicles`)."""
        return archive_vehicles(self.settings)

    def vehicle_name(self, index: int) -> str:
        """COYPU's name of vehicle `index` (`trainParam[0][0]`), "" when it has none."""
        vehicles = self.vehicle_settings()
        if not (0 <= index < len(vehicles)):
            return ""
        return _vehicle_name(vehicles[index])

    def vehicle_rows(self, index: int) -> CoypuVehicleRows | None:
        """Vehicle `index`'s raw COYPU rows, in COYPU's units, for the shared engines. None when there is no
        vehicle."""
        return vehicle_rows_from_settings(self.settings, index)

    def run_saved(self, index: int) -> bool:
        """False when the archive saved no run for vehicle `index`: each of its run arrays is absent or empty,
        as COYPU 0.3 and 0.4 leave a vehicle they did not compute. A run with any array holding values is
        saved, whole or not; `kinematics_run` decides whether it can be read."""
        for prefix in RUN_ARRAY_PREFIXES.values():
            value = self.data_storage.get(f"{prefix}_{index}")
            if value is not None and np.size(value) > 0:
                return True
        return False

    def unsaved_vehicles(self) -> tuple[int, ...]:
        """The indices of the vehicles whose runs the archive did not save, in order."""
        count = max(self.vehicle_count, len(self.vehicle_settings()))
        return tuple(index for index in range(count) if not self.run_saved(index))

    def engine_settings(self) -> dict[str, Any]:
        """The settings the engines read, as COYPU holds them in memory (`project_file.applyStopsData`): the
        archive's `settingsData` with the stop records, the active pattern and the published line speed of
        its `stopsData` beside them, under COYPU's own keys."""
        settings = copy.deepcopy(dict(self.settings))
        if self.stop_records:
            settings["stopRecords"] = [record.to_json() for record in self.stop_records]
        settings["activeStopPattern"] = self.active_stop_pattern
        if self.published_speed is not None:
            for key, values in zip(PUBLISHED_SPEED_KEYS, self.published_speed, strict=True):
                settings[key] = list(values)
        return settings

    def train_stop_rows(self) -> tuple[tuple[Any, ...], ...]:
        """The archive's `trainStops` as COYPU stores them: each row is (station in km, dwell in s, name)."""
        return tuple(tuple(row) for row in self.stops)

    def record_stops(self) -> tuple[Stop, ...]:
        """Every stop record in the order the archive stores them, each with its pattern membership."""
        return tuple(record.to_stop() for record in self.stop_records)

    def pattern_stops(self) -> tuple[Stop, ...]:
        """The records of the active pattern in station order: the stops a run is simulated with."""
        selected = [r.to_stop() for r in self.stop_records if self.active_stop_pattern in r.patterns]
        return tuple(sorted(selected, key=lambda stop: stop.station_m))

    def kinematics(self, index: int) -> dict[str, np.ndarray]:
        keys = {name: f"{prefix}_{index}" for name, prefix in RUN_ARRAY_PREFIXES.items()}
        return {
            name: np.asarray(self.data_storage[key]) for name, key in keys.items() if key in self.data_storage
        }

    def map_stops_to_active(self, stops: Sequence[Stop]) -> tuple[Stop, ...]:
        """Stops entered on the baseline chainage, moved onto COYPU's active chainage; unchanged when the
        archive has no applicable chainage map."""
        chainage = self.chainage_map
        if chainage is None:
            return tuple(stops)
        baseline_km, active_km = chainage
        mapped = baseline_to_active_m(
            np.array([stop.station_m for stop in stops], dtype=float), baseline_km, active_km
        )
        return tuple(
            dataclasses.replace(stop, station_m=float(station_m))
            for stop, station_m in zip(stops, mapped, strict=True)
        )

    def kinematics_run(
        self, index: int, *, stops: Sequence[Stop] = (), on_active_chainage: bool = False
    ) -> KinematicsRun:
        """One vehicle's stored run. By default its stations are mapped back onto the baseline chainage of the
        embedded LandXML. With `on_active_chainage` the stations are kept as stored and the stops are mapped
        baseline to active, for an archive whose optimised geometry Builder uses (T-129)."""
        raw = self.kinematics(index)
        required = ("station_m", "time_s", "speed_ms", "accel_ms2")
        missing = [key for key in required if key not in raw]
        stations = np.size(raw.get("station_m", ()))
        uneven = sorted(key for key, values in raw.items() if np.size(values) != stations)
        if missing or uneven:
            # a partial run (T-255): some arrays saved, others absent or of other lengths
            raise ValueError(
                f"vehicle {index}: archive kinematics is missing required arrays: {missing}"
                if missing
                else f"vehicle {index}: archive kinematics arrays {uneven} differ in length from its stations"
            )
        station_m = raw["station_m"]
        chainage = self.chainage_map
        if chainage is not None and not on_active_chainage:
            station_m = _active_to_baseline_m(np.asarray(station_m, dtype=float), *chainage)
        if on_active_chainage:
            stops = self.map_stops_to_active(stops)
        run = normalise_run(
            station_m,
            raw["time_s"],
            raw["speed_ms"],
            raw["accel_ms2"],
            f_traction_kn=raw.get("f_trac_kn"),
            f_braking_kn=raw.get("f_brake_kn"),
            f_resistance_kn=raw.get("f_res_kn"),
            dwell_s=raw.get("dwell_s"),
            stops=stops,
            vehicle_index=index,
        )
        if self.stop_records:
            pattern = self.pattern_stops()
            if on_active_chainage:
                pattern = self.map_stops_to_active(pattern)
            return dataclasses.replace(run, stops=pattern)
        return run

    def kinematics_runs(
        self, *, stops: Sequence[Stop] = (), on_active_chainage: bool = False
    ) -> tuple[KinematicsRun, ...]:
        """The saved runs, each with its vehicle's index (`vehicle_index`); a vehicle without a saved run
        (`run_saved`) has none, and a saved run that cannot be read refuses the archive."""
        return tuple(
            self.kinematics_run(i, stops=stops, on_active_chainage=on_active_chainage)
            for i in range(self.vehicle_count)
            if self.run_saved(i)
        )


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _population(value: Any) -> int | None:
    number = _finite(value)
    return None if number is None else int(round(number))


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite number {name} is not allowed")


def _stop_records(raw_records: Any) -> tuple[tuple[CoypuStopRecord, ...], int]:
    records = []
    skipped = 0
    for raw in raw_records or []:
        station_km = _finite(raw.get("stationingKm")) if isinstance(raw, dict) else None
        if station_km is None:
            skipped += 1
            continue
        dwell_s = _finite(raw.get("dwellTimeS"))
        patterns = tuple(key for key in PATTERN_KEYS if bool(raw.get(f"stopIn{key}", key == "Os")))
        records.append(
            CoypuStopRecord(
                stop_id=_text(raw.get("stopId")),
                name=_text(raw.get("stopName")),
                station_km=station_km,
                dwell_s=DEFAULT_DWELL_S if dwell_s is None else dwell_s,
                municipality=_text(raw.get("municipalityName")),
                population=_population(raw.get("population")),
                patterns=patterns,
            )
        )
    return tuple(records), skipped


def _direction_labels(vehicle: Any) -> dict[str, str]:
    raw = _mapping(vehicle).get("directionLabels")
    if not isinstance(raw, dict):
        return {}
    return {key: _text(raw.get(key)) for key in ("forward", "reverse")}


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite number {text} is not allowed")
    return value


def _parse_karto(text: bytes) -> tuple[dict[str, Any] | None, str | None]:
    try:
        data = json.loads(text.decode("utf-8"), parse_constant=_reject_constant, parse_float=_finite_float)
    except (ValueError, RecursionError) as exc:
        return None, f"{KARTO_ENTRY_NAME} ignored: {exc}"
    if not isinstance(data, dict):
        return None, f"{KARTO_ENTRY_NAME} ignored: it is not a JSON object"
    version = data.get("schemaVersion")
    if type(version) is not int or version != KARTO_SCHEMA_VERSION:
        return None, f"{KARTO_ENTRY_NAME} ignored: schemaVersion {version!r} is not {KARTO_SCHEMA_VERSION}"
    return data, None


def _chainage_arrays(
    landxml_derived: dict[str, Any], landxml: dict[str, Any]
) -> tuple[np.ndarray, np.ndarray] | None:
    """(baseline_km, active_km) of the optimisation map. COYPU keeps it with the calculated results
    (`calculationCache.landXmlDerived`); the parsed LandXML is checked as well."""
    for source in (landxml_derived, landxml):
        baseline = source.get(CHAINAGE_BASELINE_KEY)
        active = source.get(CHAINAGE_ACTIVE_KEY)
        if baseline is not None and active is not None:
            return np.asarray(baseline, dtype=float), np.asarray(active, dtype=float)
    return None


def _is_identity(baseline_km: np.ndarray, active_km: np.ndarray) -> bool:
    return baseline_km.shape == active_km.shape and bool(
        np.all(np.abs(active_km - baseline_km) <= CHAINAGE_IDENTITY_TOL_KM)
    )


def _applicable_chainage(
    arrays: tuple[np.ndarray, np.ndarray] | None,
) -> tuple[np.ndarray, np.ndarray] | None:
    if arrays is None:
        return None
    baseline_km, active_km = arrays
    if baseline_km.size < 2 or baseline_km.shape != active_km.shape or _is_identity(baseline_km, active_km):
        return None
    if not np.all(np.diff(active_km) > 0.0):
        return None
    return arrays


def _chainage_warnings(arrays: tuple[np.ndarray, np.ndarray] | None) -> list[str]:
    if arrays is None:
        return []
    baseline_km, active_km = arrays
    if baseline_km.size < 2 or _is_identity(baseline_km, active_km):
        return []
    if baseline_km.shape != active_km.shape:
        return [MISMATCHED_CHAINAGE_WARNING]
    if not np.all(np.diff(active_km) > 0.0):
        return [NON_MONOTONIC_CHAINAGE_WARNING]
    shift_m = float(np.max(np.abs(active_km - baseline_km))) * 1000.0
    return [OPTIMISED_CHAINAGE_WARNING.format(d=shift_m)]


def _refuse_if_over(name: str, size: int, limit: int) -> None:
    if size > limit:
        raise ValueError(f"{name} is {size} bytes, over the {limit}-byte limit")


def _refuse_if_assets_over(asset_infos: Sequence[zipfile.ZipInfo]) -> None:
    total = 0
    for info in asset_infos:
        total += info.file_size
        if total > ASSETS_MAX_BYTES:
            raise ValueError(
                f"{info.filename} is {info.file_size} bytes; the assets/*.xml entries together reach "
                f"{total} bytes, over the {ASSETS_MAX_BYTES}-byte limit"
            )


READ_CHUNK_BYTES = 1 << 20


def _read_entry(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    """Read one entry in chunks, so a header that understates its size cannot inflate past `limit`."""
    chunks: list[bytes] = []
    total = 0
    with archive.open(info) as stream:
        while chunk := stream.read(READ_CHUNK_BYTES):
            total += len(chunk)
            if total > limit:
                raise ValueError(f"{info.filename} inflates past the {limit}-byte limit")
            chunks.append(chunk)
    return b"".join(chunks)


def _active_to_baseline_m(
    station_m: np.ndarray, baseline_km: np.ndarray, active_km: np.ndarray
) -> np.ndarray:
    """Stations on COYPU's active chainage mapped back to the baseline; beyond the map's ends the shift of
    the nearest end is kept (unit slope), so stations never collapse onto one value."""
    station_km = station_m / 1000.0
    mapped_km = np.interp(station_km, active_km, baseline_km)
    below = station_km < active_km[0]
    above = station_km > active_km[-1]
    mapped_km[below] = baseline_km[0] + (station_km[below] - active_km[0])
    mapped_km[above] = baseline_km[-1] + (station_km[above] - active_km[-1])
    return mapped_km * 1000.0


def baseline_to_active_m(station_m: np.ndarray, baseline_km: np.ndarray, active_km: np.ndarray) -> np.ndarray:
    """Stations on the baseline chainage mapped onto COYPU's active chainage, the mirror of
    `_active_to_baseline_m`: beyond the map's ends the shift of the nearest end is kept."""
    station_km = np.asarray(station_m, dtype=float) / 1000.0
    mapped_km = np.interp(station_km, baseline_km, active_km)
    below = station_km < baseline_km[0]
    above = station_km > baseline_km[-1]
    mapped_km[below] = active_km[0] + (station_km[below] - baseline_km[0])
    mapped_km[above] = active_km[-1] + (station_km[above] - baseline_km[-1])
    return mapped_km * 1000.0


def _format_version(payload: dict[str, Any]) -> int:
    version = payload.get("formatVersion")
    if type(version) is not int or version < 1:
        raise ValueError("not a COYPU project file")
    return version


def read_coypu(path: str | Path) -> CoypuProject:
    try:
        return _read_coypu(path)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as exc:
        raise ValueError("not a COYPU project file") from exc


def _read_coypu(path: str | Path) -> CoypuProject:
    with zipfile.ZipFile(Path(path), "r") as archive:
        entries = archive.infolist()
        by_name = {info.filename: info for info in entries}
        if PROJECT_JSON_NAME not in by_name:
            raise ValueError("not a COYPU project file")
        _refuse_if_over(PROJECT_JSON_NAME, by_name[PROJECT_JSON_NAME].file_size, PROJECT_JSON_MAX_BYTES)
        karto_info = by_name.get(KARTO_ENTRY_NAME)
        if karto_info is not None:
            _refuse_if_over(KARTO_ENTRY_NAME, karto_info.file_size, KARTO_DATASET_MAX_BYTES)
        asset_infos = [
            info
            for info in entries
            if info.filename.startswith(ASSET_PREFIX) and info.filename.endswith(ASSET_SUFFIX)
        ]
        _refuse_if_assets_over(asset_infos)

        project_bytes = _read_entry(archive, by_name[PROJECT_JSON_NAME], PROJECT_JSON_MAX_BYTES)
        karto_bytes = (
            _read_entry(archive, karto_info, KARTO_DATASET_MAX_BYTES) if karto_info is not None else None
        )
        raw_assets = {}
        budget = ASSETS_MAX_BYTES
        for info in asset_infos:
            data = _read_entry(archive, info, budget)
            budget -= len(data)
            raw_assets[info.filename] = data.decode("utf-8", errors="replace")

    try:
        payload = json.loads(project_bytes.decode("utf-8"))
    except ValueError as exc:
        raise ValueError("not a COYPU project file") from exc
    if not isinstance(payload, dict):
        raise ValueError("not a COYPU project file")
    format_version = _format_version(payload)

    warnings: list[str] = []
    if format_version > max(SUPPORTED_FORMAT_VERSIONS):
        warnings.append(
            f"written by a newer COYPU (format {format_version}); only the parts this version knows are read"
        )

    metadata = _mapping(payload.get("projectMetadata"))
    line = CoypuLine(
        number=_text(metadata.get("lineNumber")),
        name=_text(metadata.get("lineName")),
        category=_text(metadata.get("lineCategory")),
    )
    if line.category not in LINE_CATEGORIES:
        warnings.append(f"unknown line category '{line.category}' kept as written")

    stops_data = _mapping(payload.get("stopsData"))
    active_pattern = stops_data.get("activeStopPattern", DEFAULT_ACTIVE_PATTERN)
    if active_pattern not in PATTERN_KEYS:
        warnings.append(f"unknown activeStopPattern '{active_pattern}'; using {DEFAULT_ACTIVE_PATTERN}")
        active_pattern = DEFAULT_ACTIVE_PATTERN
    stop_records, skipped = _stop_records(decode_value(stops_data.get("stopRecords", [])))
    if skipped:
        warnings.append(f"{skipped} stop record(s) without a usable stationingKm skipped")

    alignments = _mapping(payload.get("alignmentsData"))
    cache = _mapping(payload.get("calculationCache"))
    settings = _mapping(decode_value(_mapping(payload.get("vehicleConfiguration")).get("settingsData", {})))
    direction_labels = tuple(_direction_labels(vehicle) for vehicle in settings.get("vehicles") or [])

    landxml = decode_value(alignments.get("landXml", {}))
    landxml_derived = decode_value(cache.get("landXmlDerived", {}))
    warnings.extend(_chainage_warnings(_chainage_arrays(landxml_derived, landxml)))

    karto = None
    if karto_bytes is not None:
        karto, karto_warning = _parse_karto(karto_bytes)
        if karto_warning is not None:
            warnings.append(karto_warning)

    data_storage = decode_value(cache.get("dataStorage", {}))
    if not isinstance(data_storage, dict):
        data_storage = {}
    scenario_cells, skipped_cells = _scenario_cells(data_storage)
    if skipped_cells:
        warnings.append(
            f"{skipped_cells} scenario matrix cell(s) without a known vehicle, tier, direction or pattern "
            "skipped"
        )

    return CoypuProject(
        format_version=format_version,
        metadata=metadata,
        landxml=landxml,
        landxml_derived=landxml_derived,
        data_storage=data_storage,
        settings=settings,
        stops=decode_value(stops_data.get("trainStops", [])),
        source_segments=decode_value(alignments.get("sourceSegments", [])),
        raw_assets=raw_assets,
        line=line,
        stop_records=stop_records,
        active_stop_pattern=active_pattern,
        run_reversed=bool(settings.get("runReversed", False)),
        direction_labels=direction_labels,
        karto=karto,
        warnings=tuple(warnings),
        published_speed=_published_speed(stops_data),
        scenario_cells=scenario_cells,
    )


def _vehicle_name(vehicle: Any) -> str:
    try:
        return str(vehicle["trainParam"][0][0]).strip()
    except (IndexError, KeyError, TypeError):
        return ""


def archive_vehicles(settings: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """The vehicles of an archive's `settingsData`: its `vehicles` list, else the one legacy vehicle COYPU
    makes of the settings' own keys when the list is absent or empty (`scenario_matrix.matrixVehicles`)."""
    vehicles = settings.get("vehicles") or []
    if vehicles:
        return tuple(vehicle if isinstance(vehicle, dict) else {} for vehicle in vehicles)
    if not settings.get("trainParam"):
        return ()
    v_init = settings.get("vInit") or [120]
    return (
        {
            "trainInitialSpeed": settings.get("trainInitialSpeed", 0.0),
            "trainFinalSpeed": settings.get("trainFinalSpeed", 0.0),
            "trainMaxSpeed": settings.get("trainMaxSpeed", v_init[0]),
            "trainBrakeDecel": settings.get("trainBrakeDecel", 0.45),
            "trainRes": settings.get("trainRes", []),
            "trainTrac": settings.get("trainTrac", []),
            "trainParam": settings.get("trainParam", []),
            "maxCantDeficiencyMm": settings.get("maxCantDeficiencyMm", DEFAULT_MAX_CANT_DEFICIENCY_MM),
            "speedLimitPlot": settings.get("speedLimitPlot", ["stationSpeed150", "speedLimits150"]),
            "runReversed": False,
        },
    )


def _published_speed(stops_data: dict[str, Any]) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    """The published line speed of `stopsData`, when both arrays hold values of one length; else None."""
    arrays = []
    for key in PUBLISHED_SPEED_KEYS:
        values = decode_value(stops_data.get(key))
        try:
            array = np.asarray(values if values is not None else [], dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return None
        arrays.append(array)
    stations, speeds = arrays
    if stations.size == 0 or stations.size != speeds.size or not np.all(np.isfinite(stations)):
        return None
    return tuple(float(v) for v in stations), tuple(float(v) for v in speeds)


def _optional_text(value: Any) -> str | None:
    return None if value is None else str(value)


def _scenario_cell(raw: Any) -> CoypuScenarioCell | None:
    if not isinstance(raw, dict):
        return None
    index = raw.get("vehicleIndex")
    tier = SCENARIO_TIERS.get(str(raw.get("profileKey")))
    direction = SCENARIO_DIRECTIONS.get(str(raw.get("direction")))
    pattern = raw.get("patternKey")
    if (
        type(index) is not int
        or index < 0
        or tier is None
        or direction is None
        or pattern not in PATTERN_KEYS
    ):
        return None
    return CoypuScenarioCell(
        vehicle_index=index,
        vehicle_name=_text(raw.get("vehicleName")),
        pattern=pattern,
        tier=tier,
        direction=direction,
        status=_text(raw.get("status")),
        raw_total_run_s=_finite(raw.get("rawTotalRunS")),
        raw_origin_dest_s=_finite(raw.get("rawOriginDestS")),
        origin_stop_id=_optional_text(raw.get("originStopId")),
        destination_stop_id=_optional_text(raw.get("destinationStopId")),
    )


def _scenario_cells(data_storage: dict[str, Any]) -> tuple[tuple[CoypuScenarioCell, ...], int]:
    """The cells of the archive's scenario matrix, and how many cells were skipped because they name no
    known vehicle index, tier, direction or pattern. No matrix gives no cell."""
    matrix = data_storage.get(SCENARIO_MATRIX_KEY)
    if not isinstance(matrix, dict):
        return (), 0
    cells = []
    skipped = 0
    for raw in matrix.get("cells") or []:
        cell = _scenario_cell(raw)
        if cell is None:
            skipped += 1
        else:
            cells.append(cell)
    return tuple(cells), skipped


def vehicle_rows_from_settings(settings: dict[str, Any], index: int) -> CoypuVehicleRows | None:
    """Vehicle `index`'s rows from a `.coypu` archive's `settingsData`, kept exactly as COYPU stores them.
    The vehicles are `archive_vehicles`: the list, else COYPU's one legacy vehicle.

    Returns None when `index` has no vehicle, and raises when the entry has a `trainParam` but no speed or
    deceleration, as `dynamics_from_coypu` does.
    """
    vehicles = archive_vehicles(settings)
    if not (0 <= index < len(vehicles)):
        return None
    entry = vehicles[index]
    train_param = entry.get("trainParam") or []
    if not train_param or not train_param[0]:
        return None
    name = str(train_param[0][0])
    if "trainMaxSpeed" not in entry or "trainBrakeDecel" not in entry:
        raise ValueError(
            f"vehicle {index} ({name}): archive settings has trainParam but no trainMaxSpeed/trainBrakeDecel"
        )
    # A key the archive lacks stays None, so COYPU sees it missing; a key present with no rows is ()
    res_rows = entry.get("trainRes")
    train_res = None if res_rows is None else (tuple(res_rows[0]) if res_rows and res_rows[0] else ())
    trac_rows = entry.get("trainTrac")
    train_trac = None if trac_rows is None else tuple(tuple(row) for row in trac_rows if row)
    plot = entry.get("speedLimitPlot")
    return CoypuVehicleRows(
        name=name,
        train_param=tuple(train_param[0]),
        train_res=train_res,
        train_trac=train_trac,
        max_speed_kmh=float(entry["trainMaxSpeed"]),
        brake_decel_ms2=float(entry["trainBrakeDecel"]),
        max_cant_deficiency_mm=float(entry.get("maxCantDeficiencyMm", DEFAULT_MAX_CANT_DEFICIENCY_MM)),
        initial_speed_kmh=float(entry.get("trainInitialSpeed", 0.0)),
        final_speed_kmh=float(entry.get("trainFinalSpeed", 0.0)),
        speed_limit_plot=None if plot is None else tuple(str(key) for key in plot),
    )
