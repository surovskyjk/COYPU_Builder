"""Check the backend package dependency rules (ADR 0012, decisions 1 and 2).

Every package is backend/packages/<name>/ with a pyproject.toml, a src/<import_name>/ package and a
[tool.coypu] table that must agree with PINNED below. The architect owns PINNED: a package cannot
promote itself by editing its own pyproject. A package may import only the workspace packages and the
third-party modules its pyproject declares (optional extras included), and only packages of a strictly
lower tier. A pure package does no I/O: it imports no stdlib I/O module, opens no file, and uses only the
third-party modules PINNED allows it. An extra-only dependency may not be imported at module level. A job
target may name only a package in JOB_PACKAGES, which must be a set of workspace packages. The graph of
imports must be acyclic. A module below a folder of HOST_MODULES may also import the modules its host program
provides (the Blender bridge: `bpy`, `mathutils`), and nothing else beyond its package's declarations. When
tools/check_deps_client.py exists, its main([]) is run and its violations and exit code are folded into this
check (ADR 0012, decision 3).

Exit 0 when every rule holds. Otherwise exit 1 and list each violation as file:line, the import, and the rule
broken. The graph is printed as package -> packages on every run. Standard library only.
Usage: python tools/check_deps.py [--root DIR]
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import re
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = "backend/packages"
JOB_MODULE = "backend/packages/io-gis/src/coypu_io_gis/jobs.py"
CLIENT_CHECK = Path(__file__).with_name("check_deps_client.py")
DEP_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
STDLIB = set(sys.stdlib_module_names) | {"__future__"}
DIST_OF_IMPORT = {
    "PIL": "pillow",
    "mcp_types": "mcp",
    "pyclothoids": "pyclothoids",
    "ruamel": "ruamel-yaml",
    "shapefile": "pyshp",
}
# The foreign members (ADR 0012, decision 1) are vendored or added by a later task, so a base may lack them.
# Their rows still bind when the directory exists.
FOREIGN_MEMBERS = frozenset({"coypu_engines", "coypu_params"})
IO_MODULES = frozenset(
    {
        "asyncio",
        "ftplib",
        "http",
        "multiprocessing",
        "mmap",
        "selectors",
        "shutil",
        "smtplib",
        "socket",
        "sqlite3",
        "ssl",
        "subprocess",
        "tempfile",
        "urllib",
    }
)
FILE_METHODS = frozenset({"open", "read_bytes", "read_text", "write_bytes", "write_text"})
# The architect's exemptions for code another program runs: a folder (below a package's src/) and the modules
# that program's Python provides there. The Blender bridge runs inside Blender (T-236, ADR 0025 §7).
HOST_MODULES: dict[str, frozenset[str]] = {
    "coypu_io_render/bridge/": frozenset({"bpy", "mathutils"}),
}


@dataclass(frozen=True)
class Pin:
    tier: int
    pure: bool
    third: frozenset[str] = frozenset()


# The architect's table (ADR 0012). Third-party names are import names. A pure package may use only these.
PINNED: dict[str, Pin] = {
    "coypu_kernel": Pin(0, True, frozenset({"numpy", "scipy", "pyproj"})),
    "coypu_params": Pin(0, True, frozenset({"ruamel", "jsonschema"})),
    "coypu_engines": Pin(0, True, frozenset({"numpy", "pyclothoids"})),
    "coypu_kinematics": Pin(1, True, frozenset({"numpy"})),
    "coypu_model": Pin(1, True, frozenset({"numpy", "networkx"})),
    "coypu_design": Pin(2, True, frozenset({"numpy", "scipy", "networkx"})),
    "coypu_drafting": Pin(3, True, frozenset({"numpy"})),
    "coypu_io_drawings": Pin(4, False),
    "coypu_io_bcf": Pin(4, False),
    "coypu_io_reports": Pin(4, False),
    "coypu_protocol": Pin(2, False),
    "coypu_document": Pin(3, False),
    "coypu_mcp": Pin(3, False),
    "coypu_io_landxml": Pin(4, False),
    "coypu_io_mesh": Pin(4, False),
    "coypu_io_ifc": Pin(4, False),
    "coypu_io_model": Pin(4, False),
    "coypu_io_coypu": Pin(5, False),
    "coypu_io_render": Pin(5, False),
    "coypu_io_gis": Pin(6, False),
    "coypu_server": Pin(7, False),
    "coypu_cli": Pin(8, False),
}


@dataclass
class Package:
    dist: str
    import_name: str
    pin: Pin
    directory: Path
    workspace: set[str] = field(default_factory=set)
    third: set[str] = field(default_factory=set)
    third_extra: set[str] = field(default_factory=set)

    @property
    def src(self) -> Path:
        return self.directory / "src" / self.import_name


def normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency_names(specs: list[str], where: str, problems: list[str]) -> list[str]:
    names = []
    for spec in specs:
        match = DEP_NAME.match(spec)
        if match is None:
            problems.append(f"{where}: cannot read dependency {spec!r}")
        else:
            names.append(normalise(match.group(1)))
    return names


def load_packages(root: Path, problems: list[str]) -> dict[str, Package]:
    packages: dict[str, Package] = {}
    base = root / PACKAGES
    if not base.is_dir():
        problems.append(f"no {PACKAGES} directory")
        return packages
    for directory in sorted(p for p in base.iterdir() if p.is_dir()):
        where = directory.relative_to(root).as_posix()
        pyproject = directory / "pyproject.toml"
        if not pyproject.is_file():
            problems.append(f"{where}: no pyproject.toml")
            continue
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            problems.append(f"{where}/pyproject.toml: cannot be read: {exc}")
            continue
        project = data.get("project", {})
        coypu = data.get("tool", {}).get("coypu", {})
        name = coypu.get("import_name")
        if name not in PINNED:
            problems.append(f"{where}: [tool.coypu] import_name {name!r} is not in the architect table")
            continue
        pin = PINNED[name]
        if coypu.get("tier") != pin.tier or coypu.get("pure") is not pin.pure:
            problems.append(
                f"{where}: [tool.coypu] tier and pure disagree with the architect table "
                f"(table: tier {pin.tier}, pure {pin.pure})"
            )
        package = Package(
            dist=normalise(project.get("name", "")), import_name=name, pin=pin, directory=directory
        )
        if not package.src.is_dir():
            problems.append(f"{where}: no src/{name} package")
        for path in sorted((directory / "src").rglob("*.py")) if (directory / "src").is_dir() else []:
            if package.src not in path.parents:
                problems.append(f"{path.relative_to(root).as_posix()}: a module outside src/{name}")
        for dep in dependency_names(list(project.get("dependencies", [])), where, problems):
            (package.workspace if dep.startswith("coypu-") else package.third).add(dep)
        for extra in project.get("optional-dependencies", {}).values():
            for dep in dependency_names(list(extra), where, problems):
                if not dep.startswith("coypu-") and dep not in package.third:
                    package.third_extra.add(dep)
        packages[name] = package
    for name in PINNED:
        if name not in packages and name not in FOREIGN_MEMBERS:
            problems.append(f"{PACKAGES}: the architect table names {name}, which has no package")
    return packages


def imports_and_file_access(tree: ast.AST) -> Iterator[tuple[ast.AST, str, str, bool, str]]:
    """(node, "import" or "call", name, at module level, statement) for every import, literal string import,
    builtin or pathlib file access in the tree."""

    def walk(node: ast.AST, lazy: bool) -> Iterator[tuple[ast.AST, str, str, bool, str]]:
        for child in ast.iter_child_nodes(node):
            child_lazy = lazy or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            statement = ast.unparse(child) if isinstance(child, (ast.Import, ast.ImportFrom)) else ""
            if isinstance(child, ast.ImportFrom) and not child.level:
                yield child, "import", (child.module or "").split(".")[0], lazy, statement
            elif isinstance(child, ast.Import):
                for alias in child.names:
                    yield child, "import", alias.name.split(".")[0], lazy, statement
            elif isinstance(child, ast.Call):
                yield from calls(child, lazy)
            yield from walk(child, child_lazy)

    def calls(call: ast.Call, lazy: bool) -> Iterator[tuple[ast.AST, str, str, bool, str]]:
        func = call.func
        dynamic = (isinstance(func, ast.Name) and func.id in {"__import__", "import_module"}) or (
            isinstance(func, ast.Attribute) and func.attr == "import_module"
        )
        text = ast.unparse(call)
        if (
            dynamic
            and call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            yield call, "import", call.args[0].value.split(".")[0], lazy, text
        if (isinstance(func, ast.Name) and func.id == "open") or (
            isinstance(func, ast.Attribute) and func.attr in FILE_METHODS
        ):
            yield call, "call", text, lazy, text

    return walk(tree, False)


def host_modules(module: str) -> frozenset[str]:
    """The modules a host program provides to `module`, a path below a package's src/ folder."""
    return frozenset().union(*(names for folder, names in HOST_MODULES.items() if module.startswith(folder)))


def check_package(
    package: Package, packages: dict[str, Package], root: Path, edges: dict[str, set[str]]
) -> list[str]:
    problems: list[str] = []
    by_dist = {p.dist: p for p in packages.values()}
    for dep in sorted(package.workspace):
        if dep not in by_dist:
            problems.append(f"{package.dist}: declares {dep}, which is not a package under {PACKAGES}")
        elif by_dist[dep].pin.tier >= package.pin.tier:
            problems.append(
                f"{package.dist} (tier {package.pin.tier}) declares {dep} (tier {by_dist[dep].pin.tier})"
            )
        elif package.pin.pure and not by_dist[dep].pin.pure:
            problems.append(f"pure package {package.dist} declares the non-pure package {dep}")

    for path in sorted(package.src.rglob("*.py")):
        where = path.relative_to(root).as_posix()
        hosted = host_modules(path.relative_to(package.src.parent).as_posix())
        try:
            tree = ast.parse(path.read_bytes(), filename=str(path))
        except SyntaxError as exc:
            problems.append(f"{where}:{exc.lineno}: syntax error: {exc.msg}")
            continue
        for node, kind, name, lazy, statement in imports_and_file_access(tree):
            line = f"{where}:{node.lineno}: {statement or name}"
            if kind == "call":
                if package.pin.pure:
                    problems.append(f"{line}: a pure package does no file access")
                continue
            if name in hosted:
                continue
            problems += check_import(package, packages, edges, name, lazy, line)
    return problems


def check_import(
    package: Package,
    packages: dict[str, Package],
    edges: dict[str, set[str]],
    top: str,
    lazy: bool,
    line: str,
) -> list[str]:
    if not top:
        return []
    if top == "coypu_builder":
        return [f"{line}: a member must not import the meta-package coypu_builder"]
    if top.startswith("coypu_"):
        target = packages.get(top)
        if target is None:
            return [f"{line}: {top} is not a package under {PACKAGES}"]
        if target is package:
            return []
        edges.setdefault(package.import_name, set()).add(top)
        problems = []
        if target.dist not in package.workspace:
            problems.append(f"{line}: {top} is not declared by {package.dist}")
        if target.pin.tier >= package.pin.tier:
            problems.append(
                f"{line}: layer order: {top} (tier {target.pin.tier}) is not below tier {package.pin.tier}"
            )
        if package.pin.pure and not target.pin.pure:
            problems.append(f"{line}: pure package {package.dist} imports the non-pure {top}")
        return problems
    if top in STDLIB:
        if package.pin.pure and top in IO_MODULES:
            return [f"{line}: a pure package may not use the I/O module {top}"]
        return []
    dist = DIST_OF_IMPORT.get(top, normalise(top))
    if dist in package.third_extra and not lazy:
        return [f"{line}: {top} is only an optional extra of {package.dist} and is imported at module level"]
    if dist not in package.third and dist not in package.third_extra:
        return [f"{line}: third-party {top} is not declared by {package.dist}"]
    if package.pin.pure and top not in package.pin.third:
        return [
            f"{line}: pure package {package.dist} may not use {top} "
            f"(the table allows {sorted(package.pin.third)})"
        ]
    return []


def job_package_problems(root: Path, packages: dict[str, Package]) -> list[str]:
    """JOB_PACKAGES must name workspace packages, and every *_TARGET string in any package must name a module
    inside JOB_PACKAGES (F5): a process job runs only those."""
    path = root / JOB_MODULE
    if not path.is_file():
        return [f"{JOB_MODULE}: the job runner module is missing"]
    job_names: set[str] | None = None
    for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "JOB_PACKAGES" for t in node.targets):
            job_names = {
                c.value
                for c in ast.walk(node.value)
                if isinstance(c, ast.Constant) and isinstance(c.value, str)
            }
    if job_names is None:
        return [f"{JOB_MODULE}: JOB_PACKAGES is not defined"]
    if not job_names:
        return [f"{JOB_MODULE}: JOB_PACKAGES names no package"]
    problems = [
        f"{JOB_MODULE}: JOB_PACKAGES names {name}, not a workspace package"
        for name in sorted(job_names - set(packages))
    ]
    for package in packages.values():
        for source in sorted(package.src.rglob("*.py")):
            tree = ast.parse(source.read_bytes(), filename=str(source))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Constant):
                    continue
                value = node.value.value
                names = [t.id for t in node.targets if isinstance(t, ast.Name) and t.id.endswith("_TARGET")]
                if not names or not isinstance(value, str):
                    continue
                module = value.partition(":")[0].split(".")[0]
                if module not in job_names:
                    where = source.relative_to(root).as_posix()
                    problems.append(f"{where}:{node.lineno}: {names[0]} = {value!r} is outside JOB_PACKAGES")
    return problems


def find_cycle(edges: dict[str, set[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in sorted(edges.get(node, ())):
            if state.get(nxt) == 1:
                return [*stack[stack.index(nxt) :], nxt]
            if state.get(nxt) is None:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in sorted(edges):
        if state.get(node) is None:
            found = visit(node)
            if found:
                return found
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the backend package dependency rules.")
    parser.add_argument(
        "--root", type=Path, default=ROOT, help="the repository root (default: this checkout)"
    )
    parser.add_argument("--client", type=Path, default=CLIENT_CHECK, help="the client checker, if present")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    problems: list[str] = []
    packages = load_packages(root, problems)
    if not packages:
        problems.append(f"no package found under {PACKAGES}")
    edges: dict[str, set[str]] = {}
    for package in packages.values():
        problems += check_package(package, packages, root, edges)
    problems += job_package_problems(root, packages)
    cycle = find_cycle(edges)
    if cycle:
        problems.append("import cycle between packages: " + " -> ".join(cycle))

    print("package dependency graph (actual imports, package -> packages):")
    for name in sorted(packages):
        targets = sorted(edges.get(name, ()))
        print(f"  {name} -> {', '.join(targets) if targets else '(none)'}")
    edge_count = sum(map(len, edges.values()))
    print(f"acyclic: {'no' if cycle else 'yes'}; packages: {len(packages)}; import edges: {edge_count}")
    status = 0
    if problems:
        print(f"{len(problems)} violation(s):")
        for problem in problems:
            print(f"  {problem}")
        status = 1
    else:
        print("ok: every import is declared, every layer order holds, pure packages are pure")
    if args.client.is_file():
        print(f"client check ({args.client.name}):")
        client_status = run_client_check(args.client)
        print(f"client check exit: {client_status}")
        status = status or client_status
    return status


def run_client_check(path: Path) -> int:
    """Import the client checker from its file and return its main([]) exit code (ADR 0012, decision 3)."""
    spec = importlib.util.spec_from_file_location("check_deps_client", path)
    if spec is None or spec.loader is None:
        print(f"  {path.name}: cannot be loaded")
        return 1
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return int(module.main([]))


if __name__ == "__main__":
    raise SystemExit(main())
