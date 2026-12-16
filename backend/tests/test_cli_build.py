"""T-231 A, contract 4 and criteria 3, 5, 6 and 7 (the CLI's share): `build` and `export` exit 0 when they
succeed, 1 when a step fails, 2 on a usage or file error and 3 when an export's validation fails; `--json`
prints the report; the smoke recipe builds the same tables twice with a fixed clock and the same seed, and a
random seed changes only ids. Every subprocess has a deadline: a hang fails instead of waiting."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from timing_budget import assert_within_budget

BACKEND = Path(__file__).resolve().parents[1]
SMOKE = BACKEND / "tests" / "fixtures" / "recipes" / "kralupy_smoke"
SMOKE_TIME = "2026-12-15T10:00:00Z"
DEADLINE_S = 300
HEADER = "schema: coypu/build/1\nproject:\n  name: cli\n  crs: EPSG:5514\n  base_point: auto\nsteps:\n"


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "coypu_cli", *args],
        capture_output=True,
        text=True,
        timeout=DEADLINE_S,
        check=False,
        cwd=BACKEND,
    )


def _recipe(folder: Path, steps: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "recipe.yaml"
    path.write_bytes((HEADER + steps).encode("utf-8"))
    return path


def _tables(project: Path) -> dict[str, list[tuple]]:
    conn = sqlite3.connect(project)
    try:
        names = [
            row[0] for row in conn.execute("select name from sqlite_master where type='table' order by name")
        ]
        return {name: sorted(conn.execute(f'select * from "{name}"').fetchall(), key=repr) for name in names}
    finally:
        conn.close()


def test_a_build_that_succeeds_exits_zero_and_prints_its_report(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - variant.create:\n      name: a\n")
    out = tmp_path / "out" / "a.coypub"
    out.parent.mkdir()
    result = _cli("build", str(recipe), "-o", str(out), "--time", SMOKE_TIME, "--json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["steps"] == 1
    assert report["exports"] == []
    assert report["cursor"] == 1
    assert out.is_file()
    assert "step 1/1 variant.create" in result.stderr


def test_a_step_that_fails_exits_one_and_writes_no_file(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - variant.activate:\n      id: no-such-variant\n")
    out = tmp_path / "out" / "fail.coypub"
    out.parent.mkdir()
    result = _cli("build", str(recipe), "-o", str(out), "--json")
    assert result.returncode == 1, result.stderr
    assert json.loads(result.stdout)["ok"] is False
    assert not out.exists()


def test_a_recipe_the_schema_refuses_exits_two(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - no.such_method: {}\n")
    out = tmp_path / "out" / "x.coypub"
    out.parent.mkdir()
    result = _cli("build", str(recipe), "-o", str(out))
    assert result.returncode == 2
    assert "recipe.unknown_method" in result.stderr or "no.such_method" in result.stderr
    assert not out.exists()


def test_a_missing_recipe_file_exits_two(tmp_path):
    result = _cli("build", str(tmp_path / "missing.yaml"), "-o", str(tmp_path / "x.coypub"))
    assert result.returncode == 2


def test_an_output_without_the_project_suffix_exits_two(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - variant.create:\n      name: a\n")
    result = _cli("build", str(recipe), "-o", str(tmp_path / "x.zip"))
    assert result.returncode == 2


def test_a_time_that_is_not_a_date_exits_two(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - variant.create:\n      name: a\n")
    result = _cli("build", str(recipe), "-o", str(tmp_path / "x.coypub"), "--time", "not-a-date")
    assert result.returncode == 2


def test_an_existing_output_needs_force(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - variant.create:\n      name: a\n")
    out = tmp_path / "x.coypub"
    out.write_bytes(b"old")
    assert _cli("build", str(recipe), "-o", str(out)).returncode == 2
    assert out.read_bytes() == b"old"
    assert _cli("build", str(recipe), "-o", str(out), "--force").returncode == 0


def test_an_export_that_the_design_refuses_exits_three(tmp_path):
    recipe = _recipe(
        tmp_path / "r",
        "  - variant.create:\n      name: a\n"
        "exports:\n  - landxml:\n      path: out.xml\n      design_ids: [no-such-design]\n",
    )
    out = tmp_path / "out" / "x.coypub"
    out.parent.mkdir()
    result = _cli("build", str(recipe), "-o", str(out))
    assert result.returncode == 3, result.stderr
    assert not out.exists()


def test_the_smoke_recipe_builds_the_same_tables_twice_and_within_a_minute(tmp_path):
    first, second = tmp_path / "a" / "smoke.coypub", tmp_path / "b" / "smoke.coypub"
    first.parent.mkdir()
    second.parent.mkdir()
    started = time.perf_counter()
    one = _cli("build", str(SMOKE / "recipe.yaml"), "-o", str(first), "--time", SMOKE_TIME)
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert one.returncode == 0, one.stderr
    two = _cli("build", str(SMOKE / "recipe.yaml"), "-o", str(second), "--time", SMOKE_TIME)
    assert two.returncode == 0, two.stderr
    assert _tables(first) == _tables(second)
    assert_within_budget([elapsed_ms], 60_000, "the smoke build")


def test_a_random_seed_changes_only_the_ids(tmp_path):
    seeded_a, seeded_b = tmp_path / "s1" / "smoke.coypub", tmp_path / "s2" / "smoke.coypub"
    random_out = tmp_path / "rn" / "smoke.coypub"
    for path in (seeded_a, seeded_b, random_out):
        path.parent.mkdir()
    assert (
        _cli("build", str(SMOKE / "recipe.yaml"), "-o", str(seeded_a), "--time", SMOKE_TIME).returncode == 0
    )
    assert (
        _cli("build", str(SMOKE / "recipe.yaml"), "-o", str(seeded_b), "--time", SMOKE_TIME).returncode == 0
    )
    assert (
        _cli(
            "build",
            str(SMOKE / "recipe.yaml"),
            "-o",
            str(random_out),
            "--time",
            SMOKE_TIME,
            "--id-seed",
            "random",
        ).returncode
        == 0
    )
    seeded, random_tables = _tables(seeded_a), _tables(random_out)
    assert seeded == _tables(seeded_b)
    assert seeded.keys() == random_tables.keys()
    assert {name: len(rows) for name, rows in seeded.items()} == {
        name: len(rows) for name, rows in random_tables.items()
    }
    assert seeded != random_tables


def _design_recipe(folder: Path) -> Path:
    steps = (
        "  - design.create:\n      name: a\n"
        "      pis:\n        - {e: -1000, n: -1000}\n        - {e: -1500, n: -1000}\n"
        "        - {e: -1900, n: -1300}\n"
        "      vpis:\n        - {station: 0, height: 200}\n        - {station: 400, height: 210}\n"
        "        - {station: 700, height: 205}\n"
    )
    return _recipe(folder, steps)


def _design_id(project: Path) -> str:
    conn = sqlite3.connect(project)
    try:
        return conn.execute("select id from entity where kind = 'alignment_design'").fetchone()[0]
    finally:
        conn.close()


def test_export_writes_the_named_file_from_a_built_project(tmp_path):
    project = tmp_path / "out" / "built.coypub"
    project.parent.mkdir()
    assert _cli("build", str(_design_recipe(tmp_path / "r")), "-o", str(project)).returncode == 0
    target = tmp_path / "out" / "exported.xml"
    result = _cli("export", str(project), "--landxml", str(target), "--design", _design_id(project), "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True and payload["exports"][0]["kind"] == "landxml"
    assert "LandXML" in target.read_text(encoding="utf-8")


def test_export_with_nothing_named_exits_two(tmp_path):
    project = tmp_path / "p.coypub"
    project.write_bytes(b"x")
    result = _cli("export", str(project))
    assert result.returncode == 2


def test_export_of_a_missing_project_exits_two(tmp_path):
    result = _cli("export", str(tmp_path / "none.coypub"), "--landxml", str(tmp_path / "x.xml"))
    assert result.returncode == 2


def test_export_without_force_keeps_an_existing_file(tmp_path):
    recipe = _recipe(tmp_path / "r", "  - variant.create:\n      name: a\n")
    project = tmp_path / "out" / "built.coypub"
    project.parent.mkdir()
    assert _cli("build", str(recipe), "-o", str(project)).returncode == 0
    target = tmp_path / "out" / "exported.xml"
    target.write_bytes(b"keep")
    assert _cli("export", str(project), "--landxml", str(target)).returncode == 2
    assert target.read_bytes() == b"keep"
