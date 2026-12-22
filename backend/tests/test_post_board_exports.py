"""T-264 contract 2 on the exports: a post's board text reaches the IFC export, as `COYPU_Design.Text` on
the post, and the glTF export, as `text` in the post node's extras. The posts come from the synthetic pack's
rule on a synthetic straight track, so the hectometre post at 1 200 m reads "1.2"."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from coypu_document import placement_rows
from coypu_server.inproc import InProcessSession
from fixtures.synthetic.systems import ORIGIN, rule_params

PACK = Path(__file__).parent / "fixtures" / "synthetic" / "packs" / "basic"
TIME = "2026-12-22T10:00:00"


@pytest.fixture
def posts(tmp_path):
    session = InProcessSession()
    try:
        e0, n0 = ORIGIN
        session.new_project(crs="EPSG:5514", base_point=(e0, n0, 200.0))
        session.call("catalogue.import_pack", {"path": str(PACK), "activate": True})
        design = session.call(
            "design.create",
            {
                "name": "Track 1",
                "mode": "heavy_rail",
                "pis": [{"e": e0, "n": n0, "radius": None}, {"e": e0 + 1300.0, "n": n0, "radius": None}],
                "vpis": [{"station": 0.0, "height": 200.0}, {"station": 650.0, "height": 200.0}],
            },
        )["design_id"]
        made = session.call("generator.create", rule_params("pack_posts", [(design, 1000.0, 1200.0)]))
        session.settle()
        yield session, made["generator_id"]
    finally:
        session.close()


def _texts(session: InProcessSession, generator_id: str) -> dict[str, str]:
    """Each post's guid and the text the rule gave it."""
    found = {}
    for row in session.project.design.values():
        if row.kind != placement_rows.OBJECT_KIND:
            continue
        record = placement_rows.object_of(row.data)
        if record.generator == generator_id:
            found[record.guid] = record.text
    return found


def test_the_ifc_export_writes_each_posts_text_on_the_post(posts, tmp_path):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    import ifcopenshell.util.element as element_util

    from coypu_io_ifc.guid import global_id

    session, generator_id = posts
    texts = _texts(session, generator_id)
    assert "1.2" in texts.values() and len(texts) == 3
    out = tmp_path / "posts.ifc"
    session.call("ifc.export", {"path": str(out), "overwrite": True, "options": {"time": TIME}})
    file = ifcopenshell.open(str(out))
    for guid, text in texts.items():
        product = file.by_guid(global_id(guid))
        assert element_util.get_psets(product)["COYPU_Design"]["Text"] == text
    alignments = [p for p in file.by_type("IfcProduct") if p.GlobalId not in {global_id(g) for g in texts}]
    assert all("Text" not in element_util.get_psets(p).get("COYPU_Design", {}) for p in alignments)


def _glb_json(path: Path) -> dict:
    data = path.read_bytes()
    length = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20 : 20 + length].decode("utf-8"))


def test_the_gltf_export_carries_each_posts_text_in_its_extras(posts, tmp_path):
    session, generator_id = posts
    out = tmp_path / "posts.glb"
    session.call("gltf.export", {"path": str(out)})
    document = _glb_json(out)
    shown = sorted(node["extras"]["text"] for node in document["nodes"] if "text" in node.get("extras", {}))
    assert shown == sorted(_texts(session, generator_id).values())
    assert "1.2" in shown
