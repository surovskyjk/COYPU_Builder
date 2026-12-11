"""T-173, criteria 6 and 7 at the file level, with the design folded into T-167's design rows: an alignment
design is an `entity` row with a variant, whose `data` holds the design and its derivation report and whose
`provenance` names its source. It round-trips through the project file with its id, status, variant and
lineage, byte for byte; the file stays schema 2, with no table of its own; and a row that does not hold a
design, or names a source the file does not hold, refuses the file."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest

from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    TransitionSpec,
)
from coypu_document import coypub, migrations
from coypu_document.design_codec import design_key, design_text
from coypu_kernel.modes import Mode
from fixtures.synthetic.project_wire import _document

VARIANT = migrations.base_variant_id("p-1")  # the Base variant of `_document`'s project


def _design(design_id: str = "d-1") -> AlignmentDesign:
    return AlignmentDesign(
        id=design_id,
        name="Kralupy design",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(
            PI(e=0.0, n=0.0, radius=None),
            PI(
                e=0.0,
                n=1000.0,
                radius=300.0,
                entry=TransitionSpec("clothoid", 60.0),
                exit=TransitionSpec("clothoid", 60.0),
                locks=frozenset({"radius"}),
            ),
            PI(e=800.0, n=1000.0, radius=None),
        ),
        vpis=(VPI(station=0.0, height=200.0), VPI(station=1500.0, height=203.0)),
        cant=(CurveCant(pi_index=1, cant_mm=50.0),),
        chainage_breaks=(ChainageBreak(station=900.0, back=880.0, ahead=1000.0),),
    )


def _stored(design: AlignmentDesign, **changes) -> coypub.StoredDesign:
    base = dict(
        design=design,
        source_alignment_id=None,
        derivation=None,
        variant_id=VARIANT,
        lineage="lin-1",
        status="modified",
    )
    base.update(changes)
    return coypub.StoredDesign(**base)


def _row(design: AlignmentDesign, **changes):
    return coypub.alignment_design_row(design.id, _stored(design, **changes))


def _tables(path: Path) -> set[str]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()


def _entity_row(path: Path, row_id: str) -> tuple:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(
            "SELECT kind, parent, data, variant_id, lineage, status, provenance FROM entity WHERE id = ?",
            (row_id,),
        ).fetchone()
    finally:
        conn.close()


def test_a_design_round_trips_with_its_id_status_variant_and_lineage(tmp_path):
    design = _design()
    row = _row(design, source_alignment_id="a1", derivation={"notes": ["kept"]})
    target = tmp_path / "designs.coypub"
    coypub.write_document(target, _document(design={design.id: row}))
    document = coypub.read_document(target)
    assert document.design[design.id] == row, "decoding then encoding gives the identical row"
    reopened = document.alignment_designs()[design.id]
    assert reopened.design == design
    assert design_key(reopened.design) == design_key(design)
    assert reopened.status == "modified"
    assert reopened.lineage == "lin-1"
    assert reopened.variant_id == VARIANT
    assert reopened.source_alignment_id == "a1"
    assert reopened.derivation == {"notes": ["kept"]}


def test_the_design_is_an_entity_row_with_its_payload_in_data_and_its_source_in_provenance(tmp_path):
    """The one storage model: the row's `data` holds the design's canonical text and the derivation report,
    `provenance` names the imported alignment, and the design's id is the row's id, not a field of the
    text."""
    design = _design()
    target = tmp_path / "row.coypub"
    row = _row(design, source_alignment_id="a1", derivation={"notes": ["kept"]})
    coypub.write_document(target, _document(design={design.id: row}))
    kind, parent, data, variant_id, lineage, status, provenance = _entity_row(target, design.id)
    assert (kind, parent, variant_id, lineage, status) == (
        "alignment_design",
        None,
        VARIANT,
        "lin-1",
        "modified",
    )
    assert json.loads(provenance) == {"derived_from": "a1"}
    payload = json.loads(data)
    assert sorted(payload) == ["derivation", "design"]
    assert payload["derivation"] == {"notes": ["kept"]}
    assert "id" not in payload["design"]
    assert data == '{"derivation":{"notes":["kept"]},"design":' + design_text(design) + "}"


def test_a_design_made_in_the_app_has_no_provenance(tmp_path):
    design = _design()
    target = tmp_path / "authored.coypub"
    coypub.write_document(target, _document(design={design.id: _row(design, status="new")}))
    assert _entity_row(target, design.id)[6] is None
    assert coypub.read_document(target).alignment_designs()[design.id].source_alignment_id is None


def test_the_cant_is_part_of_the_stored_design(tmp_path):
    """The design's content hash covers the cant (the cache key of criterion 8): a cant that did not
    file would give the same key for two different designs."""
    with_cant = _design()
    without_cant = _design()
    without_cant = AlignmentDesign(**{**_fields(without_cant), "cant": ()})
    assert design_key(with_cant) != design_key(without_cant)
    target = tmp_path / "cant.coypub"
    coypub.write_document(target, _document(design={with_cant.id: _row(with_cant)}))
    reopened = coypub.read_document(target).alignment_designs()[with_cant.id]
    assert design_key(reopened.design) == design_key(with_cant)


def _fields(design: AlignmentDesign) -> dict:
    return {name: getattr(design, name) for name in design.__dataclass_fields__}


def test_a_file_with_a_design_is_schema_2_with_no_design_table(tmp_path):
    """Designs add no table and no schema version: the file is the schema-2 file of ADR 0014."""
    design = _design()
    target = tmp_path / "v2.coypub"
    coypub.write_document(target, _document(design={design.id: _row(design)}))
    assert "alignment_design" not in _tables(target)
    conn = sqlite3.connect(f"{target.resolve().as_uri()}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT schema_version FROM project").fetchone() == (2,)
    finally:
        conn.close()


def _edited(path: Path, sql: str, *params) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def test_a_design_row_that_does_not_hold_a_design_refuses_the_file(tmp_path):
    design = _design()
    target = tmp_path / "damaged.coypub"
    coypub.write_document(target, _document(design={design.id: _row(design)}))
    _edited(target, "UPDATE entity SET data = ? WHERE id = ?", '{"design":{}}', design.id)
    message = f"is damaged in table 'entity': design '{design.id}'"
    with pytest.raises(coypub.ProjectFileError, match=re.escape(message)):
        coypub.read_document(target)


def test_a_design_whose_source_the_file_does_not_hold_refuses_the_file(tmp_path):
    design = _design()
    target = tmp_path / "orphan.coypub"
    coypub.write_document(target, _document(design={design.id: _row(design, source_alignment_id="a1")}))
    _edited(target, "UPDATE entity SET provenance = ? WHERE id = ?", '{"derived_from":"gone"}', design.id)
    message = f"design '{design.id}' refers to a source the file does not hold"
    with pytest.raises(coypub.ProjectFileError, match=re.escape(message)):
        coypub.read_document(target)
