"""COYPU v0.4.0's default settings, norm tables and vehicle catalogue defaults, as data.

The settings are ported from `default_values.py`, `defVal` (COYPU v0.4.0, MIT). The GUI deep-copies them into
`settingsData` on a fresh project, and the engines read the norm tables (`I`, `dI`, `nLin`, `nILin`), `vInit`,
`iterationStep`, `maxIterations`, `maxD` and `designApproach` from there. The catalogue defaults are COYPU's
`vehicle_catalog` fallbacks for a vehicle whose file states no value. Values are copied unchanged; a change
here changes COYPU's results, so it must be made in COYPU first.
"""

from __future__ import annotations

import copy
from typing import Any

DEFAULT_MAX_CANT_DEFICIENCY_MM = 150.0
"""COYPU's `vehicle_catalog.DEFAULT_MAX_CANT_DEFICIENCY_MM`: the certified ceiling of a vehicle that states
none."""

DEFAULT_ROT_MASS_FACTOR = 1.08
"""COYPU's `vehicle_catalog.DEFAULT_ROT_MASS_FACTOR`, for a vehicle CSV without a rotating-mass factor."""

DEFAULT_BRAKE_DECEL_MS2 = 0.45
"""COYPU's `vehicle_catalog.DEFAULT_BRAKE_DECEL`, for a vehicle CSV without a brake deceleration."""

DEFAULT_MAX_SPEED_KMH = 120.0
"""COYPU's `vehicle_catalog.DEFAULT_MAX_SPEED`: the top speed when neither the Meta block nor the traction
bands give one."""

DEFAULT_SPEED_LIMIT_PLOT = ("stationSpeed150", "speedLimits150")
"""COYPU's `vehicle_catalog.DEFAULT_SPEED_LIMIT_PLOT`: the profile a vehicle runs on when its settings name
none."""

ENGINE_DEFAULT_SETTINGS: dict[str, Any] = {
    "I": [
        [0, 79, 80, 100, 130],
        [79, 230, 80, 100, 150],
        [230, 250, 70, 100, 130],
        [250, 300, 70, 80, 100],
        [300, 360, 60, 65, 90],
    ],
    "dI": [
        [0, 100, 50, 85, 100],
        [100, 120, 40, 85, 85],
        [120, 170, 40, 50, 60],
        [170, 230, 25, 30, 40],
    ],
    "nLin": [
        [0, 80, 10, 500, 6, 500, 6, 400],
        [80, 120, 10, 800, 7, 560, 6, 480],
        [120, 160, 10, 1200, 8, 960, 7, 840],
        [160, 200, 10, 1600, 8, 1280, 7, 1120],
        [200, 360, 7, 2000, 6, 1200, 5, 1000],
    ],
    "nILin": [
        [0, 160, 10, 4, 4],
        [160, 200, 10, 8, 6],
        [200, 360, 10, 9, 6],
    ],
    "vInit": [120],
    "iterationStep": 5.0,
    "maxIterations": 50,
    "profileDefault": ["I150"],
    "maxD": [150],
    "designApproach": "standard",
    "disableGeometryMaxD": False,
    "balanceInflectionCants": False,
    "alignmentOptimization": {
        "dMaxM": 0.5,
        "lMinM": 25.0,
        "lkMaxM": 250.0,
        "isRMaxEnabled": False,
        "rMaxM": 10000.0,
        "ratioCPercent": 50,
        "modeLcl": "shiftArc",
        "modeLscsl": "shiftAndExtend",
    },
    "trainRes": [["Generic BEMU", 1.6616, 0.00415, 0.00017]],
    "trainTrac": [
        ["Generic BEMU", 0, 53.724, 112.5, 0, 0],
        ["Generic BEMU", 53.724, 95.72, 264.1023212, -3.758085809, 0.017385477],
        ["Generic BEMU", 95.72, 160, 152.6900328, -1.247380411, 0.003296517],
    ],
    "trainBrakeDecel": 0.45,
    "trainParam": [["Generic BEMU", 1.08, 113.5, 52.9]],
    "maxCantDeficiencyMm": 150.0,
    "baselineVehicleNames": ["DMU BR 650 (CD 840)", "Generic BEMU", "Expres (230 km/h)"],
    "stopRecords": [],
    "defaultDwellTime": 30.0,
    "activeStopPattern": "Os",
    "spPopulationThreshold": 2000,
    "isSpThresholdAuto": True,
    "scheduleSettings": {
        "recoveryMargins": {
            "Os": {"percent": 5.0, "minutesPer100Km": 0.0, "fixedMinutes": 0.0},
            "Sp": {"percent": 5.0, "minutesPer100Km": 0.0, "fixedMinutes": 0.0},
            "Ex": {"percent": 5.0, "minutesPer100Km": 0.0, "fixedMinutes": 0.0},
        },
        "roundingStepMin": 0.5,
        "roundingMode": "nearest",
    },
}


def default_settings() -> dict[str, Any]:
    """A fresh deep copy of COYPU's default settings, safe to edit."""
    return copy.deepcopy(ENGINE_DEFAULT_SETTINGS)
