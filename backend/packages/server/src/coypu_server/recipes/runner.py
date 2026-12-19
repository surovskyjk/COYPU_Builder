"""The build runner (ADR 0028 §1 and §2): one recipe, run in process through the server's own request path,
saved as
one project file.

The project is created in a temporary file beside the output, so the output appears only when the build has
succeeded. A step that fails stops the build with its index, its line, its method and the error's code and
message; nothing is written unless `keep_partial` is set, and then the file holds the project as it stood
after the last step that succeeded. The ids come from the id source of the build (`kernel.ids`): a seeded
source keyed by the recipe's text, so one recipe always makes the same ids (ADR 0028 §3)."""

from __future__ import annotations

import contextlib
import os
import re
import secrets
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from coypu_document import coypub, design_tables, migrations
from coypu_kernel import ids
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import render
from coypu_server.commands import DocumentChange
from coypu_server.id_scope import scope_params
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.message_keys import MESSAGES
from coypu_server.recipes import schema as recipe_schema
from coypu_server.recipes.exports import EXPORTS, ExportOptionsError, ExportValidationError, options_of
from coypu_server.recipes.schema import DATA_PREFIX, TEXT_PARAMETER, Export, Recipe, Step

PROJECT_SUFFIX = coypub.SUFFIX
"""The suffix of a project file (the server's `.coypub`)."""


class OutputError(Exception):
    """The output cannot be written: it exists without `force`, or its folder is missing (exit 2)."""

    def __init__(self, key: str, args: Mapping[str, Any]) -> None:
        self.key = key
        self.message_args = dict(args)
        self.message = render(MESSAGES, key, args)
        super().__init__(self.message)


class BuildError(Exception):
    """A step of the recipe failed, or a reference in it could not be resolved (exit 1)."""

    def __init__(
        self, key: str, args: Mapping[str, Any], *, step: Step | None = None, code: str = ""
    ) -> None:
        self.key = key
        self.message_args = dict(args)
        self.message = render(MESSAGES, key, args)
        self.step = step
        self.code = code
        super().__init__(self.message)


class ExportError(Exception):
    """An export's options or its writing failed (exit 3)."""

    def __init__(self, kind: str, message: str, code: str = "") -> None:
        self.kind = kind
        self.code = code
        self.message = render(MESSAGES, "build.export_failed", {"kind": kind, "message": message})
        super().__init__(self.message)


@dataclass(frozen=True)
class Symbol:
    """What a step named with `as` made: its reply, the change it made (for the first entity it added), and
    the key of its seeded ids, the history position it ran at, its method and its params (for `$symbol#n`)."""

    reply: dict[str, Any]
    change: DocumentChange | None
    cursor: int = 0
    method: str = ""
    params: dict[str, Any] | None = None


@dataclass(frozen=True)
class ExportOutcome:
    kind: str
    path: str
    reply: dict[str, Any]


@dataclass(frozen=True)
class BuildReport:
    out: str
    recipe: str
    seed: str  # "recipe" (the recipe's text), "random", or "given"
    steps: int
    revision: int
    cursor: int
    exports: tuple[ExportOutcome, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "out": self.out,
            "recipe": self.recipe,
            "seed": self.seed,
            "steps": self.steps,
            "revision": self.revision,
            "cursor": self.cursor,
            "exports": [
                {"kind": item.kind, "path": item.path, "result": item.reply} for item in self.exports
            ],
        }


def resolve(
    value: Any, symbols: Mapping[str, Symbol], folder: Path, environ: Mapping[str, str], name: str = ""
) -> Any:
    """A step's parameter with its references replaced: `$symbol` by the id it made, `$symbol.field` by
    that field of
    its reply, `{file: path}` by the file's text for a parameter named text, else by the file's absolute
    path, and a
    `${COYPU_DATA}` path by its expansion. Walks the value in order; `name` is the key of the value."""
    if isinstance(value, str):
        chain = recipe_schema.references(value)
        if chain is not None:
            resolved = _reference_value(chain[-1], symbols)
            for variant in reversed(chain[:-1]):  # the copy of the row in each variant, innermost first
                resolved = design_tables.copy_id(_reference_value(variant, symbols), resolved)
            return resolved
        if value.startswith(DATA_PREFIX):
            return str(recipe_schema.expand(value, environ))
        return value
    if isinstance(value, dict):
        if set(value) == {"file"}:
            return _file_value(value["file"], folder, environ, name)
        return {key: resolve(item, symbols, folder, environ, key) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, symbols, folder, environ, name) for item in value]
    return value


def _symbol_value(symbol: str, field: str | None, symbols: Mapping[str, Symbol]) -> Any:
    made = symbols.get(symbol)
    if made is None:
        raise BuildError("recipe.symbol_undefined", {"symbol": symbol})
    if field is None:
        identity = made.reply.get("id")
        if isinstance(identity, str):
            return identity
        if made.change is not None and made.change.added:
            return made.change.added[0]
        raise BuildError("recipe.symbol_no_id", {"symbol": symbol})
    if field not in made.reply:
        raise BuildError("recipe.symbol_no_field", {"symbol": symbol, "field": field})
    return made.reply[field]


def _reference_value(found: re.Match[str], symbols: Mapping[str, Symbol]) -> Any:
    if found.group(3) is not None:
        return _made_id(found.group(1), int(found.group(3)), found.group(4) == "x", symbols)
    return _symbol_value(found.group(1), found.group(2), symbols)


def _made_id(symbol: str, index: int, hex_form: bool, symbols: Mapping[str, Symbol]) -> str:
    """The `index`-th id the step named `symbol` made: the seeded source's id at that step's key (ADR 0028
    §3). A random source has no order to repeat."""
    made = symbols.get(symbol)
    if made is None:
        raise BuildError("recipe.symbol_undefined", {"symbol": symbol})
    source = ids.active_source()
    if not isinstance(source, ids.SeededIdSource):
        raise BuildError("recipe.symbol_needs_seed", {"symbol": symbol})
    scope = scope_params(made.method, made.params)
    value = ids.scoped_id(source, made.cursor, made.method, scope, index)
    return value.hex if hex_form else str(value)


def _file_value(text: Any, folder: Path, environ: Mapping[str, str], name: str) -> str:
    if not isinstance(text, str) or not text:
        raise BuildError("recipe.file_name", {})
    try:
        path = recipe_schema.path_inside(text, folder, environ)
    except KeyError:
        raise BuildError("recipe.data_unset", {"variable": recipe_schema.DATA_VARIABLE}) from None
    except ValueError:
        raise BuildError("recipe.path_outside", {"path": text}) from None
    if TEXT_PARAMETER.search(name):
        return path.read_bytes().decode("utf-8")
    return str(path)


def _run_export(
    session: InProcessSession,
    export: Export,
    symbols: Mapping[str, Symbol],
    folder: Path,
    environ: Mapping[str, str],
) -> ExportOutcome:
    spec = EXPORTS[export.kind]
    raw = resolve(export.raw, symbols, folder, environ)
    if isinstance(raw.get("path"), str):
        try:
            raw["path"] = str(recipe_schema.path_inside(raw["path"], folder, environ))
        except (KeyError, ValueError) as error:
            raise ExportError(export.kind, f"the output path is not allowed: {error}") from None
    try:
        options = options_of(export.kind, raw)
    except ExportOptionsError as error:
        raise ExportError(export.kind, str(error)) from None
    try:
        reply = spec.run(session, options)
    except InProcessError as exc:
        raise ExportError(export.kind, exc.message, exc.code) from exc
    except ExportValidationError as exc:
        raise ExportError(export.kind, exc.message) from exc
    return ExportOutcome(kind=export.kind, path=str(options.path), reply=reply)


def run_recipe(
    recipe_path: Path,
    out: Path,
    *,
    seed: str | None = None,
    clock: datetime | None = None,
    keep_partial: bool = False,
    force: bool = False,
    cancel: CancelToken | None = None,
    progress: Callable[[str], None] | None = None,
    environ: Mapping[str, str] | None = None,
) -> BuildReport:
    """Builds the recipe at `recipe_path` into the project file `out`.

    `seed` is the id seed: None takes the recipe's text (so one recipe always builds the same ids), "random"
    turns the seed off, and any other text is the seed itself. `clock` fixes the dates the document holds
    (`--time`). Raises DefinitionError or RecipeError for a recipe that is not valid, OutputError for an
    output that cannot be written, BuildError when a step fails, and ExportError when an export does."""
    env = os.environ if environ is None else environ
    recipe_file = Path(recipe_path)
    text = recipe_file.read_bytes().decode("utf-8")
    recipe = recipe_schema.parse_recipe(
        text, source=recipe_file.name, folder=recipe_file.resolve().parent, environ=env
    )
    target = Path(out).resolve()
    if target.suffix.lower() != coypub.SUFFIX:
        raise OutputError("build.output_suffix", {"path": str(target), "suffix": coypub.SUFFIX})
    if target.exists() and not force:
        raise OutputError("build.output_exists", {"path": str(target)})
    if not target.parent.is_dir():
        raise OutputError("build.output_folder", {"path": str(target)})
    if seed == "random":
        source: ids.IdSource = ids.random_source()
        seed_label = "random"
    else:
        source = ids.seeded_source(text if seed is None else seed)
        seed_label = "recipe" if seed is None else "given"
    work = target.parent / f".building-{secrets.token_hex(8)}"
    scratch = work / target.name  # the file's stem is the project's name, so it is the output's own
    clock_source = None if clock is None else (lambda: clock)
    work.mkdir()
    try:
        with ids.use_id_source(source), coypub.use_clock(clock_source):
            return _build(recipe, target, scratch, seed_label, keep_partial, cancel, progress, env)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _build(
    recipe: Recipe,
    target: Path,
    scratch: Path,
    seed_label: str,
    keep_partial: bool,
    cancel: CancelToken | None,
    progress: Callable[[str], None] | None,
    environ: Mapping[str, str],
) -> BuildReport:
    session = InProcessSession()
    symbols: dict[str, Symbol] = {}
    failure: BaseException | None = None
    exports: list[ExportOutcome] = []
    total = len(recipe.steps)
    try:
        created = session.new_project(
            crs=recipe.project.crs, base_point=recipe.project.base_point, template=recipe.project.template
        )
        base = migrations.base_variant_id(str(created["project_id"]))
        symbols[recipe_schema.BASE_SYMBOL] = Symbol(reply={"id": base}, change=None)
        session.save_as(str(scratch))
        for step in recipe.steps:
            if cancel is not None:
                cancel.check()
            if progress is not None:
                progress(f"step {step.index}/{total} {step.method}")
            _run_step(session, step, symbols, recipe.folder, environ)
        session.settle()
        for export in recipe.exports:
            if progress is not None:
                progress(f"export {export.kind}")
            exports.append(_run_export(session, export, symbols, recipe.folder, environ))
        session.settle()
    except BaseException as exc:  # the scratch file is handled below, whatever ended the build
        failure = exc
    project = session.project
    if failure is None or keep_partial:
        try:
            session.save_as(str(scratch))
        except Exception as exc:  # the save of what was built: a failure of it is the build's failure
            failure = failure or exc
    revision = 0 if project is None else project.revision
    cursor = 0 if project is None else project.history_cursor
    session.close()
    if (failure is None or keep_partial) and scratch.exists():
        os.replace(scratch, target)
    else:
        with contextlib.suppress(OSError):
            scratch.unlink()
    if failure is not None:
        raise failure
    return BuildReport(
        out=str(target),
        recipe=recipe.source,
        seed=seed_label,
        steps=total,
        revision=revision,
        cursor=cursor,
        exports=tuple(exports),
    )


def _run_step(
    session: InProcessSession,
    step: Step,
    symbols: dict[str, Symbol],
    folder: Path,
    environ: Mapping[str, str],
) -> None:
    project = session.project
    cursor = 0 if project is None else project.history_cursor
    try:
        params = resolve(step.params, symbols, folder, environ)
        reply = session.call(step.method, params)
    except (BuildError, InProcessError) as exc:
        raise BuildError(
            "build.step_failed",
            {"index": step.index, "line": step.line, "method": step.method, "message": exc.message},
            step=step,
            code=exc.code,
        ) from exc
    if step.symbol is not None:
        symbols[step.symbol] = Symbol(
            reply=reply, change=session.last_change, cursor=cursor, method=step.method, params=params
        )
    if step.wait:
        session.settle()
