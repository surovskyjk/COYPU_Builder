#!/usr/bin/env python3
"""Check the Godot client's feature addons against their declarations (ADR 0012). Standard library only.

Each addon lives in client/addons/coypu_<name>/ and declares the addons it may use in its addon.cfg:

    [addon]
    depends=["coypu_core"]

A script or scene in an addon may use another addon only when that addon is declared. Three kinds of use are
checked: a class_name of another addon, an autoload owned by another addon, and a res:// path into another
addon (preload, load, ext_resource). An addon may not reach the composition root (anything at the client root
outside addons/) either. The bare project root (res://, used to find the backend beside the client) is not a
reach. Comments are not code; a string literal is not code, but its res:// path is read.

Exit code 0: clean. Exit code 1: one line per violation, with file:line, the name or path used and the rule
broken. The addon graph is printed on every run. Usage:

    python tools/check_deps_client.py [--client DIR]

tools/check_deps.py calls main([]) to run the same check with the defaults (ADR 0012, section 3). Zero addons
found is a violation: the check must never pass on an empty tree.
"""

from __future__ import annotations

import argparse
import configparser
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_DEFAULT = Path(__file__).resolve().parents[1]
ADDON_PREFIX = "coypu_"
ROOT_OWNER = "(root)"
IDENT = re.compile(r"(?<![\w.$&])([A-Za-z_]\w*)")
TSCN_PATH = re.compile(r'path="(res://[^"]+)"')
CLASS_NAME = re.compile(r"^\s*class_name\s+(\w+)", re.MULTILINE)
AUTOLOAD = re.compile(r'^(\w+)="\*?res://([^"]+)"\s*$')


@dataclass
class Report:
    violations: list[str] = field(default_factory=list)

    def add(self, where: str, message: str) -> None:
        self.violations.append(f"{where}: {message}")


def split_source(text: str) -> tuple[list[str], list[tuple[int, str]]]:
    """Return the code of each line, with string literals and comments removed, and the string literals.

    Each literal is (line, body). A string literal leaves the placeholder "" in the code, so the code still
    shows where a literal was.
    """
    lines: list[str] = []
    literals: list[tuple[int, str]] = []
    out: list[str] = []
    buf: list[str] = []
    quote = ""
    quote_line = 1
    line = 1
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if quote:
            if c == "\\" and i + 1 < n:
                buf.append(text[i : i + 2])
                i += 2
                continue
            if text.startswith(quote, i):
                literals.append((quote_line, "".join(buf)))
                buf = []
                i += len(quote)
                quote = ""
                continue
            if c == "\n" and len(quote) == 1:
                literals.append((quote_line, "".join(buf)))
                buf = []
                quote = ""
                continue
            if c == "\n":
                lines.append("".join(out))
                out = []
                line += 1
            buf.append(c)
            i += 1
            continue
        if c == "#":
            end = text.find("\n", i)
            i = n if end == -1 else end
            continue
        if c in "\"'":
            triple = c * 3
            quote = triple if text.startswith(triple, i) else c
            quote_line = line
            out.append('""')
            i += len(quote)
            continue
        if c == "\n":
            lines.append("".join(out))
            out = []
            line += 1
            i += 1
            continue
        out.append(c)
        i += 1
    lines.append("".join(out))
    return lines, literals


def read_addon_cfg(path: Path, report: Report, rel: str) -> list[str] | None:
    parser = configparser.ConfigParser()
    try:
        parser.read_string(path.read_text(encoding="utf-8"))
        deps = json.loads(parser.get("addon", "depends"))
    except (configparser.Error, json.JSONDecodeError, OSError) as error:
        report.add(
            rel, f"unreadable addon.cfg ({error.__class__.__name__}: {error}); expected [addon] depends=[...]"
        )
        return None
    if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
        report.add(rel, "depends must be a list of addon names")
        return None
    return deps


def check_graph(graph: dict[str, list[str]], report: Report) -> None:
    state: dict[str, int] = {}

    def visit(node: str, trail: list[str]) -> None:
        if state.get(node) == 2:
            return
        if state.get(node) == 1:
            report.add("addon.cfg", "dependency cycle: " + " -> ".join(trail + [node]))
            return
        state[node] = 1
        for dep in graph.get(node, []):
            if dep == node:
                report.add(f"addons/{node}/addon.cfg", "an addon may not depend on itself")
            elif dep not in graph:
                report.add(f"addons/{node}/addon.cfg", f"depends on {dep}, which is not an addon in addons/")
            else:
                visit(dep, trail + [node])
        state[node] = 2

    for name in graph:
        visit(name, [])


def owner_of(res_path: str, addons: set[str]) -> str:
    """The owner of a path under res:// (without the scheme): an addon name, or ROOT_OWNER."""
    parts = res_path.split("/")
    if len(parts) > 2 and parts[0] == "addons" and parts[1] in addons:
        return parts[1]
    return ROOT_OWNER


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--client", type=Path, default=REPO_DEFAULT / "client", help="the Godot project folder"
    )
    args = parser.parse_args(argv)
    client: Path = args.client.resolve()
    addons_dir = client / "addons"
    report = Report()

    addon_dirs = sorted(p for p in addons_dir.glob(f"{ADDON_PREFIX}*") if p.is_dir())
    addons = {p.name for p in addon_dirs}
    if not addon_dirs:
        report.add("addons", f"no {ADDON_PREFIX}* addon found under {addons_dir}; nothing was checked")
    graph: dict[str, list[str]] = {}
    for folder in addon_dirs:
        cfg_rel = f"addons/{folder.name}/addon.cfg"
        cfg_path = folder / "addon.cfg"
        if not cfg_path.is_file():
            report.add(cfg_rel, "missing addon.cfg: every coypu_* addon declares its depends")
            graph[folder.name] = []
            continue
        deps = read_addon_cfg(cfg_path, report, cfg_rel)
        graph[folder.name] = deps if deps is not None else []
    check_graph(graph, report)

    class_owner: dict[str, str] = {}
    for path in sorted(client.rglob("*.gd")):
        rel = path.relative_to(client).as_posix()
        if rel.startswith(("addons/gdUnit4/", "tests/", ".godot/", "reports/")):
            continue
        owner = owner_of(rel, addons)
        for name in CLASS_NAME.findall(path.read_text(encoding="utf-8")):
            class_owner.setdefault(name, owner)

    autoload_owner: dict[str, str] = {}
    project = client / "project.godot"
    in_autoload = False
    for raw in project.read_text(encoding="utf-8").splitlines():
        if raw.startswith("["):
            in_autoload = raw.strip() == "[autoload]"
            continue
        if in_autoload:
            match = AUTOLOAD.match(raw.strip())
            if match:
                autoload_owner[match.group(1)] = owner_of(match.group(2), addons)

    scanned = 0
    for folder in addon_dirs:
        owner_name = folder.name
        declared = set(graph.get(owner_name, []))
        for path in sorted(folder.rglob("*")):
            if path.suffix not in (".gd", ".tscn", ".tres") or not path.is_file():
                continue
            scanned += 1
            rel = path.relative_to(client).as_posix()
            text = path.read_text(encoding="utf-8")
            _check_file(
                rel, text, path.suffix, owner_name, declared, class_owner, autoload_owner, addons, report
            )

    print(f"client addon check: {len(addon_dirs)} addons, {scanned} scripts and scenes scanned")
    print("addon graph (addon -> depends on):")
    for name in sorted(graph):
        print(f"  {name} -> {', '.join(graph[name]) if graph[name] else '(none)'}")
    if report.violations:
        print(f"FAILED: {len(report.violations)} violation(s)")
        for line in report.violations:
            print(f"  {line}")
        return 1
    print("OK: every reference to another addon is declared, and the addon graph is acyclic")
    return 0


def _check_file(
    rel: str,
    text: str,
    suffix: str,
    owner: str,
    declared: set[str],
    class_owner: dict[str, str],
    autoload_owner: dict[str, str],
    addons: set[str],
    report: Report,
) -> None:
    def require(target: str, where: str, what: str) -> None:
        if target == owner:
            return
        if target == ROOT_OWNER:
            report.add(
                where, f"{what} reaches the composition root (client/ outside addons/); an addon may not"
            )
        elif target not in declared:
            report.add(where, f"{what} belongs to {target}; {owner} does not declare it in addon.cfg")

    if suffix == ".gd":
        code, literals = split_source(text)
        for number, line in enumerate(code, start=1):
            for match in IDENT.finditer(line):
                name = match.group(1)
                if name in class_owner:
                    require(class_owner[name], f"{rel}:{number}", f"uses class_name {name}")
                if name in autoload_owner:
                    require(autoload_owner[name], f"{rel}:{number}", f"reaches autoload {name}")
        for number, body in literals:
            if body.startswith("res://") and body != "res://":
                res_path = body[len("res://") :]
                require(owner_of(res_path, addons), f"{rel}:{number}", f"uses path res://{res_path}")
    else:
        for number, line in enumerate(text.splitlines(), start=1):
            for match in TSCN_PATH.finditer(line):
                res_path = match.group(1)[len("res://") :]
                require(owner_of(res_path, addons), f"{rel}:{number}", f"references res://{res_path}")


if __name__ == "__main__":
    sys.exit(main())
