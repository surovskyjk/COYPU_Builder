"""The built-in sheet templates and drawing styles, read from the drafting package's catalogue (ADR 0023 §2).

The drafting package reads no file: this module reads the catalogue's text through `importlib.resources`
and embeds it with `coypu_drafting.definitions.load_builtins`.
"""

from __future__ import annotations

from importlib import resources

from coypu_drafting.definitions import DrawingDefinitions, load_builtins

CATALOGUE_PACKAGE = "coypu_drafting"
CATALOGUE_FOLDER = "catalogue"


def read_catalogue(name: str) -> str:
    """The text of one catalogue file, such as `sheet_a0_landscape.yaml`."""
    return (resources.files(CATALOGUE_PACKAGE) / CATALOGUE_FOLDER / name).read_text(encoding="utf-8")


def builtin_definitions() -> DrawingDefinitions:
    """Every built-in template and style, embedded and ready for a composition."""
    return load_builtins(read_catalogue)
