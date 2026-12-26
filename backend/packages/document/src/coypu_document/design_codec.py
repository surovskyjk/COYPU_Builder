"""JSON of an `AlignmentDesign` and its derivation report, as an alignment design's `entity` row keeps them
(T-173, folded into T-167's design rows).

An alignment design is a design row (ADR 0014 §5): an `entity` row of kind `alignment_design` with a variant.
Its `data` is `{"derivation": <report or null>, "design": <design>}`, plus `"derived": {"reference", "side",
"rule"}` for a derived parallel track (T-178), plus `"section_regions": [...]` when sections are assigned
to it (T-179, `docs/data-contracts/sections.md`), `"generated": {"junction", "role"}` for a junction's
generated leg and `"continues": {"leg", "end"}` for a design that continues from a leg's end (T-187, ADR 0020
§3), `"line_speed_kmh": <number>` for a design with a line speed (T-190; none is written when it has none),
and `"category": <text>` and `"station_ranges": [[from, to], ...]` for a design with a track category or
station ranges (T-285), and its `provenance` names the imported alignment it was derived from, as
`{"derived_from": "<alignment id>"}`, or is null for a design made in the app.

The text is canonical: keys are sorted, lock names are sorted, and every float is written with `repr`, the
shortest text that reads back to the same float. So a design decoded from its row and encoded again gives the
identical row, byte for byte, and the content hash of the text is stable across processes. Only finite numbers
are written: a design with a non-finite number is not a design the file can hold. The design's part of the
row's `data` is exactly `design_text`, so the content key computed from the row is the key of the design.

The design's id is not written: it is its row's id. So the copy of a design in another variant, which has a
new id and the same lineage (T-167), holds the identical `data`, and compares `same` until one is edited.

The codec is pure: it works on values and never touches a connection (`coypub.py` writes the rows).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    TransitionSpec,
)
from coypu_design.alignment.parallel import (
    CantOverride,
    DerivedTrack,
    ParallelExtent,
    SpacingOverride,
    SpacingRule,
    WideningRow,
)
from coypu_document.message_keys import MESSAGES
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.modes import Mode


class DesignCodecError(ValueError):
    """A design text the file refuses: the message names the field and the rule."""


LEG_ENDS = ("start", "end")
DAYLIGHT_STACK = (
    "stack"  # a section region's daylight runs to the terrain stack unless it names a surface (T-260)
)


@dataclass(frozen=True)
class Generated:
    """A junction's generated leg (T-187, ADR 0020 §3): the junction's id and the leg's key (its role, with
    `_2` for a second leg of the same role)."""

    junction: str
    role: str


@dataclass(frozen=True)
class Continues:
    """A design that continues from an end of a generated leg (T-187): the leg's design id and which end.
    `flag` is the message key of why it could not be re-anchored to the leg's end, or None."""

    leg: str
    end: str
    flag: str | None = None


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DesignCodecError(f"{where} is not a number")
    number = float(value)
    if not math.isfinite(number):
        raise DesignCodecError(f"{where} is not finite")
    return number


def _optional_number(value: Any, where: str) -> float | None:
    return None if value is None else _number(value, where)


def _transition_to(spec: TransitionSpec) -> dict[str, Any]:
    return {"kind": spec.kind, "length": _number(spec.length, "transition length")}


def _ramp_to(ramp: tuple[float | None, str | None]) -> list[Any]:
    length, shape = ramp
    return [None if length is None else _number(length, "ramp length"), shape]


def breaks_to_builtin(breaks: Sequence[ChainageBreak]) -> list[dict[str, float]]:
    """Chainage breaks as JSON-compatible values: a design's, or an imported alignment's (T-309)."""
    return [
        {
            "station": _number(item.station, "chainage break station"),
            "back": _number(item.back, "chainage break back value"),
            "ahead": _number(item.ahead, "chainage break ahead value"),
        }
        for item in breaks
    ]


def breaks_from_builtin(value: Any) -> tuple[ChainageBreak, ...]:
    return tuple(
        ChainageBreak(
            station=_number(brk["station"], "chainage break station"),
            back=_number(brk["back"], "chainage break back value"),
            ahead=_number(brk["ahead"], "chainage break ahead value"),
        )
        for brk in (_mapping(b, "a chainage break") for b in _list(value, "breaks"))
    )


def design_to_builtin(design: AlignmentDesign) -> dict[str, Any]:
    """The design as JSON-compatible values, with its lists in their stored order. Its id is left out: the
    row's id is the design's id."""
    return {
        "name": design.name,
        "mode": design.mode.value,
        "station_start": _number(design.station_start, "station_start"),
        "pis": [
            {
                "e": _number(pi.e, f"PI {k} easting"),
                "n": _number(pi.n, f"PI {k} northing"),
                "radius": _optional_number(pi.radius, f"PI {k} radius"),
                "entry": _transition_to(pi.entry),
                "exit": _transition_to(pi.exit),
                "locks": sorted(pi.locks),
            }
            for k, pi in enumerate(design.pis)
        ],
        "vpis": [
            {
                "station": _number(vpi.station, f"VPI {k} station"),
                "height": _number(vpi.height, f"VPI {k} height"),
                "radius": _optional_number(vpi.radius, f"VPI {k} radius"),
                "kind": vpi.kind,
                **({"derived": True} if vpi.derived else {}),
            }
            for k, vpi in enumerate(design.vpis)
        ],
        "cant": [
            {
                "pi_index": cant.pi_index,
                "cant_mm": _number(cant.cant_mm, "cant"),
                "ramp_in": _ramp_to(cant.ramp_in),
                "ramp_out": _ramp_to(cant.ramp_out),
            }
            for cant in design.cant
        ],
        "chainage_breaks": breaks_to_builtin(design.chainage_breaks),
        "pivot": design.pivot.value,
        "gauge_mm": _number(design.gauge_mm, "gauge"),
        "base_mm": _number(design.base_mm, "base width"),
    }


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def design_text(design: AlignmentDesign) -> str:
    """The canonical text of a design: the `design` member of its row's `data`, as `data_text` writes it."""
    return _canonical(design_to_builtin(design))


def design_key(design: AlignmentDesign) -> str:
    """The content hash of a design: the SHA-256 of its canonical text. Two designs with the same key evaluate
    to the same alignment, so an evaluation is cached under it (ADR 0013 §4), and a run attached to a design
    records it. The id is not part of it; the cache and the run hold the design's id beside the key."""
    return hashlib.sha256(design_text(design).encode("utf-8")).hexdigest()


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DesignCodecError(f"{where} is not an object")
    return value


def _list(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise DesignCodecError(f"{where} is not a list")
    return value


def _transition_from(value: Any, where: str) -> TransitionSpec:
    item = _mapping(value, where)
    try:
        return TransitionSpec(str(item["kind"]), _number(item["length"], f"{where} length"))
    except (KeyError, ValueError) as exc:
        raise DesignCodecError(f"{where} is not a transition: {exc}") from None


def _ramp_from(value: Any, where: str) -> tuple[float | None, str | None]:
    items = _list(value, where)
    if len(items) != 2:
        raise DesignCodecError(f"{where} must hold a length and a shape")
    return _optional_number(items[0], f"{where} length"), items[1]


def _pi_from(value: Any, k: int) -> PI:
    item = _mapping(value, f"PI {k}")
    try:
        return PI(
            e=_number(item["e"], f"PI {k} easting"),
            n=_number(item["n"], f"PI {k} northing"),
            radius=_optional_number(item["radius"], f"PI {k} radius"),
            entry=_transition_from(item["entry"], f"PI {k} entry transition"),
            exit=_transition_from(item["exit"], f"PI {k} exit transition"),
            locks=frozenset(str(lock) for lock in _list(item["locks"], f"PI {k} locks")),
        )
    except KeyError as exc:
        raise DesignCodecError(f"PI {k} lacks {exc}") from None
    except ValueError as exc:
        raise DesignCodecError(f"PI {k}: {exc}") from None


def _vpi_from(value: Any, k: int) -> VPI:
    item = _mapping(value, f"VPI {k}")
    try:
        return VPI(
            station=_number(item["station"], f"VPI {k} station"),
            height=_number(item["height"], f"VPI {k} height"),
            radius=_optional_number(item["radius"], f"VPI {k} radius"),
            kind=str(item["kind"]),
            derived=item.get("derived") is True,
        )
    except KeyError as exc:
        raise DesignCodecError(f"VPI {k} lacks {exc}") from None
    except ValueError as exc:
        raise DesignCodecError(f"VPI {k}: {exc}") from None


def design_from_builtin(value: Any, design_id: str) -> AlignmentDesign:
    """A design from its JSON-compatible values, under the id of its row. Refuses a value the domain would
    refuse."""
    item = _mapping(value, "the design")
    try:
        return AlignmentDesign(
            id=design_id,
            name=str(item["name"]),
            mode=Mode(item["mode"]),
            station_start=_number(item["station_start"], "station_start"),
            pis=tuple(_pi_from(pi, k) for k, pi in enumerate(_list(item["pis"], "the PIs"))),
            vpis=tuple(_vpi_from(vpi, k) for k, vpi in enumerate(_list(item["vpis"], "the VPIs"))),
            cant=tuple(
                CurveCant(
                    pi_index=int(cant["pi_index"]),
                    cant_mm=_number(cant["cant_mm"], "cant"),
                    ramp_in=_ramp_from(cant["ramp_in"], "the entry ramp"),
                    ramp_out=_ramp_from(cant["ramp_out"], "the exit ramp"),
                )
                for cant in (_mapping(c, "a cant") for c in _list(item["cant"], "the cant settings"))
            ),
            chainage_breaks=breaks_from_builtin(item["chainage_breaks"]),
            pivot=RotationPivot(item["pivot"]),
            gauge_mm=_number(item["gauge_mm"], "gauge"),
            base_mm=_number(item["base_mm"], "base width"),
        )
    except KeyError as exc:
        raise DesignCodecError(f"the design lacks {exc}") from None
    except ValueError as exc:
        raise DesignCodecError(f"the design is not valid: {exc}") from None


def _refuse_constant(token: str) -> Any:
    raise DesignCodecError(f"the design text holds {token}, which is not a finite number")


def derived_to_builtin(derived: DerivedTrack) -> dict[str, Any]:
    """A derived track's reference, side and spacing rule (T-178), as JSON-compatible values. Its `extent`
    (T-244) is written only when it is set, so a whole track's record is the same as before."""
    rule = derived.rule
    record: dict[str, Any] = {
        "reference": derived.reference,
        "side": int(derived.side),
        "rule": {
            "d": _number(rule.d, "the spacing"),
            "widening": [
                [_number(row.max_radius_m, "a widening radius"), _number(row.e_m, "a widening")]
                for row in rule.widening
            ],
            "overrides": [
                [
                    _number(item.station_from, "an override's first station"),
                    _number(item.station_to, "an override's last station"),
                    _number(item.d, "an override's spacing"),
                ]
                for item in rule.overrides
            ],
            "cant": [[int(item.pi_index), _number(item.cant_mm, "a cant override")] for item in rule.cant],
        },
    }
    if derived.extent is not None:
        record["extent"] = [
            _number(derived.extent.station_from, "the extent's first station"),
            _number(derived.extent.station_to, "the extent's last station"),
        ]
    return record


def _rows(value: Any, where: str, width: int) -> list[list[Any]]:
    rows = _list(value, where)
    for row in rows:
        if len(_list(row, where)) != width:
            raise DesignCodecError(f"{where} must hold rows of {width} values")
    return rows


def _index(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DesignCodecError(f"{where} is not an integer")
    return value


def derived_from_builtin(value: Any) -> DerivedTrack:
    """A derived track's record from its JSON-compatible values. Refuses a value the domain would refuse."""
    item = _mapping(value, "the derived track")
    if set(item) not in ({"reference", "side", "rule"}, {"reference", "side", "rule", "extent"}):
        raise DesignCodecError(
            "the derived track must hold exactly 'reference', 'side' and 'rule', and 'extent'"
        )
    rule = _mapping(item["rule"], "the spacing rule")
    if set(rule) != {"d", "widening", "overrides", "cant"}:
        raise DesignCodecError("the spacing rule must hold exactly 'd', 'widening', 'overrides' and 'cant'")
    if not isinstance(item["reference"], str):
        raise DesignCodecError("the derived track's reference is not a text")
    extent = None
    if "extent" in item:
        first, last = _rows([item["extent"]], "the extent", 2)[0]
        extent = ParallelExtent(
            _number(first, "the extent's first station"), _number(last, "the extent's last station")
        )
    try:
        return DerivedTrack(
            reference=item["reference"],
            side=_index(item["side"], "the derived track's side"),
            rule=SpacingRule(
                d=_number(rule["d"], "the spacing"),
                widening=tuple(
                    WideningRow(_number(r, "a widening radius"), _number(e, "a widening"))
                    for r, e in _rows(rule["widening"], "the widening", 2)
                ),
                overrides=tuple(
                    SpacingOverride(
                        _number(a, "an override's first station"),
                        _number(b, "an override's last station"),
                        _number(d, "an override's spacing"),
                    )
                    for a, b, d in _rows(rule["overrides"], "the overrides", 3)
                ),
                cant=tuple(
                    CantOverride(_index(k, "a cant override's PI"), _number(mm, "a cant override"))
                    for k, mm in _rows(rule["cant"], "the cant overrides", 2)
                ),
            ),
            extent=extent,
        )
    except ValueError as exc:
        if isinstance(exc, DesignCodecError):
            raise
        raise DesignCodecError(f"the derived track is not valid: {exc}") from None


@dataclass(frozen=True)
class RegionRecord:
    """One section region of a design as its row keeps it (T-179): the stations, the section by the SHA-256
    of its definition text (the `definition` table, ADR 0014), the target bindings (role -> alignment id),
    the parameter overrides (name -> expression text), the transition length and the surface its daylight
    runs to (T-260: `stack`, a terrain source id or a design id). A region on the stack keeps no
    `daylight_surface` member, so its row is the row it was before T-260. `profiles` are the parameters'
    values along the track (T-320): name -> (station, expression text) in station order; a region without any
    keeps no `parameter_profiles` member."""

    station_from: float
    station_to: float
    section: str
    bindings: tuple[tuple[str, str], ...] = ()
    overrides: tuple[tuple[str, str], ...] = ()
    transition_m: float = 0.0
    daylight_surface: str = DAYLIGHT_STACK
    profiles: tuple[tuple[str, tuple[tuple[float, str], ...]], ...] = ()


_REGION_KEYS = {"station_from", "station_to", "section", "bindings", "overrides", "transition_m"}
_DAYLIGHT_KEY = "daylight_surface"
_PROFILES_KEY = "parameter_profiles"


def region_to_builtin(region: RegionRecord) -> dict[str, Any]:
    value: dict[str, Any] = {
        "station_from": _number(region.station_from, "a section region's station_from"),
        "station_to": _number(region.station_to, "a section region's station_to"),
        "section": region.section,
        "bindings": dict(sorted(region.bindings)),
        "overrides": dict(sorted(region.overrides)),
        "transition_m": _number(region.transition_m, "a section region's transition_m"),
    }
    if region.daylight_surface != DAYLIGHT_STACK:
        value[_DAYLIGHT_KEY] = region.daylight_surface
    if region.profiles:
        value[_PROFILES_KEY] = {
            name: [[_number(s, f"a station of '{name}'"), text] for s, text in points]
            for name, points in sorted(region.profiles)
        }
    return value


def _profiles(value: Any, where: str) -> tuple[tuple[str, tuple[tuple[float, str], ...]], ...]:
    found = []
    for name, rows in sorted(_mapping(value, where).items()):
        held = _rows(rows, f"{where} '{name}'", 2)
        _texts({str(k): text for k, (_, text) in enumerate(held)}, f"{where} '{name}'")
        points = [(_number(station, f"a station of {where} '{name}'"), text) for station, text in held]
        found.append((str(name), tuple(points)))
    return tuple(found)


def _texts(value: Any, where: str) -> tuple[tuple[str, str], ...]:
    item = _mapping(value, where)
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in item.items()):
        raise DesignCodecError(f"{where} must map texts to texts")
    return tuple(sorted(item.items()))


def region_from_builtin(value: Any, k: int) -> RegionRecord:
    where = f"section region {k}"
    item = _mapping(value, where)
    surface = item.get(_DAYLIGHT_KEY, DAYLIGHT_STACK)
    named = (
        isinstance(surface, str)
        and bool(surface)
        and (surface != DAYLIGHT_STACK or _DAYLIGHT_KEY not in item)
    )
    profiles = item.get(_PROFILES_KEY)
    held = _PROFILES_KEY not in item or (isinstance(profiles, dict) and profiles and all(profiles.values()))
    if set(item) - {_DAYLIGHT_KEY, _PROFILES_KEY} != _REGION_KEYS or not named or not held:
        raise DesignCodecError(
            f"{where} must hold exactly {', '.join(sorted(_REGION_KEYS))}, and may hold a "
            f"{_DAYLIGHT_KEY} that names a surface other than the stack, and {_PROFILES_KEY} with "
            "a parameter and its points"
        )
    section = item["section"]
    if not (
        isinstance(section, str) and len(section) == 64 and all(c in "0123456789abcdef" for c in section)
    ):
        raise DesignCodecError(f"{where} must name its section by a SHA-256 in lower-case hex")
    return RegionRecord(
        station_from=_number(item["station_from"], f"{where}'s station_from"),
        station_to=_number(item["station_to"], f"{where}'s station_to"),
        section=section,
        bindings=_texts(item["bindings"], f"{where}'s bindings"),
        overrides=_texts(item["overrides"], f"{where}'s overrides"),
        transition_m=_number(item["transition_m"], f"{where}'s transition_m"),
        daylight_surface=surface,
        profiles=_profiles(item.get(_PROFILES_KEY, {}), f"{where}'s values along the track"),
    )


def data_text(
    design: AlignmentDesign,
    derivation: Mapping[str, Any] | None,
    derived: DerivedTrack | None = None,
    regions: Sequence[RegionRecord] = (),
    *,
    generated: Generated | None = None,
    continues: Continues | None = None,
    line_speed_kmh: float | None = None,
    category: str | None = None,
    station_ranges: Sequence[tuple[float, float]] = (),
) -> str:
    """The `data` of an alignment design's row: the design and its derivation report, canonical. A derived
    track (T-178) also holds its `derived` record, and a design with sections its `section_regions` (T-179);
    a design without either holds no such member, so its row is the row it was before T-179. A junction's
    generated leg holds `generated`, a design that continues from a leg holds `continues` (T-187), and a
    design with a line speed holds its `line_speed_kmh` (T-190). A track category and station ranges are
    held the same way (T-285)."""
    report = None if derivation is None else dict(derivation)
    value: dict[str, Any] = {"derivation": report, "design": design_to_builtin(design)}
    if derived is not None:
        value["derived"] = derived_to_builtin(derived)
    if regions:
        value["section_regions"] = [region_to_builtin(region) for region in regions]
    if generated is not None:
        value["generated"] = {"junction": generated.junction, "role": generated.role}
    if continues is not None:
        held: dict[str, Any] = {"leg": continues.leg, "end": continues.end}
        if continues.flag is not None:
            held["flag"] = continues.flag
        value["continues"] = held
    if line_speed_kmh is not None:
        value["line_speed_kmh"] = _number(line_speed_kmh, "the line speed")
    if category is not None:
        value["category"] = category
    if station_ranges:
        value["station_ranges"] = [
            [_number(a, "a station range's start"), _number(b, "a station range's end")]
            for a, b in station_ranges
        ]
    return _canonical(value)


REQUIRED_MEMBERS = frozenset({"derivation", "design"})
OPTIONAL_MEMBERS = frozenset(
    {
        "derived",
        "section_regions",
        "generated",
        "continues",
        "line_speed_kmh",
        "category",
        "station_ranges",
    }
)


def _row_value(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text, parse_constant=_refuse_constant)
    except json.JSONDecodeError as exc:
        raise DesignCodecError(f"the design row is not JSON: {exc}") from None
    item = _mapping(value, "the design row")
    if not REQUIRED_MEMBERS <= set(item) <= REQUIRED_MEMBERS | OPTIONAL_MEMBERS:
        raise DesignCodecError(
            "the design row must hold exactly 'design' and 'derivation', and may hold 'derived', "
            "'section_regions', 'generated', 'continues', 'line_speed_kmh', 'category' and 'station_ranges'"
        )
    if "section_regions" in item and not _list(item["section_regions"], "the section regions"):
        raise DesignCodecError("the design row holds 'section_regions' only when it has a region")
    return item


def _generated_from(value: Any) -> Generated:
    item = _mapping(value, "the generated leg")
    if set(item) != {"junction", "role"} or not all(isinstance(item[k], str) for k in item):
        raise DesignCodecError("a generated leg must hold exactly the texts 'junction' and 'role'")
    return Generated(item["junction"], item["role"])


def _continues_from(value: Any) -> Continues:
    item = _mapping(value, "the continuation")
    if not {"leg", "end"} <= set(item) <= {"leg", "end", "flag"}:
        raise DesignCodecError("a continuation must hold 'leg' and 'end', and may hold 'flag'")
    flag = item.get("flag")
    if not isinstance(item["leg"], str) or item["end"] not in LEG_ENDS or not isinstance(flag, str | None):
        raise DesignCodecError("a continuation names a leg by its id and its 'start' or 'end'")
    return Continues(item["leg"], item["end"], flag)


def generated_from_text(text: str) -> Generated | None:
    """The junction a generated leg belongs to, or None for a design that is not a leg (T-187)."""
    item = _row_value(text)
    return _generated_from(item["generated"]) if "generated" in item else None


def continues_from_text(text: str) -> Continues | None:
    """The leg end a design continues from, or None (T-187)."""
    item = _row_value(text)
    return _continues_from(item["continues"]) if "continues" in item else None


def remap_ids(text: str, moved: Callable[[str], str], copied: Collection[str] = frozenset()) -> str:
    """The row's `data` with the junction its leg belongs to and the leg it continues from renamed by `moved`
    (a variant copy names the copies, T-167), and each section region's bound alignment renamed too when it
    is one of the `copied` rows (T-179; an imported alignment is not copied, so it keeps its id). A text that
    names none of them is returned as it is. A derived track names its reference by lineage, which a copy
    keeps."""
    if '"generated"' not in text and '"continues"' not in text and '"section_regions"' not in text:
        return text
    item = _row_value(text)
    if "generated" in item:
        item["generated"] = {**item["generated"], "junction": moved(item["generated"]["junction"])}
    if "continues" in item:
        item["continues"] = {**item["continues"], "leg": moved(item["continues"]["leg"])}
    if "section_regions" in item:
        item["section_regions"] = [
            _rebound(region_from_builtin(value, k), moved, copied)
            for k, value in enumerate(item["section_regions"])
        ]
    remapped = _canonical(item)
    return text if remapped == text else remapped


def _rebound(region: RegionRecord, moved: Callable[[str], str], copied: Collection[str]) -> dict[str, Any]:
    bindings = tuple((role, moved(a) if a in copied else a) for role, a in region.bindings)
    return region_to_builtin(replace(region, bindings=bindings))


def data_from_text(text: str, design_id: str) -> tuple[AlignmentDesign, dict[str, Any] | None]:
    """The design of the row `design_id` and its derivation report, from the row's `data`. Refuses a text that
    `data_text` would not write."""
    item = _row_value(text)
    report = item["derivation"]
    derivation = None if report is None else _mapping(report, "the derivation")
    return design_from_builtin(item["design"], design_id), derivation


def regions_from_text(text: str) -> tuple[RegionRecord, ...]:
    """The section regions of a row's `data` (T-179), in their order; empty for a design without sections."""
    item = _row_value(text)
    values = _list(item.get("section_regions", []), "the section regions")
    return tuple(region_from_builtin(value, k) for k, value in enumerate(values))


def derived_from_text(text: str) -> DerivedTrack | None:
    """The derived track's record of a row's `data`, or None for a design that is not derived (T-178)."""
    item = _row_value(text)
    return derived_from_builtin(item["derived"]) if "derived" in item else None


def line_speed_from_text(text: str) -> float | None:
    """The line speed in km/h of a row's `data`, or None for a design without one (T-190)."""
    item = _row_value(text)
    if "line_speed_kmh" not in item:
        return None
    return _number(item["line_speed_kmh"], "the line speed")


def category_from_text(text: str) -> str | None:
    """The track category of a row's `data`, or None for a design without one (T-285)."""
    value = _row_value(text).get("category")
    if value is not None and not (isinstance(value, str) and value):
        raise DesignCodecError(MESSAGES["design.category_shape"])
    return value


def station_ranges_from_text(text: str) -> tuple[tuple[float, float], ...]:
    """The station ranges of a row's `data`, in station order; none for a design without any (T-285)."""
    found: list[tuple[float, float]] = []
    for value in _list(_row_value(text).get("station_ranges", []), "the station ranges"):
        pair = _list(value, "a station range")
        if len(pair) != 2:
            raise DesignCodecError(MESSAGES["design.station_range_shape"])
        a, b = (_number(item, "a station range's end") for item in pair)
        if a >= b or (found and a < found[-1][1]):
            raise DesignCodecError(MESSAGES["design.station_ranges_order"])
        found.append((a, b))
    return tuple(found)


def provenance_text(source_alignment_id: str | None) -> str | None:
    """The `provenance` of an alignment design's row: the imported alignment it was derived from, or null for
    a design made in the app (ADR 0014 §5)."""
    if source_alignment_id is None:
        return None
    return _canonical({"derived_from": source_alignment_id})


def source_from_provenance(text: str | None) -> str | None:
    """The imported alignment an alignment design's `provenance` names, or None. Refuses any other form."""
    if text is None:
        return None
    try:
        value = json.loads(text, parse_constant=_refuse_constant)
    except json.JSONDecodeError as exc:
        raise DesignCodecError(f"the design's provenance is not JSON: {exc}") from None
    item = _mapping(value, "the design's provenance")
    source = item.get("derived_from")
    if set(item) != {"derived_from"} or not isinstance(source, str):
        raise DesignCodecError("the design's provenance must name the alignment it was derived from")
    return source
