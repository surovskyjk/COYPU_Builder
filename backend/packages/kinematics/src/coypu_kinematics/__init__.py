"""Kinematics: train runs, their baked tables and trainset posing.

The names below are loaded on first use (PEP 562), so importing one submodule, such as `coypu_kinematics.run`,
does not import the trainset chain and through it SciPy. The shared engines' child process (T-170 B2) imports
`run` and `speeds` only, and starts faster for it.
"""

from importlib import import_module
from typing import Any

_EXPORTS = {
    "CREEP_SPEED_MS": "run",
    "DWELL_THRESHOLD_S_DEFAULT": "run",
    "STATION_EPSILON_M_DEFAULT": "run",
    "KinematicsRun": "run",
    "RunDirection": "run",
    "Stop": "run",
    "normalise_run": "run",
    "RunTable": "table",
    "StopTime": "table",
    "bake_run_table": "table",
    "BogiePose": "trainset",
    "CarPose": "trainset",
    "TrainsetPose": "trainset",
    "pose_trainset": "trainset",
    "pose_trainset_many": "trainset",
}

__all__ = [
    "CREEP_SPEED_MS",
    "DWELL_THRESHOLD_S_DEFAULT",
    "STATION_EPSILON_M_DEFAULT",
    "BogiePose",
    "CarPose",
    "KinematicsRun",
    "RunDirection",
    "RunTable",
    "Stop",
    "StopTime",
    "TrainsetPose",
    "bake_run_table",
    "normalise_run",
    "pose_trainset",
    "pose_trainset_many",
]


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.{module}"), name)
    globals()[name] = value
    return value
