"""The base map of a plan (T-216 A): the vectorised renderer draws the same pixels as the per-tile loop it
replaced, bit for bit, on the Kralupy tile and on a two-level case; equal input gives equal bytes; and a box
no held tile covers gives no image. The reference below is the renderer as it was before the change,
copied."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image as PilImage

from coypu_io_gis.imagery.basemap import basemap_png
from coypu_io_gis.imagery.mesh_tiles import ImageryTile
from coypu_io_mesh.terrain_tiles import tile_edge

KRALUPY_BOX = (-746400.0, -1025200.0, -746000.0, -1024800.0)


def reference_basemap_png(tiles, box, width_px, height_px):
    if not tiles or width_px <= 0 or height_px <= 0:
        return None
    e0, n0, e1, n1 = box
    east = e0 + (np.arange(width_px) + 0.5) * ((e1 - e0) / width_px)
    north = n1 - (np.arange(height_px) + 0.5) * ((n1 - n0) / height_px)
    rgb = np.full((height_px, width_px, 3), 255, dtype=np.uint8)
    covered = np.zeros((height_px, width_px), dtype=bool)
    for tile in sorted(tiles.values(), key=lambda held: held.level):
        edge = float(tile.edge_m)
        x0, y0 = tile.ix * edge, tile.iy * edge
        if x0 >= e1 or x0 + edge <= e0 or y0 >= n1 or y0 + edge <= n0:
            continue
        cols = np.nonzero((east >= x0) & (east < x0 + edge))[0]
        rows = np.nonzero((north >= y0) & (north < y0 + edge))[0]
        if cols.size == 0 or rows.size == 0:
            continue
        image = np.asarray(PilImage.open(io.BytesIO(tile.jpeg)).convert("RGB"))
        size = image.shape[0]
        px = np.clip(np.floor((east[cols] - x0) / edge * size).astype(np.int64), 0, size - 1)
        py = np.clip(np.floor((y0 + edge - north[rows]) / edge * size).astype(np.int64), 0, size - 1)
        sample = image[np.ix_(py, px)]
        if tile.alpha is not None:
            valid = np.asarray(tile.alpha)[np.ix_(py, px)] > 0
        else:
            valid = np.ones(sample.shape[:2], dtype=bool)
        window = np.ix_(rows, cols)
        fill = valid & ~covered[window]
        target = rgb[window]
        target[fill] = sample[fill]
        rgb[window] = target
        covered[window] = covered[window] | valid
    if not covered.any():
        return None
    buffer = io.BytesIO()
    PilImage.fromarray(rgb).save(buffer, format="PNG")
    return buffer.getvalue()


def _decoded(png: bytes) -> np.ndarray:
    return np.asarray(PilImage.open(io.BytesIO(png)).convert("RGB"))


def _textured_jpeg(seed: int, size: int = 512) -> bytes:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size]
    base = np.stack([xx * 255 // size, yy * 255 // size, (xx + yy) * 255 // (2 * size)], axis=-1)
    noise = rng.integers(-40, 41, size=(size, size, 3))
    pixels = np.clip(base + noise, 0, 255).astype(np.uint8)
    buffer = io.BytesIO()
    PilImage.fromarray(pixels).save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


def _tile(level: int, east: float, north: float, seed: int, alpha=None) -> ImageryTile:
    edge = tile_edge(level)
    ix, iy = int(np.floor(east / edge)), int(np.floor(north / edge))
    return ImageryTile(
        level=level, ix=ix, iy=iy, edge_m=edge, jpeg=_textured_jpeg(seed), alpha=alpha, source_ids=("held",)
    )


def test_the_kralupy_tile_draws_the_same_pixels_as_the_reference():
    centre_e, centre_n = (KRALUPY_BOX[0] + KRALUPY_BOX[2]) / 2, (KRALUPY_BOX[1] + KRALUPY_BOX[3]) / 2
    tiles = {(0, 0, 0): _tile(0, centre_e, centre_n, seed=1)}
    found = basemap_png(tiles, KRALUPY_BOX, 640, 400)
    reference = reference_basemap_png(tiles, KRALUPY_BOX, 640, 400)
    assert found is not None and reference is not None
    assert np.array_equal(_decoded(found), _decoded(reference))


def test_two_levels_with_a_partly_transparent_fine_tile_draw_the_same_pixels_as_the_reference():
    box = (KRALUPY_BOX[0] - 300.0, KRALUPY_BOX[1] - 300.0, KRALUPY_BOX[2] + 300.0, KRALUPY_BOX[3] + 300.0)
    fine = _tile(0, KRALUPY_BOX[0], KRALUPY_BOX[1], seed=2)
    alpha = np.zeros((512, 512), dtype=np.uint8)
    alpha[:, 256:] = 255
    fine = ImageryTile(
        level=fine.level,
        ix=fine.ix,
        iy=fine.iy,
        edge_m=fine.edge_m,
        jpeg=fine.jpeg,
        alpha=alpha,
        source_ids=fine.source_ids,
    )
    coarse = _tile(1, KRALUPY_BOX[0] + 100.0, KRALUPY_BOX[1] + 100.0, seed=3)
    tiles = {(0, fine.ix, fine.iy): fine, (1, coarse.ix, coarse.iy): coarse}
    found = basemap_png(tiles, box, 500, 380)
    reference = reference_basemap_png(tiles, box, 500, 380)
    assert found is not None and reference is not None
    assert np.array_equal(_decoded(found), _decoded(reference))


def test_equal_input_gives_equal_bytes():
    centre_e, centre_n = (KRALUPY_BOX[0] + KRALUPY_BOX[2]) / 2, (KRALUPY_BOX[1] + KRALUPY_BOX[3]) / 2
    tiles = {(0, 0, 0): _tile(0, centre_e, centre_n, seed=1)}
    first = basemap_png(tiles, KRALUPY_BOX, 320, 200)
    second = basemap_png(tiles, KRALUPY_BOX, 320, 200)
    assert first == second


def test_a_box_no_held_tile_covers_gives_no_image():
    far = _tile(0, KRALUPY_BOX[0] + 50_000.0, KRALUPY_BOX[1], seed=4)
    assert basemap_png({(0, far.ix, far.iy): far}, KRALUPY_BOX, 100, 100) is None
    assert basemap_png({}, KRALUPY_BOX, 100, 100) is None


@pytest.mark.parametrize("width, height", [(1, 1), (7, 3)])
def test_tiny_images_match_the_reference(width, height):
    centre_e, centre_n = (KRALUPY_BOX[0] + KRALUPY_BOX[2]) / 2, (KRALUPY_BOX[1] + KRALUPY_BOX[3]) / 2
    tiles = {(0, 0, 0): _tile(0, centre_e, centre_n, seed=5)}
    found = basemap_png(tiles, KRALUPY_BOX, width, height)
    assert np.array_equal(_decoded(found), _decoded(reference_basemap_png(tiles, KRALUPY_BOX, width, height)))


def test_the_pixels_no_held_tile_covers_are_transparent_and_the_covered_ones_opaque():
    """T-258, acceptance criterion 8: the map is an RGBA image, transparent where no tile is held, so the
    paper shows through; the covered pixels are the reference's, opaque."""
    box = (KRALUPY_BOX[0] - 300.0, KRALUPY_BOX[1] - 300.0, KRALUPY_BOX[2] + 300.0, KRALUPY_BOX[3] + 300.0)
    fine = _tile(0, KRALUPY_BOX[0], KRALUPY_BOX[1], seed=2)
    alpha = np.zeros((512, 512), dtype=np.uint8)
    alpha[:, 256:] = 255
    fine = ImageryTile(
        level=fine.level,
        ix=fine.ix,
        iy=fine.iy,
        edge_m=fine.edge_m,
        jpeg=fine.jpeg,
        alpha=alpha,
        source_ids=fine.source_ids,
    )
    found = basemap_png({(0, fine.ix, fine.iy): fine}, box, 500, 380)
    assert found is not None
    image = PilImage.open(io.BytesIO(found))
    assert image.mode == "RGBA"
    pixels = np.asarray(image)
    opaque = pixels[:, :, 3] == 255
    clear = pixels[:, :, 3] == 0
    assert np.all(opaque | clear)
    assert opaque.any() and clear.any()
    reference = _decoded(reference_basemap_png({(0, fine.ix, fine.iy): fine}, box, 500, 380))
    assert np.array_equal(pixels[:, :, :3][opaque], reference[opaque])
    # The reference paints the uncovered pixels white: those are the transparent ones.
    assert np.all(reference[clear] == 255)
