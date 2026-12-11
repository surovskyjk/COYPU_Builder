"""The repair worker's entry does not load the heavy geometry stack (T-163, item 8): `coypu_io_mesh` loads its
public names on first use, so the worker's child, which only repairs shapes, starts without SciPy or pyproj.
Measured in a clean interpreter, since this test process has imported them already."""

from __future__ import annotations

import subprocess
import sys

_PROBE = (
    "import sys\n"
    "import coypu_io_mesh.repair\n"
    "heavy = [name for name in ('scipy', 'pyproj') if name in sys.modules]\n"
    "print(','.join(heavy))\n"
)


def test_the_repair_entry_does_not_load_scipy_or_pyproj():
    result = subprocess.run([sys.executable, "-c", _PROBE], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


def test_the_package_names_still_resolve_on_first_use():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import coypu_io_mesh as m; print(m.Profile.__name__, m.tube_indices.__name__, len(m.__all__))",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["Profile", "tube_indices", "7"]
