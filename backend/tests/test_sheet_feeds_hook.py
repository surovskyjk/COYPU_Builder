"""The test-only hook `COYPU_TEST_SHEET_FEEDS` and the synthetic sheet service it names (T-242 contract 1).

The hook is read once, when `coypu_io_gis.cuzk_atom` is imported, so its cases run in a fresh interpreter.
Unset or empty, the provider keeps its feed URL, schemes and hosts; set to the service's URL, the `cuzk-dmr5g`
feed reads the service and nothing else changes; any other value is refused."""

from __future__ import annotations

import io
import json
import math
import os
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import laspy
import numpy as np
import pytest

from coypu_io_gis import cuzk_atom
from coypu_io_gis.cuzk_atom import TEST_SHEET_FEEDS, CuzkDataset
from fixtures.synthetic.cuzk_service import (
    SCENARIO_SHEET_M,
    SCENARIO_SPACING_M,
    sheet_grid,
    synthetic_sheet_service,
)
from fixtures.synthetic.terrain import surface

BACKEND = Path(__file__).resolve().parents[1]
DEADLINE_S = 120  # a fresh interpreter importing the provider: the hang guard, unscaled
BOX = (-746_200.0, -1_026_300.0, -744_650.0, -1_024_900.0)  # scenario 2's terrain clip
PROBE = (
    "import json; from coypu_io_gis import cuzk_atom as c; "
    "print(json.dumps({'feeds': {k.value: v for k, v in c.SERVICE_FEEDS.items()}, "
    "'schemes': list(c.ALLOWED_SCHEMES), 'hosts': list(c.ALLOWED_HOSTS)}))"
)


def _fresh(value: str | None) -> subprocess.CompletedProcess[str]:
    """The provider's feeds, schemes and hosts as a backend started with the hook at `value` reads them."""
    env = {key: item for key, item in os.environ.items() if key != TEST_SHEET_FEEDS}
    if value is not None:
        env[TEST_SHEET_FEEDS] = value
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-c", PROBE],
        capture_output=True,
        text=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
        env=env,
    )


def _state(value: str | None) -> dict:
    result = _fresh(value)
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout)


def test_an_unset_or_empty_hook_leaves_the_provider_as_it_was():
    unset = _state(None)
    assert _state("") == unset
    assert unset["schemes"] == ["https"]
    assert not {"127.0.0.1", "localhost"} & set(unset["hosts"])
    for url in unset["feeds"].values():
        parts = urlsplit(url)
        assert parts.scheme == "https" and parts.hostname not in ("127.0.0.1", "localhost"), url


def test_a_set_hook_points_only_the_dmr5g_feed_at_the_loopback_service():
    unset = _state(None)
    hooked = _state("http://127.0.0.1:45678")
    assert hooked["feeds"][CuzkDataset.DMR5G.value] == "http://127.0.0.1:45678/DMR5G.xml"
    others = {key: url for key, url in hooked["feeds"].items() if key != CuzkDataset.DMR5G.value}
    assert others == {key: url for key, url in unset["feeds"].items() if key != CuzkDataset.DMR5G.value}
    assert hooked["schemes"] == ["https", "http"]
    assert hooked["hosts"] == ["127.0.0.1", *unset["hosts"]]


@pytest.mark.parametrize(
    "value",
    [
        "https://127.0.0.1:45678",  # not http
        "http://192.0.2.1:45678",  # not the loopback host
        "http://user@127.0.0.1:45678",  # a user name
        "http://127.0.0.1:45678/feeds",  # a path
        "http://127.0.0.1:45678/?a=1",  # a query
        "file:///feeds",
    ],
)
def test_any_other_value_is_refused_and_changes_nothing(monkeypatch, value):
    monkeypatch.setitem(
        cuzk_atom.SERVICE_FEEDS, CuzkDataset.DMR5G, cuzk_atom.SERVICE_FEEDS[CuzkDataset.DMR5G]
    )
    monkeypatch.setattr(cuzk_atom, "ALLOWED_SCHEMES", cuzk_atom.ALLOWED_SCHEMES)
    monkeypatch.setattr(cuzk_atom, "ALLOWED_HOSTS", cuzk_atom.ALLOWED_HOSTS)
    before = (dict(cuzk_atom.SERVICE_FEEDS), cuzk_atom.ALLOWED_SCHEMES, cuzk_atom.ALLOWED_HOSTS)
    with pytest.raises(ValueError, match=TEST_SHEET_FEEDS):
        cuzk_atom.use_test_sheet_feeds(value)
    assert (dict(cuzk_atom.SERVICE_FEEDS), cuzk_atom.ALLOWED_SCHEMES, cuzk_atom.ALLOWED_HOSTS) == before
    result = _fresh(value)
    assert result.returncode != 0 and TEST_SHEET_FEEDS in result.stderr


# --- the synthetic sheet service ----------------------------------------------------------------------------


def test_the_grid_holds_every_sheet_the_box_touches_and_no_other():
    sheets = sheet_grid(BOX)
    assert len(sheets) == 16
    for code, (e0, n0, e1, n1) in sheets.items():
        assert (e1 - e0, n1 - n0) == (SCENARIO_SHEET_M, SCENARIO_SHEET_M)
        assert e0 < BOX[2] and e1 > BOX[0] and n0 < BOX[3] and n1 > BOX[1]
        assert code == f"E{abs(round(e0))}N{abs(round(n0))}"
    west = min(outline[0] for outline in sheets.values())
    south = min(outline[1] for outline in sheets.values())
    assert west <= BOX[0] < west + SCENARIO_SHEET_M and south <= BOX[1] < south + SCENARIO_SHEET_M


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as response:  # the loopback service of the test
        return response.read()


def _sheet_points(body: bytes) -> np.ndarray:
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        (name,) = archive.namelist()
        las = laspy.read(io.BytesIO(archive.read(name)))
    return np.column_stack([np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)])


def test_the_service_publishes_each_sheet_of_the_surface_the_same_every_run():
    """Each sheet is the surface at a mean spacing of 2 m over its outline, and two services give the same
    bytes."""
    box = (-745_600.0, -1_026_100.0, -745_400.0, -1_025_900.0)  # across a corner of four sheets
    bodies = []
    for _run in range(2):
        with synthetic_sheet_service(box) as feeds:
            assert set(feeds.sheets) == set(sheet_grid(box)) and len(feeds.sheets) == 4
            assert feeds.environment() == {TEST_SHEET_FEEDS: feeds.url}
            assert urlsplit(feeds.url).hostname == "127.0.0.1"
            service = _get(f"{feeds.url}/{CuzkDataset.DMR5G.value}.xml").decode("utf-8")
            files = sorted(path for path in feeds.state.routes if "/files/" in path)
            assert len(files) == 4 and all(code in service for code in feeds.sheets)
            bodies.append({path: _get(feeds.url + path) for path in files})
    assert bodies[0] == bodies[1]
    for path, body in bodies[0].items():
        code = next(code for code in sheet_grid(box) if code in path)
        e0, n0, e1, n1 = sheet_grid(box)[code]
        points = _sheet_points(body)
        assert points[:, 0].min() >= e0 and points[:, 0].max() <= e1
        assert points[:, 1].min() >= n0 and points[:, 1].max() <= n1
        spacing = SCENARIO_SHEET_M / math.sqrt(len(points))
        assert abs(spacing - SCENARIO_SPACING_M) <= 0.1 * SCENARIO_SPACING_M, spacing
        assert np.abs(points[:, 2] - surface(points[:, 0], points[:, 1])).max() <= 1e-3  # the LAZ's 1 mm
