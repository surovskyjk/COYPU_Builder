"""WGS 84 to the national grid (T-309): the operation is the country's own over the whole country, checked
against the published formulas worked out by hand in `krovak.py`."""

from __future__ import annotations

import math

import numpy as np
import pytest

from accuracy import krovak
from accuracy.check import within
from coypu_io_gis.sources.registry import ImportSettings
from coypu_io_gis.sources.runner import resolve_transform
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.datum import in_slovakia

CZECHIA = {
    "Kralupy": (14.31, 50.24),
    "Ostrava": (18.26, 49.83),
    "Aš": (12.19, 50.22),
    "Zlín": (17.67, 49.22),
    "Břeclav": (16.90, 48.75),
    "Jablunkov": (18.76, 49.58),
}
SLOVAKIA = {"Bratislava": (17.11, 48.15), "Žilina": (18.74, 49.22), "Košice": (21.26, 48.72)}
GRID = ProjectCRS(5514)


@pytest.mark.parametrize("place", CZECHIA)
def test_a_czech_place_is_taken_by_the_czech_operation(place):
    lon, lat = CZECHIA[place]
    found = GRID.from_crs("EPSG:4326", lon, lat)
    # the hand formula keeps the shift's rotation to the first order in its angles: under a millimetre
    within(f"{place} in the grid", 1e3 * math.dist(found, krovak.from_wgs84(lon, lat)), 1.0)
    back = GRID.to_wgs84(*found)
    assert math.dist(back, (lon, lat)) < 1e-7


def test_a_data_set_across_the_old_rectangles_edge_has_no_step():
    """Every 100 m along 17.6° E over 49.61° N, where PROJ's own choice steps by 0.44 m."""
    lat = np.arange(49.55, 49.67, 0.0009)
    e, n = GRID.from_crs("EPSG:4326", np.full(len(lat), 17.6), lat)
    bends = np.hypot(np.diff(e, 2), np.diff(n, 2))
    within("a step in a line of points", 1e3 * float(bends.max()), 5.0)


@pytest.mark.parametrize("place", SLOVAKIA)
def test_a_slovak_place_keeps_the_slovak_operation(place):
    lon, lat = SLOVAKIA[place]
    assert bool(in_slovakia(lon, lat))
    found = GRID.from_crs("EPSG:4326", lon, lat)
    assert 0.5 < math.dist(found, krovak.from_wgs84(lon, lat)) < 3.0  # of the Czech one


def test_an_import_names_the_operation_of_its_place():
    settings = ImportSettings(horizontal_crs="EPSG:4326")
    names = {}
    for place in ("Kralupy", "Zlín", "Žilina"):
        lon, lat = {**CZECHIA, **SLOVAKIA}[place]
        found = resolve_transform(settings, None, GRID, GRID.from_crs("EPSG:4326", lon, lat))
        names[place] = found.description
        assert found.accuracy_m == 1.0
    assert names["Kralupy"] == names["Zlín"] != names["Žilina"]


@pytest.mark.parametrize("via", ["EPSG:32633", "EPSG:3857"])
def test_a_place_is_the_same_through_every_system_of_one_datum(via):
    for lon, lat in CZECHIA.values():
        there = ProjectCRS(via).from_crs("EPSG:4326", lon, lat)
        assert math.dist(GRID.from_crs(via, *there), GRID.from_crs("EPSG:4326", lon, lat)) < 1e-3
