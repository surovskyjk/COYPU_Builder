"""Editing a `section/1` file in a form (T-180, ADR 0016 §4): its parameters with their values, a change of
parameters written back through the round-trip writer, and the copy a built-in section is edited as.

A form change keeps every line it does not change byte for byte (`coypu_params.edit.keep_untouched`), so the
text and the form edit one file: a change of one parameter changes one line, and its comments stay. Every
edit is checked as `SectionLoader.load` checks a file, and a refusal is a `DefinitionError` with the line and
the column of the node it names; the text given is never changed. Pure: this module reads no file.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Final

from coypu_design.sections.schema import Section, SectionError, SectionLoader, _scope
from coypu_params import Definition, DefinitionError, Dimension, dump, load
from coypu_params.edit import keep_untouched
from coypu_params.loader import locate

PARAMETERS: Final = "parameters"
BOM: Final = "\ufeff"
COPY_SUFFIX: Final = "_copy"
MAX_NAME: Final = 64
_SI: Final = (("m", "length"), ("kg", "mass"), ("s", "time"))


@dataclass(frozen=True)
class ParameterRow:
    """One parameter as a form shows it: its expression as typed in the file, its value in SI units, and the
    unit of that value (`m` for a length, empty for a ratio)."""

    name: str
    expression: str
    value: float
    unit: str


def unit_of(dimension: Dimension) -> str:
    """The SI unit of a dimension: `m`, `m^2`, `kg m^-1`; empty when it has none."""
    parts: list[str] = []
    for symbol, attribute in _SI:
        exponent: Fraction = getattr(dimension, attribute)
        if exponent == 0:
            continue
        parts.append(symbol if exponent == 1 else f"{symbol}^{exponent}")
    return " ".join(parts)


def parameter_rows(section: Section) -> tuple[ParameterRow, ...]:
    """The section's parameters in the file's order, each with its expression as typed and its value."""
    raw = load(section.text, source=section.source).data.get(PARAMETERS, {}) or {}
    scope = _scope(section, dict(section.parameters), section.order)
    return tuple(
        ParameterRow(name, str(raw.get(name, "")), float(scope[name].value), unit_of(scope[name].dimension))
        for name, _expr in section.parameters
    )


def _refusal(source: str, document: object, path: tuple[str, ...], message: str) -> DefinitionError:
    line, column = locate(document, path)
    return DefinitionError(source, line, column, message)


def _token_end(line: str, start: int) -> int | None:
    """The end of the one-line scalar that starts at `start`: a quoted one to its closing quote, a plain one
    to the comment or the end of the line. None for a block scalar or a flow collection."""
    if start >= len(line):
        return None
    first = line[start]
    if first == '"':
        at = start + 1
        while at < len(line):
            if line[at] == "\\":
                at += 2
                continue
            if line[at] == '"':
                return at + 1
            at += 1
        return None
    if first == "'":
        at = start + 1
        while at < len(line):
            if line[at] == "'":
                if line[at + 1 : at + 2] == "'":
                    at += 2
                    continue
                return at + 1
            at += 1
        return None
    if first in "|>[{&*!":
        return None
    body = line.rstrip("\n")
    comment = body.find(" #", start)
    end = len(body) if comment < 0 else comment
    return start + len(body[start:end].rstrip())


def _value_span(document: Any, lines: list[str], path: tuple[str, ...]) -> tuple[int, int, int] | None:
    """The line and the columns of the one-line scalar at `path` in the text `lines` the document was read
    from, or None when it is not one."""
    parent: Any = document
    for segment in path[:-1]:
        parent = parent[segment]
    line, start = parent.lc.value(path[-1])
    if not 0 <= line < len(lines):
        return None
    end = _token_end(lines[line], start)
    return None if end is None else (line, start, end)


def _splice(text: str, before: Any, edited: str, paths: list[tuple[str, ...]]) -> str | None:
    """`text` with the scalars at `paths` replaced by their tokens in `edited`, each in place on its line, so
    the spacing and the comment after it stay. None when a value is not a one-line scalar in either text."""
    lines = text.splitlines(keepends=True)
    after = load(edited, source="edited").document
    edited_lines = edited.splitlines(keepends=True)
    changes: dict[int, list[tuple[int, int, str]]] = {}
    for path in paths:
        old = _value_span(before, lines, path)
        new = _value_span(after, edited_lines, path)
        if old is None or new is None:
            return None
        changes.setdefault(old[0], []).append((old[1], old[2], edited_lines[new[0]][new[1] : new[2]]))
    for line, spans in changes.items():
        row = lines[line]
        for start, end, token in sorted(spans, reverse=True):
            row = row[:start] + token + row[end:]
        lines[line] = row
    return "".join(lines)


def _write(definition: Definition, text: str, base: str, before: Any, paths: list[tuple[str, ...]]) -> str:
    """The edited definition as text: its changed scalars spliced into `text` in place, else the edit merged
    line by line (`keep_untouched`), else the writer's own text; the first whose data equals the edit's."""
    edited = dump(definition)
    expected = definition.data
    for candidate in (_splice(text, before, edited, paths), keep_untouched(text, base, edited)):
        if candidate is None:
            continue
        try:
            if load(candidate, source="candidate").data == expected:
                return candidate
        except DefinitionError:
            continue
    return edited


def set_parameters(loader: SectionLoader, text: str, values: Mapping[str, str], *, source: str) -> str:
    """`text` with each parameter of `values` (name -> expression text) set, checked as a section file. Only
    the values of the parameters changed change, each in place on its line, with its comment. Raises
    `DefinitionError` naming the line and the column of the first problem: a parameter the file has not, an
    expression that does not parse, a unit error, a cycle."""
    text = text.removeprefix(BOM).replace("\r\n", "\n")
    definition = load(text, source=source)
    before = definition.document
    base = dump(definition)
    held = definition.data.get(PARAMETERS)
    if not isinstance(held, dict):
        raise _refusal(source, definition.document, (), "the section has no parameters to set")
    paths: list[tuple[str, ...]] = []
    for name, value in values.items():
        if name not in held:
            raise _refusal(
                source, definition.document, (PARAMETERS,), f"the section has no parameter '{name}' to set"
            )
        if not isinstance(value, str) or not value.strip():
            raise _refusal(
                source, definition.document, (PARAMETERS, name), f"parameter '{name}' needs an expression"
            )
        definition.set((PARAMETERS, name), value.strip())
        paths.append((PARAMETERS, name))
    edited = _write(definition, text, base, before, paths)
    check(loader, edited, source=source)
    return edited


def check(loader: SectionLoader, text: str, *, source: str) -> Section:
    """The section `text` loads to, or the `DefinitionError` that names its first problem. A `SectionError`
    (a refusal with no position) is given the position of the file's start."""
    try:
        return loader.load(text, source=source)
    except SectionError as exc:
        raise DefinitionError(source, 1, 1, str(exc)) from None


def copy_name(name: str, taken: set[str]) -> str:
    """The name of a copy of the section `name`: `<name>_copy`, then `<name>_copy_2` and on, the first that no
    section in `taken` has, within the identifier's 64 characters."""
    for index in range(1, 1000):
        suffix = COPY_SUFFIX if index == 1 else f"{COPY_SUFFIX}_{index}"
        candidate = name[: MAX_NAME - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
    raise SectionError(f"no free name is left for a copy of '{name}'")


def duplicate(loader: SectionLoader, text: str, name: str, title: str, *, source: str) -> str:
    """`text` with its `name` and `title` replaced, the rest of it byte for byte: the copy of a section that
    the project edits. A file without a `title` keeps none."""
    text = text.removeprefix(BOM).replace("\r\n", "\n")
    definition = load(text, source=source)
    before = definition.document
    base = dump(definition)
    definition.set(("name",), name)
    paths: list[tuple[str, ...]] = [("name",)]
    if "title" in definition.data:
        definition.set(("title",), title)
        paths.append(("title",))
    edited = _write(definition, text, base, before, paths)
    check(loader, edited, source=source)
    return edited
