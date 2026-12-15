"""The restricted loader and the round-trip writer for definitions (ADR 0016 section 1).

`load` runs in four steps, and every failure is a `DefinitionError`:

1. A linear prescan refuses a file over 1 MiB (UTF-8 bytes), over 25 000 lines, one that is not valid Unicode,
   and a directive other than `%YAML 1.2`. It runs before the YAML parser, which is quadratic on long comment
   runs, so the caps bound the parser's work.
2. A pass over the parser's events refuses each banned construct (anchors, aliases, merge keys, tags, more
than
   one document, non-string keys, YAML 1.1 booleans and numbers, octal-looking, non-finite and over-long
   numbers)
   and each cap that needs the structure (25 000 nodes, nesting deeper than 32), with its line.
3. The round-trip document is built. Plain scalars are typed by the YAML 1.2 core schema here, not by ruamel's
   own resolver, which is looser (it accepts `1_000` and dates, for example).
4. The header is checked: the first key is `schema: coypu/<kind>/<major>`.

The text before the first content (directives, comments and `---`) and the `...` that ends the document are
kept
as text, so `dump` writes them back exactly; the body is written with the indentation the file was read with.
"""

from __future__ import annotations

import copy
import functools
import io
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, TypeVar

from coypu_params.errors import DefinitionError

if TYPE_CHECKING:
    from ruamel.yaml import YAML
    from ruamel.yaml.comments import CommentedMap
    from ruamel.yaml.error import YAMLError
    from ruamel.yaml.events import ScalarEvent

MAX_BYTES: Final = 1024 * 1024
MAX_LINES: Final = 25_000
MAX_DEPTH: Final = 32
MAX_NODES: Final = 25_000
MAX_INT_DIGITS: Final = 18
MAX_FLOAT_DIGITS: Final = 17
QUOTE_LIMIT: Final = 80
MESSAGE_LIMIT: Final = 200
SCHEMA_KEY: Final = "schema"
_DEFAULT_LAYOUT: Final = (2, 4, 2)
_LINE_WIDTH: Final = 4096

_BREAK: Final = re.compile(r"\r\n|[\r\n\x85\u2028\u2029]")
_DOCUMENT_START: Final = re.compile(r"---(?:[ \t]+#.*)?")
_DOCUMENT_END: Final = re.compile(r"\.\.\.(?:[ \t]+#.*)?")
_SCHEMA_ID: Final = re.compile(r"coypu/([a-z][a-z0-9_-]*)/([1-9][0-9]*)")
_NULL: Final = frozenset({"", "~", "null", "Null", "NULL"})
_BOOLEANS: Final = {"true": True, "True": True, "TRUE": True, "false": False, "False": False, "FALSE": False}
_INT: Final = re.compile(r"[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+")
_FLOAT: Final = re.compile(
    r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)"
)
_YAML11_BOOLEAN_WORDS: Final = frozenset({"y", "yes", "n", "no", "on", "off"})
_OCTAL_LOOKING: Final = re.compile(r"[-+]?0[0-9]")
_YAML11_NUMBER: Final = re.compile(r"[-+]?(?:0[bB][01_]+|[0-9][0-9_]*(?:\.[0-9_]*)?(?:[eE][-+]?[0-9_]+)?)")
_CORE_TAGS: Final = {
    "null": "tag:yaml.org,2002:null",
    "bool": "tag:yaml.org,2002:bool",
    "int": "tag:yaml.org,2002:int",
    "float": "tag:yaml.org,2002:float",
    "str": "tag:yaml.org,2002:str",
}

T = TypeVar("T")


@dataclass(frozen=True)
class SchemaId:
    """The kind and major version a file declares, as `coypu/<kind>/<major>`."""

    kind: str
    major: int

    def __str__(self) -> str:
        return f"coypu/{self.kind}/{self.major}"


def parse_schema_id(text: str) -> SchemaId:
    """Read `coypu/<kind>/<major>`. Raises ValueError when the text has any other form."""
    match = _SCHEMA_ID.fullmatch(text)
    if match is None:
        raise ValueError(text)
    return SchemaId(kind=match.group(1), major=int(match.group(2)))


def _quoted(text: str) -> str:
    """Text quoted from the input in a message, cut to 80 characters."""
    return text if len(text) <= QUOTE_LIMIT else text[:QUOTE_LIMIT] + "…"


def _message(text: str) -> str:
    """A whole message, cut to 200 characters."""
    return text if len(text) <= MESSAGE_LIMIT else text[:MESSAGE_LIMIT] + "…"


def _line_column(text: str, position: int) -> tuple[int, int]:
    """The 1-based line and column of a character position. Every line break counts: CR LF, CR, LF, NEL, LS
    and PS."""
    line = 1
    start = 0
    for match in _BREAK.finditer(text, 0, position):
        line += 1
        start = match.end()
    return line, position - start + 1


def _significant_digits(number: str) -> int:
    mantissa = re.split(r"[eE]", number.lstrip("+-"), maxsplit=1)[0]
    return len(mantissa.replace(".", "").strip("0"))


def _integer_digits(number: str) -> int:
    body = number.lstrip("+-")
    if body[:2] in ("0o", "0x"):
        body = body[2:]
    return len(body)


class Definition:
    """A loaded definition: its source label, its schema, and the round-trip document for writing it back.

    `data` is a plain snapshot of the document. `set` changes the document, after checking that the result
    dumps
    and loads back with the same value; `dump` writes it back with the text around it.
    """

    def __init__(
        self,
        *,
        source: str,
        schema: SchemaId,
        document: CommentedMap,
        prefix: str = "",
        suffix: str = "",
        layout: tuple[int, int, int] = _DEFAULT_LAYOUT,
    ) -> None:
        self.source = source
        self.schema = schema
        self.document = document
        self.prefix = prefix
        self.suffix = suffix
        self.layout = layout

    @property
    def data(self) -> dict[str, Any]:
        plain = _plain(self.document)
        if not isinstance(plain, dict):
            raise TypeError("a definition document is a mapping")
        return plain

    def set(self, path: str | Sequence[str | int], value: Any) -> None:
        """Replace the scalar at `path`, given as a JSON pointer such as `/width`, or as a tuple of keys.

        The key or index must already exist, except that a new key may be added to an existing mapping. The
        `schema` key is never set. The change is made on a copy, dumped and loaded again, and must read back
        as
        the same value; otherwise the document is left unchanged and a `DefinitionError` is raised.
        """
        from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

        segments = self._segments(path)
        if segments == (SCHEMA_KEY,):
            raise self._error(segments, "the 'schema' key is set by the file, not by a form")
        if not segments:
            raise self._error(segments, "the root of a definition cannot be replaced")
        candidate = copy.deepcopy(self.document)
        parent: Any = candidate
        for index, segment in enumerate(segments[:-1]):
            parent = self._child(parent, segment, segments[: index + 1])
        stored = _storable(value, lambda message: self._error(segments, message))
        last = segments[-1]
        if isinstance(parent, CommentedMap):
            parent[last] = stored
        elif isinstance(parent, CommentedSeq):
            parent[self._index(last, len(parent), segments)] = stored
        else:
            raise self._error(segments, "the path does not name a mapping entry or a list item")
        try:
            reloaded = load(dump_document(self, candidate), source=self.source)
        except DefinitionError as error:
            raise self._error(segments, f"the new value would not load back: {error.message}") from error
        readback = _read(reloaded.document, segments)
        if type(readback) is not type(value) or readback != value:
            raise self._error(segments, "the new value would not read back unchanged")
        self.document = reloaded.document

    def _segments(self, path: str | Sequence[str | int]) -> tuple[str, ...]:
        if isinstance(path, str):
            if path == "":
                return ()
            if not path.startswith("/"):
                raise self._error((), f"{_quoted(path)} is not a JSON pointer such as /section/width")
            return tuple(part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/"))
        return tuple(str(segment) for segment in path)

    def _error(self, segments: Sequence[str | int], message: str) -> DefinitionError:
        line, column = locate(self.document, segments)
        return DefinitionError(self.source, line, column, _message(message))

    def _index(self, segment: str, length: int, segments: Sequence[str]) -> int:
        if not segment.isdecimal() or int(segment) >= length:
            raise self._error(segments, f"no list item {_quoted(segment)} here")
        return int(segment)

    def _child(self, parent: Any, segment: str, segments: Sequence[str]) -> Any:
        from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

        if isinstance(parent, CommentedMap):
            if segment not in parent:
                raise self._error(segments, f"no key {_quoted(segment)} here; add it in the form or the file")
            return parent[segment]
        if isinstance(parent, CommentedSeq):
            return parent[self._index(segment, len(parent), segments)]
        raise self._error(segments, "the path goes through a scalar")


def _read(document: Any, segments: Sequence[str]) -> Any:
    from ruamel.yaml.comments import CommentedMap  # deferred (ADR 0012)

    node: Any = document
    for segment in segments:
        node = node[segment] if isinstance(node, CommentedMap) else node[int(segment)]
    return _plain(node)


def _storable(value: Any, fail: Callable[[str], DefinitionError]) -> Any:
    from ruamel.yaml.scalarstring import DoubleQuotedScalarString  # deferred (ADR 0012)

    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if len(str(abs(value))) > MAX_INT_DIGITS:
            raise fail(f"the integer has more than {MAX_INT_DIGITS} digits")
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise fail("only finite numbers are stored")
        if _significant_digits(repr(value)) > MAX_FLOAT_DIGITS:
            raise fail(f"the number has more than {MAX_FLOAT_DIGITS} significant digits")
        return value
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise fail("the text is not valid Unicode") from None
        if _plain_refusal(value, is_key=False) is not None:
            return DoubleQuotedScalarString(value)
        return value
    raise fail(f"a value of type {type(value).__name__} is not stored; only scalars are")


def _position(mark: Any) -> tuple[int, int]:
    return mark.line + 1, mark.column + 1


def _plain_core(value: str) -> str:
    """The YAML 1.2 core tag of an unquoted scalar: null, bool, int, float or str."""
    if value in _NULL:
        return "null"
    if value in _BOOLEANS:
        return "bool"
    if _INT.fullmatch(value):
        return "int"
    if _FLOAT.fullmatch(value):
        return "float"
    return "str"


def _finite_float(value: str) -> bool:
    """Whether a core float is finite. Python's float() does not read YAML's `.inf` and `.nan`, so they are
    caught here."""
    if value.lstrip("+-").lower() in (".inf", ".nan"):
        return False
    return math.isfinite(float(value))


def _plain_refusal(value: str, *, is_key: bool) -> str | None:
    """Why an unquoted scalar is refused, or None when it is accepted."""
    if value == "<<":
        return "a merge key is not allowed"
    if value == "=":
        return "the value key '=' is a YAML 1.1 form and is not allowed"
    core = _plain_core(value)
    if not is_key and value.lower() in _YAML11_BOOLEAN_WORDS:
        return f"{_quoted(value)} is a YAML 1.1 boolean; write true or false"
    if core in ("int", "float") and _OCTAL_LOOKING.match(value):
        return f"{_quoted(value)} looks like an octal number; write it as 0o... or without leading zeros"
    if core == "int" and _integer_digits(value) > MAX_INT_DIGITS:
        return f"the integer {_quoted(value)} has more than {MAX_INT_DIGITS} digits"
    if core == "float" and _significant_digits(value) > MAX_FLOAT_DIGITS:
        return f"the number {_quoted(value)} has more than {MAX_FLOAT_DIGITS} significant digits"
    if core == "float" and not _finite_float(value):
        return f"{_quoted(value)} is not a finite number"
    if core == "str" and _YAML11_NUMBER.fullmatch(value) and ("_" in value or "b" in value.lower()):
        return f"{_quoted(value)} is a YAML 1.1 number form; write a YAML 1.2 number or quote it"
    return None


@functools.cache
def _core_resolver() -> type:
    """The resolver of the reader and the writer, built on first use (ADR 0012).

    It types unquoted scalars by the YAML 1.2 core schema, and every other scalar as a string.
    """
    from ruamel.yaml.nodes import ScalarNode
    from ruamel.yaml.resolver import VersionedResolver
    from ruamel.yaml.tag import Tag

    class CoreResolver(VersionedResolver):
        def resolve(self, kind: Any, value: Any, implicit: Any) -> Any:
            if kind is ScalarNode and implicit[0]:
                return Tag(suffix=_CORE_TAGS[_plain_core(value)])
            return super().resolve(kind, value, implicit)

    return CoreResolver


def _writer(layout: tuple[int, int, int]) -> YAML:
    from ruamel.yaml import YAML

    mapping, sequence, offset = layout
    yaml = YAML(typ="rt")
    yaml.Resolver = _core_resolver()
    yaml.preserve_quotes = True
    yaml.indent(mapping=mapping, sequence=sequence, offset=offset)
    yaml.width = _LINE_WIDTH
    return yaml


class _EventScan:
    """The second pass: refuses each banned construct and each structural cap, one parser event at a time."""

    def __init__(self, source: str) -> None:
        self._source = source
        self._documents = 0
        self._nodes = 0
        self._frames: list[list[bool]] = []

    def feed(self, event: Any) -> None:
        from ruamel.yaml.events import (  # deferred (ADR 0012)
            AliasEvent,
            CollectionEndEvent,
            CollectionStartEvent,
            DocumentStartEvent,
            MappingStartEvent,
            ScalarEvent,
        )

        mark = event.start_mark
        if isinstance(event, DocumentStartEvent):
            self._documents += 1
            if self._documents > 1:
                raise self._refuse(mark, "a definition is one YAML document; this file has more than one")
            return
        if isinstance(event, AliasEvent):
            raise self._refuse(mark, f"an alias (*{_quoted(event.anchor)}) is not allowed")
        if isinstance(event, CollectionEndEvent):
            self._frames.pop()
            return
        if not isinstance(event, ScalarEvent | CollectionStartEvent):
            return
        if event.anchor is not None:
            raise self._refuse(mark, f"an anchor (&{_quoted(event.anchor)}) is not allowed")
        if event.tag is not None:
            raise self._refuse(mark, f"a tag ({_quoted(event.tag)}) is not allowed")
        self._nodes += 1
        if self._nodes > MAX_NODES:
            raise self._refuse(mark, f"the file has more than {MAX_NODES} nodes")
        is_key = self._take_slot()
        if isinstance(event, CollectionStartEvent):
            if is_key:
                raise self._refuse(mark, "a mapping or a list cannot be a key; keys are strings")
            if len(self._frames) + 1 > MAX_DEPTH:
                raise self._refuse(mark, f"the nesting is deeper than {MAX_DEPTH} levels")
            self._frames.append([isinstance(event, MappingStartEvent), True])
            return
        self._check_scalar(event, is_key, mark)

    def _take_slot(self) -> bool:
        """Whether the next node is a key of the innermost open mapping; keys and values alternate."""
        if self._frames and self._frames[-1][0]:
            frame = self._frames[-1]
            is_key = frame[1]
            frame[1] = not is_key
            return is_key
        return False

    def _check_scalar(self, event: ScalarEvent, is_key: bool, mark: Any) -> None:
        if not event.implicit[0]:
            return
        value = event.value
        core = _plain_core(value)
        if is_key and core != "str":
            raise self._refuse(mark, f"the key {_quoted(value)} is read as {core}, not as a string; quote it")
        refusal = _plain_refusal(value, is_key=is_key)
        if refusal is not None:
            raise self._refuse(mark, refusal)

    def _refuse(self, mark: Any, message: str) -> DefinitionError:
        line, column = _position(mark)
        return DefinitionError(self._source, line, column, _message(message))


def _prescan(text: str, source: str) -> None:
    """The linear caps and the directives, before any YAML parser runs."""
    try:
        encoded = len(text.encode("utf-8"))
    except UnicodeEncodeError as error:
        line, column = _line_column(text, error.start)
        raise DefinitionError(
            source, line, column, "the text holds a character that is not valid Unicode"
        ) from None
    if encoded > MAX_BYTES:
        raise DefinitionError(source, 1, 1, f"the file is {encoded} bytes; the limit is {MAX_BYTES} bytes")
    breaks = len(_BREAK.findall(text))
    lines = breaks if text.endswith(("\n", "\r", "\x85", "\u2028", "\u2029")) else breaks + 1
    if lines > MAX_LINES:
        raise DefinitionError(source, MAX_LINES + 1, 1, f"the file has more than {MAX_LINES} lines")
    for number, line in enumerate(_BREAK.split(text), start=1):
        if not line.startswith("%"):
            stripped = line.strip()
            if stripped == "" or stripped.startswith("#"):
                continue
            return
        parts = line.split()
        if parts[:2] == ["%YAML", "1.2"]:
            continue
        if parts[0] == "%TAG":
            raise DefinitionError(source, number, 1, "tag directives (%TAG) are not allowed")
        if parts[0] == "%YAML":
            raise DefinitionError(source, number, 1, f"only YAML 1.2 is accepted, found {_quoted(line)}")
        raise DefinitionError(source, number, 1, f"the directive {_quoted(parts[0])} is not allowed")


def _from_yaml_error(source: str, text: str, error: YAMLError) -> DefinitionError:
    from ruamel.yaml.error import MarkedYAMLError  # deferred (ADR 0012)

    if isinstance(error, MarkedYAMLError):
        mark = getattr(error, "problem_mark", None) or getattr(error, "context_mark", None)
        message = _message(str(error.problem or error.context or "the YAML is not valid"))
        if mark is not None:
            line, column = _position(mark)
            return DefinitionError(source, line, column, message)
        return DefinitionError(source, 1, 1, message)
    position = getattr(error, "position", None)
    reason = _message(str(getattr(error, "reason", None) or "the YAML is not valid"))
    if isinstance(position, int):
        line, column = _line_column(text, position)
        return DefinitionError(source, line, column, reason)
    return DefinitionError(source, 1, 1, reason)


def _guarded[R](source: str, text: str, action: Callable[[], R]) -> R:
    """Run a parser or writer step; every failure it raises becomes a `DefinitionError`."""
    from ruamel.yaml.error import YAMLError  # deferred (ADR 0012)

    try:
        return action()
    except DefinitionError:
        raise
    except YAMLError as error:
        raise _from_yaml_error(source, text, error) from error
    except Exception as error:
        raise DefinitionError(source, 1, 1, f"the file cannot be read ({type(error).__name__})") from error


def _scan_events(text: str, source: str) -> None:
    """Refuse every banned construct and structural cap from the parser's events, before a value is built."""
    from ruamel.yaml import YAML  # deferred (ADR 0012)

    scan = _EventScan(source)

    def run() -> None:
        for event in YAML(typ="safe", pure=True).parse(text):
            scan.feed(event)

    _guarded(source, text, run)


def _construct(text: str, source: str) -> CommentedMap:
    from ruamel.yaml import YAML  # deferred (ADR 0012)

    loader = YAML(typ="rt")
    loader.Resolver = _core_resolver()
    loader.preserve_quotes = True
    loader.allow_duplicate_keys = False
    return _guarded(source, text, lambda: loader.load(text))


def _pair(found: Any) -> tuple[int, int] | None:
    if found is None:
        return None
    return found[0] + 1, found[1] + 1


def _header(document: Any, source: str) -> SchemaId:
    from ruamel.yaml.comments import CommentedMap  # deferred (ADR 0012)

    if not isinstance(document, CommentedMap) or len(document) == 0:
        raise DefinitionError(source, 1, 1, "a definition is a mapping whose first key is 'schema'")
    first = next(iter(document))
    key_line, key_column = _pair(document.lc.key(first)) or (1, 1)
    if first != SCHEMA_KEY:
        raise DefinitionError(
            source, key_line, key_column, "the first key must be 'schema: coypu/<kind>/<major>'"
        )
    value = document[first]
    value_line, value_column = _pair(document.lc.value(first)) or (key_line, key_column)
    if not isinstance(value, str):
        raise DefinitionError(
            source, value_line, value_column, "schema must be a string: coypu/<kind>/<major>"
        )
    try:
        return parse_schema_id(value)
    except ValueError:
        raise DefinitionError(
            source,
            value_line,
            value_column,
            f"{_quoted(value)} is not a schema id; write coypu/<kind>/<major>",
        ) from None


def _framing(text: str, source: str) -> tuple[str, str]:
    """The text before the first content line, through `---`, and the `...` line and what follows it."""
    lines = text.splitlines(keepends=True)
    prefix = ""
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped == "" or stripped.startswith("#") or line.startswith("%"):
            continue
        content = line.rstrip("\r\n")
        if _DOCUMENT_START.fullmatch(content.rstrip()):
            prefix = "".join(lines[: index + 1])
        elif content.startswith(("--- ", "---\t")):
            raise DefinitionError(
                source, index + 1, 5, "text after --- is not allowed; start the document on the next line"
            )
        break
    suffix = ""
    for index in range(len(lines) - 1, -1, -1):
        stripped = lines[index].strip()
        if stripped == "" or stripped.startswith("#"):
            continue
        if _DOCUMENT_END.fullmatch(lines[index].rstrip()) and lines[index].startswith("..."):
            suffix = "".join(lines[index:])
        break
    return prefix, suffix


def _detect_layout(document: CommentedMap) -> tuple[int, int, int]:
    """The mapping indent, the sequence indent and the sequence offset, read from the first nested mapping and
    the first sequence under a key. The defaults are 2, 4 and 2."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

    mapping: int | None = None
    sequence: int | None = None
    offset: int | None = None
    queue: list[Any] = [document]
    for node in queue:
        if isinstance(node, CommentedMap):
            for key in node:
                child = node[key]
                if not isinstance(child, CommentedMap | CommentedSeq) or len(child) == 0:
                    continue
                key_column = node.lc.key(key)[1]
                if isinstance(child, CommentedMap) and mapping is None:
                    mapping = child.lc.col - key_column
                if isinstance(child, CommentedSeq) and offset is None:
                    offset = child.lc.col - key_column
                    sequence = child.lc.item(0)[1] - key_column
                queue.append(child)
        elif isinstance(node, CommentedSeq):
            queue.extend(item for item in node if isinstance(item, CommentedMap | CommentedSeq))
    layout = (mapping if mapping is not None else 2, sequence or 4, offset if offset is not None else 2)
    mapping_indent, sequence_indent, offset_indent = layout
    if not (
        1 <= mapping_indent <= 9 and 0 <= offset_indent <= 9 and offset_indent + 2 <= sequence_indent <= 9
    ):
        return _DEFAULT_LAYOUT
    return layout


def _plain(node: Any) -> Any:
    from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)
    from ruamel.yaml.scalarbool import ScalarBoolean

    if isinstance(node, CommentedMap):
        return {str(key): _plain(value) for key, value in node.items()}
    if isinstance(node, CommentedSeq):
        return [_plain(item) for item in node]
    if node is None:
        return None
    if isinstance(node, bool | ScalarBoolean):
        return bool(node)
    if isinstance(node, int):
        return int(node)
    if isinstance(node, float):
        return float(node)
    if isinstance(node, str):
        return str(node)
    raise TypeError(f"an unexpected node of type {type(node).__name__}")


def load(text: str, *, source: str) -> Definition:
    """Read one definition from `text`. Every banned construct and cap is refused with its line.

    `source` is the label used in error messages, such as a file name; the loader never opens a file itself.
    """
    if not isinstance(text, str):
        raise TypeError("a definition is text")
    text = text.removeprefix("\ufeff")
    _prescan(text, source)
    text = text.replace("\r\n", "\n")
    if not text.strip():
        raise DefinitionError(source, 1, 1, "the file is empty")
    _scan_events(text, source)
    document = _construct(text, source)
    schema = _header(document, source)
    prefix, suffix = _framing(text, source)
    return Definition(
        source=source,
        schema=schema,
        document=document,
        prefix=prefix,
        suffix=suffix,
        layout=_detect_layout(document),
    )


def dump_document(definition: Definition, document: CommentedMap) -> str:
    """The text of `document` with the definition's header and trailer around it."""
    stream = io.StringIO()
    _guarded(definition.source, "", lambda: _writer(definition.layout).dump(document, stream))
    return definition.prefix + stream.getvalue() + definition.suffix


def dump(definition: Definition) -> str:
    """Write a definition back. Comments, order, the header, `---`, directives and the indentation are
    kept."""
    return dump_document(definition, definition.document)


def locate(document: Any, path: Sequence[str | int], *, at_key: bool = False) -> tuple[int, int]:
    """The 1-based line and column of the node at `path`. When the path does not exist, the deepest node that
    does. With `at_key`, the last segment's key is the position, rather than its value."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq  # deferred (ADR 0012)

    line, column = 1, 1
    if isinstance(document, CommentedMap | CommentedSeq) and document.lc.line is not None:
        line, column = document.lc.line + 1, document.lc.col + 1
    node = document
    segments = list(path)
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        found: tuple[int, int] | None
        if isinstance(node, CommentedMap) and segment in node:
            found = _pair(node.lc.key(segment) if last and at_key else node.lc.value(segment))
            node = node[segment]
        elif isinstance(node, CommentedSeq) and str(segment).isdecimal() and int(segment) < len(node):
            found = _pair(node.lc.item(int(segment)))
            node = node[int(segment)]
        else:
            break
        if found is not None:
            line, column = found
    return line, column
