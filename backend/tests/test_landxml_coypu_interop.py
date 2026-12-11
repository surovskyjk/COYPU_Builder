"""T-169 acceptance 4: COYPU reads the LandXML that Builder writes. Opt-in.

Skipped unless `COYPU_SOURCE` (a COYPU checkout) and `COYPU_PYTHON` (that checkout's interpreter) are both
set. The checkout is only read: its `readfile.ParseLandXML` runs in a subprocess under `COYPU_PYTHON` on files
this test writes into a temporary folder. Its dense samples (station in km and COYPU's internal Křovák point)
are compared with Builder's own positions at the same stations, in metres on the Křovák plane.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from pyproj import Transformer

from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_io_landxml.writer import write_landxml
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment

COYPU_SOURCE = os.environ.get("COYPU_SOURCE", "")
COYPU_PYTHON = os.environ.get("COYPU_PYTHON", "")
pytestmark = pytest.mark.skipif(
    not (COYPU_SOURCE and COYPU_PYTHON),
    reason="COYPU_SOURCE and COYPU_PYTHON must both be set to run the COYPU interop check",
)

MARKER = "COYPU-JSON "
POSITION_TOLERANCE_M = 1e-3
LENGTH_TOLERANCE_M = 1e-3

DRIVER = f'''
import json
import sys

import numpy as np

sys.path.insert(0, sys.argv[1])
import readfile
from readfile import ReadFile

internal = {{}}
projected = readfile.transformToLatLon


def recording(x, y, epsg_input, transformer=None):
    lat, lon = projected(x, y, epsg_input, transformer)
    for xi, yi, la, lo in zip(np.asarray(x, float), np.asarray(y, float), np.asarray(lat, float),
                              np.asarray(lon, float)):
        internal[(float(la), float(lo))] = (float(xi), float(yi))
    return lat, lon


readfile.transformToLatLon = recording
with open(sys.argv[2], "rb") as handle:
    parsed = ReadFile().ParseLandXML(handle.read(), "EPSG:5514", 0)
if "error" in parsed:
    print("{MARKER}" + json.dumps({{"error": parsed["error"]}}))
else:
    dense = []
    for s, lat, lon in parsed["denseAlignment"]:
        x, y = internal[(float(lat), float(lon))]
        dense.append([float(s), x, y, float(lat), float(lon)])
    print("{MARKER}" + json.dumps({{"dense": dense}}))
'''


def _pyc_files(root: str) -> set[str]:
    """Every .pyc under the COYPU checkout, skipping its virtual environment and version control."""
    found: set[str] = set()
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".venv", ".git")]
        found.update(os.path.join(folder, f) for f in files if f.endswith(".pyc"))
    return found


def _coypu_dense(driver: Path, landxml: Path) -> list[list[float]]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [COYPU_PYTHON, "-B", "-X", "utf8", str(driver), COYPU_SOURCE, str(landxml)],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    lines = [line for line in result.stdout.splitlines() if line.startswith(MARKER)]
    assert lines, result.stdout[-2000:]
    payload = json.loads(lines[-1][len(MARKER) :])
    assert "error" not in payload, payload.get("error")
    return payload["dense"]


def _synthetic_clothoid_alignment() -> Alignment:
    """Line, clothoid entry, arc, clothoid exit, line: Krovak coordinates of the Czech range."""
    line = Line(-732000.0, -1024000.0, 0.3, 150.0)
    entry = Clothoid(*line.end, line.heading_end, 90.0, 0.0, 1 / 250)
    arc = CircularArc(*entry.end, entry.heading_end, 200.0, 1 / 250)
    exit_ = Clothoid(*arc.end, arc.heading_end, 90.0, 1 / 250, 0.0)
    tail = Line(*exit_.end, exit_.heading_end, 60.0)
    horizontal = HorizontalAlignment((line, entry, arc, exit_, tail))
    vertical = VerticalAlignment.constant(200.0, horizontal.stations[0], horizontal.station_end)
    cant = CantProfile.zero(horizontal.stations[0], horizontal.station_end)
    return Alignment(horizontal, vertical, cant, name="synthetic_clothoid")


def _compare(
    driver: Path, workdir: Path, alignment: Alignment, crs: ProjectCRS, name: str
) -> tuple[float, float, float]:
    """(largest position difference in the project CRS, the same through WGS84, length difference), metres.

    COYPU's own EPSG:5514 reading gives its internal point (x, y) with E = -y and N = -x
    (`transformToLatLon`), which is compared with Builder's (E, N). The WGS84 figure goes through pyproj
    twice and carries that round trip's own error (about 1.3 to 1.4 mm on the Krovak plane), so it is
    reported, not asserted."""
    written = write_landxml([alignment], crs)
    path = workdir / f"{name}.xml"
    path.write_bytes(written)
    dense = np.array(_coypu_dense(driver, path))
    stations_m = dense[:, 0] * 1000.0
    clipped = np.clip(stations_m, alignment.station_start, alignment.station_end)
    builder_en = alignment.horizontal.point(clipped)
    coypu_e, coypu_n = -dense[:, 2], -dense[:, 1]
    deviation = np.hypot(coypu_e - builder_en[:, 0], coypu_n - builder_en[:, 1])
    to_crs = Transformer.from_crs("EPSG:4326", crs.crs, always_xy=True)
    wgs_e, wgs_n = (np.asarray(v) for v in to_crs.transform(dense[:, 4], dense[:, 3]))
    wgs_deviation = np.hypot(wgs_e - builder_en[:, 0], wgs_n - builder_en[:, 1])
    length_difference = abs((stations_m.max() - stations_m.min()) - alignment.length)
    return float(deviation.max()), float(wgs_deviation.max()), float(length_difference)


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("coypu-driver") / "coypu_driver.py"
    path.write_text(DRIVER, encoding="utf-8", newline="\n")
    return path


def test_coypu_reads_the_kralupy_round_trip_within_a_millimetre(driver, kralupy_xml, tmp_path):
    crs = ProjectCRS("EPSG:5514")
    [alignment] = [to_alignment(raw, crs).alignment for raw in read_landxml(kralupy_xml)]
    deviation, wgs, length_difference = _compare(driver, tmp_path, alignment, crs, "kralupy_builder")
    print(f"kralupy: EN {deviation:.6g} m, via WGS84 {wgs:.6g} m, length {length_difference:.6g} m")
    assert deviation <= POSITION_TOLERANCE_M
    assert length_difference <= LENGTH_TOLERANCE_M


def test_coypu_reads_a_synthetic_clothoid_alignment_within_a_millimetre(driver, tmp_path):
    crs = ProjectCRS("EPSG:5514")
    alignment = _synthetic_clothoid_alignment()
    deviation, wgs, length_difference = _compare(driver, tmp_path, alignment, crs, "clothoid_builder")
    print(f"clothoid: EN {deviation:.6g} m, via WGS84 {wgs:.6g} m, length {length_difference:.6g} m")
    assert deviation <= POSITION_TOLERANCE_M
    assert length_difference <= LENGTH_TOLERANCE_M


def test_reading_through_coypu_writes_no_bytecode_into_its_checkout(driver, tmp_path):
    path = tmp_path / "bytecode_check.xml"
    path.write_bytes(write_landxml([_synthetic_clothoid_alignment()], ProjectCRS("EPSG:5514")))
    before = _pyc_files(COYPU_SOURCE)
    _coypu_dense(driver, path)
    assert _pyc_files(COYPU_SOURCE) == before
