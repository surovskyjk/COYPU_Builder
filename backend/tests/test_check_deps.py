"""tools/check_deps.py folds the client checker's exit code into its own (ADR 0012, decision 3), and lets only
the Blender bridge's folder import Blender's own modules (T-236)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[2]


def load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_deps", REPO / "tools" / "check_deps.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_client_checker_exit_code_and_violations_are_folded_in(tmp_path, capsys):
    stub = tmp_path / "check_deps_client.py"
    stub.write_bytes(b"def main(argv=None):\n    print('  stub violation')\n    return 3\n")
    status = load_checker().main(["--client", str(stub)])
    out = capsys.readouterr().out
    assert status == 3
    assert "stub violation" in out
    assert "client check exit: 3" in out


def test_the_real_tree_passes_when_no_client_checker_exists(tmp_path, capsys):
    assert load_checker().main(["--client", str(tmp_path / "absent.py")]) == 0
    assert "ok: every import is declared" in capsys.readouterr().out


def _module(root: Path, package: str, relative: str, source: str) -> None:
    path = root / "backend" / "packages" / package / "src" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source.encode("utf-8"))


def _package(checker: ModuleType, root: Path, folder: str, import_name: str):
    return checker.Package(
        dist=f"coypu-{folder}",
        import_name=import_name,
        pin=checker.PINNED[import_name],
        directory=root / "backend" / "packages" / folder,
    )


def test_only_the_blender_bridge_may_import_blenders_modules(tmp_path):
    checker = load_checker()
    bridge = "import bpy\nimport mathutils\nfrom mathutils import Vector\nimport numpy\n"
    _module(tmp_path, "io-render", "coypu_io_render/bridge/script.py", bridge)
    _module(tmp_path, "io-render", "coypu_io_render/job.py", "import bpy\n")
    _module(tmp_path, "io-mesh", "coypu_io_mesh/bridge/script.py", "import mathutils\n")
    render = _package(checker, tmp_path, "io-render", "coypu_io_render")
    mesh = _package(checker, tmp_path, "io-mesh", "coypu_io_mesh")
    packages = {"coypu_io_render": render, "coypu_io_mesh": mesh}
    problems = checker.check_package(render, packages, tmp_path, {})
    problems += checker.check_package(mesh, packages, tmp_path, {})
    undeclared = "{}: third-party {} is not declared by {}"
    assert sorted(problems) == [
        undeclared.format(
            "backend/packages/io-mesh/src/coypu_io_mesh/bridge/script.py:1: import mathutils",
            "mathutils",
            "coypu-io-mesh",
        ),
        undeclared.format(
            "backend/packages/io-render/src/coypu_io_render/bridge/script.py:4: import numpy",
            "numpy",
            "coypu-io-render",
        ),
        undeclared.format(
            "backend/packages/io-render/src/coypu_io_render/job.py:1: import bpy", "bpy", "coypu-io-render"
        ),
    ]
    assert checker.host_modules("coypu_io_render/bridge/coypu_blender_bridge.py") == {"bpy", "mathutils"}
    assert checker.host_modules("coypu_io_render/process.py") == frozenset()
