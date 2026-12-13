"""T-170 Part B2c: the project keeps what a re-run of the engines needs.

The LandXML text an import read, with the alignment's index in it, the COYPU vehicle rows, the archive's
settings and its stop rows are one `engine_sources` row of the project file, written with the import, read
back on open, and undone with the import. A compute on the unedited alignment after a save and a reopen reads
the same bytes as before, so its runs and speeds are bit-identical. A rename changes no geometry and keeps the
text. An edit of the geometry switches to the writer's text, and an undo back to the imported state reads the
kept text again. No command edits an imported alignment's geometry in place yet, so the tests register one,
`test.flatten_profile`, for their own run. A project saved before
this task opens unchanged and computes from the writer's text with the `kinematics.source_text_fallback`
warning, which says why; so does a text over the size cap.

The round trip runs the Kralupy archive; the rest run the short synthetic corridor.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import msgspec
import numpy as np
import pytest

from coypu_document import coypub
from coypu_document import engine_sources as kept_sources
from coypu_io_landxml.writer import write_landxml
from coypu_kernel.geometry.alignment import Alignment
from coypu_kinematics.run import Stop
from coypu_server import commands, computed_runs, handlers
from coypu_server.session import ProjectState
from engine_fixtures import (
    KRALUPY_DIR,
    VEHICLE_A,
    VEHICLE_B,
    as_landxml,
    clothoid_corridor,
    coypu_style_rows,
    two_alignments_landxml,
)
from fixtures.synthetic.project_wire import _doc_file
from test_document_edits import Wire

KRALUPY_COYPU = KRALUPY_DIR / "kralupy_neratovice_092.coypu"
FALLBACK_KEY = "kinematics.source_text_fallback"


@pytest.fixture(autouse=True)
def isolated_provider_cache(monkeypatch, tmp_path):
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")


class EngineSpy:
    """Records the text and the input key of every compute that reaches the engines, and of every one served
    from the session's cache, through `compute_inputs`."""

    def __init__(self, monkeypatch) -> None:
        self.inputs: list[computed_runs.ComputeInputs] = []
        real = computed_runs.compute_inputs

        def spy(project, req):
            inputs = real(project, req)
            self.inputs.append(inputs)
            return inputs

        monkeypatch.setattr(computed_runs, "compute_inputs", spy)

    @property
    def texts(self) -> list[bytes]:
        return [inputs.request.landxml_text for inputs in self.inputs]

    @property
    def keys(self) -> list[str]:
        return [inputs.key() for inputs in self.inputs]


def _sha256(values: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(values, dtype=np.float64).tobytes()).hexdigest()


def _result_digests(project: ProjectState, alignment_id: str) -> dict[str, str]:
    """The SHA-256 of every array of the alignment's computed runs and speeds, by run and field."""
    result = project.computed.current[alignment_id].result
    digests: dict[str, str] = {}
    for tier in result.speeds.tiers:
        for name in ("station_m", "speed_ms", "cant_mm", "cant_deficiency_mm"):
            digests[f"speeds/{tier.tier}/{name}"] = _sha256(getattr(tier, name))
    for index, run in enumerate(result.runs):
        for item in dataclasses.fields(run):
            value = getattr(run, item.name)
            if isinstance(value, np.ndarray):
                digests[f"run/{index}/{run.name}/{int(run.direction)}/{item.name}"] = _sha256(value)
    return digests


async def _corridor_wire(tmp_path: Path) -> tuple[Wire, str, bytes]:
    """A project with the synthetic corridor imported from its file, and two COYPU-style vehicles whose rows
    the session holds."""
    text = as_landxml(clothoid_corridor())
    path = tmp_path / "corridor.xml"
    path.write_bytes(text)
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    alignment_id = (await wire.ok("import.landxml", {"path": str(path)}))["alignments"][0]["alignment_id"]
    for raw in (VEHICLE_A, VEHICLE_B):
        trainset = await wire.ok("trainset.create", {"spec_key": "generic_bemu", "name": raw["name"]})
        wire.project.engine_sources.vehicle_rows[trainset["trainset_id"]] = coypu_style_rows(raw)
    return wire, alignment_id, text


async def _compute(wire: Wire, alignment_id: str) -> dict[str, Any]:
    return await wire.ok("kinematics.compute", {"alignment_id": alignment_id, "tiers": ["I150"]})


class _FlattenParams(msgspec.Struct, frozen=True):
    alignment_id: str


def _flatten_profile(session, project: ProjectState, req: _FlattenParams):
    """A geometry edit of an imported alignment in place: its profile becomes flat, 10 m above its start."""
    entry = project.alignments[req.alignment_id]
    alignment = entry.alignment
    height = float(np.asarray(alignment.vertical.elevation(np.array([alignment.station_start])))[0]) + 10.0
    entry.alignment = Alignment.flat(alignment.horizontal, height, name=alignment.name, mode=alignment.mode)
    return {}, frozenset({(commands.ENTITY, req.alignment_id)})


@pytest.fixture
def geometry_edit(monkeypatch) -> str:
    """Registers `test.flatten_profile` as a recorded command for one test: an undo restores the geometry."""
    name = "test.flatten_profile"
    command = commands.Command(name, _FlattenParams, lambda req: "Flatten", _flatten_profile)
    monkeypatch.setitem(commands.COMMANDS, name, command)
    monkeypatch.setitem(handlers.DISPATCH, name, handlers._command_handler(name))
    return name


def _writer_text(project: ProjectState, alignment_id: str) -> bytes:
    assert project.crs is not None
    return write_landxml([project.alignments[alignment_id].alignment], project.crs)


def _fallback_reasons(reply: dict[str, Any]) -> list[str]:
    return [ref["args"]["reason"] for ref in reply["warning_refs"] if ref["key"] == FALLBACK_KEY]


def _engine_sources_row(path: Path) -> dict[str, Any] | None:
    with closing(sqlite3.connect(path)) as conn:
        row = conn.execute("SELECT data FROM entity WHERE id = ?", (kept_sources.ROW_ID,)).fetchone()
    return None if row is None else json.loads(row[0])


def _blob_bytes(path: Path, ref: dict[str, str]) -> bytes:
    with closing(sqlite3.connect(path)) as conn:
        (data,) = conn.execute("SELECT data FROM blob WHERE id = ?", (ref["$blob"],)).fetchone()
    return bytes(data)


def _write(path: Path, sql: str, params: tuple[Any, ...]) -> None:
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(sql, params)


# --- acceptance 1: the round trip ---------------------------------------------------------------------------


async def test_kralupy_computes_bit_identically_after_a_save_and_a_reopen(
    tmp_path, project_stores_in_tmp, monkeypatch
):
    """Import Kralupy's archive, compute, save, close, reopen and compute again: the second compute reads the
    same bytes, settings, vehicle rows and stop rows, so its input key is the first one's, the engines run
    again (the reopened session has no results), and every run and speed array has the same SHA-256."""
    spy = EngineSpy(monkeypatch)
    wire = Wire()
    await wire.ok("project.new", {})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    first = await _compute(wire, alignment_id)
    before = _result_digests(wire.project, alignment_id)
    kept_before = wire.project.engine_sources
    target = tmp_path / "kralupy.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("project.new", {})  # closes the project

    await wire.ok("project.open", {"path": str(target)})
    assert not await wire.dirty()
    second = await _compute(wire, alignment_id)
    after = _result_digests(wire.project, alignment_id)

    assert (first["cached"], second["cached"]) == (False, False)
    assert (first["settings"], second["settings"]) == ("archive", "archive")
    assert _fallback_reasons(first) == _fallback_reasons(second) == []
    assert spy.texts[0] == spy.texts[1] == kept_before.texts[alignment_id].text
    assert spy.keys[0] == spy.keys[1]
    reopened = wire.project.engine_sources
    assert repr(reopened.vehicle_rows) == repr(kept_before.vehicle_rows) and reopened.vehicle_rows
    assert reopened.stop_rows == kept_before.stop_rows and reopened.stops == kept_before.stops
    assert reopened.settings == kept_before.settings
    assert len(before) > 8 and after == before
    print(f"T-170 B2c round trip: {len(before)} arrays, SHA-256 of their digests {_sha256_of(before)}")


async def test_a_renamed_kralupy_alignment_still_computes_from_its_kept_text(tmp_path, monkeypatch):
    """A rename changes no geometry: the compute after it reads the kept text, so its input key is the first
    compute's, and the session serves the same results."""
    spy = EngineSpy(monkeypatch)
    wire = Wire()
    await wire.ok("project.new", {})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    kept = wire.project.engine_sources.texts[alignment_id].text
    first = await _compute(wire, alignment_id)
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "Kralupy, renamed"})
    assert wire.project.alignments[alignment_id].alignment.name == "Kralupy, renamed"
    renamed = await _compute(wire, alignment_id)

    assert spy.texts == [kept, kept]
    assert spy.keys[1] == spy.keys[0]
    assert (first["cached"], renamed["cached"]) == (False, True)
    assert _fallback_reasons(renamed) == []


def _sha256_of(digests: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(digests, sort_keys=True).encode("ascii")).hexdigest()


# --- contract 2: written with the import, read back on open -------------------------------------------------


async def test_the_saved_file_holds_the_kept_text_as_a_blob_and_the_archive_inputs(
    tmp_path, project_stores_in_tmp
):
    """The import records the `engine_sources` row: the file holds the text the import read, byte for byte, as
    a blob the row names, with the alignment's key, and the archive's settings, vehicles and stop rows."""
    wire = Wire()
    await wire.ok("project.new", {})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    kept = wire.project.engine_sources.texts[alignment_id]
    target = tmp_path / "kept.coypub"
    await wire.ok("project.save", {"path": str(target)})

    row = _engine_sources_row(target)
    assert row is not None and row["codec"] == kept_sources.CODEC and row["unkept"] == {}
    stored = row["texts"][alignment_id]
    assert _blob_bytes(target, stored["text"]) == kept.text
    assert stored["alignment"] == kept_sources.alignment_key(wire.project.alignments[alignment_id].alignment)
    inputs = json.loads(_blob_bytes(target, row["inputs"]).decode("utf-8"))
    assert inputs["settings"] == wire.project.engine_sources.settings
    assert set(inputs["vehicles"]) == set(wire.project.engine_sources.vehicle_rows)
    assert inputs["stop_rows"] == [list(r) for r in wire.project.engine_sources.stop_rows]


async def test_an_import_and_its_kept_sources_are_one_history_entry_undone_together(tmp_path):
    wire = Wire()
    await wire.ok("project.new", {})
    entries = len((await wire.ok("history.list"))["entries"])
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    assert len((await wire.ok("history.list"))["entries"]) == entries + 1
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    kept = wire.project.engine_sources
    assert alignment_id in kept.texts and kept.vehicle_rows and kept.settings is not None

    await wire.ok("history.undo")
    assert wire.project.engine_sources.stored() is None

    await wire.ok("history.redo")
    redone = wire.project.engine_sources
    assert redone.texts[alignment_id] == kept.texts[alignment_id]
    assert repr(redone.vehicle_rows) == repr(kept.vehicle_rows)
    assert (redone.settings, redone.stop_rows, redone.stops) == (kept.settings, kept.stop_rows, kept.stops)


# --- contract 3 and acceptance 2: an edit switches to the writer, an undo back reads the kept text again ----


async def test_an_edit_reads_the_writers_text_and_an_undo_reads_the_kept_text_again(
    tmp_path, monkeypatch, geometry_edit
):
    spy = EngineSpy(monkeypatch)
    wire, alignment_id, text = await _corridor_wire(tmp_path)
    first = await _compute(wire, alignment_id)
    await wire.ok(geometry_edit, {"alignment_id": alignment_id})
    edited = await _compute(wire, alignment_id)
    written = _writer_text(wire.project, alignment_id)
    await wire.ok("history.undo")
    undone = await _compute(wire, alignment_id)

    assert spy.texts == [text, written, text]
    assert written != text
    assert spy.keys[2] == spy.keys[0] != spy.keys[1]
    assert (first["cached"], edited["cached"], undone["cached"]) == (False, False, True)
    assert _fallback_reasons(edited) == []  # an edit is not a fallback: the writer's text is the right one
    assert alignment_id in wire.project.engine_sources.texts  # the kept text stayed stored for the undo


async def test_the_kept_text_matches_the_alignment_again_after_a_save_and_a_reopen_of_an_edited_one(
    tmp_path, project_stores_in_tmp, monkeypatch, geometry_edit
):
    """An edited alignment is saved with its kept text, still computes from the writer's text after a reopen,
    and an undo after the reopen reads the kept text again."""
    spy = EngineSpy(monkeypatch)
    wire, alignment_id, text = await _corridor_wire(tmp_path)
    await wire.ok(geometry_edit, {"alignment_id": alignment_id})
    target = tmp_path / "edited.coypub"
    await wire.ok("project.save", {"path": str(target)})
    await wire.ok("project.open", {"path": str(target)})
    for raw, trainset_id in zip((VEHICLE_A, VEHICLE_B), list(wire.project.trainsets), strict=True):
        wire.project.engine_sources.vehicle_rows[trainset_id] = coypu_style_rows(raw)
    await _compute(wire, alignment_id)
    written = _writer_text(wire.project, alignment_id)
    await wire.ok("history.undo")
    await _compute(wire, alignment_id)
    assert spy.texts == [written, text]


# --- acceptance 3: a document saved before this task --------------------------------------------------------


async def test_a_document_saved_before_this_task_opens_unchanged_and_computes_with_the_fallback_warning(
    tmp_path, project_stores_in_tmp, monkeypatch
):
    spy = EngineSpy(monkeypatch)
    wire, alignment_id, _text = await _corridor_wire(tmp_path)
    target = tmp_path / "old.coypub"
    await wire.ok("project.save", {"path": str(target)})
    # the file as a version before this task wrote it: no such row
    _write(target, "DELETE FROM entity WHERE id = ?", (kept_sources.ROW_ID,))
    assert _engine_sources_row(target) is None

    opened = await wire.ok("project.open", {"path": str(target)})
    assert opened["warnings"] == [] and not await wire.dirty()
    assert wire.project.engine_sources.stored() is None
    for raw, trainset_id in zip((VEHICLE_A, VEHICLE_B), list(wire.project.trainsets), strict=True):
        wire.project.engine_sources.vehicle_rows[trainset_id] = coypu_style_rows(raw)
    reply = await _compute(wire, alignment_id)

    assert _fallback_reasons(reply) == [kept_sources.SAVED_BEFORE]
    ref = next(ref for ref in reply["warning_refs"] if ref["key"] == FALLBACK_KEY)
    assert ref["message"] in reply["warnings"] and "saved by a version" in ref["message"]
    assert spy.texts == [_writer_text(wire.project, alignment_id)]
    again = tmp_path / "old-again.coypub"
    await wire.ok("project.save", {"path": str(again)})
    assert _engine_sources_row(again) is None  # the project keeps none, so it still writes no row


async def test_a_record_this_version_cannot_read_opens_as_damaged_and_computes_with_the_fallback(
    tmp_path, project_stores_in_tmp
):
    wire, alignment_id, _text = await _corridor_wire(tmp_path)
    target = tmp_path / "damaged.coypub"
    await wire.ok("project.save", {"path": str(target)})
    row = _engine_sources_row(target)
    assert row is not None
    row["codec"] = kept_sources.CODEC + 1
    _write(target, "UPDATE entity SET data = ? WHERE id = ?", (json.dumps(row), kept_sources.ROW_ID))

    await wire.ok("project.open", {"path": str(target)})
    assert wire.project.engine_sources.damage is not None and not wire.project.engine_sources.texts
    for raw, trainset_id in zip((VEHICLE_A, VEHICLE_B), list(wire.project.trainsets), strict=True):
        wire.project.engine_sources.vehicle_rows[trainset_id] = coypu_style_rows(raw)
    reply = await _compute(wire, alignment_id)
    assert _fallback_reasons(reply) == [kept_sources.DAMAGED]


# --- contract 4: the size cap and the budget ----------------------------------------------------------------


async def test_a_text_over_the_cap_is_not_kept_and_the_fallback_warning_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(computed_runs, "KEPT_TEXT_MAX_BYTES", 1024)
    wire, alignment_id, _text = await _corridor_wire(tmp_path)
    assert alignment_id not in wire.project.engine_sources.texts
    assert wire.project.engine_sources.unkept[alignment_id] == kept_sources.TOO_LARGE
    reply = await _compute(wire, alignment_id)
    assert _fallback_reasons(reply) == [kept_sources.TOO_LARGE]
    message = next(ref["message"] for ref in reply["warning_refs"] if ref["key"] == FALLBACK_KEY)
    assert "over the 0 MiB a kept text may hold" in message  # 1024 bytes, in whole MiB


async def test_a_text_that_would_pass_the_projects_budget_is_not_kept(tmp_path, monkeypatch):
    wire, first_id, text = await _corridor_wire(tmp_path)
    monkeypatch.setattr(computed_runs, "KEPT_TEXTS_MAX_BYTES", len(text) + 1)
    second_id = (await wire.ok("import.landxml", {"path": str(tmp_path / "corridor.xml")}))["alignments"][0][
        "alignment_id"
    ]
    kept = wire.project.engine_sources
    assert first_id in kept.texts and second_id not in kept.texts
    assert kept.unkept == {second_id: kept_sources.OVER_BUDGET}
    assert _fallback_reasons(await _compute(wire, second_id)) == [kept_sources.OVER_BUDGET]


async def test_a_file_of_several_alignments_keeps_no_text_and_says_so(tmp_path):
    path = tmp_path / "two.xml"
    path.write_bytes(two_alignments_landxml())
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    imported = await wire.ok("import.landxml", {"path": str(path)})
    ids = [summary["alignment_id"] for summary in imported["alignments"]]
    assert len(ids) == 2 and not wire.project.engine_sources.texts
    assert wire.project.engine_sources.unkept == dict.fromkeys(ids, kept_sources.SEVERAL_ALIGNMENTS)


# --- the record's codec -------------------------------------------------------------------------------------


def _record() -> kept_sources.StoredEngineSources:
    return kept_sources.StoredEngineSources(
        texts={"a": kept_sources.KeptSourceText(b"<LandXML>\xc3\xa9</LandXML>", 0, "0" * 64)},
        unkept={"b": kept_sources.SEVERAL_ALIGNMENTS},
        vehicle_rows={"t": coypu_style_rows(VEHICLE_A)},
        settings={"I": [100, 130.0], "vehicles": [{"trainParam": [["x", 1, 2.5, None]]}]},
        stop_rows=((0.5, 30.0, "A"), (1.25, 45, "B")),
        stops=(Stop(500.0, 30.0, "A"), Stop(1250.0, 45.0, "B")),
    )


def test_the_record_round_trips_exactly_through_its_row_and_blobs():
    record = _record()
    data, blobs = kept_sources.encode(record)
    decoded = kept_sources.decode(json.loads(json.dumps(data)), blobs)
    assert decoded.damage is None
    assert decoded.texts == record.texts and decoded.unkept == record.unkept
    assert repr(decoded.vehicle_rows) == repr(record.vehicle_rows)
    assert (decoded.settings, decoded.stop_rows, decoded.stops) == (
        record.settings,
        record.stop_rows,
        record.stops,
    )
    assert all(arr.dtype == np.uint8 for arr in blobs.values()) and len(blobs) == 2


def test_a_document_written_whole_keeps_the_record(tmp_path):
    """The whole-document writer (`coypub.write_document`) writes the row too; the reader gives it back."""
    record = _record()
    read = coypub.read_document(_doc_file(tmp_path, engine_sources=record)).engine_sources
    assert read is not None and read.damage is None
    assert read.texts == record.texts and read.unkept == record.unkept
    assert (read.settings, read.stop_rows, read.stops) == (record.settings, record.stop_rows, record.stops)
    assert coypub.read_document(_doc_file(tmp_path, "none.coypub")).engine_sources is None


@pytest.mark.parametrize(
    "damage",
    [
        lambda data, blobs: data.update(codec=2),
        lambda data, blobs: data.pop("unkept"),
        lambda data, blobs: data["unkept"].update(b="not a reason"),
        lambda data, blobs: data["texts"]["a"].update(index=-1),
        lambda data, blobs: blobs.clear(),
        lambda data, blobs: blobs.update({k: np.frombuffer(b"\xff{", np.uint8) for k in list(blobs)[1:]}),
    ],
)
def test_a_record_this_version_cannot_read_is_damaged_never_raised(damage):
    data, blobs = kept_sources.encode(_record())
    data = json.loads(json.dumps(data))
    damage(data, blobs)
    decoded = kept_sources.decode(data, blobs)
    assert decoded.damage is not None and decoded.is_empty


def test_an_alignment_key_is_its_geometry_and_a_rename_keeps_it():
    alignment = clothoid_corridor()
    key = kept_sources.alignment_key(alignment)
    assert kept_sources.alignment_key(dataclasses.replace(alignment)) == key
    assert kept_sources.alignment_key(dataclasses.replace(alignment, name="other")) == key
    flat = Alignment.flat(alignment.horizontal, 200.0, name=alignment.name, mode=alignment.mode)
    assert kept_sources.alignment_key(flat) != key


def test_a_project_that_keeps_nothing_writes_no_row():
    document = coypub.ProjectDocument(
        project_id="p",
        name="n",
        created_at="2026-01-01T00:00:00+00:00",
        saved_at=None,
        crs=None,
        base_point=None,
        alignments={},
        runs={},
        trainsets={},
        stops=(),
        sources={},
    )
    assert document.engine_sources is None
    assert ProjectState(project_id="p").engine_sources.stored() is None
