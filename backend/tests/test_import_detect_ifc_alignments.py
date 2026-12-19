"""T-250 contract 1 (F208, F213): Detect and an IFC file that holds alignments only.

`import.inspect` with no kind refuses an IFC file with `IfcAlignment`s and no product, with a keyed sentence
that names the alignment import. A file with products is still inspected as a model, and a kind given
explicitly is answered as before.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_server.message_keys import MESSAGES
from test_document_edits import Wire

pytest.importorskip("ifcopenshell")

FIXTURES_IFC = Path(__file__).parent / "fixtures" / "ifc"
ALIGNMENTS = FIXTURES_IFC / "alignment_all_types.ifc"
BRIDGE = FIXTURES_IFC / "context_ifc43_bridge.ifc"
KEY = "import.ifc_alignments_only"


async def _wire() -> Wire:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    return wire


async def test_detect_refuses_an_alignment_only_ifc_and_names_the_alignment_import():
    wire = await _wire()
    reply, _blobs, _events = await wire.call("import.inspect", {"path": str(ALIGNMENTS)})
    assert reply.type == "err", reply
    assert (reply.error.code, reply.error.key) == ("E_BAD_PARAMS", KEY)
    assert reply.error.args["name"] == ALIGNMENTS.name and reply.error.args["count"] >= 1
    assert "Import IFC alignments…" in reply.error.message
    assert reply.error.message == MESSAGES[KEY].format(**reply.error.args)


async def test_an_explicit_models_kind_still_inspects_an_alignment_only_ifc():
    wire = await _wire()
    report = await wire.ok("import.inspect", {"path": str(ALIGNMENTS), "kind": "models"})
    assert report["counts"]["products"] == 0 and report["counts"]["alignments"] >= 1


async def test_detect_still_inspects_an_ifc_with_products_as_a_model():
    wire = await _wire()
    report = await wire.ok("import.inspect", {"path": str(BRIDGE)})
    assert report["kind"] == "models" and report["counts"]["products"] > 0
    assert "alignments" not in report["counts"]


async def test_the_alignment_import_reads_the_file_detect_refuses():
    wire = await _wire()
    answer = await wire.ok("import.ifc_alignments", {"path": str(ALIGNMENTS)})
    assert answer["alignments"]
