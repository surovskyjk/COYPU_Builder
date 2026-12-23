"""The refusal of every placement rule (ADR 0022): a stable message key, its raw arguments and the English
sentence (ADR 0019)."""

from __future__ import annotations


class PlacementError(ValueError):
    """A definition, a parameter, a generator or a placement is refused. `key` is stable and `args` holds the
    raw values the sentence names, so a client translates the message without reading the English."""

    def __init__(self, key: str, message: str, **args: str | int | float) -> None:
        super().__init__(message)
        self.key = key
        self.message = message
        self.args_map: dict[str, str | int | float] = dict(args)


DEFINITION = "placement.definition"
TOO_LARGE = "placement.too_large"
WRONG_KIND = "placement.wrong_kind"
EXPRESSION = "placement.expression"
PARAMETER = "placement.parameter"
UNKNOWN_PARAMETER = "placement.unknown_parameter"
PRIMITIVE_SIZE = "placement.primitive_size"
PRIMITIVE_SEGMENTS = "placement.primitive_segments"
PROFILE = "placement.profile"
PATH = "placement.path"
GLYPH = "placement.glyph"
ASPECT = "placement.aspect"
DUPLICATE_PART = "placement.duplicate_part"
UNKNOWN_POINT = "placement.unknown_point"
MISSING_PART = "placement.missing_part"
CYCLE = "placement.cycle"
TOO_MANY_PARTS = "placement.too_many_parts"
TOO_DEEP = "placement.too_deep"
TOO_MANY_INSTANCES = "placement.too_many_instances"
SPACING = "placement.spacing"
STATION_RANGE = "placement.station_range"
TOO_MANY_SLOTS = "placement.too_many_slots"
POLYGON = "placement.polygon"
SCATTER = "placement.scatter"
SNAP_STEP = "placement.snap_step"
HEIGHT_REF = "placement.height_ref"
NO_TRACK = "placement.no_track"
FORMATION_NOT_AVAILABLE = "placement.formation_not_available"
GROUND_NOT_AVAILABLE = "placement.ground_not_available"
STATION_OUTSIDE = "placement.station_outside"
ALIGNMENT_MISSING = "placement.alignment_missing"
ANCHORING = "placement.anchoring"
UNKNOWN_REF = "placement.unknown_ref"
AMBIGUOUS_NAME = "placement.ambiguous_name"
UNKNOWN_OBJECT = "placement.unknown_object"
UNKNOWN_GENERATOR = "placement.unknown_generator"
GENERATOR_KIND = "placement.generator_kind"
MOVE = "placement.move"
UNKNOWN_PART = "placement.unknown_part"
PART_IN_USE = "placement.part_in_use"
