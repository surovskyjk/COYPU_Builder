"""The accuracy of what is measured and set out (T-309): `project.map_scale` and `design.setting_out`, two
reads, and `design.export_setting_out`, a job that writes the table.

`ACCURACY_METHODS` joins the method table through `messages.FEATURE_METHODS`. The project's height system is
the setting `heights.system` of `project.set_setting`. This module imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MessageRef, MethodSpec, Stability


class ProjectMapScaleParams(msgspec.Struct, frozen=True):
    """The point: a value left out is that of the middle of the project's longest track."""

    e: float | None = None
    n: float | None = None
    h: float | None = None  # above the ellipsoid; the project's height stands in for it


class ProjectMapScaleResult(msgspec.Struct, frozen=True):
    """The differences in millimetres per kilometre of ground length, positive where the map is longer."""

    e: float
    n: float
    h: float
    projection_mm_per_km: float
    height_mm_per_km: float
    combined_mm_per_km: float
    earth_radius_m: float  # the ellipsoid's mean radius of curvature at the point
    crs: str  # the grid's name
    height_system: str | None  # the project's; null when it names none
    height_system_set: bool  # false when the name is the one the grid implies


class SettingOutParams(msgspec.Struct, frozen=True):
    design_id: str  # a design of the active variant, or an imported alignment
    points: str = "both"  # "main", "interval" or "both"
    interval_m: float = 20.0  # between 0.1 and 10 000
    lines: tuple[str, ...] = ("axis",)  # of "axis", "left_rail" and "right_rail"
    offsets: tuple[float, ...] = ()  # level offsets from the axis, metres, positive to the left


class SettingOutPointDTO(msgspec.Struct, frozen=True):
    # The point's names: start, end; ts, sc, cs, st, tc, ct, cc, ss, tt (the joints of the plan's elements);
    # vertical_begin, vertex, vertical_end; cant_begin, cant_end; or "point", a point at the interval alone
    kinds: tuple[str, ...]
    station: float
    chainage: float  # the shown chainage: the station with the design's chainage breaks
    e: float
    n: float
    h: float
    bearing_gon: float  # of the axis, clockwise from grid north, 0 to 400
    radius_m: float | None  # positive to the left; null on a straight
    cant_mm: float
    grade_permille: float
    distance_m: float  # level, on the map, from the row before; 0 for the first


class SettingOutLineDTO(msgspec.Struct, frozen=True):
    kind: str  # "axis", "left_rail", "right_rail" or "offset"
    offset_m: float  # the rail's or the offset line's distance from the axis, positive to the left
    points: tuple[SettingOutPointDTO, ...]


class SettingOutResult(msgspec.Struct, frozen=True):
    design_id: str
    name: str
    crs: str
    height_system: str | None
    combined_mm_per_km: float | None  # the map's scale at the middle of the track (`project.map_scale`)
    lines: tuple[SettingOutLineDTO, ...]


class ExportSettingOutParams(msgspec.Struct, frozen=True):
    path: str  # absolute, outside the repository, ending in .csv, .xlsx or .pdf
    design_id: str
    points: str = "both"
    interval_m: float = 20.0
    lines: tuple[str, ...] = ("axis",)
    offsets: tuple[float, ...] = ()
    order: str = "EN"  # "EN", or "YX": the positive Y and X of the Křovák grid
    decimals: int = 3  # of the coordinates, the height, the chainage and the distances: 0 to 6
    format: str | None = None  # "csv", "xlsx" or "pdf"; null takes the path's suffix
    language: str = "en"  # "en" or "cs"
    overwrite: bool = False
    job_id: str | None = None  # names the request for `job.cancel` and `job.progress`


class ExportSettingOutResult(msgspec.Struct, frozen=True):
    path: str
    bytes: int
    format: str
    language: str
    order: str
    rows: int
    pages: int | None = None  # of a PDF
    warnings: tuple[str, ...] = ()
    warning_refs: tuple[MessageRef, ...] = ()


_READ_ERRORS = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND)

ACCURACY_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="project.map_scale",
        summary=(
            "How much longer a length is on the project's map than on the ground, in millimetres per "
            "kilometre: from the projection, from the height, and together. Coordinates, stations and design "
            "lengths are map lengths. The point is given in the project's grid; a value left out is that of "
            "the middle of the project's longest track. A project whose CRS is no map projection is refused "
            "with `map_scale.no_projection`. It also names the project's height system: the setting "
            "`heights.system`, else the one the grid implies. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ProjectMapScaleParams,
        result=ProjectMapScaleResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="design.setting_out",
        summary=(
            "The setting-out table of a track: its main points (of the plan, the profile and the cant), the "
            "points at whole multiples of `interval_m` of the shown chainage, or both, for the axis, the two "
            "rails and lines at level offsets. Each point has its names, station, chainage, E, N, height, "
            "bearing, radius, cant, grade and the distance to the point before, as 64-bit numbers with no "
            "rounding. A rail is the middle of its head; the axis and the offsets are at the height of the "
            "profile, which is the lower rail's top. At most 50 000 points. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SettingOutParams,
        result=SettingOutResult,
        errors=_READ_ERRORS,
    ),
    MethodSpec(
        name="design.export_setting_out",
        summary=(
            "Write the table of `design.setting_out` as CSV, XLSX or PDF (A4 landscape), with labels in "
            "`language`. Every number is rounded once, so the three files hold the same values: the "
            "coordinates, heights, chainages and distances to `decimals`, the bearing to 5 decimals of a "
            "gon. `order` YX writes the positive Y and X of the Křovák grid, with the bearing from the +X "
            "axis. The head names the grid, the height system and the map's scale. `path` is absolute and "
            "outside the repository; an existing file is replaced only with `overwrite`. It changes nothing "
            "in the document."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=ExportSettingOutParams,
        result=ExportSettingOutResult,
        effects=("file_write",),
        errors=(*_READ_ERRORS, ErrorCode.BUSY, ErrorCode.INTERNAL),
    ),
)
