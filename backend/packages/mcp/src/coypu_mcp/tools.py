"""The MCP tool table: which protocol methods the server exposes, their JSON Schemas and how a result reaches
the model (ADR 0010, decision 6, as amended by ADR 0028 §4).

The table is generated from the protocol's method registry: every method is a tool unless `EXCLUDED`
(`exclusions.py`) names it, and an `internal` method never is. A tool's schema is the method's msgspec params
type, with every `$ref` inlined; its description is the method's summary, or a curated text from
`SUMMARY_OVERRIDES`. Blobs are listed by name and size, never sent.
"""

from __future__ import annotations

import copy
import functools
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import msgspec
from jsonschema import Draft202012Validator
from mcp_types import Tool, ToolAnnotations

from coypu_mcp.exclusions import EXCLUDED
from coypu_protocol.messages import METHODS, BlobRef, MethodSpec, Stability

EXPERIMENTAL_SUFFIX = " (experimental API)"
RESULT_LIMIT = 100_000  # characters of tool text returned before the rest is cut (acceptance 8)
DESCRIPTION_LIMIT = 1_000  # characters of a tool's description; a longer summary is cut at a sentence's end
CUT_POINTER = " [Cut here: docs/mcp.md says where the full text is.]"
BLOBS_OMITTED = "blobs_omitted"
HOME_MARK = "~"
HOME_SCRUBBED = frozenset({"plugins_list"})  # results that name installed files: the home folder is hidden
OPEN_WORLD_READS = frozenset({"project_open"})  # read tools that may reach beyond the server's own state
# A tool whose name is not its method's: the screenshot, whose method is `view.capture` (T-146, Part B).
IMAGE_TOOL_NAMES: Final[Mapping[str, str]] = {"view.capture": "view_screenshot"}
IMAGE_TOOLS = frozenset(IMAGE_TOOL_NAMES.values())
IMAGE_MIME = "image/png"
IMAGE_LIMIT_BYTES = 16 * 1024 * 1024  # the backend's limit on a PNG: an image is not cut as text is
# Tools that need the app to be attached: they capture its view, which only the app has (T-146, Part B).
APP_TOOLS = frozenset({"view_screenshot"})
_DEFS = "$defs"
_REF_PREFIX = "#/$defs/"
_NOT_SCHEMA = frozenset({"$ref", _DEFS, "$schema"})
_MAX_DEPTH = 64
_DESTRUCTIVE_VERBS = frozenset({"delete", "remove"})


@dataclass(frozen=True)
class ToolSpec:
    tool: str  # the MCP tool name: the method name with "." replaced by "_"
    method: str  # the protocol method
    writes: bool  # needs --allow-writes
    summary: str  # the override text or the method's summary, written for an AI reader; ends with the suffix


_METHOD_BY_NAME: dict[str, MethodSpec] = {spec.name: spec for spec in METHODS}

# The argument that narrows a result the server would otherwise cut (named in the cut notice).
NARROWED_BY: dict[str, str] = {
    "crs_search": "the `limit` argument",
    "alignment_ground_profile": "the `station_from` and `station_to` arguments",
}

SUMMARY_OVERRIDES: Final[Mapping[str, str]] = {
    "project.get": (
        "Return the open project: its CRS, base point, alignments, name, path and whether it has unsaved "
        "changes. Fails with E_NO_PROJECT until a project is opened or created."
    ),
    "source.list": (
        "List the data sources of the open project with their kind, name, format, object count and licence."
    ),
    "source.get": "Return one data source's dataset record by its source_id.",
    "run.list": (
        "List the kinematic runs of the open project with their stations, durations, stops and warnings."
    ),
    "run.get": (
        "Return one kinematic run's summary and stops by its run_id. Its sampled columns are binary and are "
        "listed by name and size, not sent."
    ),
    "alignment.ground_profile": (
        "Sample the ground line and the cut and fill volumes under one alignment. Returns the scalars and "
        "flags; the sampled arrays are listed by name and size, not sent."
    ),
    "catalogue.vehicles": (
        "List the vehicle specifications of the built-in catalogue, with their keys and dynamics."
    ),
    "crs.search": "Search the coordinate reference systems by an EPSG code or words of a name.",
    "import.formats": "List the file formats the importer reads, with their readers and online providers.",
    "import.inspect": (
        "Read a file's metadata (format, extent, object counts, CRS hints) without importing it. An online "
        "provider (`provider`, with `query`) needs --allow-writes: it reaches the network and writes the "
        "provider cache."
    ),
    "plugins.list": "List the backend's reader and provider plugins with their version and load state.",
    "view.capture": (
        "Capture the 3D view of the app the user has open, as a PNG image you can look at. Without "
        "include_ui it is the 3D view only; with it, the whole app window. It needs the app running: in a "
        "private session, with no app attached, it fails. It never changes the view."
    ),
    # In a private session these two replace only the assistant's private project. In a session joined to the
    # app's (Part C) they would replace the app's project, so visible_tools moves them behind --allow-writes.
    "project.open": (
        "Open a saved .coypub project file for reading, as the assistant's private project, replacing that "
        "private project. It takes no lock, so it never blocks the app, and its changes are refused. It "
        "never "
        "changes the project open in the app or a file of yours. It may fetch the project's online sources "
        "again, and it keeps its working copies in a private store."
    ),
    "project.new": (
        "Replace the assistant's private working project with an empty one. It never changes the project "
        "open in the app or a file of yours."
    ),
    "project.save": (
        "Save the open project to a .coypub file: its own file, or a new path given as absolute. A file that "
        "another program replaced meanwhile is not overwritten: ask the user before you pass `overwrite`."
    ),
    "import.run": (
        "Import terrain, imagery or other data files, or an online provider's data, as a project source."
    ),
    "import.landxml": "Import the alignments of a LandXML file into the project.",
    "import.coypu": "Import a COYPU .coypu bundle: its alignments, runs, stops and trainsets.",
    "source.update": (
        "Rename a data source or change its attribution, licence, surface-model flag or visibility."
    ),
    "source.remove": (
        "Remove a data source from the open project. Its file on disk is untouched until the next save."
    ),
    "alignment.update": "Rename an alignment or change its profile-idealised flag.",
    "alignment.envelope": (
        "Write the corridor envelope of the project's alignments to an absolute file outside the repository, "
        "as GeoJSON or Shapefile."
    ),
    "trainset.create": "Create a trainset from a catalogue specification key and a number of units.",
    "job.cancel": (
        "Cancel a request of this session by the `job_id` it was sent with. This server sends one request "
        "at a time and waits for its answer, so a cancel reaches the backend only after the request it "
        "names has ended: it cannot stop the assistant's own job yet, and then answers `cancelled` false."
    ),
}
"""The curated descriptions, by method, written for an AI reader. A method without one uses its summary."""

PRIVATE_SESSION_READS: Final = frozenset({"project.open", "project.new"})
"""The methods that change state but are read tools: in a private session they replace only the assistant's
private project, never the app's or a file. In a session joined to the app's, `JOINED_GATED` makes them write
tools."""


def tool_name(method: str) -> str:
    """The tool of a method: its name with "." replaced by "_", or the image tool's own name."""
    return IMAGE_TOOL_NAMES.get(method, method.replace(".", "_"))


def method_writes(spec: MethodSpec) -> bool:
    """Whether the method's tool needs --allow-writes: it changes state, writes a file or runs a program, as
    a read-scope connection is refused it (ADR 0010, decision 3). `PRIVATE_SESSION_READS` are the
    exception."""
    if spec.name in PRIVATE_SESSION_READS:
        return False
    return spec.mutates or "file_write" in spec.effects or "process_run" in spec.effects


def build_tools(
    methods: Iterable[MethodSpec],
    *,
    excluded: Mapping[str, str] = EXCLUDED,
    overrides: Mapping[str, str] = SUMMARY_OVERRIDES,
) -> tuple[ToolSpec, ...]:
    """The tool table of `methods`, in their order: every method that is not excluded and not `internal`."""
    table: list[ToolSpec] = []
    for spec in methods:
        if spec.name in excluded or spec.stability is Stability.INTERNAL:
            continue
        suffix = EXPERIMENTAL_SUFFIX if spec.stability is Stability.EXPERIMENTAL else ""
        table.append(
            ToolSpec(
                tool=tool_name(spec.name),
                method=spec.name,
                writes=method_writes(spec),
                summary=overrides.get(spec.name, spec.summary) + suffix,
            )
        )
    return tuple(table)


_GENERATED: tuple[ToolSpec, ...] = build_tools(METHODS)
READ_TOOLS: tuple[ToolSpec, ...] = tuple(spec for spec in _GENERATED if not spec.writes)
WRITE_TOOLS: tuple[ToolSpec, ...] = tuple(spec for spec in _GENERATED if spec.writes)
ALL_TOOLS: tuple[ToolSpec, ...] = READ_TOOLS + WRITE_TOOLS
DESTRUCTIVE_WRITES = frozenset(
    spec.tool for spec in WRITE_TOOLS if spec.method.rpartition(".")[2] in _DESTRUCTIVE_VERBS
)
# Tools that replace the project: harmless in a private session, but in a session joined to the app's they
# replace the project the user has open, so they need --allow-writes there (T-146, Part C).
JOINED_GATED = frozenset(tool_name(method) for method in PRIVATE_SESSION_READS)
JOINED_SUMMARY: dict[str, str] = {
    "project_open": (
        "Open a saved .coypub project file in the app, replacing the project open there. It reads the file "
        "and may fetch the project's online sources again. It is refused while the app's project has unsaved "
        "changes: the user must save that project in the app first."
    ),
    "project_new": (
        "Replace the project open in the app with an empty one. It is refused while the app's project has "
        "unsaved changes: the user must save that project in the app first."
    ),
}
_JOINED_TOOLS = tuple(spec for spec in READ_TOOLS if spec.tool in JOINED_GATED)
_TOOL_BY_NAME: dict[str, ToolSpec] = {spec.tool: spec for spec in ALL_TOOLS}


def visible_tools(allow_writes: bool, joined: bool = False) -> tuple[ToolSpec, ...]:
    """The tools listed for a session: in a private session the read table, plus the write table with
    --allow-writes; in a session joined to the app's, the project-replacing tools are write tools."""
    if not joined:
        return ALL_TOOLS if allow_writes else READ_TOOLS
    base = tuple(spec for spec in READ_TOOLS if spec.tool not in JOINED_GATED)
    if not allow_writes:
        return base
    return base + _JOINED_TOOLS + WRITE_TOOLS


def tool_named(name: str) -> ToolSpec | None:
    return _TOOL_BY_NAME.get(name)


def needs_writes(spec: ToolSpec, joined: bool) -> bool:
    """True when calling `spec` in this session changes the app's project or files, so --allow-writes is
    needed."""
    return spec.writes or (joined and spec.tool in JOINED_GATED)


def destructive(spec: ToolSpec, joined: bool) -> bool:
    """True when the tool deletes or removes, or, in a joined session, replaces the app's project."""
    return spec.tool in DESTRUCTIVE_WRITES or (joined and spec.tool in JOINED_GATED)


# A read tool's arguments that reach beyond the server's own state: an online provider is fetched over the
# network and its cache is written, so they need --allow-writes even though the tool is listed without it.
GATED_ARGUMENTS: dict[str, frozenset[str]] = {"import_inspect": frozenset({"provider", "query"})}


def gated_argument_refusal(tool: str, arguments: Mapping[str, Any], allow_writes: bool) -> str | None:
    """The refusal for a gated argument used without --allow-writes, or None when the call may proceed."""
    if allow_writes:
        return None
    used = sorted(name for name in GATED_ARGUMENTS.get(tool, frozenset()) if arguments.get(name) is not None)
    if not used:
        return None
    named = " and ".join(f"'{name}'" for name in used)
    return (
        f"'{tool}' with {named} reaches an online provider and writes its cache; start coypu-builder-mcp "
        "with --allow-writes to enable it for this session"
    )


def scrub_home(value: Any, home: str) -> Any:
    """`value` with the home folder replaced by `~` in every string, so an installed file's path does not name
    the user's account. A match ends at a path separator or at the end of the string."""
    if not home:
        return value
    spellings = {home, home.replace("\\", "/"), home.replace("/", "\\")}
    alternatives = "|".join(re.escape(text) for text in sorted(spellings, key=len, reverse=True))
    pattern = re.compile(rf"(?:{alternatives})(?=[\\/]|\Z)", re.IGNORECASE)

    def walk(node: Any) -> Any:
        if isinstance(node, str):
            return pattern.sub(HOME_MARK, node)
        if isinstance(node, dict):
            return {key: walk(item) for key, item in node.items()}
        if isinstance(node, list):
            return [walk(item) for item in node]
        return node

    return walk(value)


def _is_discriminator(key: str, value: Any) -> bool:
    """msgspec's OpenAPI `discriminator` keyword (a mapping to `#/$defs/` names) is not JSON Schema."""
    return key == "discriminator" and isinstance(value, dict) and "propertyName" in value


def _inline(node: Any, defs: Mapping[str, Any], depth: int) -> Any:
    if depth > _MAX_DEPTH:
        raise ValueError("a params type nests too deeply to inline")
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str):
            if not ref.startswith(_REF_PREFIX) or ref[len(_REF_PREFIX) :] not in defs:
                raise ValueError(f"unresolvable schema reference {ref!r}")
            target = _inline(copy.deepcopy(defs[ref[len(_REF_PREFIX) :]]), defs, depth + 1)
            extra = {k: _inline(v, defs, depth + 1) for k, v in node.items() if k not in _NOT_SCHEMA}
            return {**target, **extra}
        return {
            k: _inline(v, defs, depth + 1)
            for k, v in node.items()
            if k not in _NOT_SCHEMA and not _is_discriminator(k, v)
        }
    if isinstance(node, list):
        return [_inline(item, defs, depth + 1) for item in node]
    return node


@functools.cache
def params_schema(method: str) -> dict[str, Any]:
    """The JSON Schema of a method's params: `msgspec.json.schema` with every reference inlined."""
    spec = _METHOD_BY_NAME[method]
    if spec.params is None:
        return {"type": "object", "properties": {}}
    raw = msgspec.json.schema(spec.params)
    schema = _inline(raw, raw.get(_DEFS, {}), 0)
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    return schema


def argument_problem(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> str | None:
    """The first three problems with `arguments`, each naming its field, or None when they are valid."""
    errors = list(Draft202012Validator(schema).iter_errors(dict(arguments)))
    if not errors:
        return None
    parts = []
    for error in errors[:3]:
        field = ".".join(str(part) for part in error.absolute_path) or "arguments"
        parts.append(f"{field}: {error.message}")
    return "invalid arguments: " + "; ".join(parts)


_SENTENCE_GAP = re.compile(r"(?<=[.!?])\s+")
_ABBREVIATIONS = ("e.g.", "i.e.")


def cut_at_sentence(text: str, room: int) -> str:
    """`text` when it fits in `room` characters, else its longest run of whole sentences that fits; "" when
    not even its first sentence does."""
    if len(text) <= room:
        return text
    best = ""
    for gap in _SENTENCE_GAP.finditer(text):
        end = gap.start()
        if end > room:
            break
        if not text[:end].endswith(_ABBREVIATIONS):
            best = text[:end]
    return best


def effects_sentence(spec: MethodSpec) -> str:
    """The sentence that says a method writes files or runs a program on the backend's machine, or ""."""
    files = "file_write" in spec.effects
    program = "process_run" in spec.effects
    if files and program:
        return "It writes files and runs a program on the backend's machine."
    if files:
        return "It writes files."
    if program:
        return "It runs a program on the backend's machine."
    return ""


def description_of(spec: ToolSpec, joined: bool = False) -> str:
    """The tool's description, at most `DESCRIPTION_LIMIT` characters: its summary with the stability suffix,
    the effects sentence, and the method with its stability. A curated text is followed by the method's own
    summary; a generated one holds that summary once. The summary is cut at a sentence's end when the whole
    does not fit, and `CUT_POINTER` says where the rest is."""
    protocol = _METHOD_BY_NAME[spec.method]
    suffix = EXPERIMENTAL_SUFFIX if protocol.stability is Stability.EXPERIMENTAL else ""
    head = spec.summary
    if joined and spec.tool in JOINED_GATED:
        head = JOINED_SUMMARY[spec.tool] + suffix
    effects = effects_sentence(protocol)
    method_line = f"Backend method {spec.method} ({protocol.stability.value})"
    if spec.method in SUMMARY_OVERRIDES:
        prefix = "\n".join(part for part in (head, effects, method_line) if part) + ": "
        body, postfix = protocol.summary, ""
    else:
        prefix, body = "", head.removesuffix(suffix)
        postfix = suffix + "".join(f"\n{part}" for part in (effects, method_line + ".") if part)
    if len(prefix) + len(body) + len(postfix) <= DESCRIPTION_LIMIT:
        return prefix + body + postfix
    room = DESCRIPTION_LIMIT - len(prefix) - len(postfix) - len(CUT_POINTER)
    return prefix + cut_at_sentence(body, room) + CUT_POINTER + postfix


def describe(spec: ToolSpec, joined: bool = False) -> Tool:
    if needs_writes(spec, joined):
        annotations = ToolAnnotations(
            read_only_hint=False, destructive_hint=True if destructive(spec, joined) else None
        )
    else:
        annotations = ToolAnnotations(read_only_hint=True, open_world_hint=spec.tool in OPEN_WORLD_READS)
    return Tool(
        name=spec.tool,
        description=description_of(spec, joined),
        input_schema=copy.deepcopy(params_schema(spec.method)),
        annotations=annotations,
    )


def blob_listing(blobs: Iterable[BlobRef]) -> list[dict[str, Any]]:
    return [
        {"name": ref.name, "dtype": ref.dtype, "shape": list(ref.shape), "bytes": ref.length} for ref in blobs
    ]


def _unchanged(text: str) -> str:
    return text


def render_result(
    result: Mapping[str, Any],
    blobs: Sequence[BlobRef],
    tool: str,
    redact: Callable[[str], str] = _unchanged,
    home: str | None = None,
) -> str:
    """The tool text: the protocol result as JSON with sorted keys, its blobs listed and not sent, its home
    folder hidden where the tool names installed files, redacted, and cut at `RESULT_LIMIT` characters with a
    final line that says how many were left out."""
    body: dict[str, Any] = dict(result)
    if tool in HOME_SCRUBBED:
        body = scrub_home(body, str(Path.home()) if home is None else home)
    if blobs:
        body[BLOBS_OMITTED] = blob_listing(blobs)
    text = redact(json.dumps(body, sort_keys=True, indent=2, ensure_ascii=False))
    return cut_text(text, NARROWED_BY.get(tool))


def cut_text(text: str, narrowed_by: str | None) -> str:
    if len(text) <= RESULT_LIMIT:
        return text
    left = len(text) - RESULT_LIMIT
    if narrowed_by is None:
        hint = "no argument narrows this result"
    else:
        hint = f"narrow it with {narrowed_by}"
    return f"{text[:RESULT_LIMIT]}\n[cut: {left} characters left out; {hint}]"
