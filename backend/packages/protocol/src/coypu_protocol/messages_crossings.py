"""Level crossings (T-280): where the roads cross the tracks, and what a road user sees of the track.

`CROSSING_METHODS` joins the method table through `messages.FEATURE_METHODS`. Both are reads: they change no
project and send no blob. This module imports `spec.py` only.

- `crossing.candidates` gives every place where a road or trolleybus design crosses rail designs of the
  active variant. Tracks of one mode close together along the road are one candidate, the inputs of one rule.
  Each names the rule generator that stands there already, if any.
- `crossing.sight` gives the sight triangles of a level-crossing generator: from the road user's eye on each
  approach, both ways along every track. The needed length is the line speed times the rule's `clear_time`;
  the terrain, where the project has one, says how much of it is seen.

Positions are relative to the project base point, in Godot axes (x east, y up, z south).
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class CrossingCandidatesParams(msgspec.Struct, frozen=True):
    pass


class CrossingTrackDTO(msgspec.Struct, frozen=True):
    design_id: str
    name: str
    station: float  # the track's station of the crossing, absolute metres
    road_station: float
    angle_deg: float  # between the road and the track, 0 to 90
    s_from: float  # the range of the track to give the rule: it holds this crossing and no other
    s_to: float


class CrossingCandidateDTO(msgspec.Struct, frozen=True):
    road_id: str
    road_name: str
    mode: str  # the tracks' mode, "heavy_rail" or "light_rail_tram"
    position: tuple[float, float, float]  # the middle of the crossing at the rail head
    tracks: tuple[CrossingTrackDTO, ...]  # in the road's order
    road_width: float  # the carriageway's width there, metres
    generator_id: str | None = None  # the level crossing that stands there


class CrossingCandidatesResult(msgspec.Struct, frozen=True):
    candidates: tuple[CrossingCandidateDTO, ...] = ()  # by road, then along it


class CrossingSightParams(msgspec.Struct, frozen=True):
    generator_id: str


class SightDTO(msgspec.Struct, frozen=True):
    """One look: from the eye on an approach, along one track, one way."""

    approach: str  # "before" or "after"
    design_id: str
    direction: int  # 1 up the track's stations, -1 down them
    speed_kmh: float
    needed_m: float  # the length the road user must see
    length_m: float  # what the track offers of it before it ends
    seen_m: float  # how much is seen from the crossing outwards without a break
    outline: tuple[tuple[float, float, float], ...]  # the eye, then the track's points outwards
    hidden: tuple[bool, ...]  # for each track point: the ground hides it


class CrossingSightResult(msgspec.Struct, frozen=True):
    generator_id: str
    clear_time_s: float
    terrain: bool  # false: no terrain, so the ground was taken as flat
    sights: tuple[SightDTO, ...] = ()
    no_speed: tuple[str, ...] = ()  # the tracks with no line speed set, which have no triangle


_READ = (ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS)

CROSSING_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="crossing.candidates",
        summary=(
            "Every place where a road or trolleybus design of the active variant crosses rail designs: the "
            "tracks with their stations and angles, the carriageway's width and the level crossing that "
            "stands there, if any. Tracks close together are one candidate. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CrossingCandidatesParams,
        result=CrossingCandidatesResult,
        errors=_READ,
    ),
    MethodSpec(
        name="crossing.sight",
        summary=(
            "The sight triangles of a level crossing's generator: from the road user's eye on each approach, "
            "both ways along every track, the length needed at the line speed and how much of it is seen "
            "over the terrain. Structures and trees are not looked at. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=CrossingSightParams,
        result=CrossingSightResult,
        errors=(*_READ, ErrorCode.NOT_FOUND, ErrorCode.BUSY),
    ),
)
