"""The MCP tool table: which protocol methods the server exposes, their JSON Schemas and how a result reaches
the model (ADR 0010, decision 6 as amended on 2026-12-03).

A method outside this table is not exposed, whatever its stability. Blobs are listed by name and size,
never sent. The schema of a tool is the method's msgspec params type, with every `$ref` inlined.
"""

from __future__ import annotations

import copy
import functools
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import msgspec
from jsonschema import Draft202012Validator
from mcp_types import Tool, ToolAnnotations

from coypu_protocol.messages import METHODS, BlobRef, MethodSpec, Stability

EXPERIMENTAL_SUFFIX = " (experimental API)"
RESULT_LIMIT = 100_000  # characters of tool text returned before the rest is cut (acceptance 8)
BLOBS_OMITTED = "blobs_omitted"
HOME_MARK = "~"
HOME_SCRUBBED = frozenset({"plugins_list"})  # results that name installed files: the home folder is hidden
OPEN_WORLD_READS = frozenset({"project_open"})  # read tools that may reach beyond the server's own state
# A tool whose name is not its method's: the screenshot, whose method is `view.capture` (T-146, Part B).
IMAGE_TOOLS = frozenset({"view_screenshot"})
IMAGE_MIME = "image/png"
IMAGE_LIMIT_BYTES = 16 * 1024 * 1024  # the backend's limit on a PNG: an image is not cut as text is
# Tools that need the app to be attached: they capture its view, which only the app has (T-146, Part B).
APP_TOOLS = frozenset({"view_screenshot"})
_DEFS = "$defs"
_REF_PREFIX = "#/$defs/"
_NOT_SCHEMA = frozenset({"$ref", _DEFS, "$schema"})
_MAX_DEPTH = 64


@dataclass(frozen=True)
class ToolSpec:
    tool: str  # the MCP tool name: the method name with "." replaced by "_"
    method: str  # the protocol method
    writes: bool  # needs --allow-writes
    summary: str  # the tool description's first line, written for an AI reader; ends with the suffix


_METHOD_BY_NAME: dict[str, MethodSpec] = {spec.name: spec for spec in METHODS}

# The argument that narrows a result the server would otherwise cut (named in the cut notice).
NARROWED_BY: dict[str, str] = {
    "crs_search": "the `limit` argument",
    "alignment_ground_profile": "the `station_from` and `station_to` arguments",
}


def _spec(tool: str, method: str, writes: bool, text: str) -> ToolSpec:
    protocol = _METHOD_BY_NAME[method]
    summary = text + (EXPERIMENTAL_SUFFIX if protocol.stability is Stability.EXPERIMENTAL else "")
    if tool != method.replace(".", "_") and tool not in IMAGE_TOOLS:
        raise ValueError(f"tool '{tool}' must be named after its method '{method}'")
    return ToolSpec(tool=tool, method=method, writes=writes, summary=summary)


READ_TOOLS: tuple[ToolSpec, ...] = (
    _spec(
        "project_get",
        "project.get",
        False,
        "Return the open project: its CRS, base point, alignments, name, path and whether it has unsaved "
        "changes. Fails with E_NO_PROJECT until a project is opened or created.",
    ),
    _spec(
        "source_list",
        "source.list",
        False,
        "List the data sources of the open project with their kind, name, format, object count and licence.",
    ),
    _spec("source_get", "source.get", False, "Return one data source's dataset record by its source_id."),
    _spec(
        "run_list",
        "run.list",
        False,
        "List the kinematic runs of the open project with their stations, durations, stops and warnings.",
    ),
    _spec(
        "run_get",
        "run.get",
        False,
        "Return one kinematic run's summary and stops by its run_id. Its sampled columns are binary and are "
        "listed by name and size, not sent.",
    ),
    _spec(
        "alignment_ground_profile",
        "alignment.ground_profile",
        False,
        "Sample the ground line and the cut and fill volumes under one alignment. Returns the scalars and "
        "flags; the sampled arrays are listed by name and size, not sent.",
    ),
    _spec(
        "catalogue_vehicles",
        "catalogue.vehicles",
        False,
        "List the vehicle specifications of the built-in catalogue, with their keys and dynamics.",
    ),
    _spec(
        "crs_search",
        "crs.search",
        False,
        "Search the coordinate reference systems by an EPSG code or words of a name.",
    ),
    _spec(
        "import_formats",
        "import.formats",
        False,
        "List the file formats the importer reads, with their readers and online providers.",
    ),
    _spec(
        "import_inspect",
        "import.inspect",
        False,
        "Read a file's metadata (format, extent, object counts, CRS hints) without importing it. An online "
        "provider (`provider`, with `query`) needs --allow-writes: it reaches the network and writes the "
        "provider cache.",
    ),
    _spec(
        "plugins_list",
        "plugins.list",
        False,
        "List the backend's reader and provider plugins with their version and load state.",
    ),
    _spec(
        "view_screenshot",
        "view.capture",
        False,
        "Capture the 3D view of the app the user has open, as a PNG image you can look at. Without "
        "include_ui it is the 3D view only; with it, the whole app window. It needs the app running: in a "
        "private session, with no app attached, it fails. It never changes the view.",
    ),
    # In a private session these two replace only the assistant's private project. In a session joined to the
    # app's (Part C) they would replace the app's project, so visible_tools moves them behind --allow-writes.
    _spec(
        "project_open",
        "project.open",
        False,
        "Open a saved .coypub project file for reading, as the assistant's private project, replacing that "
        "private project. It takes no lock, so it never blocks the app, and its changes are refused. It "
        "never "
        "changes the project open in the app or a file of yours. It may fetch the project's online sources "
        "again, and it keeps its working copies in a private store.",
    ),
    _spec(
        "project_new",
        "project.new",
        False,
        "Replace the assistant's private working project with an empty one. It never changes the project "
        "open in the app or a file of yours.",
    ),
)

WRITE_TOOLS: tuple[ToolSpec, ...] = (
    _spec(
        "project_save",
        "project.save",
        True,
        "Save the open project to a .coypub file: its own file, or a new path given as absolute.",
    ),
    _spec(
        "import_run",
        "import.run",
        True,
        "Import terrain, imagery or other data files, or an online provider's data, as a project source.",
    ),
    _spec(
        "import_landxml", "import.landxml", True, "Import the alignments of a LandXML file into the project."
    ),
    _spec(
        "import_coypu",
        "import.coypu",
        True,
        "Import a COYPU .coypu bundle: its alignments, runs, stops and trainsets.",
    ),
    _spec(
        "source_update",
        "source.update",
        True,
        "Rename a data source or change its attribution, licence, surface-model flag or visibility.",
    ),
    _spec(
        "source_remove",
        "source.remove",
        True,
        "Remove a data source from the open project. Its file on disk is untouched until the next save.",
    ),
    _spec(
        "alignment_update",
        "alignment.update",
        True,
        "Rename an alignment or change its profile-idealised flag.",
    ),
    _spec(
        "alignment_envelope",
        "alignment.envelope",
        True,
        "Write the corridor envelope of the project's alignments to an absolute file outside the repository, "
        "as GeoJSON or Shapefile.",
    ),
    _spec(
        "trainset_create",
        "trainset.create",
        True,
        "Create a trainset from a catalogue specification key and a number of units.",
    ),
)

ALL_TOOLS: tuple[ToolSpec, ...] = READ_TOOLS + WRITE_TOOLS
DESTRUCTIVE_WRITES = frozenset({"source_remove"})
# Tools that replace the project: harmless in a private session, but in a session joined to the app's they
# replace the project the user has open, so they need --allow-writes there (T-146, Part C).
JOINED_GATED = frozenset({"project_open", "project_new"})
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
    return next((spec for spec in ALL_TOOLS if spec.tool == name), None)


def needs_writes(spec: ToolSpec, joined: bool) -> bool:
    """True when calling `spec` in this session changes the app's project or files, so --allow-writes is
    needed."""
    return spec.writes or (joined and spec.tool in JOINED_GATED)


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


def describe(spec: ToolSpec, joined: bool = False) -> Tool:
    protocol = _METHOD_BY_NAME[spec.method]
    summary = spec.summary
    if joined and spec.tool in JOINED_GATED:
        suffix = EXPERIMENTAL_SUFFIX if protocol.stability is Stability.EXPERIMENTAL else ""
        summary = JOINED_SUMMARY[spec.tool] + suffix
    description = f"{summary}\nBackend method {spec.method}: {protocol.summary}"
    if needs_writes(spec, joined):
        destructive = spec.tool in DESTRUCTIVE_WRITES or (joined and spec.tool in JOINED_GATED)
        annotations = ToolAnnotations(read_only_hint=False, destructive_hint=True if destructive else None)
    else:
        annotations = ToolAnnotations(read_only_hint=True, open_world_hint=spec.tool in OPEN_WORLD_READS)
    return Tool(
        name=spec.tool,
        description=description,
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
