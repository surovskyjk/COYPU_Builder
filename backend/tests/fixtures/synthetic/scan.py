"""A synthetic laser scan of a small station (T-314): two rails on sleepers and ballast beside a platform with
an edge, a shelter, posts and a contact wire. Made up, with round measures; nothing of it is a real place.

Along the track runs s, to its left y, up z from the foot of the ballast. The classes follow the usual codes:
2 ground, 6 building, 10 rail, 14 wire, 17 structure (the platform), 1 unclassified (the posts).
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

import numpy as np

GROUND, OTHER, BUILDING, RAIL, WIRE, PLATFORM = 2, 1, 6, 10, 14, 17
RAIL_TOP_Z = 0.70
RAIL_Y = 0.7535  # the middle of a rail head, for a gauge of 1.435 m
PLATFORM_Y = 1.70
PLATFORM_Z = RAIL_TOP_Z + 0.55
SHARE = {  # of the points, by part
    "ground": 0.30,
    "ballast": 0.24,
    "rails": 0.10,
    "platform": 0.22,
    "edge": 0.05,
    "shelter": 0.06,
    "posts": 0.02,
    "wire": 0.01,
}


def _part(part: str, n: int, length: float, rng: np.random.Generator):
    s = rng.uniform(0.0, length, n)
    u, v = rng.uniform(0.0, 1.0, n), rng.uniform(0.0, 1.0, n)
    grey = rng.normal(0.0, 7.0, n)
    if part == "ground":
        y = np.where(u < 0.5, -2.6 - 14.0 * v, 6.2 + 9.0 * v)
        z = -0.05 + 0.04 * np.sin(s * 0.7) * np.cos(y * 0.9) - 0.01 * np.abs(y)
        return s, y, z, GROUND, (96, 116, 70), grey * 1.6, 21000
    if part == "ballast":
        y = -2.6 + (PLATFORM_Y + 2.6) * u
        z = np.minimum(0.5, 0.5 * (y + 2.6) / 0.8)
        sleeper = (np.mod(s, 0.6) < 0.24) & (np.abs(y) < 1.3)
        z = np.where(sleeper, 0.52, z + rng.normal(0.0, 0.015, n))
        colour = np.where(sleeper[:, None], (168, 164, 156), (122, 114, 106))
        return s, y, z, GROUND, colour, grey, 26000
    if part == "rails":
        side = np.where(u < 0.5, 1.0, -1.0)
        on_top = v < 0.45
        y = side * RAIL_Y + np.where(on_top, rng.uniform(-0.036, 0.036, n), side * 0.036 * np.sign(v - 0.72))
        z = np.where(on_top, RAIL_TOP_Z, rng.uniform(0.54, RAIL_TOP_Z, n))
        colour = np.where(on_top[:, None], (196, 196, 200), (118, 82, 62))
        return s, y, z, RAIL, colour, grey, 52000
    if part == "platform":
        y = PLATFORM_Y + 4.5 * u
        z = np.full(n, PLATFORM_Z)
        band = np.abs(y - PLATFORM_Y - 0.9) < 0.12
        colour = np.where(band[:, None], (226, 210, 120), (158, 158, 154))
        return s, y, z, PLATFORM, colour, grey, 34000
    if part == "edge":
        return (
            s, np.full(n, PLATFORM_Y), PLATFORM_Z * u, PLATFORM, (176, 174, 168), grey, 38000,
        )  # fmt: skip
    if part == "shelter":
        middle = 0.5 * length
        s = middle - 5.0 + 10.0 * s / length
        roof = u < 0.5
        y = np.where(roof, PLATFORM_Y + 2.0 + 2.4 * v, PLATFORM_Y + 4.3)
        z = np.where(roof, PLATFORM_Z + 2.5, PLATFORM_Z + 2.5 * v)
        colour = np.where(roof[:, None], (120, 60, 52), (92, 128, 150))
        return s, y, z, BUILDING, colour, grey, 15000
    if part == "posts":
        post = np.floor(rng.uniform(0.0, max(1.0, length / 25.0), n))
        around = 2.0 * math.pi * u
        s = 12.5 + 25.0 * post + 0.10 * np.cos(around)
        return (
            s, -3.2 + 0.10 * np.sin(around), 7.0 * v, OTHER, (138, 140, 142), grey, 44000,
        )  # fmt: skip
    sag = 0.15 * np.sin(math.pi * np.mod(s, 25.0) / 25.0)
    return s, rng.normal(0.0, 0.006, n), RAIL_TOP_Z + 5.5 - sag, WIRE, (70, 60, 50), grey * 0.3, 60000


def station_scan(
    count: int,
    *,
    origin: tuple[float, float, float],
    azimuth: float = 0.0,
    length: float = 100.0,
    seed: int = 7,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(xyz f8, class u1, rgb u2, intensity u2) of `count` points. The track starts at `origin` (E, N, H) and
    runs at `azimuth` radians counter-clockwise from east."""
    rng = np.random.default_rng(seed)
    xyz, classes, colours, intensities = [], [], [], []
    left = count
    for part, share in SHARE.items():
        n = left if part == "wire" else min(left, round(count * share))
        left -= n
        s, y, z, code, colour, grey, bright = _part(part, n, length, rng)
        cos, sin = math.cos(azimuth), math.sin(azimuth)
        xyz.append(
            np.column_stack([origin[0] + s * cos - y * sin, origin[1] + s * sin + y * cos, origin[2] + z])
        )
        classes.append(np.full(n, code, dtype=np.uint8))
        shade = np.broadcast_to(np.asarray(colour, dtype=np.float64), (n, 3)) + np.asarray(grey)[:, None]
        colours.append((np.clip(shade, 0, 255) * 257.0).astype(np.uint16))
        intensities.append(np.clip(bright + 400.0 * np.asarray(grey), 0, 65535).astype(np.uint16))
    order = rng.permutation(count)
    return (
        np.concatenate(xyz)[order],
        np.concatenate(classes)[order],
        np.concatenate(colours)[order],
        np.concatenate(intensities)[order],
    )


def write_las(path: Path, blocks: Iterator[tuple] | list[tuple], *, epsg: int | None = 5514) -> int:
    """A LAS 1.4 file (LAZ when its name says so) of blocks as `station_scan` gives them, with coordinates to
    0.1 mm. Returns the number of points."""
    import laspy
    from pyproj import CRS

    header = laspy.LasHeader(point_format=7, version="1.4")
    header.scales = np.full(3, 0.0001)
    total = 0
    writer = None
    try:
        for xyz, cls, rgb, intensity in blocks:
            if writer is None:
                header.offsets = np.floor(xyz[0])
                if epsg is not None:
                    header.add_crs(CRS.from_epsg(epsg))
                writer = laspy.open(path, mode="w", header=header)
            record = laspy.ScaleAwarePointRecord.zeros(len(xyz), header=header)
            record.x, record.y, record.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
            record.classification = cls
            record.red, record.green, record.blue = rgb[:, 0], rgb[:, 1], rgb[:, 2]
            record.intensity = intensity
            writer.write_points(record)
            total += len(xyz)
    finally:
        if writer is not None:
            writer.close()
    return total
