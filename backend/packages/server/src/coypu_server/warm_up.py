"""The start-up warm-up (T-201): after READY, the modules that features need load in one background thread.

ADR 0012 keeps heavy dependencies out of `import coypu_server.app`, so `start` runs once the server has
answered READY and imports them, in the order the frame-rate requests reach them first. A request that needs a
module before the thread has imported it imports it itself, in its own handler path. Python's import lock
makes the two safe, and the request waits only for that module, not for the whole warm-up.

Parsing the built-in items is seconds of pure Python, and a request hands over between the event loop and a
worker many times. Each time it would wait for the interpreter's whole switch interval, so the interval is
`SWITCH_INTERVAL_S` while the thread runs, and the interpreter's own again after it (F448).
"""

from __future__ import annotations

import importlib
import logging
import sys
import threading
from collections.abc import Callable
from typing import Final

from coypu_io_gis import crs_search
from coypu_server import placement_catalogue

log = logging.getLogger("coypu_builder.warm_up")

MODULES: Final[tuple[str, ...]] = (
    # what `alignment.frame_table`, `design.preview` and the ghost previews reach first: the clothoid and the
    # cubic parabola (scipy.special), the project CRS of a preview (pyproj), and the definitions an array or a
    # generator preview reads (ruamel.yaml, jsonschema)
    "scipy.special",
    "pyproj.database",
    "pyproj.enums",
    "ruamel.yaml",
    "jsonschema",
    # the rest, in the order the features need them
    "networkx",
    "scipy.spatial",
    "coypu_io_gis.jobs",
)
"""The deferred imports, in the order the frame-rate requests and then the features need them."""

SWITCH_INTERVAL_S: Final = 0.0005
"""How long the warm-up thread keeps the interpreter while a request waits; Python's default is 5 ms."""

_lock = threading.Lock()
_started = False


def load() -> None:
    """Import every deferred module, parse the built-in items (seconds of YAML since T-286), and read the EPSG
    catalogue last."""
    for name in MODULES:
        importlib.import_module(name)
    placement_catalogue.builtin()
    crs_search.catalogue()


def start(load_step: Callable[[], None] = load) -> None:
    """Start the warm-up thread, once. `load_step` is `load` unless a test injects another."""
    global _started
    with _lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_run, args=(load_step,), name="coypu-warm-up", daemon=True).start()


def _run(load_step: Callable[[], None]) -> None:
    before = sys.getswitchinterval()
    sys.setswitchinterval(SWITCH_INTERVAL_S)
    try:
        load_step()
    except Exception as exc:  # not fatal: the request that needs the module imports it, and reports it
        log.warning("the start-up warm-up failed: %s", type(exc).__name__)
    finally:
        sys.setswitchinterval(before)
