"""The message keys of junctions (T-187, ADR 0019): their argument names and their English sentences.

The solver and the family loader refuse with a key and positional values (T-186). The wire carries a key with
named values (`ErrorInfo.args`, `MessageRef.args`), so this table names them. A value that is a sequence is
sent as its items joined by ", ", each number with up to nine decimals.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from coypu_protocol import messages as wire
from coypu_server.message_keys import MESSAGES

ARG_NAMES: Final[dict[str, tuple[str, ...]]] = {
    # the family loader (T-186)
    "family.not_text": (),
    "family.definition": ("line", "column", "message"),
    "family.unknown_kind": ("kind",),
    "family.field_missing": ("field", "kind"),
    "family.turnout_missing": ("kind",),
    "family.ratio_not_above_one": ("ratio",),
    "family.radius_not_positive": ("radius",),
    "family.a_below_tangent": ("value", "tangent"),
    "family.b_below_tangent": ("value", "tangent"),
    "family.tangent_undefined": ("field",),
    "family.length_not_positive": ("field", "value"),
    "family.bearer_spacing_not_positive": ("spacing",),
    "family.bearer_wider_than_spacing": ("width", "spacing"),
    "family.angle_range_empty": ("min_deg", "max_deg"),
    "family.legs_do_not_cross": ("b", "minimum"),
    "family.no_crossing_ratio": ("name",),
    "family.no_radius": ("name",),
    "family.streets_not_diamond": ("kind",),
    # the solver (T-186)
    "junction.track_missing": ("track",),
    "junction.outside_track": ("track", "lo", "hi"),
    "junction.main_not_uniform": ("track", "stations"),
    "junction.curved_not_allowed": ("track", "radius"),
    "junction.main_radius_too_small": ("radius", "minimum"),
    "junction.leg_radius_too_small": ("radius", "minimum"),
    "junction.second_on_other_side": ("track",),
    "junction.tracks_too_close": ("spacing", "minimum"),
    "junction.tracks_not_parallel": ("main", "second", "variation"),
    "junction.turnout_family_missing": ("turnout",),
    "junction.turnout_family_mismatch": ("turnout", "name"),
    "junction.no_intersection": ("main", "second", "station"),
    "junction.angle_mismatch": ("angle_deg", "ratio"),
    "junction.kind_mismatch": ("placement", "family"),
    "junction.mode_mismatch": ("design", "design_mode", "family", "family_mode"),
    "junction.bad_direction": ("direction",),
    "junction.bad_station": ("station",),
    "junction.bad_hand": ("hand",),
    "junction.reverse_cant": ("leg", "cant_mm"),
    "junction.vertical_curve_in_extent": ("track", "station"),
    # the document (T-187)
    "junction.unknown_family": ("family",),
    "junction.unknown": ("id",),
    "junction.symmetrical_not_at_track_end": ("station", "track_end"),
    "junction.inside_junction": ("junction", "station"),
    "junction.cycle": ("junction",),
    "junction.continuation_detached": ("design",),
    "design.locked_by_junction": ("junction", "design"),
    "design.continues_unknown_leg": ("leg",),
    "design.continues_not_at_leg_end": ("leg", "distance_m"),
    "design.continues_not_anchored": ("leg",),
    # the derived network (T-187)
    "topology.duplicate_id": ("id",),
    "topology.dangling_start": ("link", "node"),
    "topology.dangling_end": ("link", "node"),
    "topology.zero_length": ("link",),
    "topology.undeclared_junction": ("node", "degree"),
    "topology.degree_mismatch": ("node", "kind", "degree", "expected"),
    "topology.station_outside": ("link", "alignment", "s_start", "s_end", "start", "end"),
    "topology.ends_not_joined": ("node", "other", "gap_m", "angle_rad"),
    "topology.junction_flagged": ("junction", "reason"),
    "topology.unknown_mode": ("mode",),
    "topology.issue": ("message",),
}

SENTENCES: Final[dict[str, str]] = {
    # the template is the server's keyed message (T-184), so one key has one sentence
    "junction.mode_mismatch": MESSAGES["junction.mode_mismatch"],
    "family.definition": "the family does not load (line {line}, column {column}): {message}",
    "family.unknown_kind": "'{kind}' is not a junction kind",
    "family.field_missing": "a {kind} family needs '{field}'",
    "family.streets_not_diamond": "only a diamond family crosses streets, not a {kind} family",
    "junction.track_missing": "the track '{track}' is not a design of the active variant",
    "junction.outside_track": "the junction would reach from {lo} to {hi}, outside the track '{track}'",
    "junction.main_not_uniform": "the track '{track}' changes element inside the junction, at {stations}",
    "junction.curved_not_allowed": "this family cannot be bent onto the curve of radius {radius} m",
    "junction.main_radius_too_small": "the main track's radius {radius} m is below the family's {minimum} m",
    "junction.leg_radius_too_small": "the leg's radius {radius} m is below the family's {minimum} m",
    "junction.tracks_too_close": "the tracks are {spacing} m apart; this crossover needs {minimum} m",
    "junction.tracks_not_parallel": "the tracks vary in spacing by {variation} m over the crossover",
    "junction.angle_mismatch": "the tracks cross at {angle_deg} degrees (1:{ratio}): the family refuses it",
    "junction.unknown_family": "no junction family is named '{family}'",
    "junction.unknown": "no junction '{id}' in the active variant",
    "junction.symmetrical_not_at_track_end": (
        "a symmetrical turnout sits where its main track ends ({track_end}), not at {station}"
    ),
    "junction.inside_junction": "the station {station} lies inside the junction '{junction}' on this leg",
    "junction.cycle": "the junction '{junction}' would depend on its own legs",
    "junction.continuation_detached": "the design '{design}' no longer continues from a leg: it was detached",
    "design.locked_by_junction": (
        "the design '{design}' is a leg of the junction '{junction}': edit the junction"
    ),
    "design.continues_unknown_leg": "'{leg}' is not a junction's leg in the active variant",
    "design.continues_not_at_leg_end": "the design's first PI is {distance_m} m from the leg's end",
    "design.continues_not_anchored": "the design could not be re-anchored to the end of the leg '{leg}'",
    "topology.ends_not_joined": "the ends {node} and {other} are {gap_m} m apart: they are not joined",
    "topology.station_outside": "the link {link} runs outside its design '{alignment}'",
    "topology.junction_flagged": "the junction '{junction}' is flagged: {reason}",
}


def _value(value: Any) -> str | int | float:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float | str):
        return value
    if value is None:
        return ""
    if isinstance(value, Sequence):
        return ", ".join(_text(item) for item in value)
    return str(value)


def _text(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.9f}".rstrip("0").rstrip(".")
    return str(value)


def named(key: str, values: Sequence[Any]) -> dict[str, str | int | float]:
    """The values of a key by name: its table's names, `arg<i>` past them."""
    names = ARG_NAMES.get(key, ())
    return {
        (names[index] if index < len(names) else f"arg{index}"): _value(value)
        for index, value in enumerate(values)
    }


def sentence(key: str, args: dict[str, str | int | float]) -> str:
    template = SENTENCES.get(key)
    if template is None:
        details = ", ".join(f"{name} {_text(value)}" for name, value in args.items())
        return f"{key}: {details}" if details else key
    try:
        return template.format(**{name: _text(value) for name, value in args.items()})
    except (KeyError, IndexError):
        return key


def message_ref(key: str, values: Sequence[Any]) -> wire.MessageRef:
    args = named(key, values)
    return wire.MessageRef(key=key, args=args, message=sentence(key, args))
