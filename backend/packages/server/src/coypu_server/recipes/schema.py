"""The build recipe `coypu/build/1` (ADR 0028 §1): its schema, its static checks and the methods it may not
name.

A recipe is a definition file (ADR 0016): `load` reads it with the restricted YAML loader, `Schema.validate`
checks it against `build_1.schema.json`, and this module checks what a schema cannot: the methods named, the
symbols each reference needs, the paths that leave the recipe's folder and the variables they need. Every
refusal is a `RecipeError`, which names its key and its line. Nothing here runs a command.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_kernel.messages import MessageError, render
from coypu_params import DefinitionError, Schema, load
from coypu_params.loader import Definition, locate
from coypu_protocol.messages import METHODS
from coypu_server.message_keys import MESSAGES
from coypu_server.recipes.exports import EXPORTS

SCHEMA_ID: Final = "coypu/build/1"
DATA_VARIABLE: Final = "COYPU_DATA"
DATA_PREFIX: Final = "${COYPU_DATA}"
SYMBOL: Final = re.compile(r"[a-z][a-z0-9_]*")
REFERENCE: Final = re.compile(r"\$([a-z][a-z0-9_]*)(?:\.([A-Za-z_][A-Za-z0-9_]*)|#([0-9]+)(x?))?")
"""`$symbol`, `$symbol.field`, or `$symbol#n` (`#nx` in hex form): the n-th id the step made, from 0, which
`history.export_recipe` writes for a step that made several (T-231 B)."""
COPY_SEPARATOR: Final = "/"
BASE_SYMBOL: Final = "base"
"""The symbol every recipe has before its first step: `$base` is the project's Base variant, which the project
makes and no step does (T-231 B). A step may not name itself `base`."""


def references(value: str) -> list[re.Match[str]] | None:
    """The references a whole string is made of: one, or a chain `$variant/$row` naming a variant's copy of a
    design row (`$a/$b/$c` is the copy, in `$a`, of the copy of `$c` in `$b`); None for other text."""
    found = [REFERENCE.fullmatch(part) for part in value.split(COPY_SEPARATOR)]
    if any(match is None for match in found):
        return None
    return [match for match in found if match is not None]


STEP_KEYS: Final = frozenset({"as", "wait"})
TEXT_PARAMETER: Final = re.compile(r"(?:^|_)text$")
"""A `{file}` reference for a parameter whose name ends in `text` (or is `text`) takes the file's text; any
other takes the file's absolute path (the method's parameter type decides, ADR 0028 §1)."""

RECIPE_EXCLUDED: Final[Mapping[str, str]] = {
    "session.hello": "session control: a connection says hello, and a recipe has no connection",
    "session.ping": "session control: a connection's keep-alive",
    "job.cancel": "session control: it stops a job of a connection",
    "project.new": "the recipe's `project` header makes the project",
    "project.open": "the runner opens the project it builds, and a recipe does not open another",
    "project.save": "a file write: the runner saves the project it builds",
    "project.close": "session control: the app ends its project, and the runner its own",  # T-326
    "recovery.list": "session control: the app's own copies of unsaved work",  # T-326
    "recovery.open": "session control: the app's own copies of unsaved work",  # T-326
    "recovery.delete": "a file write: the app's own copies of unsaved work",  # T-326
    "alignment.envelope": "a file write: an export, named under `exports`",
    "design.export_landxml": "a file write: an export, named under `exports`",
    "design.export_csv": "a file write: an export, named under `exports`",
    "drawing.export": "a file write: an export, named under `exports`",  # T-220
    "ifc.export": "a file write: an export, named under `exports`",
    "gltf.export": "a file write: an export, named under `exports`",
    "export.model_dxf": "a file write: an export, named under `exports`",  # T-283
    "review.export_bcf": "a file write: an export, named under `exports`",
    "report.export": "a file write: an export, named under `exports`",
    "checks.export_report": "a file write: the app or the command line writes it from the project",  # T-293
    "timetable.export": "a file write: the app writes it from the project",  # T-311
    "design.export_setting_out": "a file write: the app writes it from the project",  # T-309
    "project.pack": "a file write: the app or the command line writes it from the project",  # T-312
    "reference.set_root": "a file write: this computer's settings, which are not part of a project",  # T-312
    "history.export_recipe": "a file write: the history written as a recipe, which a recipe does not repeat",
    "history.goto": "moves the history cursor: a recipe is a forward run of commands",
    "history.undo": "moves the history cursor: a recipe is a forward run of commands",
    "history.redo": "moves the history cursor: a recipe is a forward run of commands",
    "view.capture": "the client's own view capture, a binary display read",
    "view.capture_result": "the client's own view capture, a binary display read",
    "alignment.frame_table": "a binary display read for the client's interpolation",
    "alignment.track_mesh": "a binary display read: a mesh for the client",
    "alignment.ground_profile": "a binary display read: a profile for the client",
    "terrain.tile": "a binary display read: a terrain tile for the client",
    "context.tile": "a binary display read: a context tile for the client",
    "context.mesh": "a binary display read: a context mesh for the client",
    "basemap.get": "a binary display read: a basemap image for the client",
    "dxf.preview": "a binary display read: a drawing's picture for the client, before its import",
    "imagery.tile": "a binary display read: an imagery tile for the client",
    "speeds.get": "a binary display read: the speed tables for the client",
    "run.get": "a binary display read: a computed run for the client",
    "design.get": "a binary display read: the design's geometry for the client",
    "design.preview": "a binary display read: a preview of an edit, which changes nothing",
    "object.preview": "a binary display read: a preview of a placement, which changes nothing",
    "object.mesh": "a binary display read: an object's mesh for the client",
    "object.instances": "a binary display read: the instances of an object for the client",
    "structure.preview": "a binary display read: a preview of a structure, which changes nothing",
    "structure.mesh": "a binary display read: a structure's mesh for the client",
    "junction.preview": "a binary display read: a preview of a junction, which changes nothing",
    "junction.mesh": "a binary display read: a junction's mesh for the client",
    "generator.preview": "a binary display read: a preview of a generator, which changes nothing",
    "generator.mesh": "a binary display read: a generator's mesh for the client",
    "assembly.preview": "a binary display read: a preview of an assembly, which changes nothing",
    # T-236 A: the offline render and its encode write files through the user's own Blender or FFmpeg
    "render.offline": "a file write: pictures rendered by the user's Blender, not part of the build",
    "render.encode": "a file write: a video encoded by the user's Blender or FFmpeg, not part of the build",
}
"""The methods a recipe may not name, each with its reason (ADR 0028 §4 and the T-231 contract A2): the
session control, the file writes (exports go under `exports`), the client's own events, and the binary reads
the client draws."""

_METHOD_NAMES: Final = frozenset(spec.name for spec in METHODS)


class RecipeError(MessageError):
    """A recipe that breaks the rules of `coypu/build/1`: its key, its named values, and its line."""

    def __init__(self, key: str, args: Mapping[str, Any], *, source: str, line: int, column: int = 1) -> None:
        super().__init__(key, args, render(MESSAGES, key, args))
        self.source = source
        self.line = line
        self.column = column

    def __str__(self) -> str:
        return f"{self.source}:{self.line}:{self.column}: {self.message}"


class InvalidRecipe(Exception):
    """A recipe the definition language refuses (a syntax, cap or schema failure), with its source and
    line."""


@dataclass(frozen=True)
class Project:
    name: str
    crs: str
    base_point: tuple[float, float, float] | None  # None is `auto`: the first imported alignment's point
    template: str | None


@dataclass(frozen=True)
class Step:
    index: int  # 1-based
    line: int
    method: str
    params: dict[str, Any]
    symbol: str | None  # the `as` name, the id the step creates is `$symbol`
    wait: bool


@dataclass(frozen=True)
class Export:
    index: int
    line: int
    kind: str
    raw: dict[str, Any]  # the options as written; references resolve when the export runs
    options: msgspec.Struct  # the options checked against the export's type


@dataclass(frozen=True)
class Recipe:
    source: str
    folder: Path
    text: str
    project: Project
    steps: tuple[Step, ...]
    exports: tuple[Export, ...]


@lru_cache(maxsize=1)
def registry() -> Schema:
    """The schema registry of the recipe kinds, built once (ADR 0016 §3)."""
    text = resources.files("coypu_server.recipes").joinpath("build_1.schema.json").read_text(encoding="utf-8")
    schema = Schema()
    schema.register("build", 1, json.loads(text))
    return schema


def _refuse(
    key: str, args: Mapping[str, Any], definition: Definition, segments: tuple[str | int, ...]
) -> RecipeError:
    line, column = locate(definition.document, segments, at_key=True)
    return RecipeError(key, args, source=definition.source, line=line, column=column)


def expand(text: str, environ: Mapping[str, str]) -> Path:
    """A path that starts with `${COYPU_DATA}` in the data folder the variable names; the variable must be
    set."""
    root = environ.get(DATA_VARIABLE, "")
    if not root:
        raise KeyError(DATA_VARIABLE)
    return Path(os.path.normpath(root + text[len(DATA_PREFIX) :]))


def path_inside(text: str, folder: Path, environ: Mapping[str, str]) -> Path:
    """The absolute path a recipe names: beside the recipe, or under `${COYPU_DATA}`. Raises KeyError when the
    variable is missing, and ValueError when a path leaves the recipe's folder (ADR 0028 §1)."""
    if text.startswith(DATA_PREFIX):
        return expand(text, environ)
    candidate = Path(text)
    resolved = candidate if candidate.is_absolute() else folder / candidate
    resolved = Path(os.path.normpath(resolved))
    if not resolved.is_relative_to(Path(os.path.normpath(folder))):
        raise ValueError(text)
    return resolved


def parse_recipe(text: str, *, source: str, folder: Path, environ: Mapping[str, str] | None = None) -> Recipe:
    """Read and check a recipe. `text` is its file's text, `folder` the folder references are resolved in.
    Raises DefinitionError for a file the definition language refuses, and RecipeError for a rule of
    `coypu/build/1` (each with its key and line)."""
    env = os.environ if environ is None else environ
    try:
        definition = load(text, source=source)
        data = registry().validate(definition)
    except DefinitionError as error:
        raise InvalidRecipe(str(error)) from error
    project = _project(data, definition, env)
    steps = _steps(data, definition, folder, env)
    defined = {BASE_SYMBOL, *(step.symbol for step in steps if step.symbol)}
    exports = _exports(data, definition, folder, env, defined)
    return Recipe(source=source, folder=folder, text=text, project=project, steps=steps, exports=exports)


def _project(data: dict[str, Any], definition: Definition, environ: Mapping[str, str]) -> Project:
    raw = data["project"]
    base = raw["base_point"]
    point = None if base == "auto" else (float(base[0]), float(base[1]), float(base[2]))
    return Project(name=raw["name"], crs=raw["crs"], base_point=point, template=raw.get("template"))


def _steps(
    data: dict[str, Any], definition: Definition, folder: Path, environ: Mapping[str, str]
) -> tuple[Step, ...]:
    steps: list[Step] = []
    defined: set[str] = {BASE_SYMBOL}
    for index, raw in enumerate(data.get("steps", []), start=1):
        at = ("steps", index - 1)
        methods = [key for key in raw if key not in STEP_KEYS]
        if len(methods) != 1:
            raise _refuse("recipe.step_shape", {"count": len(methods)}, definition, at)
        method = methods[0]
        if method not in _METHOD_NAMES:
            raise _refuse("recipe.unknown_method", {"method": method}, definition, (*at, method))
        if method in RECIPE_EXCLUDED:
            reason = {"method": method, "reason": RECIPE_EXCLUDED[method]}
            raise _refuse("recipe.method_excluded", reason, definition, (*at, method))
        params = raw[method] if raw[method] is not None else {}
        if not isinstance(params, dict):
            raise _refuse("recipe.step_params", {"method": method}, definition, (*at, method))
        _check_references(params, defined, definition, (*at, method), folder, environ)
        symbol = raw.get("as")
        if symbol is not None:
            if symbol in defined:
                raise _refuse("recipe.symbol_duplicate", {"symbol": symbol}, definition, (*at, "as"))
            defined.add(symbol)
        steps.append(
            Step(
                index=index,
                line=locate(definition.document, at)[0],
                method=method,
                params=params,
                symbol=symbol,
                wait=bool(raw.get("wait", False)),
            )
        )
    return tuple(steps)


def _check_references(
    value: Any,
    defined: set[str],
    definition: Definition,
    segments: tuple[str | int, ...],
    folder: Path,
    environ: Mapping[str, str],
) -> None:
    """Refuses a reference to a symbol no earlier step names, a path outside the folder, a missing file, and a
    `${COYPU_DATA}` path while the variable is unset. Walks the step's parameters in order."""
    if isinstance(value, str):
        for found in references(value) or ():
            if found.group(1) not in defined:
                raise _refuse("recipe.symbol_undefined", {"symbol": found.group(1)}, definition, segments)
        if value.startswith(DATA_PREFIX):
            _data_path(value, definition, segments, environ)
        return
    if isinstance(value, dict):
        if set(value) == {"file"}:
            _file_reference(value["file"], folder, definition, segments, environ)
            return
        for key, item in value.items():
            _check_references(item, defined, definition, (*segments, key), folder, environ)
        return
    if isinstance(value, list):
        for position, item in enumerate(value):
            _check_references(item, defined, definition, (*segments, position), folder, environ)


def _data_path(
    text: str, definition: Definition, segments: tuple[str | int, ...], environ: Mapping[str, str]
) -> Path:
    try:
        return expand(text, environ)
    except KeyError:
        raise _refuse("recipe.data_unset", {"variable": DATA_VARIABLE}, definition, segments) from None


def _file_reference(
    text: Any,
    folder: Path,
    definition: Definition,
    segments: tuple[str | int, ...],
    environ: Mapping[str, str],
) -> Path:
    if not isinstance(text, str) or not text:
        raise _refuse("recipe.file_name", {}, definition, segments)
    if text.startswith(DATA_PREFIX):
        resolved = _data_path(text, definition, segments, environ)
    else:
        try:
            resolved = path_inside(text, folder, environ)
        except ValueError:
            raise _refuse("recipe.path_outside", {"path": text}, definition, segments) from None
    if not resolved.is_file():
        raise _refuse("recipe.file_missing", {"path": text}, definition, segments)
    return resolved


def _exports(
    data: dict[str, Any],
    definition: Definition,
    folder: Path,
    environ: Mapping[str, str],
    defined: set[str],
) -> tuple[Export, ...]:
    exports: list[Export] = []
    for index, raw in enumerate(data.get("exports", []), start=1):
        at = ("exports", index - 1)
        kinds = list(raw)
        if len(kinds) != 1:
            raise _refuse("recipe.export_shape", {"count": len(kinds)}, definition, at)
        kind = kinds[0]
        spec = EXPORTS.get(kind)
        if spec is None:
            raise _refuse("recipe.unknown_export", {"kind": kind}, definition, (*at, kind))
        options = raw[kind] if raw[kind] is not None else {}
        if not isinstance(options, dict):
            raise _refuse(
                "recipe.export_options", {"kind": kind, "message": "not a mapping"}, definition, (*at, kind)
            )
        _check_references(options, defined, definition, (*at, kind), folder, environ)
        try:
            parsed = msgspec.convert(options, spec.options)
        except msgspec.ValidationError as error:
            raise _refuse(
                "recipe.export_options", {"kind": kind, "message": str(error)}, definition, (*at, kind)
            ) from None
        target = getattr(parsed, "path", None)
        if target is not None:
            if target.startswith(DATA_PREFIX):
                _data_path(target, definition, (*at, kind), environ)
            else:
                try:
                    path_inside(target, folder, environ)
                except ValueError:
                    raise _refuse("recipe.path_outside", {"path": target}, definition, (*at, kind)) from None
        exports.append(
            Export(
                index=index,
                line=locate(definition.document, at)[0],
                kind=kind,
                raw=options,
                options=parsed,
            )
        )
    return tuple(exports)


__all__ = [
    "DATA_PREFIX",
    "DATA_VARIABLE",
    "RECIPE_EXCLUDED",
    "SCHEMA_ID",
    "Export",
    "Project",
    "Recipe",
    "InvalidRecipe",
    "RecipeError",
    "Step",
    "expand",
    "parse_recipe",
    "path_inside",
    "registry",
]
