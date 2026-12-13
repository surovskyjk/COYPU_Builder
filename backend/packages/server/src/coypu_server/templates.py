"""Project templates on disk (T-176): the built-in ones shipped in `coypu_params/templates`, and the user's
own in the per-user templates folder, `<config folder>/templates`.

`template.list` reads both, every time, so a file the user just saved is listed. A file that does not load
is listed with its error and does not stop the others. A user template with the name of a built-in one is
the one used: the user's folder is searched first.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from coypu_document.definitions import DefinitionRecord, read_definitions, record_of
from coypu_params import DefinitionError
from coypu_params.loader import MAX_BYTES
from coypu_params.template import KIND, MAJOR, Template, load_template
from coypu_protocol import paths

BUILTIN = "builtin"
USER = "user"
SUFFIXES = (".yaml", ".yml")
MAX_USER_FILES = 200


@dataclass(frozen=True)
class TemplateEntry:
    """One template file: its name (the template's own, or the file's stem when it does not load), where it
    came from, its text, and either the loaded template or the error."""

    name: str
    source: str
    file: str
    text: str
    template: Template | None
    error: str | None

    def record(self) -> DefinitionRecord:
        """The `definition` row of this template (ADR 0014 §4)."""
        return record_of(KIND, self.name, str(MAJOR), self.text)


def user_templates_dir() -> Path:
    return paths.config_dir() / "templates"


def _entry(name: str, source: str, text: str) -> TemplateEntry:
    stem = name.rsplit(".", 1)[0]
    try:
        template = load_template(text, source=name)
    except DefinitionError as error:
        return TemplateEntry(stem, source, name, text, None, str(error))
    return TemplateEntry(template.name, source, name, text, template, None)


def _read(path: Path) -> TemplateEntry:
    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            return TemplateEntry(
                path.stem, USER, path.name, "", None, f"{path.name}:1:1: the file is over 1 MiB"
            )
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return TemplateEntry(path.stem, USER, path.name, "", None, f"{path.name}:1:1: the text is not UTF-8")
    except OSError as error:
        return TemplateEntry(path.stem, USER, path.name, "", None, f"{path.name}:1:1: {error.strerror}")
    return _entry(path.name, USER, text)


def builtin_templates() -> list[TemplateEntry]:
    folder = resources.files("coypu_params") / "templates"
    entries = []
    for item in sorted(folder.iterdir(), key=lambda found: found.name):
        if item.name.endswith(SUFFIXES):
            entries.append(_entry(item.name, BUILTIN, item.read_bytes().decode("utf-8")))
    return entries


def user_templates(folder: Path | None = None) -> list[TemplateEntry]:
    folder = user_templates_dir() if folder is None else folder
    if not folder.is_dir():
        return []
    files = sorted(path for path in folder.iterdir() if path.suffix.lower() in SUFFIXES and path.is_file())
    return [_read(path) for path in files[:MAX_USER_FILES]]


def list_templates() -> list[TemplateEntry]:
    """The built-in templates, then the user's, each sorted by file name."""
    return builtin_templates() + user_templates()


def find_template(name: str) -> TemplateEntry:
    """The template called `name`: the user's first, then the built-in one. A file that does not load is
    skipped. Raises `KeyError` when no file holds it, and `ValueError` with the load error when the only file
    that names it does not load."""
    broken: TemplateEntry | None = None
    for entry in user_templates() + builtin_templates():
        if entry.name != name:
            continue
        if entry.template is not None:
            return entry
        broken = broken or entry
    if broken is not None:
        raise ValueError(broken.error or f"the template '{name}' does not load")
    raise KeyError(name)


def recorded_template(conn: sqlite3.Connection) -> Template | None:
    """The template a project was made from: the text its `definition` table holds (ADR 0016 §5), so a project
    keeps its defaults when the file on disk changes. None when it was made without one."""
    for record in read_definitions(conn, KIND):
        try:
            return load_template(record.text, source=record.name)
        except DefinitionError:
            continue
    return None
