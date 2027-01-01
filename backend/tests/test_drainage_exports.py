"""T-330: an export that has no drainage yet says so, and names the nodes and the links it leaves out."""

from __future__ import annotations

import pytest

pytest.importorskip("ifcopenshell")

from coypu_server.inproc import InProcessSession

E0, N0 = -740000.0, -1040000.0


@pytest.mark.parametrize(("method", "suffix"), [("ifc.export", "ifc"), ("gltf.export", "glb")])
def test_an_export_names_the_drainage_it_leaves_out(tmp_path, method, suffix):
    session = InProcessSession()
    try:
        session.new_project(crs="EPSG:5514", base_point=(E0, N0, 200.0))
        design = {
            "name": "Line",
            "pis": [{"e": E0, "n": N0}, {"e": E0 + 200.0, "n": N0}],
            "vpis": [{"station": 0.0, "height": 200.0}, {"station": 200.0, "height": 200.0}],
        }
        design_id = session.call("design.create", design)["design_id"]
        level = {"from": "track", "value": -2.0}
        shaft = {"kind": "manhole", "part": "manhole_1000", "alignment_id": design_id, "invert": level}
        nodes = [shaft | {"id": name, "s": s, "y": 4.0} for name, s in (("a", 20.0), ("b", 60.0))]
        pipe = {"kind": "pipe", "part": "pipe_300", "from_id": "a", "to_id": "b"}
        made = session.call("drainage.add_path", {"nodes": nodes, "links": [pipe]})
        out = tmp_path / f"line.{suffix}"
        issues = session.call(method, {"path": str(out)})["issues"]
        about = [issue for issue in issues if "drainage" in issue["message"]]
        named = {item["name"]: item["id"] for issue in about for item in issue["objects"]}
        assert named == {
            "MH1": made["node_ids"][0],
            "MH2": made["node_ids"][1],
            "P1": made["link_ids"][0],
        }
        assert sum(issue["count"] for issue in about) == 3
        assert all("not exported" in i["message"] or "not written" in i["message"] for i in about)
    finally:
        session.close()
