"""T-309 contract 6: a source whose height system is not the project's, or is not known, says so."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from accuracy.check import within
from coypu_kernel.crs import ProjectCRS
from coypu_model.sources import SourceKind
from coypu_server.accuracy_views import source_heights
from coypu_server.session import Session
from fixtures.synthetic.placement import ok

GROUND = Path(__file__).parents[3] / "client/tests/fixtures/terrain/synthetic_tin.xml"


def _said(code: str | None, *, epsg: str = "EPSG:5514", kind: str = "terrain", setting: str | None = None):
    settings = {} if setting is None else {"heights.system": f'"{setting}"'}
    project = SimpleNamespace(crs=ProjectCRS(epsg), settings=settings)
    read = SimpleNamespace(vertical_crs=code)
    return source_heights(project, SimpleNamespace(kind=SourceKind(kind), name="Ground", settings=read))


def test_the_projects_own_system_is_no_warning():
    assert _said("EPSG:5705") == ("Bpv", None)


@pytest.mark.parametrize(
    ("code", "setting", "name", "key"),
    [
        (None, None, None, "import.heights_unknown"),
        ("EPSG:3855", None, "EGM2008", "import.heights_differ_by"),
        ("EPSG:4979", None, "WGS 84", "import.heights_differ_by"),
        ("EPSG:5701", None, "EPSG:5701", "import.heights_differ"),
        ("EPSG:5705", "EVRF2007", "Bpv", "import.heights_differ_by"),
    ],
)
def test_another_system_or_none_is_said_with_the_usual_difference(code, setting, name, key):
    found, warning = _said(code, setting=setting)
    assert found == name and warning is not None and warning.key == key
    if code == "EPSG:4979":
        assert "+42.00 to +48.00 m apart" in warning.message


def test_an_image_has_no_heights_to_warn_of():
    assert _said(None, kind="imagery") == (None, None)


@pytest.mark.parametrize(("code", "key"), [(None, "import.heights_unknown"), ("EPSG:5705", None)])
async def test_an_import_and_the_inspectors_reply_say_it(code, key):
    session = Session(session_id="heights", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    settings = {"horizontal_crs": "EPSG:5514", "vertical_crs": code}
    done = await ok(session, "import.run", {"path": str(GROUND), "kind": "terrain", "settings": settings})
    said = [line for line in done["warnings"] if "height system" in line]
    assert bool(said) == (key is not None)
    source = await ok(session, "source.get", {"source_id": done["source_id"]})
    assert source["height_system"] == (None if code is None else "Bpv")
    assert (source["height_warning"] or {}).get("key") == key


async def test_a_measured_length_carries_its_length_on_the_ground():
    """A kilometre, by the scale that `test_setting_out.py` holds to a second method."""
    session = Session(session_id="ground", expected_token=None, hello_received=True)
    base = {"easting": -742_000.0, "northing": -1_027_000.0, "height": 180.0}
    await ok(session, "project.new", {"crs": "EPSG:5514", "base_point": base})
    places = [{"e": base["easting"] + 1000.0 * k, "n": base["northing"], "h": 180.0} for k in (0, 1)]
    measured = await ok(session, "measure.points", {"points": places})
    scale = await ok(
        session, "project.map_scale", {"e": base["easting"] + 500.0, "n": base["northing"], "h": 180.0}
    )
    ground = 1000.0 / (1.0 + scale["combined_mm_per_km"] / 1e6)
    within("a length on the ground", 1e3 * abs(measured["ground_length"] - ground), 0.001)
    assert measured["ground_length"] - measured["horizontal_length"] > 0.1
