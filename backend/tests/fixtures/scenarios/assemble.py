"""The scenarios' recipes made ready to build (T-241 contract 1; scenario 2, T-242, uses it too).

A recipe names only files beside itself (ADR 0028 §1), so `assemble_scenario` copies the scenario's folder
into a destination and puts its inputs beside the recipe there: the repository's fixtures, the example
definitions of the design package that the recipe applies, and the ground. Nothing is referenced by a path
that leaves the recipe's folder, and nothing is written into the repository.

The ground is synthetic by default: the repository's analytic terrain (`fixtures/synthetic/terrain.py`) as a
LandXML TIN over the scenario's plan range, with a margin, written by `e2e.steps.write_synthetic_ground`. A
scenario may add its own terms to it (scenario 1 adds a valley under its bridges). With `real=True` the
recipe's terrain step is replaced by the provider imports of the scenario's `real_terrain.yaml`, whose files
go to the provider cache.

A scenario may instead take its ground from a provider (scenario 2): its recipe imports `cuzk-dmr5g`, and with
`real=False` the provider reads the repository's synthetic sheet service
(`fixtures/synthetic/cuzk_service.py`), which `assemble_scenario` starts for the scenario's box unless a
service is already named by the test-only hook `COYPU_TEST_SHEET_FEEDS`. It sets the hook for every backend
started after it, and points this process's provider at the service too."""

from __future__ import annotations

import atexit
import math
import os
import shutil
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import numpy as np

from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.lrs import frames

SCENARIOS = Path(__file__).resolve().parent
FIXTURES = SCENARIOS.parent
TRACK_FIXTURE = FIXTURES / "kralupy"
RECIPE = "recipe.yaml"
GROUND = "synthetic_ground.xml"
REAL_TERRAIN = "real_terrain.yaml"
TERRAIN_BEGIN = "  # terrain:begin\n"
TERRAIN_END = "  # terrain:end\n"
EXPORTS_FOLDER = "exports"
CRS = "EPSG:5514"
PLAN_STEP_M = 10.0


@dataclass(frozen=True)
class Valley:
    """A trough across a track (scenario 1): `depth` metres at the track's point at `station`, falling to 0
    as a raised cosine at `half_width` metres along the track's heading there, on either side."""

    station: float
    depth: float
    half_width: float


@dataclass(frozen=True)
class Ground:
    """A scenario's ground: the stations of the reference track whose plan, with the writer's margin, it
    covers, and the valley under its bridges, if any."""

    s_from: float
    s_to: float
    valley: Valley | None = None


@dataclass(frozen=True)
class Scenario:
    """What a scenario's folder needs beside its own files: the fixtures copied from `fixtures/kralupy`, the
    example definitions of the design package (`package`, `folder`, `name`), and its ground: a synthetic
    TIN (`ground`), or the box (min E, min N, max E, max N) of the synthetic sheet service its provider
    import reads (`sheets`). `items` are files of another scenario's folder, copied to the same place."""

    fixtures: tuple[str, ...]
    definitions: tuple[tuple[str, str, str], ...]
    ground: Ground | None
    sheets: tuple[float, float, float, float] | None = None
    items: tuple[str, ...] = ()


SCENARIO_1 = Scenario(
    fixtures=("kralupy_neratovice_092.coypu", "kralupy_neratovice_092_stops.csv"),
    definitions=(("coypu_design.wbs", "catalogue", "example_wbs.yaml"),),
    ground=Ground(13_000.0, 17_600.0, Valley(station=16_700.0, depth=12.0, half_width=200.0)),
)

SCENARIO_2_BOX = (-746000.0, -1026100.0, -744850.0, -1025100.0)  # the scenario's box, EPSG:5514
SCENARIO_2_MARGIN_M = 200.0  # the terrain's margin around the box

SCENARIO_2 = Scenario(
    fixtures=(),
    definitions=(),
    ground=None,
    sheets=(
        SCENARIO_2_BOX[0] - SCENARIO_2_MARGIN_M,
        SCENARIO_2_BOX[1] - SCENARIO_2_MARGIN_M,
        SCENARIO_2_BOX[2] + SCENARIO_2_MARGIN_M,
        SCENARIO_2_BOX[3] + SCENARIO_2_MARGIN_M,
    ),
    items=("items/buffer_stop_simple.yaml",),
)

SCENARIOS_BY_NAME: dict[str, Scenario] = {"scenario_1": SCENARIO_1, "scenario_2": SCENARIO_2}
ITEMS_FROM = SCENARIOS / "scenario_1"  # the folder whose `items` a scenario copies (T-241's items)

_SERVICES = ExitStack()  # the sheet services `assemble_scenario` started itself, closed when the process ends
atexit.register(_SERVICES.close)


def reference_alignment():
    """The track fixture's alignment, as the import reads it."""
    raw = read_landxml(TRACK_FIXTURE / "kralupy_neratovice_092.xml")[0]
    return to_alignment(raw, ProjectCRS(CRS)).alignment


def plan_box(ground: Ground) -> tuple[float, float, float, float]:
    """The plan box (min E, min N, max E, max N) of the reference track between the ground's stations."""
    stations = np.arange(ground.s_from, ground.s_to + PLAN_STEP_M, PLAN_STEP_M)
    origin = frames(reference_alignment(), np.minimum(stations, ground.s_to)).origin
    return (
        float(origin[:, 0].min()),
        float(origin[:, 1].min()),
        float(origin[:, 0].max()),
        float(origin[:, 1].max()),
    )


def ground_height(ground: Ground) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """The ground's height at (e, n): the synthetic surface, less the valley's trough."""
    from fixtures.synthetic.terrain import surface

    valley = ground.valley
    if valley is None:
        return surface
    frame = frames(reference_alignment(), np.array([valley.station]))
    e0, n0 = (float(value) for value in frame.origin[0, :2])
    heading = float(frame.heading[0])
    along_e, along_n = math.cos(heading), math.sin(heading)

    def height(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        along = (np.asarray(e) - e0) * along_e + (np.asarray(n) - n0) * along_n
        inside = np.abs(along) < valley.half_width
        trough = 0.5 * (1.0 + np.cos(np.pi * np.clip(along / valley.half_width, -1.0, 1.0)))
        return surface(e, n) - np.where(inside, valley.depth * trough, 0.0)

    return height


def _real_recipe(text: str, real_terrain: str) -> str:
    begin, end = text.index(TERRAIN_BEGIN), text.index(TERRAIN_END)
    return text[:begin] + TERRAIN_BEGIN + real_terrain + text[end:]


def serve_sheets(box: tuple[float, float, float, float]) -> str:
    """The synthetic sheet service a scenario's provider import reads: the one `COYPU_TEST_SHEET_FEEDS`
    already names, else one started for `box` for the rest of this process, which the hook then names. This
    process's provider is pointed at it as well, as a backend reads the hook when it starts."""
    from coypu_io_gis import cuzk_atom
    from fixtures.synthetic.cuzk_service import synthetic_sheet_service

    url = os.environ.get(cuzk_atom.TEST_SHEET_FEEDS)
    if not url:
        url = _SERVICES.enter_context(synthetic_sheet_service(box)).url
        os.environ[cuzk_atom.TEST_SHEET_FEEDS] = url
    cuzk_atom.use_test_sheet_feeds(url)
    return url


def assemble_scenario(name: str, dest: Path, *, real: bool = False) -> Path:
    """Copies the scenario `name` into `dest/name` with its inputs beside the recipe, and returns the
    recipe's path. `real` replaces the synthetic ground by the provider imports of the scenario's
    `real_terrain.yaml`. A scenario whose ground comes from the sheet service has it served (`serve_sheets`)
    unless `real` is set."""
    from e2e.steps import write_synthetic_ground

    scenario = SCENARIOS_BY_NAME[name]
    folder = Path(dest) / name
    shutil.copytree(SCENARIOS / name, folder, dirs_exist_ok=True)
    for fixture in scenario.fixtures:
        shutil.copyfile(TRACK_FIXTURE / fixture, folder / fixture)
    for item in scenario.items:
        (folder / item).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ITEMS_FROM / item, folder / item)
    for package, subfolder, file_name in scenario.definitions:
        (folder / file_name).write_bytes((resources.files(package) / subfolder / file_name).read_bytes())
    (folder / EXPORTS_FOLDER).mkdir(exist_ok=True)
    recipe = folder / RECIPE
    if real:
        text = recipe.read_bytes().decode("utf-8")
        terrain = (folder / REAL_TERRAIN).read_bytes().decode("utf-8")
        recipe.write_bytes(_real_recipe(text, terrain).encode("utf-8"))
    elif scenario.ground is not None:
        write_synthetic_ground(
            folder / GROUND, plan_box(scenario.ground), height=ground_height(scenario.ground)
        )
    if scenario.sheets is not None and not real:
        serve_sheets(scenario.sheets)
    return recipe
