"""The text model of an assembly (T-194, ADR 0022 §3): its canonical form, its structured edits, and what the
assembly editor reads of it.

The editor holds no geometry. It edits the assembly's text, and the text is the single source of truth: a
file built in the editor and a file written by hand are the same file.

- `parse` reads a text for the editor: the assembly, its parts as the tree shows them, and its own
  parameters. An assembly with no parts yet (`parts: []`, a new one) is read, with nothing to flatten.
- `format_text` gives the canonical text: the keys in the schema's order, each number in its shortest
  round-trip form, block style, two-space indents, LF, and every comment kept.
- `edit_text` applies one structured edit (`AddPart`, `RemovePart`, `SetRotation`, `SetParameter`, `Rename`)
  and returns the new text. Every line the edit does not change keeps its bytes, comments and key order
  included; the lines it adds follow the schema's order, so an edit of a canonical text is canonical.

Every refusal is a `PlacementError` with its key; `refusal_position` gives the line and column it names.
Flattening, which needs the definitions the parts name, is the caller's (`assembly.flatten_full`).
"""

from __future__ import annotations

import copy
import json
import math
import re
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from coypu_design.placement import errors
from coypu_design.placement.assembly import ASSEMBLY_SCHEMA_1, KIND, Assembly, assembly_of
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import KIND as ITEM_KIND
from coypu_design.placement.item import NAME_PATTERN, at, load_definition
from coypu_params import dump, load
from coypu_params.edit import (
    DEFAULT_LAYOUT,
    block_layout,
    block_style,
    canonical_numbers,
    finite_number,
    insert_key,
    is_flow,
    keep_untouched,
    mapping,
    remove_item,
    reorder,
    sequence,
)
from coypu_params.loader import Definition, locate

ROOT_ORDER: Final = tuple(ASSEMBLY_SCHEMA_1["properties"])
PART_ORDER: Final = tuple(ASSEMBLY_SCHEMA_1["properties"]["parts"]["items"]["properties"])
ATTACH_ORDER: Final = ("to", "point", "rotation")
ROOT: Final = ""
"""The name `SetParameter` uses for the assembly itself, whose parameters its parts pass down."""
SOURCE: Final = "assembly"

_NAME: Final = re.compile(NAME_PATTERN)
_INT: Final = re.compile(r"[-+]?[0-9]+")
_FLOAT: Final = re.compile(r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?")


# --- the edits ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AddPart:
    """Add a part at the end: `ref` names an item or an assembly (`ref_kind`), attached by its `own_point` to
    `parent_point` of the earlier part `parent`. The first part is the root: its `parent` is empty. Without a
    `name`, the part takes `default_name` (or `ref`), made unique with `_2`, `_3`, …"""

    ref: str
    ref_kind: str
    parent: str
    parent_point: str
    own_point: str
    name: str | None = None
    default_name: str = ""


@dataclass(frozen=True)
class RemovePart:
    """Remove a part that no other part attaches to."""

    name: str


@dataclass(frozen=True)
class SetRotation:
    """Turn a part about its attach axis, the z axis of its attach frame, to `about_deg` degrees (0 removes
    the turn). The value is kept in (-180, 180]."""

    name: str
    about_deg: float


@dataclass(frozen=True)
class SetParameter:
    """Set the parameter `key` that the part `name` passes down (an expression of the assembly's parameters,
    or a number), or with `name` empty the assembly's own parameter (a value with its unit, such as `8 m`).
    An empty or None `value` removes it, so the part takes its default."""

    name: str
    key: str
    value: str | float | None


@dataclass(frozen=True)
class Rename:
    """Rename a part; every attach that names one of its points follows."""

    name: str
    to: str


Edit = AddPart | RemovePart | SetRotation | SetParameter | Rename


# --- reading ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PartView:
    """A part as the editor's tree shows it: its name, what it is, where it attaches, its turn about its
    attach axis [deg], each parameter it passes as its text, and its line in the text."""

    name: str
    ref_kind: str
    ref: str
    parent: str = ""
    parent_point: str = ""
    own_point: str = ""
    rotation_deg: float = 0.0
    parameters: tuple[tuple[str, str], ...] = ()
    line: int = 0


@dataclass(frozen=True)
class Parsed:
    """An assembly's text read for the editor. `assembly` is None while it has no parts."""

    name: str
    parts: tuple[PartView, ...]
    parameters: tuple[tuple[str, str], ...]
    assembly: Assembly | None
    definition: Definition


def _text_of(value: Any) -> str:
    """A parameter's value as the editor shows it. A text parameter's text stands in double quotes, which sets
    it apart from an expression, and `_stored` reads it back."""
    if isinstance(value, Mapping):
        return json.dumps(str(value.get("text", "")), ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(finite_number(float(value))) if math.isfinite(float(value)) else repr(value)
    return str(value)


def _part_name(raw: Mapping[str, Any], index: int) -> str:
    return str(raw.get("name", index))


def _loaded(text: str, source: str) -> Definition:
    definition = load_definition(text, source=source)
    if definition.schema.kind != KIND:
        raise at(definition, ("schema",), errors.WRONG_KIND, f"an assembly declares coypu/{KIND}/1")
    return definition


LOADED_CACHE_SIZE: Final = 16
"""How many texts `edit` keeps read: the editor's next edit starts from the text its last edit returned."""
_LOADED: OrderedDict[tuple[str, str], tuple[Definition, str | None]] = OrderedDict()
_LOADED_LOCK = threading.Lock()


def _copy(definition: Definition) -> Definition:
    return Definition(
        source=definition.source,
        schema=definition.schema,
        document=copy.deepcopy(definition.document),
        prefix=definition.prefix,
        suffix=definition.suffix,
        layout=definition.layout,
    )


def _remember(text: str, source: str, definition: Definition, base: str | None) -> None:
    kept = _copy(definition)
    with _LOADED_LOCK:
        _LOADED[(text, source)] = (kept, base)
        _LOADED.move_to_end((text, source))
        while len(_LOADED) > LOADED_CACHE_SIZE:
            _LOADED.popitem(last=False)


def _read_for_edit(text: str, source: str) -> tuple[Definition, str]:
    """A copy of the text's document to edit, with its block layout, and the text it dumps to unedited. A copy
    of a text read before costs a deep copy instead of a read (ruamel keeps the comments in the copy)."""
    with _LOADED_LOCK:
        found = _LOADED.get((text, source))
        if found is not None:
            _LOADED.move_to_end((text, source))
    if found is not None:
        definition = _copy(found[0])
        base = found[1]
    else:
        definition = _loaded(text, source)
        base = None
    definition.layout = block_layout(definition.document)
    if base is None:
        base = dump(definition)
        _remember(text, source, definition, base)
    return definition, base


def _checked(definition: Definition, text: str) -> Assembly | None:
    """The assembly of a loaded text, or None when its parts list is empty: the rest is checked as an
    assembly with a stand-in part."""
    parts = definition.document.get("parts")
    if isinstance(parts, list) and len(parts) == 0:
        probe = Definition(
            source=definition.source,
            schema=definition.schema,
            document=copy.deepcopy(definition.document),
            prefix=definition.prefix,
            suffix=definition.suffix,
            layout=definition.layout,
        )
        probe.document["parts"] = sequence([mapping({ITEM_KIND: "stand_in"})])
        assembly_of(probe, text)
        return None
    return assembly_of(definition, text)


def parse(text: str, *, source: str = SOURCE) -> Parsed:
    """Read an assembly's text for the editor. Raises `PlacementError` with its key, line and column."""
    definition = _loaded(text, source)
    assembly = _checked(definition, text)
    data = definition.data
    views: list[PartView] = []
    for index, raw in enumerate(data.get("parts", [])):
        ref_kind = ITEM_KIND if ITEM_KIND in raw else KIND
        attach = raw.get("attach") or {}
        parent, _dot, parent_point = str(attach.get("to", "")).partition(".")
        views.append(
            PartView(
                name=_part_name(raw, index),
                ref_kind=ref_kind,
                ref=str(raw[ref_kind]),
                parent=parent,
                parent_point=parent_point,
                own_point=str(attach.get("point", "")),
                rotation_deg=float(attach.get("rotation", 0.0)),
                parameters=tuple((str(k), _text_of(v)) for k, v in (raw.get("parameters") or {}).items()),
                line=locate(definition.document, ("parts", index))[0],
            )
        )
    own = tuple((str(k), _text_of(v)) for k, v in (data.get("parameters") or {}).items())
    return Parsed(str(data.get("name", "")), tuple(views), own, assembly, definition)


def _part_path(parsed: Parsed, error: PlacementError) -> tuple[str | int, ...] | None:
    args = error.args_map
    index: int | None = None
    named = args.get("part")
    for position, view in enumerate(parsed.parts):
        if named is not None and view.name == str(named):
            index = position
            break
    if index is None and error.key == errors.MISSING_PART:
        index = next((i for i, view in enumerate(parsed.parts) if view.ref == str(args.get("ref"))), None)
    if index is None:
        return None
    view = parsed.parts[index]
    if error.key in (errors.CYCLE, errors.MISSING_PART):
        return ("parts", index, view.ref_kind)
    if error.key == errors.UNKNOWN_POINT:
        target = f"{view.parent}.{view.parent_point}"
        return ("parts", index, "attach", "to" if args.get("point") == target else "point")
    if error.key in (errors.UNKNOWN_PARAMETER, errors.PARAMETER) and "parameter" in args:
        return ("parts", index, "parameters", str(args["parameter"]))
    return ("parts", index)


def refusal_position(parsed: Parsed | None, error: PlacementError) -> tuple[int, int]:
    """The 1-based line and column a refusal names: its own, else the node of the part it names, else the
    `parts` key; (0, 0) when the text could not be read at all."""
    line, column = error.args_map.get("line"), error.args_map.get("column")
    if isinstance(line, int) and isinstance(column, int):
        return line, column
    if parsed is None:
        return 0, 0
    path = _part_path(parsed, error) or ("parts",)
    return locate(parsed.definition.document, path)


# --- the canonical text -------------------------------------------------------------------------------------


def format_text(text: str, *, source: str = SOURCE) -> str:
    """The canonical text of an assembly: the keys in the schema's order (each with its comments), numbers in
    their shortest round-trip form, block style, the indentation 2, 4, 2, LF. Refuses what `parse` refuses."""
    parse(text, source=source)
    definition = _loaded(text, source)
    before = definition.data
    document = definition.document
    reorder(document, ROOT_ORDER)
    for part in document.get("parts") or ():
        reorder(part, PART_ORDER)
        if isinstance(part.get("attach"), dict):
            reorder(part["attach"], ATTACH_ORDER)
    canonical_numbers(document)
    block_style(document)
    definition.layout = DEFAULT_LAYOUT
    out = dump(definition)
    if not out.endswith("\n"):
        out += "\n"
    if load(out, source=source).data != before:
        raise PlacementError(errors.DEFINITION, f"{source}: the text cannot be written in its canonical form")
    return out


# --- the edits applied --------------------------------------------------------------------------------------


def _refuse(key: str, message: str, **args: str | int | float) -> PlacementError:
    return PlacementError(key, message, **args)


def _parts(document: Any) -> list[Any]:
    parts = document.get("parts")
    if not isinstance(parts, list):
        raise _refuse(errors.DEFINITION, "an assembly lists its parts under 'parts'")
    return parts


def _names(parts: list[Any]) -> list[str]:
    return [_part_name(raw, index) for index, raw in enumerate(parts)]


def _index(parts: list[Any], name: str) -> int:
    names = _names(parts)
    if name not in names:
        raise _refuse(errors.UNKNOWN_PART, f"the assembly has no part named '{name}'", part=name)
    return names.index(name)


def _unique(base: str, taken: list[str]) -> str:
    stem = re.sub(r"[^a-z0-9_]", "_", base.lower())[:56] or "part"
    if not re.match(r"[a-z_]", stem):
        stem = f"_{stem}"[:56]
    if stem not in taken:
        return stem
    count = 2
    while f"{stem}_{count}" in taken:
        count += 1
    return f"{stem}_{count}"


def _quoted(value: str | float | None) -> str | None:
    """The text a value in double quotes stands for, or None when the value is not one (T-273)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        return None
    try:
        read = json.loads(text, strict=False)
    except ValueError:
        return text[1:-1]
    return read if isinstance(read, str) else None


def _stored(value: str | float | None) -> str | int | float | None:
    if value is None or isinstance(value, bool):
        if isinstance(value, bool):
            raise _refuse(errors.PARAMETER, "a parameter is a number or an expression")
        return None
    if isinstance(value, int | float):
        if not math.isfinite(float(value)):
            raise _refuse(errors.PARAMETER, "a parameter must be a finite number")
        return finite_number(float(value))
    text = str(value).strip()
    if not text:
        return None
    if _INT.fullmatch(text) and len(text.lstrip("+-")) <= 15:
        return int(text)
    if _FLOAT.fullmatch(text):
        number = float(text)
        if math.isfinite(number):
            return finite_number(number) if "." not in text and "e" not in text.lower() else number
    return text


def _add_part(document: Any, op: AddPart) -> None:
    parts = _parts(document)
    taken = _names(parts)
    name = op.name if op.name else _unique(op.default_name or op.ref, taken)
    if name in taken:
        raise _refuse(errors.DUPLICATE_PART, f"a part named '{name}' comes twice", part=name)
    if op.ref_kind not in (ITEM_KIND, KIND):
        raise _refuse(errors.UNKNOWN_REF, f"'{op.ref}' is not an item or an assembly", ref=op.ref)
    pairs: list[tuple[str, Any]] = [("name", name), (op.ref_kind, op.ref)]
    if not parts:
        if op.parent:
            raise _refuse(
                errors.UNKNOWN_POINT,
                "the first part is the root and attaches to nothing",
                point=f"{op.parent}.{op.parent_point}",
                part=name,
            )
    else:
        if not op.parent or op.parent not in taken:
            raise _refuse(
                errors.UNKNOWN_POINT,
                f"the part '{name}' attaches to a point of an earlier part, not to '{op.parent}'",
                point=f"{op.parent}.{op.parent_point}",
                part=name,
            )
        pairs.append(("attach", mapping([("to", f"{op.parent}.{op.parent_point}"), ("point", op.own_point)])))
    parts.append(mapping(pairs))
    if is_flow(parts):
        block_style(parts)


def _remove_part(document: Any, op: RemovePart) -> int:
    parts = _parts(document)
    index = _index(parts, op.name)
    for position, raw in enumerate(parts):
        attach = raw.get("attach") if isinstance(raw, dict) else None
        if position != index and isinstance(attach, dict):
            if str(attach.get("to", "")).partition(".")[0] == op.name:
                user = _part_name(raw, position)
                raise _refuse(
                    errors.PART_IN_USE,
                    f"the part '{user}' attaches to '{op.name}'; remove it first",
                    part=op.name,
                    by=user,
                )
    del parts[index]
    return index


def _set_rotation(document: Any, op: SetRotation) -> None:
    parts = _parts(document)
    raw = parts[_index(parts, op.name)]
    attach = raw.get("attach")
    if not isinstance(attach, dict):
        raise _refuse(
            errors.UNKNOWN_POINT,
            f"the root part '{op.name}' attaches to nothing, so it has no attach axis to turn about",
            point=op.name,
            part=op.name,
        )
    if not math.isfinite(op.about_deg):
        raise _refuse(errors.DEFINITION, "a rotation is a finite number of degrees")
    turn = math.fmod(float(op.about_deg), 360.0)
    if turn > 180.0:
        turn -= 360.0
    elif turn <= -180.0:
        turn += 360.0
    turn = round(turn, 9)
    if turn == 0.0:
        attach.pop("rotation", None)
    else:
        insert_key(attach, "rotation", finite_number(turn), ATTACH_ORDER)


def _set_parameter(document: Any, op: SetParameter) -> None:
    if op.name == ROOT:
        target, order = document, ROOT_ORDER
    else:
        parts = _parts(document)
        target, order = parts[_index(parts, op.name)], PART_ORDER
    if not _NAME.fullmatch(op.key):
        raise _refuse(errors.UNKNOWN_PARAMETER, f"'{op.key}' is not a parameter name", parameter=op.key)
    held = target.get("parameters")
    words = _quoted(op.value)
    if words is not None and isinstance(held, dict) and isinstance(held.get(op.key), dict):
        held[op.key]["text"] = words
        return
    stored = _stored(op.value) if words is None else mapping({"text": words})
    if stored is None:
        if isinstance(held, dict):
            held.pop(op.key, None)
            if not held:
                del target["parameters"]
        return
    if isinstance(held, dict):
        held[op.key] = stored
    else:
        insert_key(target, "parameters", mapping([(op.key, stored)]), order)


def _rename(document: Any, op: Rename) -> None:
    parts = _parts(document)
    index = _index(parts, op.name)
    if op.to == op.name:
        return
    if not _NAME.fullmatch(op.to):
        raise _refuse(
            errors.DEFINITION, f"'{op.to}' is not a part name: small letters, digits and _", part=op.to
        )
    if op.to in _names(parts):
        raise _refuse(errors.DUPLICATE_PART, f"a part named '{op.to}' comes twice", part=op.to)
    insert_key(parts[index], "name", op.to, PART_ORDER)
    for raw in parts:
        attach = raw.get("attach") if isinstance(raw, dict) else None
        if isinstance(attach, dict):
            head, dot, rest = str(attach.get("to", "")).partition(".")
            if dot and head == op.name:
                attach["to"] = f"{op.to}.{rest}"


def edit_text(text: str, op: Edit, *, source: str = SOURCE) -> str:
    """`text` with one structured edit applied, checked as `parse` checks it. Every line the edit does not
    change keeps its bytes. Raises `PlacementError` with its key; the text given is never changed."""
    return edit(text, op, source=source)[0]


def edit(text: str, op: Edit, *, source: str = SOURCE) -> tuple[str, Parsed]:
    """`edit_text`, with the new text as `parse` reads it."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    definition, base = _read_for_edit(text, source)
    direct: str | None = None
    if isinstance(op, RemovePart):
        parts = _parts(definition.document)
        index = _index(parts, op.name)
        direct = remove_item(definition, text, ("parts",), index)
        _remove_part(definition.document, op)
    elif isinstance(op, AddPart):
        _add_part(definition.document, op)
    elif isinstance(op, SetRotation):
        _set_rotation(definition.document, op)
    elif isinstance(op, SetParameter):
        _set_parameter(definition.document, op)
    elif isinstance(op, Rename):
        _rename(definition.document, op)
    else:
        raise TypeError(f"not an assembly edit: {type(op).__name__}")
    expected = definition.data
    edited = dump(definition)
    for candidate in (direct, keep_untouched(text, base, edited)):
        if candidate is None:
            continue
        try:
            parsed = parse(candidate, source=source)
        except PlacementError:
            continue
        if parsed.definition.data == expected:
            _remember(candidate, source, parsed.definition, None)
            return candidate, parsed
    parsed = parse(edited, source=source)
    _remember(edited, source, parsed.definition, None)
    return edited, parsed
