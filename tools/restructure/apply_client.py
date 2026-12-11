#!/usr/bin/env python3
"""Move the Godot client into feature addons (ADR 0012, T-164 Part B). Standard library only.

The map is tools/restructure/client_map.toml. For the repository root, this script:

1. Lists every client file the map does not place, and every map problem, and stops with exit code 2. Nothing
   is changed when it stops.
2. Moves each mapped file with `git mv` (a plain rename for an untracked file), together with its `.uid` and
   `.import` companions.
3. Rewrites `res://` paths in the client's text files to the new locations. It refuses to write when a `res://`
   path still points at a moved location, including a folder string such as "res://ui/" that the map does not
   place. A `.import` file gets the new MD5 of its source path, the name Godot gives the cached import, so the
   first `godot --headless --import` after the script changes no tracked file.
4. Rewrites the Markdown files named in `[docs]`: the layout block of `layout_file` is generated from the map
   and kept between `<!-- addons:begin -->` and `<!-- addons:end -->` markers (inserted once), and the old
   client paths in every listed file are rewritten.
5. Writes each addon's `addon.cfg`, and removes folders the moves emptied.

Run it from the repository root, or pass --repo. A second run changes nothing. `--check` prints the plan and
changes nothing. Then run `godot --headless --import` on the client, and `python tools/check_deps_client.py`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import textwrap
import tomllib
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

REPO_DEFAULT = Path(__file__).resolve().parents[2]
MAP_DEFAULT = Path(__file__).resolve().parent / "client_map.toml"
EXCLUDED = ("client/addons/gdUnit4/", "client/.godot/", "client/reports/")
COMPANION_SUFFIXES = (".uid", ".import")
REWRITE_SUFFIXES = (".gd", ".tscn", ".tres", ".import", ".godot", ".cfg", ".json", ".md")
RES_PATH = re.compile(r"res://[\w\-/]+(?:\.[\w\-/]+)*")
ADDON_PREFIX = "client/addons/coypu_"
ADDONS_ROOT = "client/addons/"
BEGIN = "<!-- addons:begin -->"
END = "<!-- addons:end -->"


class Stop(Exception):
    """The map does not describe the tree. Nothing has been changed."""


def godot_md5(res_path: str) -> str:
    """The MD5 of the res:// source path. Godot names the cached import after it (see any .import file)."""
    return hashlib.md5(res_path.encode("utf-8")).hexdigest()


def git_lines(repo: Path, *args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=repo, capture_output=True, check=True).stdout
    return [name.decode("utf-8") for name in out.split(b"\0") if name]


def present_files(repo: Path) -> set[str]:
    names = git_lines(repo, "ls-files", "-z", "-co", "--exclude-standard", "client")
    return {n for n in names if (repo / n).is_file() and not n.startswith(EXCLUDED)}


def is_generated(path: str) -> bool:
    return path.startswith(ADDON_PREFIX) and path.endswith("/addon.cfg")


def load_map(path: Path) -> dict:
    cfg = tomllib.loads(path.read_bytes().decode("utf-8"))
    addons: dict[str, list[str]] = cfg["addons"]
    for name, deps in addons.items():
        for dep in deps:
            if dep not in addons:
                raise Stop(f"addon {name} depends on {dep}, which the map does not declare")
            if dep == name:
                raise Stop(f"addon {name} depends on itself")
    _check_acyclic(addons)
    targets: dict[str, str] = {}
    for src, dst in cfg["moves"].items():
        if not src.startswith("client/") or not dst.startswith(ADDON_PREFIX):
            raise Stop(
                f"move {src} -> {dst}: sources are client/ paths, targets are client/addons/coypu_<name>/"
            )
        if dst.split("/")[2] not in addons:
            raise Stop(f"move {src} -> {dst}: the target addon is not declared in [addons]")
        if dst in targets.values():
            raise Stop(f"two moves target {dst}")
        targets[src] = dst
    return cfg


def _check_acyclic(addons: dict[str, list[str]]) -> None:
    state: dict[str, int] = {}

    def visit(node: str, trail: list[str]) -> None:
        if state.get(node) == 2:
            return
        if state.get(node) == 1:
            raise Stop("addon dependency cycle: " + " -> ".join(trail + [node]))
        state[node] = 1
        for dep in addons[node]:
            visit(dep, trail + [node])
        state[node] = 2

    for name in addons:
        visit(name, [])


def uniform_dirs(primaries: list[str], moves: dict[str, str]) -> dict[str, str]:
    """Folders (client-relative, with a trailing slash) whose every file moved under one new folder."""
    ancestors: set[str] = set()
    for src in moves:
        parts = src[len("client/") :].split("/")[:-1]
        for i in range(1, len(parts) + 1):
            ancestors.add("/".join(parts[:i]) + "/")
    result: dict[str, str] = {}
    for anc in sorted(ancestors):
        members = [p for p in primaries if p.startswith("client/" + anc)]
        if not members or any(m not in moves for m in members):
            continue
        targets: set[str] = set()
        for member in members:
            rest = member[len("client/") + len(anc) :]
            dst_rel = moves[member][len("client/") :]
            if not dst_rel.endswith(rest):
                break
            targets.add(dst_rel[: len(dst_rel) - len(rest)])
        else:
            if len(targets) == 1:
                result[anc] = targets.pop()
    return result


def doc_rewriter(keys: dict[str, str]) -> Callable[[str], str]:
    """Rewrites each old client path (with an optional client/ prefix) in one line of Markdown.

    A key matches only as a whole path: it may not follow a word character, a dot, a dash or a slash, so
    `addons/coypu_core/core/x.gd` is left alone. A file key must end at a path boundary.
    """
    if not keys:
        return lambda line: line
    parts = [
        re.escape(k) + ("" if k.endswith("/") else r"(?![\w\-/])")
        for k in sorted(keys, key=len, reverse=True)
    ]
    pattern = re.compile(r"(?<![\w/.\-])((?:client/)?)(" + "|".join(parts) + ")")
    return lambda line: pattern.sub(lambda m: m.group(1) + keys[m.group(2)], line)


def layout_lines(cfg: dict, moves: dict[str, str]) -> list[str]:
    docs = cfg.get("docs", {})
    folders: dict[str, list[str]] = defaultdict(list)
    for dst in moves.values():
        rest = dst[len(ADDONS_ROOT) :].split("/")
        addon, inner = rest[0], rest[1:]
        if len(inner) > 1 and inner[0] not in folders[addon]:
            folders[addon].append(inner[0])
    lines = ["```"]
    for addon, deps in cfg["addons"].items():
        dep_text = ", ".join(deps) if deps else "nothing"
        names = " ".join(f"{f}/" for f in sorted(folders[addon]))
        lines.append(f"addons/{addon}/  (depends on {dep_text}): {names}")
        lines += _wrap(docs.get("addon_text", {}).get(addon, ""))
    for label, text in docs.get("root_text", {}).items():
        lines.append(label)
        lines += _wrap(text)
    lines.append("```")
    return lines


def _wrap(text: str) -> list[str]:
    if not text:
        return []
    return textwrap.wrap(text, width=110, initial_indent="    ", subsequent_indent="    ")


def transform_layout(text: str, block: list[str], rewrite: Callable[[str], str]) -> str:
    """Replaces the layout block between the markers, and inserts the markers around it the first time."""
    lines = text.split("\n")
    begin = next((i for i, line in enumerate(lines) if line.strip() == BEGIN), None)
    if begin is not None:
        end = next((i for i in range(begin + 1, len(lines)) if lines[i].strip() == END), None)
        if end is None:
            raise Stop(f"a {BEGIN} marker has no {END} marker")
        head, tail = lines[: begin + 1], lines[end:]
    else:
        start = next(
            (
                i
                for i in range(len(lines) - 1)
                if lines[i].strip() == "```" and lines[i + 1].startswith(("core/", "addons/"))
            ),
            None,
        )
        if start is None:
            raise Stop(
                "the layout code block (a fence whose first line starts core/ or addons/) was not found"
            )
        stop = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == "```"), None)
        if stop is None:
            raise Stop("the layout code block is not closed")
        head, tail = lines[:start] + [BEGIN], [END] + lines[stop + 1 :]
    return "\n".join([rewrite(line) for line in head] + block + [rewrite(line) for line in tail])


def _rehash_import(text: str, base: str, moves: dict[str, str]) -> str:
    old = godot_md5("res://" + base[len("client/") :])
    new = godot_md5("res://" + moves[base][len("client/") :])
    return re.sub(r"-" + old + r"\.", "-" + new + ".", text)


def plan(repo: Path, cfg: dict) -> dict:
    files = present_files(repo)
    tracked = set(git_lines(repo, "ls-files", "-z", "client"))
    moves: dict[str, str] = cfg["moves"]
    keep_files = set(cfg["keep"]["files"])
    keep_prefixes = tuple(cfg["keep"]["prefixes"])
    docs_cfg = cfg.get("docs", {})
    doc_files: list[str] = list(docs_cfg.get("files", []))
    layout_file = docs_cfg.get("layout_file", "")

    companion_of: dict[str, str] = {}
    primaries: list[str] = []
    for p in sorted(files):
        if is_generated(p):
            continue
        base = None
        for suffix in COMPANION_SUFFIXES:
            if p.endswith(suffix) and p[: -len(suffix)] in files:
                base = p[: -len(suffix)]
        if base is None:
            primaries.append(p)
        else:
            companion_of[p] = base

    problems: list[str] = []
    for src, dst in moves.items():
        in_src, in_dst = src in files, dst in files
        if in_src and in_dst:
            problems.append(f"{src} and {dst} both exist; the map cannot tell which is current")
        elif not in_src and not in_dst:
            problems.append(
                f"{src} is in the map but neither it nor {dst} exists (moved or removed on this base)"
            )
    for keep in sorted(keep_files):
        if keep not in files:
            problems.append(f"keep entry {keep} does not exist (moved or removed on this base)")
    for doc in doc_files:
        if not (repo / doc).is_file():
            problems.append(f"[docs] file {doc} does not exist")
    unmapped = [
        p
        for p in primaries
        if p not in keep_files
        and not p.startswith(keep_prefixes)
        and p not in moves
        and p not in moves.values()
    ]
    if unmapped or problems:
        lines = []
        if unmapped:
            lines.append("UNMAPPED client files. Add each to [moves] (to an addon) or [keep] in")
            lines.append("tools/restructure/client_map.toml, then run this script again:")
            lines += [f"  {p}" for p in unmapped]
        if problems:
            lines.append("MAP PROBLEMS:")
            lines += [f"  {p}" for p in problems]
        raise Stop("\n".join(lines))

    comp_index: dict[str, list[str]] = defaultdict(list)
    for comp, base in companion_of.items():
        comp_index[base].append(comp)
    pending: list[tuple[str, str, bool]] = []
    for src, dst in sorted(moves.items()):
        if src not in files:
            continue
        pending.append((src, dst, src in tracked))
        for comp in sorted(comp_index[src]):
            pending.append((comp, dst + comp[len(src) :], comp in tracked))

    file_map: dict[str, str] = {}
    for src, dst in moves.items():
        file_map[src[len("client/") :]] = dst[len("client/") :]
    for comp, base in companion_of.items():
        if base in moves:
            file_map[comp[len("client/") :]] = (moves[base] + comp[len(base) :])[len("client/") :]

    dir_targets: dict[str, set[str]] = defaultdict(set)
    for src, dst in moves.items():
        dir_targets[os.path.dirname(src)].add(os.path.dirname(dst))
    dir_map: dict[str, str] = {}
    for src_dir, dst_dirs in dir_targets.items():
        members = [p for p in primaries if os.path.dirname(p) == src_dir]
        if len(dst_dirs) == 1 and members and all(p in moves for p in members):
            dst_dir = next(iter(dst_dirs))
            dir_map[src_dir[len("client/") :] + "/"] = dst_dir[len("client/") :] + "/"

    old_dirs = {os.path.dirname(src)[len("client/") :] + "/" for src in moves}
    old_files = {src[len("client/") :] for src in moves}
    ancestors: set[str] = set()
    for src in moves:
        parts = src[len("client/") :].split("/")[:-1]
        for i in range(1, len(parts) + 1):
            ancestors.add("/".join(parts[:i]) + "/")
    kept_dirs = {
        p[len("client/") :].rsplit("/", 1)[0] + "/"
        for p in primaries
        if (p in keep_files or p.startswith(keep_prefixes)) and "/" in p[len("client/") :]
    }
    guard_dirs = {a for a in ancestors if a not in dir_map and a not in kept_dirs}

    def map_res(rel: str) -> str:
        if rel in file_map:
            return file_map[rel]
        if rel.endswith("/") and rel in dir_map:
            return dir_map[rel]
        return rel

    new_path_of = {p: moves.get(p, p) for p in files}
    for comp, base in companion_of.items():
        if base in moves:
            new_path_of[comp] = moves[base] + comp[len(base) :]

    rewrites: dict[str, str] = {}
    doc_set = set(doc_files)
    for p in sorted(files):
        if p in doc_set or not p.endswith(REWRITE_SUFFIXES) or is_generated(p):
            continue
        try:
            text = (repo / p).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        new_text = RES_PATH.sub(lambda m: "res://" + map_res(m.group(0)[len("res://") :]), text)
        if p in companion_of and p.endswith(".import") and companion_of[p] in moves:
            new_text = _rehash_import(new_text, companion_of[p], moves)
        for match in RES_PATH.finditer(new_text):
            rel = match.group(0)[len("res://") :]
            if rel in old_files or any(rel.startswith(d) for d in old_dirs):
                raise Stop(f"{p}: res://{rel} points at a moved location and the map does not name it")
            if rel.endswith("/") and rel in guard_dirs:
                raise Stop(
                    f"{p}: res://{rel} is a folder the moves split or emptied; the map does not name it"
                )
        if new_text != text:
            rewrites[p] = new_text

    doc_keys: dict[str, str] = {src[len("client/") :]: dst[len("client/") :] for src, dst in moves.items()}
    doc_keys.update(uniform_dirs(primaries, moves))
    doc_keys.update(docs_cfg.get("aliases", {}))
    rewrite_line = doc_rewriter(doc_keys)
    block = layout_lines(cfg, moves)
    for p in doc_files:
        text = (repo / p).read_bytes().decode("utf-8")
        if p == layout_file:
            new_text = transform_layout(text, block, rewrite_line)
        else:
            new_text = "\n".join(rewrite_line(line) for line in text.split("\n"))
        if new_text != text:
            rewrites[p] = new_text
        new_path_of[p] = p

    addon_cfg = {}
    for name, deps in cfg["addons"].items():
        addon_cfg[f"client/addons/{name}/addon.cfg"] = f"[addon]\ndepends={json.dumps(list(deps))}\n"

    return {
        "pending": pending,
        "rewrites": rewrites,
        "new_path_of": new_path_of,
        "addon_cfg": addon_cfg,
        "moves": moves,
        "companions": len(companion_of),
    }


def apply(repo: Path, plan_: dict) -> list[str]:
    changed: list[str] = []
    for src, dst, is_tracked in plan_["pending"]:
        (repo / dst).parent.mkdir(parents=True, exist_ok=True)
        if is_tracked:
            subprocess.run(["git", "mv", src, dst], cwd=repo, check=True)
        else:
            os.replace(repo / src, repo / dst)
        changed.append(f"moved {src} -> {dst}")
    for old, text in plan_["rewrites"].items():
        (repo / plan_["new_path_of"][old]).write_bytes(text.encode("utf-8"))
        changed.append(f"rewrote {plan_['new_path_of'][old]}")
    for rel, content in plan_["addon_cfg"].items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8")
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
            changed.append(f"wrote {rel}")
    emptied = {os.path.dirname(src) for src in plan_["moves"]}
    for folder in sorted(emptied, key=len, reverse=True):
        path = repo / folder
        while path.is_dir() and folder.startswith("client/") and not any(path.iterdir()):
            path.rmdir()
            changed.append(f"removed empty {folder}")
            path = path.parent
            folder = os.path.dirname(folder)
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=REPO_DEFAULT)
    parser.add_argument("--map", type=Path, default=MAP_DEFAULT)
    parser.add_argument("--check", action="store_true", help="print the plan and change nothing")
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    try:
        cfg = load_map(args.map)
        result = plan(repo, cfg)
    except Stop as stop:
        print(f"STOP, nothing changed:\n{stop}", file=sys.stderr)
        return 2
    print(f"moves: {len(result['moves'])} primary files, {result['companions']} companion files")
    print(f"to move now: {len(result['pending'])} paths")
    print(f"rewrites: {len(result['rewrites'])} files")
    for old in sorted(result["rewrites"]):
        print(f"  rewrite {old}")
    if args.check:
        return 0
    changed = apply(repo, result)
    for line in changed:
        print(f"  {line}")
    print("nothing to do: the tree already matches the map" if not changed else f"changes: {len(changed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
