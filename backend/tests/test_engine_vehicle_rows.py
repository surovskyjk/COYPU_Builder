"""T-170 Part B1 without COYPU: the vehicle CSV reader takes COYPU's fallbacks as `parseCatalogFile` does.

The equivalence with COYPU itself is checked on the same synthetic files in `test_engine_equivalence.py`.
These tests state each fallback in words, so a change to it shows here even when COYPU is not installed.
"""

from __future__ import annotations

from pathlib import Path

from coypu_io_coypu.engine_defaults import DEFAULT_BRAKE_DECEL_MS2, DEFAULT_MAX_SPEED_KMH
from coypu_io_coypu.vehicles import read_vehicle_csv_rows

HEADER = "Section,Col1,Col2,Col3,Col4,Col5,Col6\n"
META_FULL = (
    "Meta,vehicleName,Test Vehicle\n"
    "Meta,maxSpeedKmh,130\n"
    "Meta,brakeDecelMs2,0.6\n"
    "Meta,lengthM,48.5\n"
    "Meta,massTonnes,62.5\n"
    "Meta,rotMassFactor,1.07\n"
    "Meta,maxCantDeficiencyMm,130\n"
)
PARAM = "Param,Test Vehicle,1.07,62.5,48.5\n"
RES = "Res,Test Vehicle,1.2,0.005,0.0004\n"
TRAC = "Trac,Test Vehicle,0,40,60,0.0,0.0\nTrac,Test Vehicle,40,130,50,0.0,0.0\n"


def write(tmp_path: Path, text: str, name: str = "vehicle.csv", encoding: str = "utf-8") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


def test_a_complete_file_gives_its_meta_values_and_its_res_and_bands(tmp_path):
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + META_FULL + PARAM + RES + TRAC))
    assert rows.name == "Test Vehicle"
    assert rows.train_param == ("Test Vehicle", 1.07, 62.5, 48.5)
    assert rows.train_res == ("Test Vehicle", 1.2, 0.005, 0.0004)
    assert rows.train_trac == (
        ("Test Vehicle", 0.0, 40.0, 60.0, 0.0, 0.0),
        ("Test Vehicle", 40.0, 130.0, 50.0, 0.0, 0.0),
    )
    assert rows.max_speed_kmh == 130.0
    assert rows.brake_decel_ms2 == 0.6
    assert rows.max_cant_deficiency_mm == 130.0
    assert rows.initial_speed_kmh == 0.0 and rows.final_speed_kmh == 0.0
    assert rows.comparable_to_coypu is True
    assert rows.speed_limit_plot is None


def test_the_length_comes_from_the_param_row_when_the_meta_block_has_no_length(tmp_path):
    meta = "".join(line for line in META_FULL.splitlines(keepends=True) if "lengthM" not in line)
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + meta + PARAM + RES + TRAC))
    assert rows.train_param[3] == 48.5
    assert rows.length_m == 48.5


def test_a_meta_length_wins_over_the_param_column(tmp_path):
    rows = read_vehicle_csv_rows(
        write(tmp_path, HEADER + META_FULL.replace("lengthM,48.5", "lengthM,60") + PARAM + RES + TRAC)
    )
    assert rows.train_param[3] == 60.0


def test_a_file_with_no_res_row_has_zero_coefficients_named_after_the_vehicle(tmp_path):
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + META_FULL + PARAM + TRAC))
    assert rows.train_res == ("Test Vehicle", 0.0, 0.0, 0.0)


def test_a_missing_max_speed_takes_the_top_speed_of_the_traction_bands(tmp_path):
    meta = META_FULL.replace("maxSpeedKmh,130", "")
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + meta + PARAM + RES + TRAC))
    assert rows.max_speed_kmh == 130.0


def test_a_missing_max_speed_with_no_bands_takes_the_default(tmp_path):
    meta = META_FULL.replace("maxSpeedKmh,130", "")
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + meta + PARAM + RES))
    assert rows.max_speed_kmh == DEFAULT_MAX_SPEED_KMH == 120.0


def test_a_missing_brake_deceleration_takes_the_default(tmp_path):
    meta = META_FULL.replace("brakeDecelMs2,0.6", "")
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + meta + PARAM + RES + TRAC))
    assert rows.brake_decel_ms2 == DEFAULT_BRAKE_DECEL_MS2 == 0.45


def test_a_value_that_is_not_a_number_takes_the_fallback_rather_than_raising(tmp_path):
    param = "Param,Test Vehicle,1.07,heavy,48.5\n"
    meta = META_FULL.replace("massTonnes,62.5", "")
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + meta + param + RES + TRAC))
    assert rows.train_param[2] == 0.0


def test_a_file_with_no_name_takes_its_stem(tmp_path):
    meta = META_FULL.replace("vehicleName,Test Vehicle", "")
    rows = read_vehicle_csv_rows(write(tmp_path, HEADER + meta + "Param,,1.07,62.5,48.5\n", "stem_name.csv"))
    assert rows.name == "stem_name"


def test_a_cp1250_file_with_no_declaration_is_read_as_cp1250(tmp_path):
    text = HEADER + META_FULL.replace("Test Vehicle", "Žďár") + PARAM.replace("Test Vehicle", "Žďár")
    rows = read_vehicle_csv_rows(write(tmp_path, text + RES + TRAC, encoding="cp1250"))
    assert rows.name == "Žďár"
