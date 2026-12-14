"""Structured edits of a definition's round-trip document, and its canonical form (ADR 0016 §4, T-194).

A form or an editor changes a definition through its document (`Definition.document`): mappings and lists that
behave as `dict` and `list`, and keep their comments. This module is what such an editor needs beyond them,
so no other package touches the YAML library:

- `mapping` makes a new block mapping, `insert_key` adds a key at its place in an order, and `reorder` puts a
  mapping's keys in an order, each key keeping its comments;
- `block_style` writes collections in block style, and `canonical_numbers` writes each number in its
  shortest round-trip form;
- `block_layout` reads the indentation of a file's block collections, so a node an edit adds is indented as
  its neighbours are;
- `keep_untouched` merges an edit back into the text it came from, so every line the edit did not change
  keeps its bytes, even where the writer would have normalised it;
- `remove_item` takes one item of a block list out of the text, with the comment lines just above it.
"""

from __future__ import annotations

import difflib
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from coypu_params.loader import Definition

DEFAULT_LAYOUT = (2, 4, 2)


def mapping(pairs: Mapping[str, Any] | Iterable[tuple[str, Any]] = ()) -> dict[str, Any]:
    """A new mapping for a document, written in block style. Nested plain dicts become mappings too."""
    from ruamel.yaml.comments import CommentedMap  # deferred (ADR 0012)

    out = CommentedMap()
    items = pairs.items() if isinstance(pairs, Mapping) else pairs
    for key, value in items:
        out[key] = (
            mapping(value) if isinstance(value, dict) and not isinstance(value, CommentedMap) else value
        )
    out.fa.set_block_style()
    return out


def sequence(items: Iterable[Any] = ()) -> list[Any]:
    """A new list for a document, written in block style."""
    from ruamel.yaml.comments import CommentedSeq  # deferred (ADR 0012)

    out = CommentedSeq(items)
    out.fa.set_block_style()
    return out


def is_mapping(node: Any) -> bool:
    return isinstance(node, dict)


def is_sequence(node: Any) -> bool:
    return isinstance(node, list)


def is_flow(node: Any) -> bool:
    """Whether a document's mapping or list is written in flow style (`{a: 1}`, `[1, 2]`)."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

    return isinstance(node, CommentedMap | CommentedSeq) and bool(node.fa.flow_style())


def insert_key(target: dict[str, Any], key: str, value: Any, order: Sequence[str]) -> None:
    """Add `key` to `target` after the last key that comes before it in `order` (at the start when none
    does), or set it where it is when `target` has it already. Keys not in `order` are not moved."""
    from ruamel.yaml.comments import CommentedMap  # deferred (ADR 0012)

    if key in target:
        target[key] = value
        return
    rank = {name: index for index, name in enumerate(order)}
    mine = rank.get(key, len(order))
    position = 0
    for index, existing in enumerate(target):
        if rank.get(existing, len(order)) <= mine:
            position = index + 1
    if isinstance(target, CommentedMap):
        target.insert(position, key, value)
    else:
        items = list(target.items())
        items.insert(position, (key, value))
        target.clear()
        target.update(items)


def reorder(target: dict[str, Any], order: Sequence[str]) -> None:
    """Put the keys of `target` in `order`; keys `order` does not name follow, in their own order. Each key
    keeps its comments."""
    from ruamel.yaml.comments import CommentedMap  # deferred (ADR 0012)

    rank = {name: index for index, name in enumerate(order)}
    keys = sorted(target, key=lambda name: (rank.get(name, len(order)), list(target).index(name)))
    for key in keys:
        if isinstance(target, CommentedMap):
            target.move_to_end(key)
        else:
            target[key] = target.pop(key)


def block_style(node: Any) -> None:
    """Write `node` and every collection in it in block style. An empty collection stays `{}` or `[]`."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

    if isinstance(node, CommentedMap | CommentedSeq):
        if len(node) > 0:
            node.fa.set_block_style()
    if isinstance(node, dict):
        for value in node.values():
            block_style(value)
    elif isinstance(node, list):
        for value in node:
            block_style(value)


def _shortest(value: Any) -> Any:
    from ruamel.yaml.scalarbool import ScalarBoolean  # deferred (ADR 0012)
    from ruamel.yaml.scalarfloat import ScalarFloat
    from ruamel.yaml.scalarint import ScalarInt

    if isinstance(value, bool | ScalarBoolean):
        return value
    if isinstance(value, ScalarInt) or (isinstance(value, int) and type(value) is not int):
        return int(value)
    if isinstance(value, ScalarFloat) or (isinstance(value, float) and type(value) is not float):
        return float(value)
    return value


def canonical_numbers(node: Any) -> None:
    """Write every number in `node` in its shortest round-trip form: an integer in decimal digits, a float as
    Python's `repr` gives it (`1.50` becomes `1.5`, `0x10` becomes `16`)."""
    if isinstance(node, dict):
        for key in list(node):
            value = node[key]
            if isinstance(value, dict | list):
                canonical_numbers(value)
            else:
                shortest = _shortest(value)
                if shortest is not value:
                    node[key] = shortest
    elif isinstance(node, list):
        for index, value in enumerate(node):
            if isinstance(value, dict | list):
                canonical_numbers(value)
            else:
                shortest = _shortest(value)
                if shortest is not value:
                    node[index] = shortest


def finite_number(value: float) -> int | float:
    """A number as a definition stores it: an integral value as an integer, any other as its float."""
    if not math.isfinite(value):
        raise ValueError("only finite numbers are stored")
    if float(value).is_integer() and abs(value) < 1e15:
        return int(value)
    return float(value)


def block_layout(document: Any) -> tuple[int, int, int]:
    """The mapping indent, the sequence indent and the sequence offset of a document's block collections, read
    from the first nested block mapping and the first block list under a key. A flow collection says nothing
    about them. The defaults are 2, 4 and 2."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

    found: dict[str, int] = {}
    queue: list[Any] = [document]
    for node in queue:
        if isinstance(node, CommentedMap):
            for key in node:
                child = node[key]
                if not isinstance(child, CommentedMap | CommentedSeq) or len(child) == 0:
                    continue
                if is_flow(child):
                    continue
                key_column = node.lc.key(key)[1]
                if isinstance(child, CommentedMap) and "mapping" not in found:
                    found["mapping"] = child.lc.col - key_column
                if isinstance(child, CommentedSeq) and "offset" not in found:
                    found["offset"] = child.lc.col - key_column
                    found["sequence"] = child.lc.item(0)[1] - key_column
                queue.append(child)
        elif isinstance(node, CommentedSeq) and not is_flow(node):
            queue.extend(item for item in node if isinstance(item, CommentedMap | CommentedSeq))
    layout = (found.get("mapping", 2), found.get("sequence", 4), found.get("offset", 2))
    mapping_indent, sequence_indent, offset_indent = layout
    if not (
        1 <= mapping_indent <= 9 and 0 <= offset_indent <= 9 and offset_indent + 2 <= sequence_indent <= 9
    ):
        return DEFAULT_LAYOUT
    return layout


def _equal_lines(base: list[str], other: list[str]) -> dict[int, int]:
    """Each line of `base` that is unchanged in `other`, with its index there."""
    matcher = difflib.SequenceMatcher(None, base, other, autojunk=False)
    out: dict[int, int] = {}
    for tag, b0, b1, o0, _o1 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(b1 - b0):
                out[b0 + offset] = o0 + offset
    return out


def keep_untouched(original: str, base: str, edited: str) -> str:
    """The edit `base → edited` applied to `original`, line by line.

    `base` is what the writer makes of `original` unchanged, and `edited` what it makes of the edited
    document, so the two differ only where the edit changed something. Where they agree, the lines of
    `original` are kept as they are; where the edit changed lines, its lines are taken. A three-way merge
    with `base` as the common ancestor."""
    if base == original:
        return edited
    o_lines = original.splitlines(keepends=True)
    b_lines = base.splitlines(keepends=True)
    e_lines = edited.splitlines(keepends=True)
    in_original = _equal_lines(b_lines, o_lines)
    in_edited = _equal_lines(b_lines, e_lines)
    anchors = sorted(set(in_original) & set(in_edited))
    out: list[str] = []
    b_at = o_at = e_at = 0
    for anchor in [*anchors, len(b_lines)]:
        o_end = in_original.get(anchor, len(o_lines))
        e_end = in_edited.get(anchor, len(e_lines))
        b_chunk, o_chunk, e_chunk = b_lines[b_at:anchor], o_lines[o_at:o_end], e_lines[e_at:e_end]
        out.extend(o_chunk if e_chunk == b_chunk else e_chunk)
        if anchor < len(b_lines):
            out.append(o_lines[o_end])
        b_at, o_at, e_at = anchor + 1, o_end + 1, e_end + 1
    return "".join(out)


def _blank_or_comment(line: str) -> bool:
    stripped = line.strip()
    return stripped == "" or stripped.startswith("#")


def remove_item(definition: Definition, text: str, path: Sequence[str], index: int) -> str | None:
    """`text` without item `index` of the block list at the key path `path`: from the comment lines just
    above the item (up to a blank line) to its last line. The comment and blank lines that end it stay, as
    they stand before the next item or key. None when the list is in flow style, the item shares a line with
    another node, or the path names no such item."""
    from ruamel.yaml.comments import CommentedSeq  # deferred (ADR 0012)

    node: Any = definition.document
    parent: Any = None
    for segment in path:
        if not isinstance(node, dict) or segment not in node:
            return None
        parent, node = node, node[segment]
    if not isinstance(node, CommentedSeq) or is_flow(node) or not 0 <= index < len(node) or parent is None:
        return None
    lines = text.splitlines(keepends=True)
    first = node.lc.item(index)[0]
    if index + 1 < len(node):
        end = node.lc.item(index + 1)[0]
    else:
        keys = list(parent)
        position = keys.index(path[-1])
        end = parent.lc.key(keys[position + 1])[0] if position + 1 < len(keys) else len(lines)
    if not 0 <= first < end <= len(lines) or (index > 0 and node.lc.item(index - 1)[0] >= first):
        return None
    while end > first + 1 and _blank_or_comment(lines[end - 1]):
        end -= 1
    start = first
    while start > 0 and lines[start - 1].strip().startswith("#"):
        start -= 1
    return "".join(lines[:start] + lines[end:])
