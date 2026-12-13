"""COYPU archives, kinematics CSV, COYPU vehicles, the vehicle catalogue and the shared engines' adapter.

`CoypuProject` and `read_coypu` are loaded on first use (PEP 562), so the shared engines' child process
(T-170 B2), which imports `engine_job` only, does not import the archive reader.
"""

from importlib import import_module
from typing import Any

__all__ = ["CoypuProject", "read_coypu"]


def __getattr__(name: str) -> Any:
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.archive"), name)
    globals()[name] = value
    return value
