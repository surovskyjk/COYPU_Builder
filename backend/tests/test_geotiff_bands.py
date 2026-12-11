"""The GeoTIFF window is read a band of rows at a time (T-163, item 9). The bands give the same heights, byte
for byte, as one read of the window, whatever the band size, and the token is checked before each band."""

from __future__ import annotations

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window

from coypu_io_gis.terrain import raster
from coypu_kernel.cancel import CancelToken, DeadlineExceeded
from coypu_model.sources import ImportSettings

NODATA = -9999.0
WINDOW = Window(4, 2, 70, 50)


class _RefusesFromCheck(CancelToken):
    def __init__(self, refuse_at: int) -> None:
        super().__init__(None, "dem.tif")
        self.refuse_at = refuse_at
        self.calls = 0

    def check(self) -> None:
        self.calls += 1
        if self.calls >= self.refuse_at:
            raise DeadlineExceeded("'dem.tif' took longer than its limit")


def _write(path):
    data = np.arange(60 * 90, dtype=np.float32).reshape(60, 90) * np.float32(0.37) - np.float32(40.0)
    data[::7, ::5] = np.nan
    data[3:9, 10:20] = NODATA
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=60,
        width=90,
        count=1,
        dtype="float32",
        nodata=NODATA,
        transform=from_origin(-500000.0, 1000000.0, 1.0, 1.0),
    ) as ds:
        ds.write(data, 1)
    return path


def _one_read(ds, settings):
    """The heights of the window from a single read, the way the reader did before the bands."""
    masked = ds.read(1, window=WINDOW, masked=True)
    heights = np.ma.filled(masked.astype(np.float64), np.nan)
    heights[heights == raster.cast_nodata(settings.nodata, str(ds.dtypes[0]))] = np.nan
    heights[~np.isfinite(heights)] = np.nan
    return heights


@pytest.mark.parametrize("block_cells", [1, 90, 400, 10**9])
def test_the_bands_give_the_heights_of_one_read_byte_for_byte(tmp_path, monkeypatch, block_cells):
    path = _write(tmp_path / "dem.tif")
    settings = ImportSettings(nodata=NODATA)
    monkeypatch.setattr(raster, "BLOCK_CELLS", block_cells)
    with rasterio.open(path) as ds:
        banded = raster._raw_heights(ds, WINDOW, settings, CancelToken(60.0, "dem.tif"))
        reference = _one_read(ds, settings)
    assert banded.dtype == np.float64
    assert banded.shape == reference.shape == (50, 70)
    assert banded.tobytes() == reference.tobytes()
    assert np.isnan(banded).any()  # the nodata and the non-finite cells are in the window


def test_the_token_is_checked_before_each_band(tmp_path, monkeypatch):
    path = _write(tmp_path / "dem.tif")
    monkeypatch.setattr(raster, "BLOCK_CELLS", 90)  # one row a band: 50 bands for the 50 rows
    token = _RefusesFromCheck(refuse_at=11)
    with rasterio.open(path) as ds, pytest.raises(ValueError, match="took longer than its limit"):
        raster._raw_heights(ds, WINDOW, ImportSettings(nodata=NODATA), token)
    assert token.calls == 11  # ten bands were read, the eleventh check refused
