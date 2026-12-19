"""T-250 contract 2 (F214): every warning an importer returns carries its key and arguments.

The walk reads each module of the built-in importers (the readers, the providers and the runner) and checks:

- each keyed warning (`warned`, `warned_in`, and the IFC reader's `_keyed`) names, as a literal, a key of the
  `message_keys` table it renders from, and gives every named field of that key's template;
- no warning is built inline: nothing given to `note` or `fetch_note`, appended or inserted into a warning
  list, or listed in one, is a sentence;
- a reader's `InspectReport` takes its warnings only through `**reported(...)`, so its `warning_refs` are
  parallel to them.

An import through the protocol then shows that `import.run`'s `warning_refs` carry the keys, with the English
of `warnings` unchanged.
"""

from __future__ import annotations

import ast
import importlib
import json
from collections.abc import Iterator, Mapping
from pathlib import Path

from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_kernel.messages import argument_names, render
from test_document_edits import Wire

PACKAGE = Path(__file__).resolve().parents[1] / "packages" / "io-gis" / "src" / "coypu_io_gis"
IMPORTER_DIRS = ("imagery", "models", "providers", "terrain", "vector")
IMPORTER_FILES = ("sources/runner.py", "jobs.py")
KEYED_CALLS = {"warned", "warned_in", "_keyed"}
NOTE_CALLS = {"note", "fetch_note"}
WARNING_LISTS = ("warnings", "messages", "notes", "found")
MIN_KEYED_SITES = 100  # the sites keyed by T-250: a walk that finds fewer has stopped reading the modules


def _importer_modules() -> list[Path]:
    found = [path for folder in IMPORTER_DIRS for path in sorted((PACKAGE / folder).glob("*.py"))]
    return [*found, *(PACKAGE / name for name in IMPORTER_FILES)]


def _module_name(path: Path) -> str:
    relative = path.relative_to(PACKAGE.parent).with_suffix("")
    return ".".join(relative.parts)


def _callee(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    return func.attr if isinstance(func, ast.Attribute) else ""


def _sentence(node: ast.AST) -> bool:
    """Whether `node` builds English inline: an f-string, a string constant with words, `%` or `.format` on
    a string, or a concatenation or choice of those."""
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return " " in node.value.strip()
    if isinstance(node, ast.BinOp):
        return _sentence(node.left) or _sentence(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return isinstance(node.func.value, ast.Constant)
    if isinstance(node, ast.IfExp):
        return _sentence(node.body) or _sentence(node.orelse)
    return False


def _receiver(call: ast.Call) -> str:
    func = call.func
    if not isinstance(func, ast.Attribute):
        return ""
    value = func.value
    if isinstance(value, ast.Name):
        return value.id
    return value.attr if isinstance(value, ast.Attribute) else ""


def _table_of(call: ast.Call, module: object) -> tuple[Mapping[str, str], ast.AST]:
    """The table a keyed call renders from, and its key argument."""
    name = _callee(call)
    if name == "warned":
        return GIS_MESSAGES, call.args[0]
    if name == "warned_in":
        table = call.args[0]
        assert isinstance(table, ast.Name), ast.unparse(call)
        return getattr(module, table.id), call.args[1]
    # the IFC reader's `_keyed(key, table=IFC_MESSAGES, **args)`
    table_node = call.args[1] if len(call.args) > 1 else None
    if table_node is None:
        return module.IFC_MESSAGES, call.args[0]
    assert isinstance(table_node, ast.Name), ast.unparse(call)
    return getattr(module, table_node.id), call.args[0]


def _calls(tree: ast.AST) -> Iterator[ast.Call]:
    return (node for node in ast.walk(tree) if isinstance(node, ast.Call))


def keyed_sites(source: str, module: object) -> tuple[int, list[str]]:
    """The number of keyed warning sites in `source`, and the problems the walk finds in it."""
    tree = ast.parse(source)
    problems: list[str] = []
    sites = 0
    forwarded = {  # the calls inside a keyed helper itself pass its key on, and are not sites
        id(call)
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name in KEYED_CALLS
        for call in _calls(node)
    }
    for call in _calls(tree):
        if id(call) in forwarded:
            continue
        name = _callee(call)
        where = f"line {call.lineno}: {ast.unparse(call)[:100]}"
        if (
            name in KEYED_CALLS
            and call.args
            and not (name == "_keyed" and isinstance(call.func, ast.Attribute))
        ):
            if name == "_keyed" and not hasattr(module, "IFC_MESSAGES"):
                continue  # another module's own `_keyed` helper (the runner's takes the English as well)
            sites += 1
            table, key = _table_of(call, module)
            choices = [key.body, key.orelse] if isinstance(key, ast.IfExp) else [key]
            for choice in choices:
                if not (isinstance(choice, ast.Constant) and isinstance(choice.value, str)):
                    problems.append(f"{where}: the key is not a literal")
                    continue
                if choice.value not in table:
                    problems.append(f"{where}: '{choice.value}' is in no message_keys table it renders from")
                    continue
                given = {keyword.arg for keyword in call.keywords}
                if None not in given:
                    missing = set(argument_names(table[choice.value])) - given
                    if missing:
                        problems.append(f"{where}: no value for {sorted(missing)}")
        if name in NOTE_CALLS and call.args and _sentence(call.args[0]):
            problems.append(f"{where}: a warning built inline")
        if name in ("append", "insert") and _receiver(call).endswith(WARNING_LISTS):
            if call.args and _sentence(call.args[-1]):
                problems.append(f"{where}: a warning built inline")
        if name == "InspectReport":
            if any(keyword.arg == "warnings" for keyword in call.keywords) and module_is_reader(module):
                problems.append(f"{where}: warnings given without `**reported(...)`")
            for keyword in call.keywords:
                if keyword.arg is None and not (
                    isinstance(keyword.value, ast.Call) and _callee(keyword.value) == "reported"
                ):
                    problems.append(f"{where}: ** of something other than `reported(...)`")
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign | ast.AnnAssign) and isinstance(node.value, ast.List | ast.Tuple):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [target.id for target in targets if isinstance(target, ast.Name)]
            if any(name.endswith(WARNING_LISTS) for name in names):
                for element in node.value.elts:
                    if _sentence(element):
                        problems.append(f"line {node.lineno}: a warning listed inline")
    return sites, problems


def module_is_reader(module: object) -> bool:
    """The runner merges reports by position; every other module is a reader or a provider."""
    return not getattr(module, "__name__", "").endswith(".sources.runner")


def _walk() -> tuple[int, list[str]]:
    total = 0
    problems: list[str] = []
    for path in _importer_modules():
        module = importlib.import_module(_module_name(path))
        sites, found = keyed_sites(path.read_text(encoding="utf-8"), module)
        total += sites
        problems.extend(f"{path.relative_to(PACKAGE).as_posix()} {problem}" for problem in found)
    return total, problems


def test_every_importer_warning_has_a_key_in_a_message_keys_table() -> None:
    sites, problems = _walk()
    assert problems == []
    assert sites >= MIN_KEYED_SITES


def test_the_walk_finds_a_key_no_table_holds_and_a_warning_built_inline() -> None:
    import coypu_io_gis.vector.geojson as module

    source = (
        "def f(n, warnings):\n"
        "    warnings.append(warned('geojson.no_such_key', count=n))\n"
        "    warnings.append(warned('geojson.rings_not_closed'))\n"
        "    note(f'{n} feature(s) skipped')\n"
        "    warnings.insert(0, 'the file has no points')\n"
        "    return InspectReport(warnings=tuple(warnings))\n"
    )
    sites, problems = keyed_sites(source, module)
    assert sites == 2
    assert len(problems) == 5, problems
    assert any("'geojson.no_such_key' is in no message_keys table" in problem for problem in problems)
    assert any("no value for ['count']" in problem for problem in problems)
    assert sum("built inline" in problem for problem in problems) == 2
    assert any("without `**reported(...)`" in problem for problem in problems)


def test_the_walk_fails_when_one_key_is_dropped_from_its_table(monkeypatch) -> None:
    """The mutant of acceptance criterion 10: a key dropped from io-gis's table is a walk failure."""
    monkeypatch.delitem(GIS_MESSAGES, "las.no_points")
    _sites, problems = _walk()
    assert any("'las.no_points' is in no message_keys table" in problem for problem in problems)


# --- import.run through the protocol ------------------------------------------------------------------------

E0, N0 = -742_000.0, -1_044_000.0


def _square(e: float, n: float, closed: bool) -> list[list[float]]:
    ring = [[e, n], [e + 10.0, n], [e + 10.0, n + 10.0], [e, n + 10.0]]
    return [*ring, ring[0]] if closed else ring


def _geojson(path: Path) -> Path:
    """Two buildings, one with a ring that is not closed, a feature with no geometry, and a CRS member that
    names no EPSG code: each gives the import a warning."""
    features = [
        {
            "type": "Feature",
            "properties": {"h": 9},
            "geometry": {"type": "Polygon", "coordinates": [_square(E0, N0, True)]},
        },
        {
            "type": "Feature",
            "properties": {"h": 12},
            "geometry": {"type": "Polygon", "coordinates": [_square(E0 + 50.0, N0, False)]},
        },
        {"type": "Feature", "properties": {}, "geometry": None},
    ]
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "LOCAL_GRID"}},
        "features": features,
    }
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle)
    return path


async def test_import_run_sends_each_warning_with_its_key_and_its_english(tmp_path) -> None:
    path = _geojson(tmp_path / "houses.geojson")
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    inspected = await wire.ok("import.inspect", {"path": str(path), "kind": "buildings"})
    assert len(inspected["warning_refs"]) == len(inspected["warnings"]) >= 3
    run = await wire.ok(
        "import.run",
        {
            "path": str(path),
            "kind": "buildings",
            "settings": {"horizontal_crs": "EPSG:5514"},
            "name": "houses",
        },
    )
    refs = run["warning_refs"]
    assert [ref["message"] for ref in refs] == run["warnings"]
    keys = [ref["key"] for ref in refs]
    assert {"geojson.crs_member_not_epsg", "geojson.rings_not_closed", "vector.features_skipped"} <= set(keys)
    for ref in refs:
        assert ref["key"] in GIS_MESSAGES, ref
        assert render(GIS_MESSAGES, ref["key"], ref["args"]) == ref["message"]
    by_key = {ref["key"]: ref for ref in refs}
    assert by_key["geojson.crs_member_not_epsg"]["args"] == {"name": "LOCAL_GRID"}
    assert by_key["geojson.rings_not_closed"]["args"] == {"count": 1}
