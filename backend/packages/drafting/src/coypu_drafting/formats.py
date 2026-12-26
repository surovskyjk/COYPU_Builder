"""Label templates and number formats of a drawing style (ADR 0023 §6; contract A6 and A7).

A label template is text with `{name}` or `{name:spec}` fields. `{{` and `}}` are literal braces. There is
no attribute access and no indexing. Each key's allowed fields are declared in `LABEL_FIELDS`, with the
kind that formats them: every view task adds its keys there. A chainage field takes no spec:
`number_formats.chainage` formats it.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from coypu_drafting.message_keys import MESSAGES
from coypu_kernel.messages import keyed

FIELD_KINDS: Final = ("text", "length", "height", "area", "grade", "radius", "angle", "chainage", "integer")
SPEC: Final = re.compile(r"[+]?[0-9]*(\.[0-9]+)?[fd]?")
FIELD_NAME: Final = re.compile(r"[a-z][a-z0-9_]*")
CHAINAGE_UNITS: Final = ("km", "m")
STATUSES: Final = ("existing", "new", "modified", "to_be_removed")
DATE_FIELDS: Final = ("Y", "y", "m", "d")
DATE_FLAGS: Final = ("-", "_", "0", "^", "#")
ISO_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

_SYMBOLS: Final = (
    "north_arrow",
    "mast",
    "signal",
    "turnout",
    "km_post",
    # the schematic (T-218 B)
    "schematic.turnout",
    "schematic.crossing",
    "schematic.buffer_stop",
    # the wiring scheme (T-282)
    "wiring.signal",
    "wiring.lamp",
    "wiring.mast",
    "wiring.lubricator",
    "wiring.heating",
    "wiring.chamber",
    "wiring.object",
    "wiring.open",
)
CABLE_SYSTEMS: Final[Mapping[str, str]] = {
    "power_mv": "Medium-voltage power",
    "power_lv": "Low-voltage power",
    "traction_feeder": "Traction feeder",
    "return": "Return current",
    "lighting": "Lighting",
    "heating": "Switch heating",
    "earthing": "Earthing",
    "signalling": "Signalling",
    "telecom": "Telecommunication",
}
"""The cable systems (T-282, `coypu_design.cables.cable.SYSTEMS`) and their English names, which a style gives
under `cable.system.<system>`."""
KEY_POINT_KINDS: Final = ("ts", "sc", "cs", "st", "tc", "ct", "cc", "ss", "tt")
"""The kinds of an element boundary (T-216 B): t a straight, s a transition (spiral), c a curve. `ts` is a
straight into a transition, `sc` a transition into an arc, and so on; `tt` is two straights meeting."""
BAND_ROWS: Final = ("stations", "horizontal", "cant", "gradient", "ground", "design", "difference")
"""The band rows of a profile (T-217), in their default order from the top."""
STRUCTURE_KINDS: Final = ("bridge", "tunnel")
"""The structures a profile draws (T-217); `structure.<kind>` names each in `label.structure`."""

PROFILE_LABEL_FIELDS: Final[Mapping[str, Mapping[str, str]]] = {
    "label.vpi": {
        "station": "chainage",
        "height": "height",
        "radius": "radius",
        "tangent": "length",
        "ordinate": "length",
    },
    "label.vpi_plain": {"station": "chainage", "height": "height"},
    "label.grade": {"grade": "grade", "length": "length"},
    "label.structure": {"kind": "text", "name": "text", "from": "chainage", "to": "chainage"},
    "label.continued_to": {"sheet": "text"},
    "label.continued_from": {"sheet": "text"},
    "label.height": {"height": "height"},
    **{f"band.{row}.title": {} for row in BAND_ROWS},
    "band.station": {"station": "chainage"},
    "band.height": {"height": "height"},
    "band.difference": {"difference": "height"},
    "band.radius": {"radius": "radius"},
    "band.clothoid": {"a": "radius"},
    "band.cant": {"cant": "integer"},
    "band.grade": {"grade": "grade"},
    "band.grade_length": {"length": "length"},
    "band.curve": {"radius": "radius"},
    **{f"structure.{kind}": {} for kind in STRUCTURE_KINDS},
}
"""The label keys of the profile view (T-217)."""

PROFILE_DEFAULT_LABELS: Final[Mapping[str, str]] = {
    "legend.title": "Legend",
    "label.datum": "Datum {datum}",
    "label.vpi": "{station}  H = {height}  R = {radius:.0f}  T = {tangent}  f = {ordinate:.3f}",
    "label.vpi_plain": "{station}  H = {height}",
    "label.grade": "{grade:+} ‰  L = {length}",
    "label.structure": "{kind} {name} {from} – {to}",
    "label.continued_to": "Continued on sheet {sheet}",
    "label.continued_from": "Continued from sheet {sheet}",
    "label.height": "{height}",
    "band.stations.title": "Stations",
    "band.horizontal.title": "Horizontal alignment",
    "band.cant.title": "Cant [mm]",
    "band.gradient.title": "Gradient",
    "band.ground.title": "Ground height",
    "band.design.title": "Design height",
    "band.difference.title": "Difference",
    "band.station": "{station}",
    "band.height": "{height}",
    "band.difference": "{difference:+}",
    "band.radius": "R = {radius}",
    "band.clothoid": "A = {a:.0f}",
    "band.cant": "{cant}",
    "band.grade": "{grade:+} ‰",
    "band.grade_length": "L = {length}",
    "band.curve": "R = {radius}",
    "structure.bridge": "Bridge",
    "structure.tunnel": "Tunnel",
}
"""The English text of the profile's label keys (T-217), used where a style does not give the key."""

TABLE_DEFAULT_LABELS: Final[Mapping[str, str]] = {
    "table.title.alignment_elements": "Alignment elements",
    "table.title.key_points": "Key points",
    "table.title.profile_points": "Profile points",
    "table.title.junctions": "Junctions",
    "table.title.structures": "Structures",
    "table.title.objects": "Objects",
    "table.title.quantities": "Quantities",
    "table.title.cadastre_parcels": "Land parcels crossed",
    "table.title.project_data": "Project data",
    "table.title.sheets": "List of sheets",
    "table.number": "No.",
    "table.element": "Element",
    "table.point": "Point",
    "table.station": "Station",
    "table.station_from": "From station",
    "table.station_to": "To station",
    "table.length": "Length [m]",
    "table.radius": "Radius [m]",
    "table.hand": "Hand",
    "table.cant": "Cant [mm]",
    "table.parameter": "A [m]",
    "table.easting": "Easting [m]",
    "table.northing": "Northing [m]",
    "table.height": "Height [m]",
    "table.grade": "Grade after [‰]",
    "table.tangent": "Tangent [m]",
    "table.ordinate": "Ordinate [m]",
    "table.name": "Name",
    "table.type": "Type",
    "table.track": "Track",
    "table.angle": "Angle [°]",
    "table.offset": "Offset [m]",
    "table.wbs": "Code",
    "table.item": "Item",
    "table.quantity": "Quantity",
    "table.unit": "Unit",
    "table.zone": "Cadastral area",
    "table.parcel": "Parcel",
    "table.area": "Area [m²]",
    "table.value": "Value",
    "table.code": "Sheet",
    "table.title": "Title",
    "table.scale": "Scale",
    "table.paper": "Paper",
    "table.revision": "Rev.",
    "table.date": "Date",
    "table.left_out": "… {count} more rows",
    "element.line": "Straight",
    "element.arc": "Arc",
    "element.clothoid": "Clothoid",
    "element.cubic_parabola": "Cubic parabola",
    "element.bloss": "Bloss curve",
    "key_point.start": "Start",
    "key_point.end": "End",
    "hand.left": "Left",
    "hand.right": "Right",
    "hand.straight": "Straight",
    "type.turnout": "Turnout",
    "type.symmetrical_turnout": "Symmetrical turnout",
    "type.crossover": "Crossover",
    "type.scissors": "Scissors crossover",
    "type.diamond": "Diamond crossing",
    "type.single_slip": "Single slip",
    "type.double_slip": "Double slip",
    "type.bridge": "Bridge",
    "type.tunnel": "Tunnel",
    "type.culvert": "Culvert",
    "type.wall": "Wall",
    "type.model": "Imported model",
    "quantity.corridor_not_built": "Not measured: corridor not built",
    "quantity.corridor_stale": "Not measured: corridor out of date",
    "quantity.no_terrain": "Not measured: terrain not available",
    "quantity.rule_original_ground": "Fill: from the original ground",
    "quantity.rule_stripped_ground": "Fill: from the stripped ground",
    "quantity.rule_included": "Ballast bed: with its sleepers",
    "quantity.rule_deducted": "Ballast bed: without its sleepers",
}
"""The English text of the table's label keys (T-284): its headings by source, its column heads, and the
words its coded values are written with."""
MARK_DEFAULT_LABELS: Final[Mapping[str, str]] = {"mark.callout": "{label} / {sheet}"}
"""How a callout names a detail on another sheet (T-284): "1 / 12"."""
TABLE_LABEL_FIELDS: Final[Mapping[str, Mapping[str, str]]] = {
    key: {"count": "integer"} if key == "table.left_out" else {} for key in TABLE_DEFAULT_LABELS
}

LABEL_FIELDS: Final[Mapping[str, Mapping[str, str]]] = {
    "label.scale_mixed": {},
    "label.datum": {"datum": "height"},
    "label.match_line": {"sheet": "text", "station": "chainage"},
    "label.detail": {"name": "text"},
    "label.radius": {"radius": "radius"},
    "label.chainage": {"station": "chainage"},
    "label.length": {"length": "length"},
    "label.chainage_break": {"back": "chainage", "ahead": "chainage"},
    "label.arc": {"radius": "radius", "length": "length"},
    "label.transition": {"a": "radius", "length": "length"},
    "label.key_point": {"kind": "text", "station": "chainage"},
    "label.scale": {"n": "integer"},
    "label.scale_value": {"value": "text"},
    "label.scale_unit": {"value": "text"},
    "label.dimension_radius": {"value": "text"},
    "label.dimension_angle": {"value": "text"},
    **{f"key_point.{kind}": {} for kind in KEY_POINT_KINDS},
    "revision.rev": {},
    "revision.date": {},
    "revision.description": {},
    "revision.by": {},
    **{f"legend.status.{status}": {} for status in STATUSES},
    **{f"legend.symbol.{name}": {} for name in _SYMBOLS},
    "legend.title": {},  # T-258: the legend's heading
    # the cross-section view (T-218 A)
    "label.xsec_title": {"station": "chainage", "section": "text", "region": "integer"},
    "label.xsec_structure": {"kind": "text", "name": "text"},
    "label.xsec_no_ground": {},
    "label.xsec_areas": {"cut": "area", "fill": "area"},
    "label.xsec_layer_area": {"code": "text", "area": "area"},
    "band.offset.title": {},
    "band.height.title": {},
    # the detail view, its callouts and the schematic (T-218 B)
    "label.detail_title": {"label": "text", "scale": "integer"},
    "label.callout": {"label": "text"},
    "label.callout_sheet": {"label": "text", "sheet": "text"},
    "label.schematic_junction": {"name": "text", "station": "chainage"},
    "label.schematic_platform": {"name": "text", "from": "chainage", "to": "chainage"},
    # the cables in plan and the wiring scheme (T-282)
    "label.cable_route": {"name": "text", "system": "text", "count": "integer"},
    "label.cable_route_empty": {"name": "text"},
    "label.wiring_feed": {"cable": "text", "cores": "integer", "length": "length"},
    "label.wiring_node": {"name": "text", "station": "chainage"},
    **{f"cable.system.{system}": {} for system in CABLE_SYSTEMS},
    # T-217: the profile view and its bands.
    **PROFILE_LABEL_FIELDS,
    # T-284: the tables, the sheet list's heading and the marks.
    **TABLE_LABEL_FIELDS,
    "mark.callout": {"label": "text", "sheet": "text"},
}

DEFAULT_LABELS: Final[Mapping[str, str]] = {
    "legend.title": "Legend",
    "label.match_line": "Match line {station}, sheet {sheet}",
    "label.chainage": "{station}",
    "label.length": "L = {length}",
    "label.chainage_break": "{back} = {ahead}",
    "label.arc": "R = {radius:.0f}, L = {length}",
    "label.transition": "A = {a:.0f}, L = {length}",
    "label.key_point": "{kind} {station}",
    "label.scale": "1:{n}",
    "label.scale_value": "{value}",
    "label.scale_unit": "{value} m",
    "label.dimension_radius": "R {value}",
    "label.dimension_angle": "{value}°",
    **{f"key_point.{kind}": kind.upper() for kind in KEY_POINT_KINDS},
    # the cross-section view (T-218 A); its datum label is the profile's
    "label.xsec_title": "{station} ({section})",
    "label.xsec_structure": "{kind} {name}: no earthworks",
    "label.xsec_no_ground": "No ground",
    "label.xsec_areas": "Cut {cut} m², fill {fill} m²",
    "label.xsec_layer_area": "{code} {area} m²",
    "band.offset.title": "Offset",
    "band.height.title": "Height",
    # the detail view, its callouts and the schematic (T-218 B)
    "label.detail_title": "Detail {label}  1:{scale}",
    "label.callout": "{label}",
    "label.callout_sheet": "{label}, sheet {sheet}",
    "label.schematic_junction": "{name}  {station}",
    "label.schematic_platform": "{name}  {from} – {to}",
    # the cables in plan and the wiring scheme (T-282)
    "label.cable_route": "{name}: {system}, {count}×",
    "label.cable_route_empty": "{name}",
    "label.wiring_feed": "{cable}, {cores}×, {length} m",
    "label.wiring_node": "{name}  {station}",
    **{f"cable.system.{system}": name for system, name in CABLE_SYSTEMS.items()},
    **PROFILE_DEFAULT_LABELS,
    **TABLE_DEFAULT_LABELS,
    **MARK_DEFAULT_LABELS,
}
"""The English text of the annotation's label keys (T-216 B), used where a style does not give the key: a
style written before Part B still composes, in English for those labels."""


@dataclass(frozen=True)
class ChainageFormat:
    """A chainage: its unit (`km` or `m`), its decimals and its prefix ("km " gives "km 13.000")."""

    unit: str
    decimals: int
    prefix: str


@dataclass(frozen=True)
class NumberFormats:
    """The decimal sign, the chainage format, each quantity's decimals, and the date format (`%Y`, `%y`, `%m`,
    `%d` and `%%` only; see `date_parts`)."""

    decimal_sign: str
    chainage: ChainageFormat
    length_decimals: int
    height_decimals: int
    area_decimals: int
    grade_decimals: int
    radius_decimals: int
    angle_decimals: int
    date_format: str

    def decimals_for(self, kind: str) -> int:
        return {
            "length": self.length_decimals,
            "height": self.height_decimals,
            "area": self.area_decimals,
            "grade": self.grade_decimals,
            "radius": self.radius_decimals,
            "angle": self.angle_decimals,
        }.get(kind, 0)


@dataclass(frozen=True)
class LabelField:
    name: str
    spec: str


type LabelToken = str | LabelField


def format_chainage(metres: float, formats: NumberFormats) -> str:
    """A chainage in metres, shown in the style's unit: "km 13.000" for 13 000 m in the English style."""
    chainage = formats.chainage
    value = metres / 1000.0 if chainage.unit == "km" else metres
    text = f"{value:.{chainage.decimals}f}".replace(".", formats.decimal_sign)
    return f"{chainage.prefix}{text}"


OPEN_LABEL_PREFIXES: Final = ("legend.layer.", "legend.hatch.", "legend.symbol.", "field.", "area.")
"""Label keys named after a style's own layers, hatches and symbols, a template's fields (T-258) or the area
codes of a section (T-315): a key under one of these prefixes is a plain text with no field."""


def label_fields(key: str) -> Mapping[str, str] | None:
    """The fields label `key` may use; None for a key that is not a label of the drawing language."""
    found = LABEL_FIELDS.get(key)
    if found is None and any(
        key.startswith(prefix) and len(key) > len(prefix) for prefix in OPEN_LABEL_PREFIXES
    ):
        return {}
    return found


def parse_label(key: str, text: str) -> tuple[LabelToken, ...]:
    """The tokens of a label template. Refusals are `MessageError`s with the keys of `drawing_style.*`."""
    allowed = label_fields(key)
    if allowed is None:
        raise keyed(MESSAGES, "drawing_style.label_key", label=key)
    tokens: list[LabelToken] = []
    literal: list[str] = []
    position = 0
    while position < len(text):
        char = text[position]
        following = text[position + 1 : position + 2]
        if char == "{" and following == "{":
            literal.append("{")
            position += 2
        elif char == "}" and following == "}":
            literal.append("}")
            position += 2
        elif char == "{":
            end = text.find("}", position + 1)
            body = text[position + 1 : end] if end >= 0 else text[position + 1 :]
            if end < 0 or "{" in body:
                raise keyed(MESSAGES, "drawing_style.label_field", label=key, field=body)
            name, _, spec = body.partition(":")
            if FIELD_NAME.fullmatch(name) is None or name not in allowed:
                raise keyed(MESSAGES, "drawing_style.label_field", label=key, field=name)
            if SPEC.fullmatch(spec) is None or (allowed[name] == "chainage" and spec):
                raise keyed(MESSAGES, "drawing_style.label_field", label=key, field=name)
            if literal:
                tokens.append("".join(literal))
                literal = []
            tokens.append(LabelField(name, spec))
            position = end + 1
        elif char == "}":
            raise keyed(MESSAGES, "drawing_style.label_field", label=key, field="}")
        else:
            literal.append(char)
            position += 1
    if literal:
        tokens.append("".join(literal))
    return tuple(tokens)


_RADIUS_HIDDEN_M: Final = 0.0005
"""A radius or a clothoid's parameter is never rounded on a sheet by more than this: past it, the text has
three decimals whatever the style asks for (T-309)."""


def _number(value: object, kind: str, spec: str, formats: NumberFormats) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise keyed(MESSAGES, "drafting.field_number", kind=kind, value=value)
    if kind == "chainage":
        return format_chainage(float(value), formats)
    sign = "+" if spec.startswith("+") else ""
    body = spec[len(sign) :]
    if body.endswith("d"):
        text = format(int(round(float(value))), f"{sign}d")
    else:
        digits = body.split(".", 1)[1].rstrip("f") if "." in body else ""
        decimals = int(digits) if digits else formats.decimals_for(kind)
        text = format(float(value), f"{sign}.{decimals}f")
        if kind == "radius" and abs(float(value) - round(float(value), decimals)) > _RADIUS_HIDDEN_M:
            text = format(float(value), f"{sign}.3f").rstrip("0")
    return text.replace(".", formats.decimal_sign)


def render_label(
    key: str, template: tuple[LabelToken, ...], values: Mapping[str, object], formats: NumberFormats
) -> str:
    """The text of a parsed label, with its fields formatted: numbers by their kind, texts as they are."""
    kinds = label_fields(key) or {}
    parts: list[str] = []
    for token in template:
        if isinstance(token, str):
            parts.append(token)
            continue
        kind = kinds[token.name]
        value = values[token.name]
        if kind == "text":
            parts.append(str(value))
        else:
            parts.append(_number(value, kind, token.spec, formats))
    return "".join(parts)


def style_label(
    labels: Mapping[str, tuple[LabelToken, ...]],
    key: str,
    values: Mapping[str, object],
    formats: NumberFormats,
) -> str:
    """The text of label `key` in a style's labels, with its fields formatted; the key's English default
    (`DEFAULT_LABELS`) where the style lacks it."""
    template = labels.get(key)
    if template is None:
        template = parse_label(key, DEFAULT_LABELS[key])
    return render_label(key, template, values, formats)


def project_name(name: str, language: str) -> str:
    """The project's name as a drawing shows it: that of a project never saved is the app's word (T-315)."""
    return "Bez názvu" if name == "Untitled" and language == "cs" else name


def style_word(
    labels: Mapping[str, tuple[LabelToken, ...]], key: str, fallback: str, formats: NumberFormats
) -> str:
    """The word a style gives for `key`, a label without fields; `fallback`, the code itself, without one."""
    return style_label(labels, key, {}, formats) if key in labels else fallback


def format_number(value: float, decimals: int, formats: NumberFormats) -> str:
    """A number with `decimals` decimals and the style's decimal sign."""
    return f"{value:.{decimals}f}".replace(".", formats.decimal_sign)


def format_trimmed(value: float, formats: NumberFormats) -> str:
    """A number without trailing zeros (25, 2.5, 0.25), with the style's decimal sign."""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text.replace(".", formats.decimal_sign)


def _directive_at(text: str, position: int) -> str:
    """The directive at `position` (a percent sign): the sign, an optional flag and one letter."""
    end = position + 2
    flag = text[position + 1 : end]
    if flag and flag in DATE_FLAGS and text[end : end + 1]:
        end += 1
    return text[position:end]


def date_parts(date_format: str) -> tuple[tuple[str, str], ...]:
    """The parts of a date format: `("text", literal)` or `("field", Y|y|m|d)`. `%%` is a percent sign.
    Any other directive is refused with `drawing_style.date_format`, naming it, so the text does not depend on
    the machine's locale."""
    parts: list[tuple[str, str]] = []
    position = 0
    while position < len(date_format):
        char = date_format[position]
        if char != "%":
            _append_text(parts, char)
            position += 1
        elif date_format[position + 1 : position + 2] in DATE_FIELDS:
            parts.append(("field", date_format[position + 1]))
            position += 2
        elif date_format[position + 1 : position + 2] == "%":
            _append_text(parts, "%")
            position += 2
        else:
            raise keyed(MESSAGES, "drawing_style.date_format", directive=_directive_at(date_format, position))
    return tuple(parts)


def _append_text(parts: list[tuple[str, str]], text: str) -> None:
    if parts and parts[-1][0] == "text":
        parts[-1] = ("text", parts[-1][1] + text)
    else:
        parts.append(("text", text))


def format_date(iso: str, date_format: str) -> str:
    """An ISO date (YYYY-MM-DD) in the style's date format. Other text stays as it is."""
    if ISO_DATE.fullmatch(iso) is None:
        return iso
    try:
        value = datetime.date.fromisoformat(iso)
    except ValueError:
        return iso
    fields = {
        "Y": f"{value.year:04d}",
        "y": f"{value.year % 100:02d}",
        "m": f"{value.month:02d}",
        "d": f"{value.day:02d}",
    }
    return "".join(text if kind == "text" else fields[text] for kind, text in date_parts(date_format))
