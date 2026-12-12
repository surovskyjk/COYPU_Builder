"""The committed DXF fixtures are the bytes their generator writes (T-183). Regenerating changes nothing."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

GENERATOR = Path(__file__).resolve().parents[2] / "tools" / "make_dxf_fixtures.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dxf"
FIXTURE_COUNT = 11


def test_every_committed_fixture_is_byte_identical_to_a_regeneration(tmp_path):
    done = subprocess.run(
        [sys.executable, "-X", "utf8", str(GENERATOR), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    committed = sorted(FIXTURES.glob("*.dxf"))
    assert len(committed) == FIXTURE_COUNT
    assert sorted(p.name for p in tmp_path.glob("*.dxf")) == [p.name for p in committed]
    for item in committed:
        assert (tmp_path / item.name).read_bytes() == item.read_bytes(), item.name
