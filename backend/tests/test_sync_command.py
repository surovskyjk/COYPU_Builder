"""T-305: every message that tells the user to install an extra gives the one command with all of them,
because `uv sync` removes the extras a command leaves out."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from coypu_kernel.extras import EXTRAS, SYNC_COMMAND

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
WHOLE = {"packages/kernel/src/coypu_kernel/extras.py"}  # the helper itself, whose text explains the command


def test_the_command_names_every_extra_of_the_backend() -> None:
    declared = tomllib.loads((BACKEND / "pyproject.toml").read_text("utf-8"))["project"]
    assert sorted(EXTRAS) == sorted(declared["optional-dependencies"])
    assert SYNC_COMMAND.split() == ["uv", "sync", *(word for name in EXTRAS for word in ("--extra", name))]


def _sources() -> list[Path]:
    found = sorted((BACKEND / "packages").glob("*/src/**/*.py"))
    found += [
        path for path in sorted((ROOT / "client/addons").glob("coypu_*/**/*.gd")) if path.stat().st_size
    ]
    return [path for path in found if path.relative_to(BACKEND, walk_up=True).as_posix() not in WHOLE]


def test_no_source_writes_a_command_that_would_remove_an_extra() -> None:
    wrong = []
    for path in _sources():
        text = path.read_text("utf-8")
        for match in re.finditer(r"uv sync(?: --extra \w+)*|with --extra \w+", text):
            if match.group() != SYNC_COMMAND:
                wrong.append((path.name, match.group()))
    assert wrong == []


@pytest.mark.parametrize(
    ("module", "key"),
    [
        ("coypu_io_gis.message_keys", "gis.extra_missing"),
        ("coypu_io_drawings.message_keys", "drawing.pdf_unavailable"),
        ("coypu_io_ifc.message_keys", "ifc.unavailable"),
        ("coypu_io_reports.message_keys", "report.xlsx_unavailable"),
        ("coypu_server.message_keys", "gltf.polygon_needs_gis"),
    ],
)
def test_the_message_of_a_missing_package_gives_the_whole_command(module: str, key: str) -> None:
    import importlib

    assert SYNC_COMMAND in importlib.import_module(module).MESSAGES[key]


def test_a_missing_gis_package_is_keyed_with_its_name(monkeypatch: pytest.MonkeyPatch) -> None:
    from coypu_io_gis.envelope import GisExtraMissing
    from coypu_io_gis.terrain import las

    def missing(name: str) -> None:
        raise ImportError(name)

    monkeypatch.setattr(las, "import_module", missing)
    with pytest.raises(GisExtraMissing) as raised:
        las._laspy()
    assert raised.value.key == "gis.extra_missing" and raised.value.message_args == {"module": "laspy"}
    assert SYNC_COMMAND in str(raised.value)


def test_serve_has_no_option_it_does_not_read(capsys: pytest.CaptureFixture[str]) -> None:
    from coypu_cli.__main__ import build_parser

    with pytest.raises(SystemExit):
        build_parser().parse_args(["serve", "--project", "plan.coypub"])
    assert "--project" in capsys.readouterr().err
