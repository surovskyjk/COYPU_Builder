"""The base map of a plan (T-216 A): a PNG of a box drawn from the imagery tiles a session already holds.
Nothing is fetched here; Pillow (the `gis` extra) is imported only when a tile must be decoded."""

from __future__ import annotations

import io
from collections.abc import Mapping

import numpy as np

from coypu_io_gis.imagery.mesh_tiles import ImageryTile


def basemap_png(
    tiles: Mapping[tuple[int, int, int], ImageryTile],
    box: tuple[float, float, float, float],
    width_px: int,
    height_px: int,
) -> bytes | None:
    """A PNG of the box from the imagery tiles the session already holds (never fetched here): each pixel
    takes the finest held tile that covers it and has data there; a pixel no tile covers is transparent (white
    with alpha 0, T-258), so the design drawn under it, or the paper, shows through. None
    when no held tile meets the box, or when Pillow is not installed (the `gis` extra)."""
    if not tiles or width_px <= 0 or height_px <= 0:
        return None
    try:
        from PIL import Image as PilImage
    except ImportError:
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
        sample = image.take(py, axis=0).take(px, axis=1)
        if tile.alpha is not None:
            valid = np.asarray(tile.alpha).take(py, axis=0).take(px, axis=1) > 0
        else:
            valid = np.ones(sample.shape[:2], dtype=bool)
        window = (slice(rows[0], rows[-1] + 1), slice(cols[0], cols[-1] + 1))
        fill = valid & ~covered[window]
        rgb[window] = np.where(fill[..., None], sample, rgb[window])
        covered[window] = covered[window] | valid
    if not covered.any():
        return None
    alpha = np.where(covered, 255, 0).astype(np.uint8)
    buffer = io.BytesIO()
    PilImage.fromarray(np.dstack([rgb, alpha])).save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue()


def rgba_png(rgb: np.ndarray, alpha: np.ndarray) -> bytes:
    """An RGBA PNG of (h, w, 3) colours and (h, w) alpha: a source drawn beneath a plan (T-259)."""
    from PIL import Image as PilImage

    rgba = np.dstack([rgb, alpha]).astype(np.uint8)
    buffer = io.BytesIO()
    PilImage.fromarray(rgba, "RGBA").save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue()
