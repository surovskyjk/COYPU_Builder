"""tools/check_deps.py folds the client checker's exit code into its own (ADR 0012, decision 3)."""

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
