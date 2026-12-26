"""The track's types on the wire (T-279): the sleepers, the fastenings and the rails of a stretch of stations.
`alignment.track_mesh` lists them beside its chunks."""

from __future__ import annotations

import msgspec


class TrackRangeDTO(msgspec.Struct, frozen=True):
    """One stretch of a track with the same sleepers, fastening and rails. The ranges cover the alignment from
    its start to its end without a gap.

    The sleepers of a range stand at `grid_start + k * spacing_m` for every such station in
    `[station_from, station_to)`, and at `station_to` too in the last range, except inside the result's
    `excluded` ranges. A `spacing_m` of 0 has none. Every length is in metres.
    """

    station_from: float
    station_to: float
    # concrete_mono, concrete_twin, timber, steel_trough, steel_y, slab_block or none
    sleeper_type: str
    sleeper_length_m: float  # across the track
    sleeper_width_m: float  # along the track
    sleeper_height_m: float
    spacing_m: float
    grid_start: float
    # elastic_clip, tension_clamp, rigid_plate or none
    fastening_type: str
    fastening_height_m: float  # from the sleeper's rail seat to the rail's foot
    # rail_heavy, rail_medium, rail_light or rail_grooved
    rail_profile: str
    rail_height_m: float  # from the track plane to the rail's foot
    rail_head_width_m: float
    rail_foot_width_m: float
    rail_centre_m: float  # from the track's axis to each rail's centre
    # The ballast's half width at its top and the run of its side for each metre down (T-290); 0 for a track
    # with no ballast.
    ballast_half_width_m: float = 0.0
    ballast_run: float = 0.0
    # What the sections' own ballast beds along the whole track are made from (T-320), "" with none: another
    # text means another drawn bed, though the sizes above are a section's plain ones.
    beds_key: str = ""
