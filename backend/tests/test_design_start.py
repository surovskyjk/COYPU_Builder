"""T-176, criteria 1, 3, 4, 5 and 6 over the wire: a design drawn through clicked points, a design from CSV
files, a CSV import onto an existing design undone exactly, and the export that reads back to an equal design.

A drawn design takes the radius and transitions of its template and a VPI at each end, at the ground height
under the end point. An infeasible drawing is refused with a sentence that names the PI, and nothing changes.
A refused CSV file changes nothing either."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_params import compile_expr, quantity
from coypu_server import templates
from coypu_server.app import serve
from fixtures.synthetic.project_wire import LAS_BOX, Client, _kralupy, _write_las
from fixtures.synthetic.terrain import sample_irregular, surface

TABLES = ("entity", "blob", "variant", "source_dataset", "source_file")
GROUND_TOLERANCE_M = 0.5  # the TIN of a point every 8 m against the synthetic surface it was sampled from
OFFSET = (-746000.0, -1025000.0)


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


@pytest.fixture(autouse=True)
def no_user_templates(tmp_path, monkeypatch):
    folder = tmp_path / "user_templates"
    folder.mkdir()
    monkeypatch.setattr(templates, "user_templates_dir", lambda: folder)


async def _hello(client: Client) -> None:
    reply, _ = await client.call("hello", "session.hello", {"client": "pytest", "client_version": "0"})
    assert reply.type == "res", reply.error


async def _design(client: Client, design_id: str) -> dict[str, Any]:
    return await client.ok("get", "design.get", {"design_id": design_id})


def _shape(design: dict[str, Any]) -> tuple:
    return design["pis"], design["vpis"], design["cant"], design["mode"], design["base_mm"]


def _dump(path: Path) -> dict[str, list]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        dump: dict[str, list] = {}
        for table in TABLES:
            names = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))
            dump[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        return dump
    finally:
        conn.close()


async def _saved(client: Client, path: Path) -> dict[str, list]:
    await client.ok("save", "project.save", {"path": str(path)})
    return _dump(path)


def _points(*offsets: tuple[float, float]) -> list[list[float]]:
    return [[OFFSET[0] + de, OFFSET[1] + dn] for de, dn in offsets]


def _turn(degrees: float, leg: float = 1000.0) -> list[list[float]]:
    """Three points: a straight leg east, then a leg turned by `degrees`."""
    angle = math.radians(degrees)
    return _points((0.0, 0.0), (leg, 0.0), (leg + leg * math.cos(angle), leg * math.sin(angle)))


def _builtin(name: str):
    entry = next(entry for entry in templates.builtin_templates() if entry.name == name)
    assert entry.template is not None
    return entry.template


async def _history_length(client: Client) -> int:
    return len((await client.ok("h", "history.list"))["entries"])


# --- design.create_from_points -----------------------------------------------------------------------------


async def test_four_clicks_without_a_template_give_angle_points_and_a_flat_profile(server_url):
    points = _points((0.0, 0.0), (400.0, 120.0), (800.0, -60.0), (1300.0, 40.0))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        made = await client.ok("c", "design.create_from_points", {"name": "Drawn", "points": points})
        design = await _design(client, made["design_id"])
        history = (await client.ok("h", "history.list"))["entries"]
    assert made["status"] == "new"
    assert [[pi["e"], pi["n"]] for pi in design["pis"]] == points
    assert all(pi["radius"] is None for pi in design["pis"])
    assert design["mode"] == "heavy_rail"
    assert [vpi["height"] for vpi in design["vpis"]] == [0.0, 0.0]
    assert design["vpis"][0]["station"] == 0.0
    legs = sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))
    assert design["vpis"][1]["station"] == pytest.approx(legs, abs=1e-6)
    assert history[-1]["label"] == "Draw design Drawn"


async def test_the_inner_points_take_the_template_radius_and_transition_rule(server_url):
    tram = _builtin("tram")
    points = _points((0.0, 0.0), (300.0, 0.0), (500.0, 200.0), (800.0, 220.0))
    async with connect(server_url) as ws:
        client = Client(ws)
        await _hello(client)
        await client.ok("n", "project.new", {"template": "tram"})
        made = await client.ok("c", "design.create_from_points", {"name": "Tram", "points": points})
        design = await _design(client, made["design_id"])
        named = await client.ok(
            "c2", "design.create_from_points", {"name": "Rail", "points": points, "template": "trolleybus"}
        )
        other = await _design(client, named["design_id"])
    rule = compile_expr("max(10 m, 0.1 * R)").evaluate({"R": quantity(tram.defaults.radius_m, "m")}).value
    assert design["mode"] == "light_rail_tram"
    assert design["pis"][0]["radius"] is None and design["pis"][-1]["radius"] is None
    for pi in design["pis"][1:-1]:
        assert pi["radius"] == tram.defaults.radius_m
        assert pi["entry"] == {"kind": tram.defaults.transition, "length": rule}
        assert pi["exit"] == {"kind": tram.defaults.transition, "length": rule}
    trolleybus = _builtin("trolleybus")
    assert other["mode"] == "trolleybus"
    assert [pi["radius"] for pi in other["pis"][1:-1]] == [trolleybus.defaults.radius_m] * 2


async def test_the_end_heights_are_the_ground_under_the_end_points(server_url, tmp_path):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    min_e, min_n, max_e, max_n = LAS_BOX
    points = [[min_e + 100.0, min_n + 100.0], [min_e + 600.0, min_n + 500.0], [max_e - 100.0, max_n - 100.0]]
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "t",
            },
        )
        made = await client.ok("c", "design.create_from_points", {"name": "Ground", "points": points})
        design = await _design(client, made["design_id"])
    expected = surface(np.array([points[0][0], points[-1][0]]), np.array([points[0][1], points[-1][1]]))
    heights = [vpi["height"] for vpi in design["vpis"]]
    assert heights == pytest.approx(expected.tolist(), abs=GROUND_TOLERANCE_M)
    assert min(abs(h) for h in heights) > 1.0


async def test_a_170_degree_turn_is_refused_with_its_pi_named_and_nothing_changes(server_url, tmp_path):
    async with connect(server_url) as ws:
        client = Client(ws)
        await _hello(client)
        await client.ok("n", "project.new", {"template": "heavy_rail_single"})
        path = tmp_path / "before.coypub"
        before = await _saved(client, path)
        entries = await _history_length(client)
        reply, _ = await client.call(
            "c", "design.create_from_points", {"name": "Hairpin", "points": _turn(170.0)}
        )
        assert reply.type == "err"
        assert reply.error.code == "E_BAD_PARAMS"
        assert "PI 1" in reply.error.message
        assert await _history_length(client) == entries
        assert await _saved(client, path) == before


@pytest.mark.parametrize(
    ("points", "needle"),
    [([[0.0, 0.0]], "at least 2 points"), ([[5.0, 5.0], [5.0, 5.0]], "")],
)
async def test_too_few_or_coincident_points_are_refused(server_url, points, needle):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("c", "design.create_from_points", {"name": "x", "points": points})
    assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS"
    assert needle in reply.error.message


async def test_an_unknown_template_is_refused(server_url):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call(
            "c", "design.create_from_points", {"name": "x", "points": _turn(30.0), "template": "nothing"}
        )
    assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS"
    assert "nothing" in reply.error.message


async def test_the_drawn_design_undoes_and_redoes(server_url):
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        made = await client.ok("c", "design.create_from_points", {"name": "Drawn", "points": _turn(30.0)})
        await client.ok("u", "history.undo")
        reply, _ = await client.call("g", "design.get", {"design_id": made["design_id"]})
        assert reply.type == "err" and reply.error.code == "E_NOT_FOUND"
        await client.ok("r", "history.redo")
        assert [pi["e"] for pi in (await _design(client, made["design_id"]))["pis"]] == [
            p[0] for p in _turn(30.0)
        ]


# --- design.export_csv and design.import_csv ---------------------------------------------------------------


@pytest.fixture
async def kralupy(server_url):
    """A session with the Kralupy alignment and a design derived from it."""
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        info = await client.ok("g", "project.get")
        derived = await client.ok(
            "d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]}
        )
        assert derived["stored"] is True, derived["report"]
        yield client, derived["design_id"]


async def test_the_kralupy_design_exported_and_imported_is_equal(kralupy, tmp_path):
    client, design_id = kralupy
    pis_path, vpis_path = tmp_path / "kralupy_pis.csv", tmp_path / "kralupy_vpis.csv"
    exported = await client.ok(
        "x",
        "design.export_csv",
        {"design_id": design_id, "pis_path": str(pis_path), "vpis_path": str(vpis_path)},
    )
    assert exported["order"] == "EN"
    assert exported["pis_path"] == str(pis_path)
    imported = await client.ok(
        "i", "design.import_csv", {"pis_path": str(pis_path), "vpis_path": str(vpis_path)}
    )
    assert imported["created"] is True
    original = await _design(client, design_id)
    back = await _design(client, imported["design_id"])
    assert _shape(back)[:3] == _shape(original)[:3]
    assert back["name"] == "kralupy_pis"
    assert back["status"] == "new"
    assert imported["pi_count"] == len(original["pis"])


async def test_an_ne_export_reads_back_through_its_order_comment(kralupy, tmp_path):
    client, design_id = kralupy
    path = tmp_path / "ne.csv"
    await client.ok("x", "design.export_csv", {"design_id": design_id, "pis_path": str(path), "order": "NE"})
    assert path.read_bytes().split(b"\n")[1] == b"# order=NE sign=negative"
    imported = await client.ok("i", "design.import_csv", {"pis_path": str(path)})
    original = await _design(client, design_id)
    back = await _design(client, imported["design_id"])
    assert back["pis"] == original["pis"]


async def test_a_csv_import_onto_a_design_is_undone_exactly(kralupy, tmp_path):
    client, design_id = kralupy
    project_path = tmp_path / "undo.coypub"
    pis_path = tmp_path / "pis.csv"
    await client.ok("x", "design.export_csv", {"design_id": design_id, "pis_path": str(pis_path)})
    lines = pis_path.read_bytes().decode("utf-8").split("\n")
    row = 3 + len(lines[3:]) // 2  # an inner PI: a smaller radius keeps the design feasible
    cells = lines[row].split(",")
    cells[3] = repr(float(cells[3]) * 0.9)
    lines[row] = ",".join(cells)
    pis_path.write_bytes("\n".join(lines).encode("utf-8"))
    original = await _design(client, design_id)
    before = await _saved(client, project_path)
    imported = await client.ok("i", "design.import_csv", {"design_id": design_id, "pis_path": str(pis_path)})
    assert imported["created"] is False
    assert imported["status"] == "modified"
    changed = await _design(client, design_id)
    assert changed["pis"][row - 3]["radius"] == float(cells[3])
    assert [pi for k, pi in enumerate(changed["pis"]) if k != row - 3] == [
        pi for k, pi in enumerate(original["pis"]) if k != row - 3
    ]
    assert changed["vpis"] == original["vpis"]
    after = await _saved(client, project_path)
    assert after != before
    await client.ok("u", "history.undo")
    assert await _design(client, design_id) == {
        **original,
        "revision": (await _design(client, design_id))["revision"],
    }
    assert await _saved(client, project_path) == before
    await client.ok("r", "history.redo")
    assert await _saved(client, project_path) == after


async def test_a_refused_csv_changes_nothing(kralupy, tmp_path):
    client, design_id = kralupy
    project_path = tmp_path / "refused.coypub"
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"id,e,n,radius\nA,1.0,2.0,\nB,x,3.0,500\nC,4.0,5.0,\n")
    before = await _saved(client, project_path)
    entries = await _history_length(client)
    for params in ({"design_id": design_id, "pis_path": str(bad)}, {"pis_path": str(bad)}):
        reply, _ = await client.call("i", "design.import_csv", params)
        assert reply.type == "err" and reply.error.code == "E_BAD_PARAMS"
        assert reply.error.message.startswith("bad.csv:3: e 'x' is not a number")
    assert await _history_length(client) == entries
    assert await _saved(client, project_path) == before


async def test_import_and_export_paths_follow_the_save_rules(kralupy, tmp_path):
    client, design_id = kralupy
    cases = [
        ("design.import_csv", {"pis_path": "relative.csv"}, "E_BAD_PARAMS", "absolute"),
        ("design.import_csv", {"pis_path": str(tmp_path / "pis.txt")}, "E_BAD_PARAMS", ".csv"),
        ("design.import_csv", {"pis_path": str(tmp_path / "missing.csv")}, "E_NOT_FOUND", "no such file"),
        ("design.import_csv", {}, "E_BAD_PARAMS", "pis_path"),
        ("design.import_csv", {"vpis_path": str(tmp_path / "v.csv")}, "E_BAD_PARAMS", "new design"),
        ("design.import_csv", {"design_id": "nope", "pis_path": str(tmp_path / "a.csv")}, "E_NOT_FOUND", ""),
        ("design.export_csv", {"design_id": design_id}, "E_BAD_PARAMS", "pis_path"),
        (
            "design.export_csv",
            {"design_id": design_id, "pis_path": str(tmp_path / "no_folder" / "p.csv")},
            "E_BAD_PARAMS",
            "does not exist",
        ),
        (
            "design.export_csv",
            {"design_id": design_id, "pis_path": str(tmp_path / "p.csv"), "order": "XY"},
            "E_BAD_PARAMS",
            "EN or NE",
        ),
        (
            "design.export_csv",
            {"design_id": design_id, "pis_path": str(Path(__file__).resolve().parent / "p.csv")},
            "E_BAD_PARAMS",
            "",
        ),
    ]
    for method, params, code, needle in cases:
        reply, _ = await client.call("p", method, params)
        assert reply.type == "err", (method, params)
        assert reply.error.code == code, (method, params, reply.error.message)
        assert needle in reply.error.message, (method, params, reply.error.message)
    assert not (Path(__file__).resolve().parent / "p.csv").exists()


async def test_an_import_of_vpis_only_keeps_the_pis(kralupy, tmp_path):
    client, design_id = kralupy
    vpis_path = tmp_path / "vpis.csv"
    await client.ok("x", "design.export_csv", {"design_id": design_id, "vpis_path": str(vpis_path)})
    lines = vpis_path.read_bytes().decode("utf-8").split("\n")
    cells = lines[3].split(",")  # VPI1, after the comment and the header
    cells[2] = repr(float(cells[2]) + 1.5)
    lines[3] = ",".join(cells)
    vpis_path.write_bytes("\n".join(lines).encode("utf-8"))
    original = await _design(client, design_id)
    await client.ok("i", "design.import_csv", {"design_id": design_id, "vpis_path": str(vpis_path)})
    changed = await _design(client, design_id)
    assert changed["pis"] == original["pis"]
    assert changed["vpis"][1]["height"] == float(cells[2])


async def test_a_new_design_from_pis_only_gets_a_flat_profile_and_the_project_template(server_url, tmp_path):
    tram = _builtin("tram")
    path = tmp_path / "line.csv"
    e0, n0 = OFFSET
    path.write_bytes(f"e,n\n{e0!r},{n0!r}\n{e0 + 300.0!r},{n0!r}\n{e0 + 500.0!r},{n0 + 200.0!r}\n".encode())
    async with connect(server_url) as ws:
        client = Client(ws)
        await _hello(client)
        await client.ok("n", "project.new", {"template": "tram"})
        imported = await client.ok("i", "design.import_csv", {"pis_path": str(path)})
        design = await _design(client, imported["design_id"])
    assert design["pis"][1]["radius"] == tram.defaults.radius_m
    assert design["pis"][1]["entry"]["kind"] == tram.defaults.transition
    assert [vpi["height"] for vpi in design["vpis"]] == [0.0, 0.0]
    assert design["mode"] == "light_rail_tram"


async def test_template_list_is_read_only_and_design_export_csv_writes_a_file(server_url):
    from coypu_protocol.messages import METHODS

    specs = {spec.name: spec for spec in METHODS}
    assert specs["template.list"].mutates is False
    assert specs["design.export_csv"].mutates is False
    assert "file_write" in specs["design.export_csv"].effects
    assert specs["design.create_from_points"].mutates is True
    assert specs["design.import_csv"].mutates is True
