"""COYPU vehicle dynamics: the Meta/Param/Res/Trac vehicle CSV and the `.coypu` archive's per-vehicle
settings block (both documented in docs/data-contracts/coypu-kinematics.md). Both key on `vehicleName`;
matching that name against the geometry catalogue (`coypu_io_coypu/catalogue/vehicles.py`) is `resolve()`'s
job -- a
non-match there is a normal outcome, not an error, so this module never raises for it.

Both sources express `trainMaxSpeed`/`maxSpeedKmh` in km/h and the traction bands as a polynomial calibrated
for `v` in km/h (`F(v_kmh) = b0 + b1*v_kmh + b2*v_kmh^2`, kN); `VehicleDynamics` is SI-normalised on import so
nothing downstream has to remember which source a number came from. Substituting `v_kmh = 3.6*v_ms` keeps
`F` identical while re-expressing the polynomial in `v_ms`, which is what `TractionBand` documents:
`b0' = b0`, `b1' = 3.6*b1`, `b2' = 3.6^2*b2`. The Davis resistance coefficients (`davis_a/b/c`) carry no such
documented formula in the data contract, so they are copied through unconverted -- see the T-113 closing
report.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import math
from pathlib import Path

from coypu_io_coypu.archive import CoypuProject
from coypu_io_coypu.engine_defaults import (
    DEFAULT_BRAKE_DECEL_MS2,
    DEFAULT_MAX_CANT_DEFICIENCY_MM,
    DEFAULT_MAX_SPEED_KMH,
    DEFAULT_ROT_MASS_FACTOR,
)
from coypu_io_coypu.engine_inputs import decode_coypu_text
from coypu_kernel.modes import Mode
from coypu_kinematics.vehicle import CarSpec, CoypuVehicleRows, TractionBand, VehicleDynamics, VehicleSpec

KMH_TO_MS = 1.0 / 3.6


def _traction_band_from_kmh(
    v_bottom_kmh: float, v_top_kmh: float, b0: float, b1: float, b2: float
) -> TractionBand:
    return TractionBand(
        v_bottom_ms=v_bottom_kmh * KMH_TO_MS,
        v_top_ms=v_top_kmh * KMH_TO_MS,
        b0=b0,
        b1=b1 * 3.6,
        b2=b2 * 3.6 * 3.6,
    )


def _csv_sections(text: str) -> tuple[dict[str, str], list[str] | None, list[str] | None, list[list[str]]]:
    """The Meta map, the first Param row, the first Res row and every Trac row of an extended vehicle CSV.

    The rows are read as COYPU's `parseCsvText` reads them: a row needs the column count its section names,
    and a repeated Param or Res row is ignored after the first.
    """
    meta: dict[str, str] = {}
    param_row: list[str] | None = None
    res_row: list[str] | None = None
    trac_rows: list[list[str]] = []

    for row in csv.reader(io.StringIO(text), delimiter=","):
        if not row or not row[0].strip():
            continue
        section = row[0].strip().lower()
        if section == "section":
            continue
        if section == "meta" and len(row) >= 3:
            meta[row[1].strip()] = row[2].strip()
        elif section == "param" and len(row) >= 4 and param_row is None:
            param_row = row
        elif section == "res" and len(row) >= 5 and res_row is None:
            res_row = row
        elif section == "trac" and len(row) >= 7:
            trac_rows.append(row)
    return meta, param_row, res_row, trac_rows


def _vehicle_csv_text(path: Path) -> str:
    # COYPU's parseCatalogFile reads the file with readfile.ReadFile.Read, so the bytes decode the same way
    return decode_coypu_text(path.read_bytes())


def _to_float(text: str, fallback: float) -> float:
    # vehicle_catalog.toFloat: a value that is not a number takes the fallback, it does not raise
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return fallback


def read_vehicle_csv(path: str | Path) -> tuple[str, VehicleDynamics]:
    """Parse the extended vehicle CSV (`Section,Col1,...` rows tagged `Meta`/`Param`/`Res`/`Trac`).

    `Meta` (when present) wins over the values duplicated in `Param`, matching COYPU's own reference reader.
    A CSV missing its `Res` and/or `Trac` rows leaves the corresponding `VehicleDynamics` fields `None`/`()`
    rather than fabricating zeros.
    """
    path = Path(path)
    meta, param_row, res_row, trac_rows = _csv_sections(_vehicle_csv_text(path))

    if "vehicleName" in meta:
        name = meta["vehicleName"]
    elif param_row is not None:
        name = param_row[1].strip()
    else:
        raise ValueError(f"{path}: vehicle CSV has neither a Meta 'vehicleName' row nor a Param row")

    if "massTonnes" in meta:
        mass_t = float(meta["massTonnes"])
    elif param_row is not None:
        mass_t = float(param_row[3])
    else:
        raise ValueError(f"{path}: vehicle CSV supplies no mass (neither Meta 'massTonnes' nor Param)")

    if "rotMassFactor" in meta:
        rotating_mass_factor = float(meta["rotMassFactor"])
    elif param_row is not None:
        rotating_mass_factor = float(param_row[2])
    else:
        raise ValueError(f"{path}: vehicle CSV supplies no rotating-mass factor")

    if "maxSpeedKmh" not in meta:
        raise ValueError(f"{path}: vehicle CSV has no Meta 'maxSpeedKmh' row")
    max_speed_ms = float(meta["maxSpeedKmh"]) * KMH_TO_MS

    if "brakeDecelMs2" not in meta:
        raise ValueError(f"{path}: vehicle CSV has no Meta 'brakeDecelMs2' row")
    brake_decel_ms2 = float(meta["brakeDecelMs2"])

    max_tractive_force_kn = float(meta["maxTractiveForceKN"]) if "maxTractiveForceKN" in meta else None

    if res_row is not None:
        davis_a, davis_b, davis_c = float(res_row[2]), float(res_row[3]), float(res_row[4])
    else:
        davis_a = davis_b = davis_c = None

    traction_bands = tuple(
        _traction_band_from_kmh(float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[6]))
        for r in trac_rows
    )

    dynamics = VehicleDynamics(
        mass_t=mass_t,
        rotating_mass_factor=rotating_mass_factor,
        max_speed_ms=max_speed_ms,
        brake_decel_ms2=brake_decel_ms2,
        max_tractive_force_kn=max_tractive_force_kn,
        davis_a=davis_a,
        davis_b=davis_b,
        davis_c=davis_c,
        traction_bands=traction_bands,
    )
    return name, dynamics


def dynamics_from_coypu(project: CoypuProject, index: int) -> tuple[str, VehicleDynamics] | None:
    """Read vehicle `index`'s dynamics out of a `.coypu` archive's `vehicleConfiguration.settingsData`.

    `trainParam` is the only piece the Preconditions promise; `trainRes`/`trainTrac`/`trainMaxSpeed`/
    `trainBrakeDecel` live alongside it per vehicle and are used when present. The archive never states a
    `maxTractiveForceKN` (that is a CSV `Meta`-only field), so that field is always `None` here.
    Returns `None` when `index` has no vehicle at all, not when a match to the geometry catalogue fails --
    that is `resolve()`'s concern, and a normal outcome.
    """
    vehicles = project.vehicle_settings()
    if not (0 <= index < len(vehicles)):
        return None
    entry = vehicles[index]

    train_param = entry.get("trainParam") or []
    if not train_param or not train_param[0]:
        return None
    name, rot_mass, mass_t = train_param[0][0], train_param[0][1], train_param[0][2]

    if "trainMaxSpeed" not in entry or "trainBrakeDecel" not in entry:
        raise ValueError(
            f"vehicle {index} ({name}): archive settings has trainParam but no trainMaxSpeed/trainBrakeDecel"
        )
    max_speed_ms = float(entry["trainMaxSpeed"]) * KMH_TO_MS
    brake_decel_ms2 = float(entry["trainBrakeDecel"])

    res_rows = entry.get("trainRes") or []
    if res_rows and res_rows[0]:
        davis_a, davis_b, davis_c = float(res_rows[0][1]), float(res_rows[0][2]), float(res_rows[0][3])
    else:
        davis_a = davis_b = davis_c = None

    trac_rows = entry.get("trainTrac") or []
    traction_bands = tuple(
        _traction_band_from_kmh(float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]))
        for r in trac_rows
        if r
    )

    dynamics = VehicleDynamics(
        mass_t=float(mass_t),
        rotating_mass_factor=float(rot_mass),
        max_speed_ms=max_speed_ms,
        brake_decel_ms2=brake_decel_ms2,
        max_tractive_force_kn=None,
        davis_a=davis_a,
        davis_b=davis_b,
        davis_c=davis_c,
        traction_bands=traction_bands,
    )
    return str(name), dynamics


def merge_dynamics(spec: VehicleSpec, dynamics: VehicleDynamics) -> VehicleSpec:
    return dataclasses.replace(spec, dynamics=dynamics)


GENERIC_SPEC_KEY = "coypu_vehicle"
"""The `spec_key` of a trainset made for an archive vehicle that no catalogue entry matches (T-255)."""
GENERIC_CAR_MAX_M = 26.5
"""A generic consist is cut into equal cars no longer than this."""
GENERIC_LENGTH_M = 25.0
"""The length of a generic consist whose vehicle states none."""


def generic_spec(name: str, length_m: float | None) -> VehicleSpec:
    """A consist of `length_m` in equal plain cars for an archive vehicle the catalogue does not hold, drawn
    procedurally. Its rows, not this spec, drive the engines; only its length and look come from here."""
    length = float(length_m) if length_m is not None and length_m > 0.0 else GENERIC_LENGTH_M
    count = max(1, math.ceil(length / GENERIC_CAR_MAX_M))
    car_m = length / count
    car = CarSpec(
        name=name,
        length_m=car_m,
        width_m=2.9,
        height_m=3.1,  # the body's own height above `floor_height_m`: the roof stands 4.2 m over the rails
        floor_height_m=1.1,
        bogie_pivot_distance_m=0.7 * car_m,
        bogie_wheelbase_m=2.5,
        wheel_diameter_m=0.9,
    )
    return VehicleSpec(
        key=GENERIC_SPEC_KEY,
        name=name,
        mode=Mode.HEAVY_RAIL,
        gauge_mm=1435.0,
        cars=(car,) * count,
        provenance="an archive vehicle with no catalogue entry: plain cars of its length",
    )


def read_vehicle_csv_rows(path: str | Path) -> CoypuVehicleRows:
    """The raw COYPU rows of an extended vehicle CSV, read the way COYPU's `parseCatalogFile` reads it.

    The speeds stay km/h and the bands keep COYPU's polynomial in km/h. A value that is missing or not a
    number takes COYPU's fallback, as `toFloat` gives it. The name is the Meta `vehicleName`, else the Param
    row's name, else the file stem. The length comes from the Param row's fifth column unless the Meta block
    states `lengthM`. A file with no Res row has COYPU's zero coefficients, and one with no `maxSpeedKmh`
    takes the top speed of its traction bands, or COYPU's default when they give none. The CSV has no initial
    or final speed, so both are 0.0 as in COYPU.
    """
    path = Path(path)
    meta, param_row, res_row, trac_rows = _csv_sections(_vehicle_csv_text(path))

    name = ""
    rot_mass = DEFAULT_ROT_MASS_FACTOR
    mass_t = 0.0
    length_m = 0.0
    if param_row is not None:
        name = param_row[1].strip()
        rot_mass = _to_float(param_row[2], DEFAULT_ROT_MASS_FACTOR)
        mass_t = _to_float(param_row[3], 0.0)
        length_m = _to_float(param_row[4], 0.0) if len(param_row) >= 5 else 0.0
    if "vehicleName" in meta:
        name = meta["vehicleName"]
    if not name:
        name = Path(path.name).stem or "Vehicle"
    if "rotMassFactor" in meta:
        rot_mass = _to_float(meta["rotMassFactor"], rot_mass)
    if "massTonnes" in meta:
        mass_t = _to_float(meta["massTonnes"], mass_t)
    if "lengthM" in meta:
        length_m = _to_float(meta["lengthM"], length_m)

    bands = tuple(
        (
            name,
            _to_float(r[2], 0.0),
            _to_float(r[3], 0.0),
            _to_float(r[4], 0.0),
            _to_float(r[5], 0.0),
            _to_float(r[6], 0.0),
        )
        for r in trac_rows
    )
    if "maxSpeedKmh" in meta:
        max_speed_kmh = _to_float(meta["maxSpeedKmh"], DEFAULT_MAX_SPEED_KMH)
    else:
        max_speed_kmh = max((band[2] for band in bands), default=0.0) or DEFAULT_MAX_SPEED_KMH
    brake_decel = DEFAULT_BRAKE_DECEL_MS2
    if "brakeDecelMs2" in meta:
        brake_decel = _to_float(meta["brakeDecelMs2"], DEFAULT_BRAKE_DECEL_MS2)
    max_cant_deficiency = (
        _to_float(meta["maxCantDeficiencyMm"], DEFAULT_MAX_CANT_DEFICIENCY_MM)
        if "maxCantDeficiencyMm" in meta
        else DEFAULT_MAX_CANT_DEFICIENCY_MM
    )
    if res_row is not None:
        train_res = (name, _to_float(res_row[2], 0.0), _to_float(res_row[3], 0.0), _to_float(res_row[4], 0.0))
    else:
        train_res = (name, 0.0, 0.0, 0.0)
    return CoypuVehicleRows(
        name=name,
        train_param=(name, rot_mass, mass_t, length_m),
        train_res=train_res,
        train_trac=bands,
        max_speed_kmh=max_speed_kmh,
        brake_decel_ms2=brake_decel,
        max_cant_deficiency_mm=max_cant_deficiency,
    )


def rows_from_spec(spec: VehicleSpec) -> CoypuVehicleRows:
    """A Builder catalogue vehicle as COYPU rows, by the inverse of the SI conversion in `read_vehicle_csv`.

    The conversion is not bit-exact with COYPU's own numbers, because COYPU never saw this vehicle. The rows
    are therefore marked `comparable_to_coypu=False`. Builder keeps no ceiling for a catalogue vehicle, so the
    COYPU default applies.
    """
    dynamics = spec.dynamics
    if dynamics is None:
        raise ValueError(f"vehicle {spec.name!r} has no traction, resistance or mass data to run")
    if dynamics.davis_a is None or dynamics.davis_b is None or dynamics.davis_c is None:
        raise ValueError(
            f"vehicle {spec.name!r} has no Davis resistance coefficients; "
            "COYPU's engine would fall back to 1, 1, 1"
        )
    name = spec.name
    return CoypuVehicleRows(
        name=name,
        train_param=(name, dynamics.rotating_mass_factor, dynamics.mass_t, spec.length_m),
        train_res=(name, dynamics.davis_a, dynamics.davis_b, dynamics.davis_c),
        train_trac=tuple(
            (
                name,
                band.v_bottom_ms * 3.6,
                band.v_top_ms * 3.6,
                band.b0,
                band.b1 / 3.6,
                band.b2 / (3.6 * 3.6),
            )
            for band in dynamics.traction_bands
        ),
        max_speed_kmh=dynamics.max_speed_ms * 3.6,
        brake_decel_ms2=dynamics.brake_decel_ms2,
        max_cant_deficiency_mm=DEFAULT_MAX_CANT_DEFICIENCY_MM,
        comparable_to_coypu=False,
    )
