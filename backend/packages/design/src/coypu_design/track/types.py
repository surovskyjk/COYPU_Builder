"""The track's kinds and sizes along a design (T-279): sleeper types, fastening types and rail profiles, and
the ranges of stations that carry them.

The ballast bed drawn under a range (T-290) reaches past its sleepers' ends by the shoulder of the section's
own track component (`ballast_half_width`), and a street track, grooved rails with no sleepers, has none.

The types are generic, with round sizes that belong to no maker and no standard. A section names its own with
three plain parameters, `sleeper_type`, `fastening_type` and `rail_profile`, whose values are the names below;
they are constants of every expression of a section (`TYPE_VALUES`), so a region overrides them as it
overrides a length. The sizes are parameters as well (`SIZE_PARAMETERS`): one the section gives replaces the
type's own.

`track_ranges` cuts a track at its section regions. A stretch with no section, or with a section that names
none of these parameters, takes its mode's default and is not `explicit`: the exports then write the geometry
they wrote before the types existed, bit for bit. The sleeper stations of the ranges are laid out by
`sleepers.lay_out`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from coypu_design.track.sleepers import (
    DEFAULT_SPACING_M,
    RAIL_FOOT_DEPTH_M,
    SLEEPER_DROP_M,
    SLEEPER_HEIGHT_M,
    SLEEPER_LENGTH_M,
    SLEEPER_WIDTH_M,
    SleeperRun,
    lay_out,
)

SLEEPER_TYPE: Final = "sleeper_type"
FASTENING_TYPE: Final = "fastening_type"
RAIL_PROFILE: Final = "rail_profile"
NONE: Final = "none"
"""No sleeper, or no fastening: the one name both kinds have."""


@dataclass(frozen=True)
class SleeperType:
    """A sleeper type's sizes (m): its length across the track, its width along it, its height, and its
    spacing."""

    length_m: float
    width_m: float
    height_m: float
    spacing_m: float


@dataclass(frozen=True)
class RailType:
    """A rail profile's sizes (m)."""

    height_m: float
    head_width_m: float
    foot_width_m: float


SLEEPER_TYPES: Final[Mapping[str, SleeperType]] = {
    "concrete_mono": SleeperType(2.6, 0.3, 0.22, 0.6),
    "concrete_twin": SleeperType(2.4, 0.3, 0.22, 0.6),
    "timber": SleeperType(2.6, 0.26, 0.16, 0.6),
    "steel_trough": SleeperType(2.5, 0.26, 0.1, 0.6),
    "steel_y": SleeperType(2.4, 0.6, 0.1, 1.2),
    "slab_block": SleeperType(2.3, 0.3, 0.15, 0.65),
    NONE: SleeperType(0.0, 0.0, 0.0, 0.0),
}
FASTENING_TYPES: Final[Mapping[str, float]] = {
    "elastic_clip": 0.01,
    "tension_clamp": 0.01,
    "rigid_plate": 0.03,
    NONE: 0.0,
}
"""Each fastening type's height (m) between the sleeper's rail seat and the rail's foot: its pad, or its plate
and pad."""
RAIL_PROFILES: Final[Mapping[str, RailType]] = {
    "rail_heavy": RailType(RAIL_FOOT_DEPTH_M, 0.072, 0.15),
    "rail_medium": RailType(0.15, 0.07, 0.13),
    "rail_light": RailType(0.12, 0.055, 0.1),
    "rail_grooved": RailType(0.18, 0.056, 0.18),
}
_GROUPS: Final[Mapping[str, tuple[int, tuple[str, ...]]]] = {
    SLEEPER_TYPE: (100, tuple(name for name in SLEEPER_TYPES if name != NONE)),
    FASTENING_TYPE: (200, tuple(name for name in FASTENING_TYPES if name != NONE)),
    RAIL_PROFILE: (300, tuple(RAIL_PROFILES)),
}
TYPE_PARAMETERS: Final = tuple(_GROUPS)
TYPE_VALUES: Final[Mapping[str, float]] = {
    NONE: 0.0,
    **{
        name: float(base + index)
        for base, names in _GROUPS.values()
        for index, name in enumerate(names, start=1)
    },
}
"""The number each type name stands for in a section's expressions: 0 for `none`, and a range of its own for
each kind, so a fastening named as a sleeper is refused. A parameter of the same name hides the constant."""
_NAMES: Final[Mapping[float, str]] = {value: name for name, value in TYPE_VALUES.items()}

SIZE_PARAMETERS: Final = (
    "sleeper_length",
    "sleeper_width",
    "sleeper_height",
    "sleeper_spacing",
    "fastening_height",
    "rail_height",
    "rail_head_width",
    "rail_foot_width",
)
"""The parameters that size the track, in metres. A section may give any of them; one that is not above 0
(`fastening_height`: below 0) is not used."""


BALLAST_SHOULDER: Final = "ballast_shoulder"
"""A section's ballast shoulder (m): how far the bed's top reaches past a sleeper's end."""
BALLAST_CROWN: Final = "ballast_crown"
"""A section's ballast crown (m): its bed's half width at the top, from the track's axis."""
BALLAST_RUN: Final = "ballast_run"
"""The horizontal run of the bed's side for each metre down."""
BALLAST_SLOPE: Final = "ballast_slope"
"""The same side as a slope, `1:run`."""
DEFAULT_SHOULDER_M: Final = 0.2
"""The shoulder of a track whose section names none. Two tracks 3 m apart then have beds that meet and do not
overlap."""
DEFAULT_BALLAST_RUN: Final = 1.5
GROOVED: Final = "rail_grooved"


def type_options(parameter: str) -> tuple[str, ...]:
    """The names a type parameter takes, `none` last where it is one of them."""
    _base, names = _GROUPS[parameter]
    return names if parameter == RAIL_PROFILE else (*names, NONE)


def type_name(parameter: str, value: float) -> str | None:
    """The name `value` stands for in the type parameter `parameter`, or None when it is none of its names."""
    name = _NAMES.get(float(value))
    return name if name is not None and name in type_options(parameter) else None


def named_types(parameters: Mapping[str, float]) -> tuple[str, ...]:
    """The type names a section's parameters give, in the order of `TYPE_PARAMETERS`; `none` is left out."""
    found = (type_name(name, parameters[name]) for name in TYPE_PARAMETERS if name in parameters)
    return tuple(name for name in found if name is not None and name != NONE)


@dataclass(frozen=True)
class TrackRange:
    """The track over `[station_from, station_to]`: its sleepers, their fastening and the rails.

    `grid_start` is the station its sleeper grid is counted from (`sleepers.lay_out`). `explicit` says that
    its section names a type or a size; a range that is not explicit is the mode's default.
    """

    station_from: float
    station_to: float
    sleeper_type: str
    sleeper_length_m: float
    sleeper_width_m: float
    sleeper_height_m: float
    spacing_m: float
    fastening_type: str
    fastening_height_m: float
    rail_profile: str
    rail_height_m: float
    rail_head_width_m: float
    rail_foot_width_m: float
    explicit: bool = False
    grid_start: float = 0.0
    ballast_shoulder_m: float = DEFAULT_SHOULDER_M
    ballast_run: float = DEFAULT_BALLAST_RUN

    @property
    def has_sleepers(self) -> bool:
        return self.sleeper_type != NONE and self.spacing_m > 0.0

    @property
    def has_ballast(self) -> bool:
        """Whether the track lies on a ballast bed: a street track, grooved rails with no sleepers, does
        not."""
        return self.has_sleepers or self.rail_profile != GROOVED

    @property
    def ballast_half_width_m(self) -> float:
        """The bed's half width at its top: half the sleeper's length and the shoulder. A track with no
        sleepers has the bed of the longest sleeper a type gives."""
        length = self.sleeper_length_m if self.has_sleepers else SLEEPER_LENGTH_M
        return length / 2.0 + self.ballast_shoulder_m

    @property
    def seat_depth_m(self) -> float:
        """The depth of the sleeper's rail seat below the track plane: the rail and the fastening under its
        foot."""
        return self.rail_height_m + self.fastening_height_m

    @property
    def sleeper_drop_m(self) -> float:
        """The depth of the sleeper's centre below the track plane, for the exports' box: half its height
        under the rail seat. A default range keeps the drop it had before the types (`SLEEPER_DROP_M`)."""
        return self.seat_depth_m + self.sleeper_height_m / 2.0 if self.explicit else SLEEPER_DROP_M

    @property
    def rail_key(self) -> tuple[str, float, float, float, float, float, float]:
        """What the track's mesh depends on: two ranges with one key are swept as one tube. The fastening's
        height moves the ballast's top; a half width of 0 is a track with no bed."""
        return (
            self.rail_profile,
            self.rail_height_m,
            self.rail_head_width_m,
            self.rail_foot_width_m,
            self.fastening_height_m,
            self.ballast_half_width_m if self.has_ballast else 0.0,
            self.ballast_run,
        )


HEAVY_RAIL: Final = "heavy_rail"
_DEFAULTS: Final[Mapping[str, tuple[str, str, str]]] = {
    HEAVY_RAIL: ("concrete_mono", "tension_clamp", "rail_heavy"),
    "light_rail_tram": ("concrete_twin", "elastic_clip", "rail_medium"),
}


def default_range(station_from: float, station_to: float, mode: str) -> TrackRange:
    """The track of a stretch with no section: its mode's default types on sleepers of the size and spacing
    every track had before the types (`sleepers.py`)."""
    sleeper, fastening, rail = _DEFAULTS.get(mode, _DEFAULTS[HEAVY_RAIL])
    profile = RAIL_PROFILES[rail]
    return TrackRange(
        station_from=station_from,
        station_to=station_to,
        sleeper_type=sleeper,
        sleeper_length_m=SLEEPER_LENGTH_M,
        sleeper_width_m=SLEEPER_WIDTH_M,
        sleeper_height_m=SLEEPER_HEIGHT_M,
        spacing_m=DEFAULT_SPACING_M,
        fastening_type=fastening,
        fastening_height_m=FASTENING_TYPES[fastening],
        rail_profile=rail,
        rail_height_m=profile.height_m,
        rail_head_width_m=profile.head_width_m,
        rail_foot_width_m=profile.foot_width_m,
    )


def _bed(parameters: Mapping[str, float], sleeper_length_m: float) -> dict[str, float]:
    """The ballast shoulder and side run a section's parameters give, by the names of `TrackRange`; empty for
    what it does not name. A crown narrower than the sleeper leaves no shoulder, and never cuts the sleeper's
    end off."""
    found = {}
    crown, shoulder = parameters.get(BALLAST_CROWN), parameters.get(BALLAST_SHOULDER)
    if shoulder is not None and shoulder >= 0.0:
        found["ballast_shoulder_m"] = float(shoulder)
    elif crown is not None and crown > 0.0:
        found["ballast_shoulder_m"] = max(float(crown) - sleeper_length_m / 2.0, 0.0)
    run, slope = parameters.get(BALLAST_RUN), parameters.get(BALLAST_SLOPE)
    if run is not None and run > 0.0:
        found["ballast_run"] = float(run)
    elif slope is not None and slope > 0.0:
        found["ballast_run"] = 1.0 / float(slope)
    return found


def section_range(
    station_from: float, station_to: float, mode: str, parameters: Mapping[str, float]
) -> TrackRange:
    """The track of a region from its section's parameters (their SI values): the types it names, else its
    mode's; then each size it names, else its type's own. A section that names none of them gives the mode's
    default, on the section's own ballast bed."""
    if not any(name in parameters for name in (*TYPE_PARAMETERS, *SIZE_PARAMETERS)):
        plain = default_range(station_from, station_to, mode)
        return replace(plain, **_bed(parameters, plain.sleeper_length_m))
    defaults = _DEFAULTS.get(mode, _DEFAULTS[HEAVY_RAIL])

    def named(parameter: str, default: str) -> str:
        value = parameters.get(parameter)
        return default if value is None else type_name(parameter, value) or default

    def size(parameter: str, default: float) -> float:
        value = parameters.get(parameter)
        return float(value) if value is not None and value > 0.0 else default

    sleeper = named(SLEEPER_TYPE, defaults[0])
    # a track with no sleepers has nothing to fasten its rails to, unless the section says otherwise
    fastening = named(FASTENING_TYPE, NONE if sleeper == NONE else defaults[1])
    rail = named(RAIL_PROFILE, defaults[2])
    body, profile = SLEEPER_TYPES[sleeper], RAIL_PROFILES[rail]
    height = parameters.get("fastening_height")
    length = body.length_m if sleeper == NONE else size("sleeper_length", body.length_m)
    return TrackRange(
        station_from=station_from,
        station_to=station_to,
        sleeper_type=sleeper,
        sleeper_length_m=length,
        sleeper_width_m=body.width_m if sleeper == NONE else size("sleeper_width", body.width_m),
        sleeper_height_m=body.height_m if sleeper == NONE else size("sleeper_height", body.height_m),
        spacing_m=body.spacing_m if sleeper == NONE else size("sleeper_spacing", body.spacing_m),
        fastening_type=fastening,
        fastening_height_m=float(height)
        if height is not None and height >= 0.0
        else FASTENING_TYPES[fastening],
        rail_profile=rail,
        rail_height_m=size("rail_height", profile.height_m),
        rail_head_width_m=size("rail_head_width", profile.head_width_m),
        rail_foot_width_m=size("rail_foot_width", profile.foot_width_m),
        explicit=True,
        **_bed(parameters, SLEEPER_LENGTH_M if sleeper == NONE else length),
    )


def track_ranges(
    station_start: float,
    station_end: float,
    mode: str,
    regions: Sequence[tuple[float, float, Mapping[str, float]]] = (),
) -> tuple[TrackRange, ...]:
    """The ranges of a track from `station_start` to `station_end`, in station order and without a gap.
    `regions` are the section regions as `(from, to, parameters)`, in station order and not overlapping; the
    stretches between them take the mode's default. Neighbours that differ in nothing but their stations are
    one range."""
    parts: list[TrackRange] = []

    def add(item: TrackRange) -> None:
        if parts and _alike(parts[-1], item):
            parts[-1] = replace(parts[-1], station_to=item.station_to)
        else:
            parts.append(item)

    cursor = station_start
    for lo, hi, parameters in regions:
        a, b = max(float(lo), cursor), min(float(hi), station_end)
        if b <= a:
            continue
        if a > cursor:
            add(default_range(cursor, a, mode))
        add(section_range(a, b, mode, parameters))
        cursor = b
    if cursor < station_end or not parts:
        add(default_range(cursor, station_end, mode))
    runs = lay_out(
        [
            SleeperRun(item.station_from, item.station_to, item.spacing_m if item.has_sleepers else 0.0)
            for item in parts
        ]
    )
    return tuple(replace(item, grid_start=run.grid_start) for item, run in zip(parts, runs, strict=True))


def _alike(a: TrackRange, b: TrackRange) -> bool:
    return replace(b, station_from=a.station_from, station_to=a.station_to, grid_start=a.grid_start) == a
