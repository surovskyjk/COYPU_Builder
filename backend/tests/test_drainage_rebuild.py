"""T-330, ADR 0028: a recipe exported from a project with drainage builds that project again. A corridor is a
result that no step of a recipe makes, so what `drainage.from_sections` and `drainage.insert_node` read of one
is kept in their own steps."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest

from coypu_document.canonical import dump
from coypu_kernel import ids
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.recipes.runner import run_recipe
from fixtures.synthetic.placement import BEND_PIS
from test_corridor_sweep import use_ground

E0, N0 = -740000.0, -1040000.0
SEED = "drainage-rebuild"
LEVEL = 200.0
DEPTHS = [(0.0, 0.4), (300.0, 1.2), (600.0, 0.4)]
BUILT = {"station_from": 7.0, "station_to": 571.0, "spacing_m": 13.0}
"""Other parameters than the ones a build has by default."""


@pytest.fixture(autouse=True)
def cut(monkeypatch):
    use_ground(monkeypatch, lambda e, n: np.full(np.asarray(e).shape, LEVEL + 5.0))


@contextmanager
def _session(seed: str) -> Iterator[InProcessSession]:
    with ids.use_id_source(ids.seeded_source(seed)):
        session = InProcessSession()
        try:
            session.new_project(crs="EPSG:5514", base_point=(E0, N0, LEVEL))
            yield session
        finally:
            session.close()


def _design_with_a_corridor(session: InProcessSession) -> str:
    design = {
        "name": "Bend",
        "pis": [{"e": E0 + e, "n": N0 + n, "radius": radius} for e, n, radius in BEND_PIS],
        "vpis": [{"station": 0.0, "height": LEVEL}, {"station": 3000.0, "height": LEVEL}],
    }
    design_id = session.call("design.create", design)["design_id"]
    listed = session.call("section.list")["sections"]
    ref = next(s["section_ref"] for s in listed if s["name"] == "heavy_rail_ballasted_single")
    points = [{"station": s, "value": f"{v} m"} for s, v in DEPTHS]
    region = {"station_from": 0.0, "station_to": 600.0, "section_ref": ref}
    region["parameter_profiles"] = {"ditch_depth": points}
    session.call("section.assign", {"design_id": design_id, "regions": [region]})
    session.call("corridor.build", {"design_id": design_id, **BUILT})
    return design_id


def _drained(session: InProcessSession, design_id: str) -> None:
    """The ditches, an outfall at a low point, a pipe between two of their joints, and nodes put on both."""
    session.call("drainage.from_sections", {"alignment_id": design_id})
    listed = session.call("drainage.list")
    low = next(n for n in listed["nodes"] if n["node"]["s"] == pytest.approx(300.0, abs=15.0))
    outlet = low["node"] | {"kind": "outfall", "part": "outfall_open"}
    session.call("drainage.set_node", {"id": low["id"], "node": outlet})
    ditch = next(k for k in listed["links"] if k["link"]["to_id"] == low["id"])
    joint = {"kind": "joint"}
    session.call("drainage.insert_node", {"link_id": ditch["id"], "at_m": 40.0, "node": joint})
    ends = {"from_id": ditch["link"]["from_id"], "to_id": low["id"]}
    pipe = {"kind": "pipe", "part": "pipe_300", **ends}
    (pipe_id,) = session.call("drainage.add_path", {"links": [pipe]})["link_ids"]
    shaft = {"kind": "manhole", "part": "manhole_1000"}
    session.call("drainage.insert_node", {"link_id": pipe_id, "at_m": 30.0, "node": shaft})
    session.call("drainage.from_sections", {"alignment_id": design_id})  # adds nothing, so it is no step


@pytest.fixture
def original(tmp_path) -> dict:
    with _session(SEED) as session:
        design_id = _design_with_a_corridor(session)
        _drained(session, design_id)
        file = tmp_path / "app" / "plan.coypub"
        file.parent.mkdir()
        session.save_as(str(file))
        reply = session.call("history.export_recipe", {"path": str(tmp_path / "recipe" / "r.yaml")})
        listed = session.call("drainage.list")
        assert session.project is not None
        cursor = session.project.history_cursor
    built = {"design_id": design_id, "file": file, "recipe": tmp_path / "recipe" / "r.yaml"}
    return built | {"listed": listed, "cursor": cursor, "reply": reply}


def _listed(file: Path) -> dict:
    """The drainage of a rebuilt project, once its corridor is built as the original's was."""
    session = InProcessSession()
    try:
        session.open_project(str(file))
        design_id = session.call("project.get")["alignments"][0]["alignment_id"]
        session.call("corridor.build", {"design_id": design_id, **BUILT})
        return session.call("drainage.list")
    finally:
        session.close()


def _plain(value):
    return json.loads(json.dumps(value))


def test_a_rebuilt_ditch_is_the_original_element_by_element(original, tmp_path):
    rebuilt = tmp_path / "rebuilt.coypub"
    report = run_recipe(original["recipe"], rebuilt, seed=SEED)
    assert report.cursor == original["cursor"] and original["reply"]["literal_ids"] == 0
    again, first = _plain(_listed(rebuilt)), _plain(original["listed"])
    assert len(first["nodes"]) == 8 and len(first["links"]) == 7
    for kind in ("nodes", "links"):
        assert [row["id"] for row in again[kind]] == [row["id"] for row in first[kind]]
        for row, held in zip(again[kind], first[kind], strict=True):
            assert row == held
    assert again["systems"] == first["systems"]
    assert dump(rebuilt) == dump(original["file"])


def test_the_rebuild_reads_no_ground_and_no_corridor(original, tmp_path, monkeypatch):
    """The ditches are those the user saw, also where the terrain is another one or is not there."""
    use_ground(monkeypatch, lambda e, n: np.full(np.asarray(e).shape, np.nan))
    rebuilt = tmp_path / "rebuilt.coypub"
    run_recipe(original["recipe"], rebuilt, seed=SEED)
    assert dump(rebuilt) == dump(original["file"])


def test_the_recipe_builds_under_another_seed_with_other_ids_only(original, tmp_path):
    rebuilt = tmp_path / "rebuilt.coypub"
    run_recipe(original["recipe"], rebuilt, seed="another")
    ident = re.compile(rb"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32}\b")

    def rows(data: bytes) -> list[bytes]:
        return sorted(ident.sub(b"id", line) for line in data.splitlines() if b"drainage" in line)

    assert rows(dump(rebuilt)) and rows(dump(rebuilt)) == rows(dump(original["file"]))


def test_ditches_given_with_the_step_are_checked_as_any_other_value():
    with _session(SEED) as session:
        design_id = _design_with_a_corridor(session)
        ditch = {"side": "L", "s_from": 10.0, "y_from": 5.0, "s_to": 90.0, "y_to": 5.0}

        def key(**wrong) -> str:
            params = {"alignment_id": design_id, "ditches": [ditch | wrong]}
            with pytest.raises(InProcessError) as error:
                session.call("drainage.from_sections", params)
            return error.value.key

        assert key(side="M") == "drainage.bad_side"
        assert key(s_to=9e6) == "drainage.station_outside"
        assert key(s_to=10.0) == "drainage.same_station"
        params = {"alignment_id": design_id, "ditches": [ditch]}
        assert len(session.call("drainage.from_sections", params)["ids"]) == 3
        assert session.call("drainage.from_sections", params)["ids"] == []
