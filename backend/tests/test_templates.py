"""T-176, criterion 2: project templates. Every built-in template loads and passes its schema; a unit error is
refused with its line and column; the user's templates are listed, and a broken one is listed with its error
without stopping the others. Also `project.new` with a template: the CRS it defaults to, and the record in the
project's `definition` table."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from coypu_params import DefinitionError, compile_expr, quantity
from coypu_params.template import TEMPLATE_SCHEMA_1, load_template, registry
from coypu_server import templates
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client

BUILTIN_DIR = Path(__file__).resolve().parents[1] / "packages/params/src/coypu_params/templates"
BUILTIN_NAMES = ("heavy_rail_double", "heavy_rail_single", "tram", "trolleybus")


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


@pytest.fixture
def user_folder(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "templates"
    folder.mkdir()
    monkeypatch.setattr(templates, "user_templates_dir", lambda: folder)
    return folder


def _tram_text() -> str:
    return (BUILTIN_DIR / "tram.yaml").read_bytes().decode("utf-8")


async def _hello(client: Client) -> None:
    reply, _ = await client.call("hello", "session.hello", {"client": "pytest", "client_version": "0"})
    assert reply.type == "res", reply.error


# --- the built-in templates --------------------------------------------------------------------------------


def test_every_builtin_template_loads_and_passes_its_schema():
    entries = templates.builtin_templates()
    assert tuple(entry.name for entry in entries) == BUILTIN_NAMES
    for entry in entries:
        assert entry.error is None, entry.error
        assert entry.source == "builtin"
        assert entry.template is not None
        assert entry.file == f"{entry.name}.yaml"
        data = registry().validate(__import__("coypu_params").load(entry.text, source=entry.file))
        assert data["schema"] == "coypu/template/1"
        assert data["name"] == entry.name


def test_each_builtin_template_says_its_values_are_examples():
    for path in sorted(BUILTIN_DIR.glob("*.yaml")):
        head = path.read_bytes().decode("utf-8").split("schema:")[0].lower()
        assert "example" in head, path.name


def test_the_builtin_modes_and_track_counts():
    by_name = {entry.name: entry.template for entry in templates.builtin_templates()}
    assert {name: (t.mode, t.tracks) for name, t in by_name.items() if t is not None} == {
        "heavy_rail_double": ("heavy_rail", 2),
        "heavy_rail_single": ("heavy_rail", 1),
        "tram": ("light_rail_tram", 2),
        "trolleybus": ("trolleybus", 2),
    }
    for template in by_name.values():
        assert template is not None
        if template.tracks == 2:
            assert template.track_spacing_m is not None and template.track_spacing_m > 0.0


def test_the_double_track_spacing_and_its_widening_table_are_read():
    template = load_template(_tram_text(), source="tram.yaml")
    assert template.track_spacing_m == 3.0
    assert [(row.max_radius_m, row.e_m) for row in template.widening] == [(50.0, 0.3), (100.0, 0.15)]


def test_the_length_rule_is_evaluated_through_the_expression_language():
    template = load_template(_tram_text(), source="tram.yaml")
    rule = compile_expr("max(10 m, 0.1 * R)")
    for radius in (50.0, 100.0, 250.0, 1000.0):
        expected = rule.evaluate({"R": quantity(radius, "m")}).value
        assert template.transition_length_m(radius) == expected


def test_the_defaults_are_stored_in_si():
    template = load_template(_tram_text(), source="tram.yaml")
    assert template.defaults.radius_m == quantity(100.0, "m").value
    assert template.defaults.vertical_radius_m == quantity(1000.0, "m").value
    assert template.defaults.max_cant_mm == pytest.approx(100.0, abs=1e-9)
    assert template.defaults.design_speed_ms == quantity(50.0, "km/h").value
    assert template.crs_epsg == 5514


# --- refusals ----------------------------------------------------------------------------------------------


def _position(text: str, needle: str) -> tuple[int, int]:
    """The 1-based line and column of `needle` in `text`."""
    index = text.index(needle)
    line = text.count("\n", 0, index) + 1
    column = index - (text.rfind("\n", 0, index) + 1) + 1
    return line, column


def test_a_length_rule_that_gives_a_speed_is_refused_with_its_line_and_column():
    text = _tram_text().replace("max(10 m, 0.1 * R)", "R / 2 s")
    with pytest.raises(DefinitionError) as caught:
        load_template(text, source="speedy.yaml")
    line, column = _position(text, "R / 2 s")
    assert (caught.value.line, caught.value.column) == (line, column)
    assert str(caught.value).startswith(f"speedy.yaml:{line}:{column}: ")
    assert "transition_length" in caught.value.message


def test_a_dimension_error_inside_a_quoted_rule_points_into_the_rule():
    text = _tram_text().replace("max(10 m, 0.1 * R)", '"max(10 m, R * V)"')
    with pytest.raises(DefinitionError) as caught:
        load_template(text, source="mixed.yaml")
    line, column = _position(text, "max(10 m, R * V)")
    assert (caught.value.line, caught.value.column) == (line, column)


@pytest.mark.parametrize(
    ("old", "new", "needle"),
    [
        ("radius: 100 m", "radius: 100 km/h", "100 km/h"),
        ("design_speed: 50 km/h", "design_speed: 50 m", "50 m\n"),
        ("max_cant: 100 mm", "max_cant: 100", "100\n  design"),
    ],
)
def test_each_default_is_checked_against_its_unit(old, new, needle):
    text = _tram_text().replace(old, new)
    with pytest.raises(DefinitionError) as caught:
        load_template(text, source="units.yaml")
    assert caught.value.line == _position(text, needle)[0]


def test_two_tracks_need_their_spacing():
    text = _tram_text().replace("track_spacing_m: 3.0\n", "")
    with pytest.raises(DefinitionError, match="track_spacing_m"):
        load_template(text, source="spacing.yaml")


def test_an_unknown_key_and_another_kind_are_refused():
    with pytest.raises(DefinitionError, match="unknown key 'colour'"):
        load_template(_tram_text() + "colour: red\n", source="key.yaml")
    with pytest.raises(DefinitionError, match="coypu/template/1"):
        load_template("schema: coypu/section/1\nname: x\n", source="kind.yaml")


def test_the_widening_rows_must_rise_in_radius():
    text = _tram_text().replace("max_radius_m: 100", "max_radius_m: 40")
    with pytest.raises(DefinitionError) as caught:
        load_template(text, source="widening.yaml")
    assert caught.value.line == _position(text, "max_radius_m: 40")[0]


def test_the_schema_is_a_json_schema_of_the_template_kind():
    assert TEMPLATE_SCHEMA_1["properties"]["schema"] == {"const": "coypu/template/1"}
    assert "track_spacing_m" in TEMPLATE_SCHEMA_1["properties"]
    assert "widening" in TEMPLATE_SCHEMA_1["properties"]


# --- the user's templates ----------------------------------------------------------------------------------


def test_the_user_folder_is_in_the_config_folder():
    from coypu_protocol import paths

    assert templates.user_templates_dir() == paths.config_dir() / "templates"


async def test_a_user_template_is_listed_and_a_broken_one_is_listed_with_its_error(server_url, user_folder):
    mine = _tram_text().replace("name: tram", "name: my_tram")
    (user_folder / "my_tram.yaml").write_bytes(mine.encode("utf-8"))
    broken = _tram_text().replace("max(10 m, 0.1 * R)", "R / 2 s")
    (user_folder / "broken.yaml").write_bytes(broken.encode("utf-8"))
    (user_folder / "notes.txt").write_bytes(b"not a template")
    async with connect(server_url) as ws:
        client = Client(ws)
        await _hello(client)
        listed = (await client.ok("t", "template.list"))["templates"]
    by_name = {item["name"]: item for item in listed}
    assert [item["name"] for item in listed if item["source"] == "builtin"] == list(BUILTIN_NAMES)
    assert by_name["my_tram"]["source"] == "user"
    assert by_name["my_tram"]["error"] is None
    assert by_name["my_tram"]["mode"] == "light_rail_tram"
    assert by_name["my_tram"]["crs"] == "EPSG:5514"
    assert by_name["broken"]["source"] == "user"
    assert by_name["broken"]["mode"] == ""
    line, column = _position(broken, "R / 2 s")
    assert by_name["broken"]["error"].startswith(f"broken.yaml:{line}:{column}: ")
    assert "notes" not in by_name
    assert len(listed) == len(BUILTIN_NAMES) + 2


def test_a_user_template_shadows_a_builtin_of_the_same_name_and_a_broken_one_does_not(user_folder):
    custom = _tram_text().replace("radius: 100 m", "radius: 120 m")
    (user_folder / "tram.yaml").write_bytes(custom.encode("utf-8"))
    found = templates.find_template("tram")
    assert found.source == "user"
    assert found.template is not None and found.template.defaults.radius_m == 120.0
    (user_folder / "tram.yaml").write_bytes(b"schema: coypu/template/1\nname: tram\n")
    assert templates.find_template("tram").source == "builtin"


def test_an_oversized_or_undecodable_user_file_is_listed_with_its_error(user_folder):
    (user_folder / "big.yaml").write_bytes(b"#" * (1024 * 1024 + 1))
    (user_folder / "latin.yaml").write_bytes(b"name: \xe9\n")
    errors = {entry.name: entry.error for entry in templates.user_templates()}
    assert errors["big"] is not None and "1 MiB" in errors["big"]
    assert errors["latin"] is not None and "UTF-8" in errors["latin"]


# --- project.new with a template ---------------------------------------------------------------------------


async def test_project_new_with_a_template_records_it_and_takes_its_crs(server_url, tmp_path, user_folder):
    path = tmp_path / "templated.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await _hello(client)
        made = await client.ok("n", "project.new", {"template": "tram"})
        assert made["crs"] == "EPSG:5514"
        await client.ok("s", "project.save", {"path": str(path)})
        pinned = await client.ok("n2", "project.new", {"template": "tram", "crs": "EPSG:32633"})
        assert pinned["crs"] == "EPSG:32633"
    text = _tram_text()
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT sha256, kind, name, version, media_type, text FROM definition").fetchall()
    finally:
        conn.close()
    assert rows == [
        (hashlib.sha256(text.encode("utf-8")).hexdigest(), "template", "tram", "1", "application/yaml", text)
    ]


async def test_project_new_without_a_template_records_none(server_url, tmp_path):
    path = tmp_path / "plain.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(path)})
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM definition").fetchone() == (0,)
    finally:
        conn.close()


async def test_an_unknown_or_broken_template_is_refused_and_the_project_stays(server_url, user_folder):
    (user_folder / "broken.yaml").write_bytes(_tram_text().replace("10 m", "10 s").encode("utf-8"))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        before = await client.ok("g", "project.get")
        for name in ("nothing_called_this", "broken"):
            reply, _ = await client.call("n", "project.new", {"template": name})
            assert reply.type == "err"
            assert reply.error.code == "E_BAD_PARAMS"
        after = await client.ok("g2", "project.get")
    assert after["project_id"] == before["project_id"]
    assert after["epoch"] == before["epoch"]
