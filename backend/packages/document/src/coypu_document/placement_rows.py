"""The `object` and `generator` design rows (ADR 0022 §4 and §5, ADR 0014 §5).

A placed object and a generator are design rows: `entity` rows of the kinds `object` and `generator` that name
a variant, with a lineage and a status. Their `data` is canonical JSON (sorted keys, no NaN), so the same
record always gives the same bytes and an undo restores a row byte for byte.

An object row holds its GUID, the item or assembly it places by SHA-256 (`ref`, `ref_kind`, `name`), the
parameters it sets, its placement (an `LrsAnchor` or a `WorldAnchor`, float64), the SHA-256 of every
definition its assembly names (`refs`, so a reopen resolves it from the project's own `definition` table with
no catalogue installed), and when a generator made it, the generator's id (also the row's `parent`), its slot
key and its overrides. `flags` hold the keys of what is wrong with it, such as a station outside its track.

A generator row holds its GUID, its kind (`array`, `scatter` or `rule`), the item it places, its parameters,
its spec, the slots its user deleted (`suppressed`) and its flags. A rule generator (T-197) names its layout
rule as its `ref`, and the item or assembly of each role, with their parts, in its `refs`; its objects each
name their own definition.

The rows are registered as the design table `placement`, so a variant copy, list, compare and delete sees
them. A copy into another variant names the copies of its track and of its generator, which the variant copy
makes with the same derived ids.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

from coypu_design.placement.generators import ArraySpec, ScatterSpec, SpacingRow, Spec
from coypu_design.systems.engine import OffsetRange, RuleSpec, TrackRange
from coypu_document import design_tables
from coypu_document.design_tables import DesignRow, DesignTable
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor

OBJECT_KIND = "object"
GENERATOR_KIND = "generator"
PLACEMENT_KINDS = frozenset({OBJECT_KIND, GENERATOR_KIND})
DEFINITION_KINDS = frozenset({"item", "assembly", "layout"})
"""The `definition` kinds the placed objects and generators name (`coypu_design.placement.item.KIND`,
`assembly.KIND`, and the layout rule of a rule generator, `coypu_design.systems.layout.SCHEMA_KIND`)."""
MODEL_KIND = "model"
"""The `definition` kind of an imported model (T-192): JSON that names its mesh blob in the `blob` table.
The document holds it with the others (`coypu_document.coypub.DOCUMENT_DEFINITION_KINDS`)."""
OVERRIDE_PARAMETERS = "parameters"
OVERRIDE_PLACEMENT = "placement"
RECORD_CACHE = 1 << 16


class PlacementRowError(ValueError):
    """A row's data is not an object or a generator record."""


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def placement_value(placement: Placement) -> dict[str, Any]:
    if isinstance(placement, LrsAnchor):
        return {
            "kind": "lrs",
            "alignment_id": placement.alignment_id,
            "s": float(placement.s),
            "y": float(placement.y),
            "z": float(placement.z),
            "heading_offset": float(placement.heading_offset),
        }
    return {
        "kind": "world",
        "e": float(placement.e),
        "n": float(placement.n),
        "h": float(placement.h),
        "yaw": float(placement.yaw),
    }


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise PlacementRowError(f"'{name}' is not a finite number")
    return float(value)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise PlacementRowError(f"'{name}' is not text")
    return value


def placement_of(value: Any) -> Placement:
    if not isinstance(value, dict):
        raise PlacementRowError("the placement is not a record")
    if value.get("kind") == "lrs":
        return LrsAnchor(
            _text(value.get("alignment_id"), "alignment_id"),
            _number(value.get("s"), "s"),
            _number(value.get("y"), "y"),
            _number(value.get("z"), "z"),
            _number(value.get("heading_offset"), "heading_offset"),
        )
    if value.get("kind") == "world":
        return WorldAnchor(
            _number(value.get("e"), "e"),
            _number(value.get("n"), "n"),
            _number(value.get("h"), "h"),
            _number(value.get("yaw"), "yaw"),
        )
    raise PlacementRowError("the placement is neither 'lrs' nor 'world'")


def _parameters(value: Any) -> tuple[tuple[str, float | str], ...]:
    if not isinstance(value, dict):
        raise PlacementRowError("the parameters are not a record")
    return tuple(
        sorted((_text(k, "parameter"), v if isinstance(v, str) else _number(v, k)) for k, v in value.items())
    )


def _refs(value: Any) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict):
        raise PlacementRowError("the refs are not a record")
    return tuple(sorted((_text(key, "ref"), _text(item, key)) for key, item in value.items()))


def _texts(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise PlacementRowError(f"'{name}' is not a list")
    return tuple(_text(item, name) for item in value)


@dataclass(frozen=True)
class ObjectRecord:
    guid: str
    ref: str
    ref_kind: str
    name: str
    placement: Placement
    parameters: tuple[tuple[str, float | str], ...] = ()
    refs: tuple[tuple[str, str], ...] = ()
    generator: str | None = None
    slot: str | None = None
    overrides: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    text: str = ""
    """What the object shows, such as a post's station (T-261). Written only when it is not empty, so the text
    of every other object is unchanged."""
    materials: tuple[tuple[str, str], ...] = ()
    """The object's own materials (T-278): a material name, or `*` for all its parts, to a definition's
    SHA-256. Written only when there is one."""

    def parameter_map(self) -> dict[str, float | str]:
        return dict(self.parameters)


def object_text(record: ObjectRecord) -> str:
    value: dict[str, Any] = {
        "guid": record.guid,
        "ref": record.ref,
        "ref_kind": record.ref_kind,
        "name": record.name,
        "placement": placement_value(record.placement),
        "parameters": dict(record.parameters),
        "refs": dict(record.refs),
        "generator": record.generator,
        "slot": record.slot,
        "overrides": sorted(set(record.overrides)),
        "flags": sorted(set(record.flags)),
    }
    if record.text:
        value["text"] = record.text
    if record.materials:
        value["materials"] = dict(record.materials)
    return canonical(value)


@lru_cache(maxsize=RECORD_CACHE)
def object_of(text: str) -> ObjectRecord:
    """The record of an object row's data. Records are frozen, so one decoded text is shared (T-197: a
    rule's regeneration reads hundreds of rows per edit)."""
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise PlacementRowError("the object row is not JSON") from exc
    if not isinstance(value, dict):
        raise PlacementRowError("the object row is not a record")
    generator = value.get("generator")
    slot = value.get("slot")
    return ObjectRecord(
        guid=_text(value.get("guid"), "guid"),
        ref=_text(value.get("ref"), "ref"),
        ref_kind=_text(value.get("ref_kind"), "ref_kind"),
        name=_text(value.get("name"), "name"),
        placement=placement_of(value.get("placement")),
        parameters=_parameters(value.get("parameters", {})),
        refs=_refs(value.get("refs", {})),
        generator=None if generator is None else _text(generator, "generator"),
        slot=None if slot is None else _text(slot, "slot"),
        overrides=_texts(value.get("overrides", []), "overrides"),
        flags=_texts(value.get("flags", []), "flags"),
        text=_text(value.get("text", ""), "text") if value.get("text", "") != "" else "",
        materials=_refs(value.get("materials", {})),
    )


GeneratorSpec = Spec | RuleSpec


def spec_value(spec: GeneratorSpec) -> dict[str, Any]:
    if isinstance(spec, RuleSpec):
        value: dict[str, Any] = {
            "kind": "rule",
            "rule": spec.rule,
            "tracks": [[track.design, float(track.s_from), float(track.s_to)] for track in spec.tracks],
            "side": int(spec.side),
            "road": spec.road,
        }
        # T-261: written only when set, so a generator without them keeps its text
        if spec.offsets:
            value["offsets"] = [
                [item.design, float(item.s_from), float(item.s_to), float(item.offset)]
                for item in spec.offsets
            ]
        if spec.avoid:
            value["avoid"] = True
        # T-264: written only when set, as T-261's are
        if spec.roles:
            value["roles"] = list(spec.roles)
        if spec.places:
            value["places"] = {role: ref for role, ref in spec.places}
        if spec.clearance is not None:
            value["clearance"] = float(spec.clearance)
        # T-280: a level crossing's own protection and deck type, written only when set
        if spec.protection:
            value["protection"] = spec.protection
        if spec.deck_type:
            value["deck_type"] = spec.deck_type
        if spec.station_name:  # T-287
            value["station_name"] = spec.station_name
        return value
    if isinstance(spec, ArraySpec):
        spacing: Any = (
            float(spec.spacing)
            if isinstance(spec.spacing, int | float)
            else [[row.radius_min_m, row.spacing_m] for row in spec.spacing]
        )
        return {
            "kind": "array",
            "alignment": spec.alignment,
            "s_from": float(spec.s_from),
            "s_to": float(spec.s_to),
            "side": int(spec.side),
            "offset_y": float(spec.offset_y),
            "z": float(spec.z),
            "spacing": spacing,
        }
    return {
        "kind": "scatter",
        "polygon": [[float(e), float(n)] for e, n in spec.polygon],
        "density_per_ha": float(spec.density_per_ha),
        "min_distance_m": float(spec.min_distance_m),
        "seed": int(spec.seed),
    }


def _side(value: dict[str, Any]) -> int:
    side = value.get("side")
    if side not in (1, -1) or isinstance(side, bool):
        raise PlacementRowError("the side is 1 or -1")
    return int(side)


def _ranges(raw: Any, name: str, shape: str) -> list[list[Any]]:
    width = shape.count(",") + 1
    if not isinstance(raw, list) or not all(isinstance(t, list) and len(t) == width for t in raw):
        raise PlacementRowError(f"the {name} are not a list of [{shape}]")
    return raw


def _rule_spec(value: dict[str, Any]) -> RuleSpec:
    tracks = _ranges(value.get("tracks"), "tracks", "design, s_from, s_to")
    side = _side(value)
    road = value.get("road")
    offsets = _ranges(value.get("offsets", []), "offsets", "design, s_from, s_to, offset")
    avoid = value.get("avoid", False)
    if not isinstance(avoid, bool):
        raise PlacementRowError("avoid is true or false")
    roles = _texts(value.get("roles", []), "roles")
    places = _refs(value.get("places", {}))
    clearance = value.get("clearance")
    return RuleSpec(
        _text(value.get("rule"), "rule"),
        tuple(
            TrackRange(_text(t[0], "design"), _number(t[1], "s_from"), _number(t[2], "s_to")) for t in tracks
        ),
        side,
        None if road is None else _text(road, "road"),
        tuple(
            OffsetRange(
                _text(t[0], "design"), _number(t[1], "s_from"), _number(t[2], "s_to"), _number(t[3], "offset")
            )
            for t in offsets
        ),
        avoid,
        roles,
        places,
        None if clearance is None else _number(clearance, "clearance"),
        _text(value.get("protection"), "protection") if "protection" in value else "",
        _text(value.get("deck_type"), "deck_type") if "deck_type" in value else "",
        _text(value.get("station_name", ""), "station_name"),
    )


def spec_of(value: Any) -> GeneratorSpec:
    if not isinstance(value, dict):
        raise PlacementRowError("the spec is not a record")
    if value.get("kind") == "rule":
        return _rule_spec(value)
    if value.get("kind") == "array":
        raw = value.get("spacing")
        spacing: Any
        if isinstance(raw, list):
            spacing = tuple(
                SpacingRow(_number(row[0], "radius_min_m"), _number(row[1], "spacing_m"))
                for row in raw
                if isinstance(row, list) and len(row) == 2
            )
        else:
            spacing = _number(raw, "spacing")
        side = _side(value)
        return ArraySpec(
            _text(value.get("alignment"), "alignment"),
            _number(value.get("s_from"), "s_from"),
            _number(value.get("s_to"), "s_to"),
            int(side),
            _number(value.get("offset_y"), "offset_y"),
            _number(value.get("z"), "z"),
            spacing,
        )
    if value.get("kind") == "scatter":
        polygon = value.get("polygon")
        if not isinstance(polygon, list):
            raise PlacementRowError("the polygon is not a list")
        seed = value.get("seed")
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise PlacementRowError("the seed is not a whole number")
        return ScatterSpec(
            tuple(
                (_number(p[0], "e"), _number(p[1], "n"))
                for p in polygon
                if isinstance(p, list) and len(p) == 2
            ),
            _number(value.get("density_per_ha"), "density_per_ha"),
            _number(value.get("min_distance_m"), "min_distance_m"),
            seed,
        )
    raise PlacementRowError("the spec is not 'array', 'scatter' or 'rule'")


@dataclass(frozen=True)
class GeneratorRecord:
    guid: str
    ref: str
    ref_kind: str
    name: str
    spec: GeneratorSpec
    parameters: tuple[tuple[str, float | str], ...] = ()
    refs: tuple[tuple[str, str], ...] = ()
    suppressed: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    around: tuple[tuple[str, str], ...] = ()
    """What a rule read beside its tracks when it last ran (T-317), a digest for each reason it may be out of
    date for, sorted; empty for an array or a scatter and in a row written before."""

    @property
    def kind(self) -> str:
        if isinstance(self.spec, RuleSpec):
            return "rule"
        return "array" if isinstance(self.spec, ArraySpec) else "scatter"


def generator_text(record: GeneratorRecord) -> str:
    around = {"around": dict(record.around)} if record.around else {}
    return canonical(
        {
            **around,
            "guid": record.guid,
            "ref": record.ref,
            "ref_kind": record.ref_kind,
            "name": record.name,
            "spec": spec_value(record.spec),
            "parameters": dict(record.parameters),
            "refs": dict(record.refs),
            "suppressed": sorted(set(record.suppressed)),
            "flags": sorted(set(record.flags)),
        }
    )


@lru_cache(maxsize=RECORD_CACHE)
def generator_of(text: str) -> GeneratorRecord:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise PlacementRowError("the generator row is not JSON") from exc
    if not isinstance(value, dict):
        raise PlacementRowError("the generator row is not a record")
    return GeneratorRecord(
        guid=_text(value.get("guid"), "guid"),
        ref=_text(value.get("ref"), "ref"),
        ref_kind=_text(value.get("ref_kind"), "ref_kind"),
        name=_text(value.get("name"), "name"),
        spec=spec_of(value.get("spec")),
        parameters=_parameters(value.get("parameters", {})),
        refs=_refs(value.get("refs", {})),
        suppressed=_texts(value.get("suppressed", []), "suppressed"),
        flags=_texts(value.get("flags", []), "flags"),
        around=_refs(value.get("around", {})),
    )


def record_of(row: DesignRow) -> ObjectRecord | GeneratorRecord:
    """The record an object or a generator row holds; `PlacementRowError` for any other row or bad data."""
    if row.kind == OBJECT_KIND:
        return object_of(row.data)
    if row.kind == GENERATOR_KIND:
        return generator_of(row.data)
    raise PlacementRowError(f"'{row.kind}' is not an object or a generator")


def named_hashes(record: ObjectRecord | GeneratorRecord) -> frozenset[str]:
    """Every definition a record names: the one it places and every one its assembly names."""
    return frozenset({record.ref, *(sha for _name, sha in record.refs)})


def copy_placement_row(row: DesignRow, new_id: str, variant_id: str) -> DesignRow:
    """The copy of an object or a generator in another variant: its track and its generator are the copies the
    same variant copy makes (`design_tables.copy_id`), so the copy follows the copied track."""

    def moved(identity: str) -> str:
        return design_tables.copy_id(variant_id, identity)

    copied = replace(row, id=new_id, variant_id=variant_id)
    if row.kind == OBJECT_KIND:
        record = object_of(row.data)
        placement = record.placement
        if isinstance(placement, LrsAnchor):
            placement = replace(placement, alignment_id=moved(placement.alignment_id))
        generator = None if record.generator is None else moved(record.generator)
        data = object_text(replace(record, placement=placement, generator=generator))
        return replace(copied, data=data, parent=generator)
    record_g = generator_of(row.data)
    spec = record_g.spec
    if isinstance(spec, ArraySpec):
        spec = replace(spec, alignment=moved(spec.alignment))
    elif isinstance(spec, RuleSpec):
        tracks = tuple(replace(track, design=moved(track.design)) for track in spec.tracks)
        road = None if spec.road is None else moved(spec.road)
        offsets = tuple(replace(item, design=moved(item.design)) for item in spec.offsets)
        spec = replace(spec, tracks=tracks, road=road, offsets=offsets)
    return replace(copied, data=generator_text(replace(record_g, spec=spec)))


PLACEMENT_TABLE = DesignTable(
    name="placement",
    kinds=PLACEMENT_KINDS,
    copy_row=copy_placement_row,
    rows_of_variant=design_tables.entity_rows_of_kinds(PLACEMENT_KINDS),
)

if all(table.name != PLACEMENT_TABLE.name for table in design_tables.registered()):
    design_tables.register(PLACEMENT_TABLE)
