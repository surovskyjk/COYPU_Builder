"""Writes the project the photogrammetric mesh's capture opens (T-319): `street_mesh.coypub`.

Everything is made up: a straight heavy-rail track with its corridor, and a textured mesh of a street of
houses with gardens and trees along it, as a photogrammetry program would write it, with an offset file beside
it. Its pictures are drawn here. Run through the backend's environment:

    uv run --no-sync --directory backend python -X utf8 ../tools/write_mesh_sample.py <out_dir>

`tools/capture.ps1` calls it for a scenario that opens `${COYPU_CAPTURE_SAMPLES}/street_mesh.coypub`. The
output folder must lie outside the repository; the script refuses one inside it.
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from coypu_server.inproc import InProcessSession
from write_street_signs_sample import E0, H0, N0, REPOSITORY, Sample

sys.path.insert(0, str(REPOSITORY / "backend" / "tests"))
from fixtures.synthetic.survey_mesh import Survey, write_glb, write_obj  # noqa: E402

SAMPLE = "street_mesh.coypub"
RAIL = "heavy_rail"
LENGTH, WIDTH = 480.0, 240.0  # the mesh, along and across the track
CELL = 0.4
GROUND_PX, HOUSES_PX = (8192, 4096), 2048
TRACK_Y = 120.0  # the track's line across the mesh
RAIL_OVER_GROUND = 0.75
STREET_Y = (134.0, 142.0)


def _noise(shape: tuple[int, int], cells: int, rng: np.random.Generator) -> np.ndarray:
    """Soft noise from -1 to 1, about `cells` spots along the longer side."""
    small = rng.uniform(0, 255, (max(2, cells * shape[0] // shape[1]), cells)).astype(np.uint8)
    image = Image.fromarray(small).resize((shape[1], shape[0]), Image.Resampling.BICUBIC)
    return np.asarray(image).astype(np.float32) / 127.5 - 1.0


def _houses(rng: np.random.Generator) -> list[tuple[float, float, float, float, float]]:
    """(x, y, length, depth, height to the eaves) of each house, in two rows along the street."""
    found = []
    for y in (152.0, 60.0):
        x = 14.0
        while x < LENGTH - 26.0:
            size = rng.uniform(11.0, 16.0)
            found.append((x, y + rng.uniform(-2.0, 2.0), size, rng.uniform(8.0, 10.0), rng.uniform(4.5, 8.0)))
            x += size + rng.uniform(7.0, 14.0)
    return found


def _ground_picture(houses, rng: np.random.Generator) -> bytes:
    width, height = GROUND_PX
    x = (np.arange(width) + 0.5) / width * LENGTH
    y = WIDTH - (np.arange(height) + 0.5) / height * WIDTH
    soft, fine = _noise((height, width), 60, rng), _noise((height, width), 1500, rng)
    shade = (1.0 + 0.10 * soft + 0.13 * fine)[..., None]
    pixels = np.empty((height, width, 3), dtype=np.float32)
    pixels[:] = (92, 108, 58)
    field = (y > 185.0) | (y < 40.0)
    pixels[field] = (148, 136, 84)
    ballast = np.abs(y - TRACK_Y) < 4.0
    pixels[ballast] = (118, 110, 102)
    street = (y > STREET_Y[0]) & (y < STREET_Y[1])
    pixels[street] = (84, 85, 88)
    for near, far in ((STREET_Y[0] - 1.6, STREET_Y[0]), (STREET_Y[1], STREET_Y[1] + 1.6)):
        pixels[(y > near) & (y < far)] = (150, 147, 140)
    middle = np.abs(y - sum(STREET_Y) / 2) < 0.07
    pixels[np.ix_(middle, (x % 9.0) < 3.0)] = (214, 212, 205)
    for hx, hy, length, depth, _eaves in houses:
        beside = (x > hx + length + 1.0) & (x < hx + length + 4.0)
        toward = (y > STREET_Y[1]) & (y < hy + depth) if hy > STREET_Y[1] else (y > hy) & (y < hy + depth + 6)
        pixels[np.ix_(toward, beside)] = (158, 142, 122)
    return _jpeg(pixels * shade)


def _houses_picture(rng: np.random.Generator) -> bytes:
    """Four walls with windows in the upper half; under them the roof, the leaves and plain plaster."""
    side = HOUSES_PX
    half, quarter = side // 2, side // 4
    pixels = np.empty((side, side, 3), dtype=np.float32)
    walls = ((222, 206, 172), (196, 176, 158), (232, 228, 216), (186, 196, 186))
    for number, colour in enumerate(walls):
        left = number * quarter
        pixels[:half, left : left + quarter] = colour
        pixels[half - 60 : half, left : left + quarter] = (128, 122, 116)
        for column in range(3):
            for row in range(2):
                a, b = left + 50 + column * 150, 110 + row * 440
                pixels[b - 14 : b + 254, a - 14 : a + 114] = (238, 236, 230)
                pixels[b : b + 240, a : a + 100] = (58, 70, 84)
                pixels[b : b + 240, a + 47 : a + 53] = (232, 230, 224)
    tiles = np.arange(half)
    pixels[half:, :half] = (156, 78, 56)
    pixels[half:, :half] *= (0.82 + 0.18 * np.abs(np.sin(tiles * np.pi / 32)))[:, None, None]
    pixels[half:, half : half + quarter] = (66, 92, 44)
    pixels[half:, half + quarter :] = walls[0]
    grain = _noise((side, side), 900, rng)[..., None]
    leaves = _noise((side, side), 160, rng)[half:, half : half + quarter, None]
    pixels *= 1.0 + 0.07 * grain
    pixels[half:, half : half + quarter] *= 1.0 + 0.45 * leaves
    return _jpeg(pixels)


def _jpeg(pixels: np.ndarray) -> bytes:
    out = io.BytesIO()
    image = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def _patch(corners, uvs, step: float, rough: float, rng: np.random.Generator):
    """A four-sided surface as a grid of triangles, a little rough as a photogrammetric one is."""
    a, b, c, d = (np.asarray(corner, dtype=np.float64) for corner in corners)
    n = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
    m = max(1, int(np.ceil(np.linalg.norm(d - a) / step)))
    s, t = (part.reshape(-1, 1) for part in np.meshgrid(np.linspace(0, 1, n + 1), np.linspace(0, 1, m + 1)))
    points = (1 - t) * ((1 - s) * a + s * b) + t * ((1 - s) * d + s * c)
    inside = ((s > 0) & (s < 1) & (t > 0) & (t < 1)).astype(np.float64)
    points += inside * rng.normal(0.0, rough, points.shape)
    left, top, right, bottom = uvs
    uv = np.column_stack([left + s * (right - left), bottom + t * (top - bottom)])
    row, column = np.meshgrid(np.arange(m), np.arange(n), indexing="ij")
    at = (row * (n + 1) + column).ravel()
    return points, uv, np.concatenate(
        [np.column_stack([at, at + 1, at + n + 2]), np.column_stack([at, at + n + 2, at + n + 1])]
    )  # fmt: skip


def _house(house, number: int, rng: np.random.Generator):
    x, y, length, depth, eaves = house
    top, over = eaves + 0.42 * depth, 0.4
    wall = (0.25 * (number % 4), 0.0, 0.25 * (number % 4) + 0.25, 0.5)
    plaster = (0.76, 0.52, 0.99, 0.99)
    base, x1, y1, ridge = -0.8, x + length, y + depth, y + depth / 2
    yield _patch([(x, y, base), (x1, y, base), (x1, y, eaves), (x, y, eaves)], wall, 0.35, 0.012, rng)
    yield _patch([(x1, y1, base), (x, y1, base), (x, y1, eaves), (x1, y1, eaves)], wall, 0.35, 0.012, rng)
    for at, first, last in ((x1, y, y1), (x, y1, y)):
        ends = [(at, first, base), (at, last, base), (at, last, eaves), (at, first, eaves)]
        yield _patch(ends, plaster, 0.35, 0.012, rng)
        gable = [(at, first, eaves), (at, last, eaves), (at, ridge, top), (at, ridge, top)]
        yield _patch(gable, plaster, 0.35, 0.0, rng)
    roof = (0.01, 0.51, 0.49, 0.99)
    west, east, drop = x - over, x1 + over, eaves - 0.84 * over
    south = [(west, y - over, drop), (east, y - over, drop), (east, ridge, top), (west, ridge, top)]
    north = [(east, y1 + over, drop), (west, y1 + over, drop), (west, ridge, top), (east, ridge, top)]
    yield _patch(south, roof, 0.35, 0.02, rng)
    yield _patch(north, roof, 0.35, 0.02, rng)


def _tree(x: float, y: float, height: float, rng: np.random.Generator):
    """A lump of leaves down to the ground, as photogrammetry sees a tree."""
    n, m = 40, 26
    turn, up = (
        part.ravel() for part in np.meshgrid(np.linspace(0, 2 * np.pi, n + 1), np.linspace(0, 1, m + 1))
    )
    lumps = rng.uniform(0.78, 1.2, (m + 1, n + 1))
    lumps[:, -1] = lumps[:, 0]
    radius = 0.36 * height * np.sin(np.pi * np.clip(0.06 + 0.94 * up, 0, 1)) ** 0.6 * lumps.ravel()
    points = np.column_stack([x + radius * np.cos(turn), y + radius * np.sin(turn), height * up - 0.4])
    uv = np.column_stack([0.51 + 0.23 * turn / (2 * np.pi), 0.98 - 0.45 * up])
    row, column = np.meshgrid(np.arange(m), np.arange(n), indexing="ij")
    at = (row * (n + 1) + column).ravel()
    return points, uv, np.concatenate(
        [np.column_stack([at, at + 1, at + n + 2]), np.column_stack([at, at + n + 2, at + n + 1])]
    )  # fmt: skip


def street(seed: int = 7) -> Survey:
    rng = np.random.default_rng(seed)
    houses = _houses(rng)
    corners = [(0, 0, 0), (LENGTH, 0, 0), (LENGTH, WIDTH, 0), (0, WIDTH, 0)]
    ground, uv, triangles = _patch(corners, (0.0, 0.0, 1.0, 1.0), CELL, 0.0, rng)
    x, y = ground[:, 0], ground[:, 1]
    away = np.clip((np.abs(y - 122.0) - 50.0) / 60.0, 0.0, 1.0)
    ground[:, 2] = away * (3.0 * np.sin(x / 60.0) + 2.5 * np.cos(y / 24.0)) + rng.normal(0.0, 0.015, len(x))
    ground[:, 2] += 0.45 * np.clip((4.2 - np.abs(y - TRACK_Y)) / 1.2, 0.0, 1.0)
    parts = [part for number, house in enumerate(houses) for part in _house(house, number, rng)]
    for hx, hy, length, depth, _eaves in houses:
        if rng.uniform() < 0.8:
            back = hy + depth + 9.0 if hy > STREET_Y[1] else hy - 8.0
            parts.append(_tree(hx + rng.uniform(0.0, length), back, rng.uniform(5.0, 10.0), rng))
    vertices, uvs, others, count = [ground], [uv], [], len(ground)
    for points, coordinates, faces in parts:
        vertices.append(points)
        uvs.append(coordinates)
        others.append(faces + count)
        count += len(points)
    return Survey(
        np.concatenate(vertices),
        np.concatenate(uvs),
        ((triangles, "ground.jpg"), (np.concatenate(others), "houses.jpg")),
        {"ground.jpg": _ground_picture(houses, rng), "houses.jpg": _houses_picture(rng)},
    )


def house(seed: int = 3) -> Survey:
    """One house about its own origin: a mesh that nothing places."""
    rng = np.random.default_rng(seed)
    points, uvs, faces, count = [], [], [], 0
    for part, coordinates, triangles in _house((-6.0, -4.5, 12.0, 9.0, 5.5), 0, rng):
        points.append(part)
        uvs.append(coordinates)
        faces.append(triangles + count)
        count += len(part)
    look = ((np.concatenate(faces), "houses.jpg"),)
    pictures = {"houses.jpg": _houses_picture(rng)}
    return Survey(np.concatenate(points), np.concatenate(uvs), look, pictures)


def build(sample: Sample, folder: Path) -> None:
    base = {"easting": E0, "northing": N0, "height": H0}
    sample.call("project.new", crs="EPSG:5514", base_point=base)
    track = sample.design("Track 1", RAIL, [(0.0, 0.0, None), (LENGTH - 40.0, 0.0, None)])
    sample.section(track, "heavy_rail_ballasted_single")
    sample.call("corridor.build", design_id=track, spacing_m=5.0)
    mesh = write_glb(folder / "Mill Street.glb", street())
    origin = (E0 - 20.0, N0 - TRACK_Y, H0 - RAIL_OVER_GROUND)
    (folder / "Mill Street.xyz").write_bytes("{} {} {}\n".format(*origin).encode("ascii"))
    write_obj(folder / "Gatehouse.obj", house())
    settings = {"horizontal_crs": "EPSG:5514"}
    sample.call("import.run", path=str(mesh), kind="reality_mesh", settings=settings, storage="embedded")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the project with a photogrammetric mesh.")
    parser.add_argument("out_dir", type=Path, help="the folder to write into; created when missing")
    out_dir = parser.parse_args(argv).out_dir.resolve()
    if out_dir.is_relative_to(REPOSITORY):
        print("write_mesh_sample: the output folder must lie outside the repository", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    session = InProcessSession()
    try:
        build(Sample(session), out_dir)
        session.call("project.save", {"path": str(out_dir / SAMPLE)})
    finally:
        session.close()
    print(f"write_mesh_sample: wrote {SAMPLE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
