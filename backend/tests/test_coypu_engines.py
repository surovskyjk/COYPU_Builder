"""The shared COYPU engines package (T-170 A).

The two modules are COYPU v0.4.0 byte for byte, so their hashes are pinned here. The smoke run builds its
corridor and vehicle in code: no COYPU data and no line data enters the repository.
"""

import hashlib
import pathlib

import numpy as np

# SHA-256 of the git blobs at COYPU v0.4.0 (LF line endings, as stored in git)
PINNED_SHA256 = {
    "vehicle_engine.py": "2d361b597d61333d7c55f81eb6fcde1b9a60aa5d9798ea5f1b42c62503e8eb13",
    "geometry_engine.py": "d468da7fb5b0a7faa1bbd861773c56e5a6092b97e1dab1c7a0ed47ed854adeeb",
}

KINEMATICS_KEYS = (
    "kinematicsStationM",
    "kinematicsSpeedM",
    "kinematicsTimeS",
    "kinematicsAcceleration",
    "kinematicsForceTractionKN",
    "kinematicsForceBrakingKN",
    "kinematicsForceResistanceKN",
    "kinematicsDwellTimesS",
)

PROFILES = ("I100", "I130", "I150", "K")

# (length m, kappa at start 1/m, kappa at end 1/m). The engines read two samples per element, start and end.
CORRIDOR_ELEMENTS = (
    (600.0, 0.0, 0.0),
    (120.0, 0.0, 1 / 450),
    (400.0, 1 / 450, 1 / 450),
    (120.0, 1 / 450, 0.0),
    (500.0, 0.0, 0.0),
    (150.0, 0.0, -1 / 700),
    (500.0, -1 / 700, -1 / 700),
    (150.0, -1 / 700, 0.0),
    (800.0, 0.0, 0.0),
)
CANT_MM = 100.0

# Synthetic design norms: rows of [vMin, vMax, then one column per approach (nLin reads two per approach)]
SYNTHETIC_NORMS = {
    "I": [[0, 360, 80, 70, 60]],
    "dI": [[0, 360, 60, 50, 40]],
    "nLin": [[0, 360, 10, 500, 7, 500, 6, 400]],
    "nILin": [[0, 360, 10, 8, 6]],
}


def build_corridor_landxml():
    stations, geometry, kappa, sign = [], [], [], []
    position = 0.0
    boundaries = [0.0]
    for length, kappaStart, kappaEnd in CORRIDOR_ELEMENTS:
        if kappaStart == 0 and kappaEnd == 0:
            kind = "Line"
            elementSign = 0.0
        elif kappaStart == kappaEnd:
            kind = "Curve"
            elementSign = float(np.sign(kappaStart))
        else:
            kind = "Spiral"
            elementSign = float(np.sign(kappaStart if kappaStart != 0 else kappaEnd))
        stations.extend([position, position + length])
        kappa.extend([kappaStart, kappaEnd])
        geometry.extend([kind, kind])
        sign.extend([elementSign, elementSign])
        position += length
        boundaries.append(position)

    cant = []
    for index in range(len(CORRIDOR_ELEMENTS) + 1):
        value = 0.0
        if index >= 1 and _is_curve(CORRIDOR_ELEMENTS[index - 1]):
            value = float(np.sign(CORRIDOR_ELEMENTS[index - 1][1])) * CANT_MM
        if index < len(CORRIDOR_ELEMENTS) and _is_curve(CORRIDOR_ELEMENTS[index]):
            value = float(np.sign(CORRIDOR_ELEMENTS[index][1])) * CANT_MM
        cant.append(value)

    return {
        "stationHorizontal": np.array(stations) / 1000.0,
        "geometryType": np.array(geometry),
        "curvature": np.array(kappa, dtype=float),
        "curvatureSign": np.array(sign, dtype=float),
        "stationCant": np.array(boundaries) / 1000.0,
        "cant": np.array(cant, dtype=float),
        "stationVertical": np.array([0.0, 1.5, position / 1000.0]),
        "slope": np.array([0.0, 8.0]),
    }


def _is_curve(element):
    _, kappaStart, kappaEnd = element
    return kappaStart == kappaEnd and kappaStart != 0


def build_storage(lxml):
    settings = {
        "designApproach": "standard",
        "trainStops": [[1.2, 20.0]],
        "vInit": [120],
        "iterationStep": 5.0,
        "maxIterations": 50,
        "maxD": [150],
        "disableGeometryMaxD": False,
        "balanceInflectionCants": False,
        "defaultDwellTime": 30.0,
        **SYNTHETIC_NORMS,
        "vehicles": [
            {
                "trainMaxSpeed": 160.0,
                "trainBrakeDecel": 0.45,
                "trainInitialSpeed": 0.0,
                "trainFinalSpeed": 0.0,
                "trainParam": [["Synthetic", 1.08, 200.0, 50.0]],
                "trainRes": [["Synthetic", 1.6, 0.004, 0.0002]],
                "trainTrac": [["Synthetic", 0, 160, 200.0, 0.0, 0.0]],
                "speedLimitPlot": ["stationSpeed150", "speedLimits150"],
                "runReversed": False,
            }
        ],
    }
    return {"settingsData": settings, "LandXML": lxml, "defaultProfile": "I150"}


def test_package_modules_match_coypu_v040():
    from coypu_engines import geometry_engine, vehicle_engine

    for name, module in (("vehicle_engine.py", vehicle_engine), ("geometry_engine.py", geometry_engine)):
        digest = hashlib.sha256(pathlib.Path(module.__file__).read_bytes()).hexdigest()
        assert digest == PINNED_SHA256[name], name


def test_package_imports():
    import coypu_engines
    from coypu_engines import geometry_engine, vehicle_engine

    assert coypu_engines.__version__ == "0.4.0"
    assert hasattr(geometry_engine, "GeometryCalculator")
    assert hasattr(vehicle_engine, "VehicleCalculator")
    assert len(vehicle_engine.KINEMATICS_RESULT_KEYS) == len(KINEMATICS_KEYS)


def test_smoke_run_both_engines_on_synthetic_corridor():
    from coypu_engines import geometry_engine, vehicle_engine

    for loopName in ("runCalculationLoop", "runCalculationLoopI"):
        storage = build_storage(build_corridor_landxml())
        geometryCalc = geometry_engine.GeometryCalculator(storage)
        getattr(geometryCalc, loopName)()

        converged = {profile: storage["LandXML"][f"converged_{profile}"] for profile in PROFILES}
        assert all(converged.values()), (loopName, converged)
        for suffix in ("100", "130", "150", "K"):
            assert np.all(np.isfinite(storage[f"speedLimits{suffix}"]))

        vehicleCalc = vehicle_engine.VehicleCalculator(storage)
        vehicleCalc.calculateKinematics()
        vehicleCalc.speedLimitsToTime()

        speeds = storage["kinematicsSpeedM_0"]
        assert len(speeds) == len(storage["kinematicsStationM_0"]) > 0
        assert np.all(np.isfinite(speeds))
        assert float(np.max(speeds)) > 0.0
        for key in KINEMATICS_KEYS:
            assert f"{key}_0" in storage, (loopName, key)
        assert "kinematicsWarning_0" not in storage
