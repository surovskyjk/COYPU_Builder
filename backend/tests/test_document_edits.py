"""T-157: document edits -- rename, provider and file field rules, hidden sources, source removal and
`alignment.update`, with their save and open (ADR 0009, the 2026-12-03 addendum).

Each test drives the server through its dispatcher: a request goes through `server.app._reply`, which runs
`_dispatch` and sends the `project.state` event a socket would send. Sources are built straight into a
`ProjectState` where a test needs no file (a provider source is never fetched), and imported from synthetic
LAS files where a test saves the project."""

from __future__ import annotations

import itertools
import json
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from coypu_document import cache as provider_cache
from coypu_document import coypub
from coypu_io_gis.catalogue import INSTALLED
from coypu_io_gis.providers.copernicus import LIABILITY_NOTICE
from coypu_kernel.ids import new_id
from coypu_kernel.imagery import ImageryRaster
from coypu_kernel.modes import Mode
from coypu_kernel.terrain import TerrainPoints
from coypu_kernel.terrain_surface import StackSource, order_sources, precedence_key
from coypu_model.sources import (
    FileOrigin,
    ImportSettings,
    ObjectRecord,
    ProviderOrigin,
    SourceDataset,
    SourceKind,
)
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, unpack_blob
from coypu_protocol.messages import Envelope
from coypu_server import app as server_app
from coypu_server.session import AlignmentEntry, Connection, ProjectState, Session, SourceEntry, SourceWarning
from fixtures.synthetic.project_samples import clothoid_alignment
from fixtures.synthetic.project_wire import LAS_BOX, _write_las
from fixtures.synthetic.terrain import sample_irregular

BOX = (
    -100.0,
    -100.0,
    700.0,
    500.0,
)  # the coarse terrain: covers the clothoid alignment, which is near the origin
FINE_BOX = (0.0, 0.0, 400.0, 300.0)  # the fine terrain: inside the coarse one, so their seam is measured
COARSE_OFFSET = (
    3.0  # the fine source is this many metres above the coarse one: which source answers is visible
)
PROVIDER = ProviderOrigin("copernicus-glo30", "{}", ())
TERRAIN_NAME_LIMIT = 120
ATTRIBUTION_LIMIT = 500
LICENCE_LIMIT = 120


class _Socket:
    """Stands in for the WebSocket: `send` keeps each frame it is given, decoded."""

    def __init__(self) -> None:
        self.sent: list[tuple[Envelope, bytes]] = []

    async def send(self, frame: bytes) -> None:
        self.sent.append(decode_frame(frame))


class Wire:
    """One connection's dispatcher without a socket. `call` returns the reply, its blobs and the events that
    followed it, as a client reads them."""

    def __init__(self, project: ProjectState | None = None) -> None:
        self.session = Session(session_id="t", expected_token=None, hello_received=True, project=project)
        self._ids = itertools.count(1)

    async def call(self, method: str, params: dict[str, Any] | None = None):
        socket = _Socket()
        conn = Connection(ws=socket, session=self.session)
        self.session.members = {conn}  # the one connection of this session: it gets the project.state event
        request = Envelope(
            v=PROTOCOL_VERSION, id=str(next(self._ids)), type="req", method=method, params=params
        )
        await server_app._reply(conn, self.session, request)
        while not conn.outbox.empty():  # the writer task sends the queue in order; here it is drained by hand
            socket.sent.append(decode_frame(conn.outbox.get_nowait()))
        (reply, tail), *events = socket.sent
        blobs = {ref.name: unpack_blob(tail, ref) for ref in reply.blobs}
        return reply, blobs, [event for event, _ in events]

    async def ok(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        reply, _blobs, _events = await self.call(method, params)
        assert reply.type == "res", reply.error
        return reply.result

    async def refused(
        self, method: str, params: dict[str, Any] | None = None, code: str = "E_BAD_PARAMS"
    ) -> str:
        reply, _blobs, _events = await self.call(method, params)
        assert (reply.type, reply.error.code) == ("err", code), reply
        return reply.error.message

    async def dirty(self) -> bool:
        return (await self.ok("project.get"))["dirty"]

    @property
    def project(self) -> ProjectState:
        assert self.session.project is not None
        return self.session.project


@pytest.fixture(autouse=True)
def isolated_provider_cache(monkeypatch, tmp_path):
    """Every provider cache of a test is a folder under the test's tmp_path, so no test reads or writes the
    user's cache, and the pins of one test never show in another's."""
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")


async def _wire() -> Wire:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    return wire


def _dataset(
    name: str, kind: SourceKind, origin, objects, settings: ImportSettings, **text: str
) -> SourceDataset:
    return SourceDataset(
        id=new_id().hex,
        kind=kind,
        name=name,
        format_id="synthetic",
        origin=origin,
        settings=settings,
        declared_crs=None,
        effective_crs="EPSG:5514",
        transformation="none",
        transformation_accuracy_m=0.0,
        licence=text.get("licence", "CC0"),
        attribution=text.get("attribution", "Synthetic attribution"),
        imported_at="2026-12-03T00:00:00+00:00",
        tool_version="test",
        objects=objects,
    )


def _injected(wire: Wire) -> None:
    """A source put into memory by hand, as no request puts one: the working copy is marked stale, so the next
    request writes it from memory first. Since T-166 B2 a source removal is a command recorded against the
    working copy, which must hold the source it removes."""
    wire.project.working_copy_stale = True


def _add_terrain(
    wire: Wire,
    name: str,
    points: np.ndarray,
    resolution_m: float,
    *,
    origin=None,
    surface_model: bool = False,
    attribution: str = "Fine survey attribution",
) -> str:
    object_id = new_id().hex
    dataset = _dataset(
        name,
        SourceKind.TERRAIN,
        origin or FileOrigin((), ()),
        (ObjectRecord("k", object_id, "h"),),
        ImportSettings(surface_model=surface_model),
        attribution=attribution,
    )
    wire.project.sources[dataset.id] = SourceEntry(
        dataset, {object_id: TerrainPoints(points, None)}, (), None, resolution_m
    )
    _injected(wire)
    return dataset.id


def _add_imagery(wire: Wire, name: str, resolution_m: float | None, *, payload: bool = True) -> str:
    object_id = new_id().hex
    dataset = _dataset(
        name,
        SourceKind.IMAGERY,
        FileOrigin((), ()),
        (ObjectRecord("k", object_id, "h"),),
        ImportSettings(),
        attribution="Synthetic orthophoto",
    )
    payloads: dict[str, object] = {}
    if payload:
        rows, cols = 40, 60
        payloads[object_id] = ImageryRaster(
            origin_e=BOX[0],
            origin_n=BOX[3],
            cell_e=(BOX[2] - BOX[0]) / cols,
            cell_n=(BOX[3] - BOX[1]) / rows,
            rgb=np.full((rows, cols, 3), 128, dtype=np.uint8),
            valid=np.ones((rows, cols), dtype=bool),
            native_resolution_m=resolution_m,
        )
    wire.project.sources[dataset.id] = SourceEntry(dataset, payloads)
    _injected(wire)
    return dataset.id


def _add_other(wire: Wire, name: str) -> str:
    dataset = _dataset(name, SourceKind.BUILDINGS, FileOrigin((), ()), (), ImportSettings())
    wire.project.sources[dataset.id] = SourceEntry(dataset, {})
    _injected(wire)
    return dataset.id


def _points(box, spacing: float, *, offset: float = 0.0, seed: int = 1) -> np.ndarray:
    points = sample_irregular(box, spacing, seed=seed)
    points[:, 2] += offset
    return points


async def _two_terrain_wire() -> tuple[Wire, str, str]:
    """A fine file source and a coarse provider-free file source, both covering the alignment."""
    wire = await _wire()
    coarse = _add_terrain(wire, "Coarse model", _points(BOX, 6.0, seed=3), 6.0)
    fine = _add_terrain(wire, "Fine survey", _points(FINE_BOX, 3.0, offset=COARSE_OFFSET, seed=4), 3.0)
    return wire, fine, coarse


def _add_alignment(wire: Wire, name: str = "clothoid", mode: Mode | None = None) -> str:
    alignment = clothoid_alignment()
    if mode is not None:
        alignment = replace(alignment, mode=mode, name=name)
    wire.project.alignments[name] = AlignmentEntry(alignment)
    return name


async def _tile_blobs(wire: Wire, listing: dict[str, Any]) -> dict[tuple[int, int], tuple[bytes, bytes]]:
    """Every tile of a `terrain.tiles` listing as its heights and source index bytes."""
    tiles: dict[tuple[int, int], tuple[bytes, bytes]] = {}
    for info in listing["tiles"]:
        reply, blobs, _events = await wire.call(
            "terrain.tile",
            {"level": listing["level"], "ix": info["ix"], "iy": info["iy"], "revision": listing["revision"]},
        )
        assert reply.type == "res", reply.error
        tiles[(info["ix"], info["iy"])] = (blobs["heights"].tobytes(), blobs["source_index"].tobytes())
    return tiles


async def _ground(wire: Wire, alignment_id: str = "clothoid") -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    reply, blobs, _events = await wire.call(
        "alignment.ground_profile", {"alignment_id": alignment_id, "spacing_m": 10.0}
    )
    assert reply.type == "res", reply.error
    return reply.result, blobs


async def _record(wire: Wire, source_id: str) -> dict[str, Any]:
    return await wire.ok("source.get", {"source_id": source_id})


async def _listed(wire: Wire) -> list[dict[str, Any]]:
    return (await wire.ok("source.list"))["sources"]


# --- criterion 1: rename --------------------------------------------------------------------------


async def test_a_rename_shows_in_source_list_and_get_and_gives_no_new_revision():
    wire, fine, _coarse = await _two_terrain_wire()
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    terrain_before = await wire.ok("terrain.tiles", {"level": 0})
    imagery_before = await wire.ok("imagery.tiles", {"level": 0})
    assert imagery in imagery_before["attributions"]

    await wire.ok("source.update", {"source_id": fine, "name": "  Fine renamed  "})

    assert [entry["name"] for entry in await _listed(wire)].count("Fine renamed") == 1
    assert (await _record(wire, fine))["name"] == "Fine renamed"
    terrain_after = await wire.ok("terrain.tiles", {"level": 0})
    imagery_after = await wire.ok("imagery.tiles", {"level": 0})
    assert terrain_after["revision"] == terrain_before["revision"]
    assert imagery_after["revision"] == imagery_before["revision"]


async def test_a_rename_reaches_the_seam_warning_and_marks_the_project_dirty():
    wire, fine, _coarse = await _two_terrain_wire()
    listed = await wire.ok("terrain.tiles", {"level": 0})
    assert any("seam between 'Fine survey' and 'Coarse model'" in text for text in listed["warnings"])
    assert not await wire.dirty()

    reply, _blobs, events = await wire.call("source.update", {"source_id": fine, "name": "Fine renamed"})

    assert reply.type == "res"
    assert [event.method for event in events] == ["document.changed", "project.state"]
    assert events[1].result["dirty"] is True
    assert await wire.dirty()
    renamed = await wire.ok("terrain.tiles", {"level": 0})
    texts = renamed["warnings"]
    assert any("seam between 'Fine renamed' and 'Coarse model'" in text for text in texts)
    assert not any("Fine survey" in text for text in texts)


async def test_a_name_with_braces_renders_literally_in_a_warning():
    wire, fine, _coarse = await _two_terrain_wire()
    await wire.ok("source.update", {"source_id": fine, "name": "a{0}b}"})
    texts = (await wire.ok("terrain.tiles", {"level": 0}))["warnings"]
    assert any("seam between 'a{0}b}' and 'Coarse model'" in text for text in texts)


def test_a_warning_renders_current_names_and_falls_back_to_the_build_names():
    warning = SourceWarning("x '{0}' and '{1}'", ("a", "b"), ("old a", "old b"))
    assert warning.render({"a": "new a"}) == "x 'new a' and 'old b'"
    assert warning.render({}) == "x 'old a' and 'old b'"
    assert SourceWarning("{0}", ("a",)).render({}) == "a"
    assert SourceWarning("n={0}", ("a",), ("x",)).render({"a": "{0} and }"}) == "n={0} and }"


# --- criterion 2: attribution and licence of a file source ----------------------------------------


async def test_attribution_and_licence_of_a_file_source_show_in_each_result_and_give_no_revision():
    wire, fine, _coarse = await _two_terrain_wire()
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    terrain_before = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    imagery_before = (await wire.ok("imagery.tiles", {"level": 0}))["revision"]

    await wire.ok(
        "source.update", {"source_id": fine, "attribution": "Synthetic survey 2026", "licence": "CC BY 4.0"}
    )

    record = await _record(wire, fine)
    assert (record["attribution"], record["licence"]) == ("Synthetic survey 2026", "CC BY 4.0")
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert (listed[fine]["attribution"], listed[fine]["licence"]) == ("Synthetic survey 2026", "CC BY 4.0")
    tiles = await wire.ok("imagery.tiles", {"level": 0})
    assert tiles["attributions"][fine] == "Synthetic survey 2026"
    assert tiles["attributions"][imagery] == "Synthetic orthophoto"
    assert (await wire.ok("terrain.tiles", {"level": 0}))["revision"] == terrain_before
    assert tiles["revision"] == imagery_before


async def test_an_attribution_edit_updates_an_imagery_cache_that_is_already_filled():
    wire, fine, _coarse = await _two_terrain_wire()
    _add_imagery(wire, "Synthetic orthophoto", 2.0)
    await wire.ok("imagery.tiles", {"level": 0})  # fills the cache
    await wire.ok("source.update", {"source_id": fine, "attribution": "Edited"})
    assert (await wire.ok("imagery.tiles", {"level": 0}))["attributions"][fine] == "Edited"


# --- criteria 3 and 4: read-only fields -----------------------------------------------------------


async def test_a_provider_source_lists_its_three_read_only_fields_and_takes_name_and_shown():
    wire = await _wire()
    provider = _add_terrain(
        wire, "Provider model", _points(BOX, 12.0, seed=5), 30.0, origin=PROVIDER, attribution="Provider text"
    )
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert tuple(listed[provider]["read_only"]) == ("attribution", "licence", "surface_model")

    await wire.ok("source.update", {"source_id": provider, "name": "Provider renamed"})
    await wire.ok("source.update", {"source_id": provider, "shown": False})
    record = await _record(wire, provider)
    assert record["name"] == "Provider renamed"
    assert [entry["shown"] for entry in await _listed(wire) if entry["id"] == provider] == [False]


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("attribution", "New text", "its attribution comes from its provider and cannot be changed"),
        ("licence", "CC0", "its licence comes from its provider and cannot be changed"),
        ("surface_model", True, "its surface-model flag comes from its provider and cannot be changed"),
    ],
)
async def test_each_read_only_field_of_a_provider_source_is_refused_and_the_name_is_left_alone(
    field, value, reason
):
    wire = await _wire()
    provider = _add_terrain(wire, "Provider model", _points(BOX, 12.0, seed=5), 30.0, origin=PROVIDER)
    before = await _record(wire, provider)

    message = await wire.refused("source.update", {"source_id": provider, "name": "Valid name", field: value})

    assert message == f"'Provider model': {reason}"  # review decision 6: the sentence, in words
    assert (await _record(wire, provider)) == before
    assert not await wire.dirty()


async def test_an_imagery_file_source_has_surface_model_read_only_and_its_attribution_editable():
    wire = await _wire()
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert tuple(listed[imagery]["read_only"]) == ("surface_model",)
    message = await wire.refused("source.update", {"source_id": imagery, "surface_model": True})
    assert message == "'Synthetic orthophoto' is not a terrain source, so it has no surface-model flag"
    assert not await wire.dirty()
    await wire.ok("source.update", {"source_id": imagery, "attribution": "Edited ortho", "licence": "CC0"})
    assert (await _record(wire, imagery))["attribution"] == "Edited ortho"


# --- criterion 5: refusals ------------------------------------------------------------------------


REFUSED_NAMES = [
    "",
    "   ",
    "x" * 121,
    "a\nb",
    "a\x07b",
    "\x07",
    "a\u2028b",  # line separator (Zl)
    "a\u2029b",  # paragraph separator (Zp)
    "a\u202eb",  # bidi control, right-to-left override
    "a\u2066b",  # bidi control, left-to-right isolate
    "\u200b",  # zero-width space: no visible character
    "\u200b\u2060",  # zero-width characters only
]


@pytest.mark.parametrize("name", REFUSED_NAMES)
async def test_a_refused_name_changes_nothing_and_leaves_the_project_clean(name):
    wire, fine, _coarse = await _two_terrain_wire()
    before = await _record(wire, fine)
    await wire.refused("source.update", {"source_id": fine, "name": name})
    assert await _record(wire, fine) == before
    assert not await wire.dirty()


async def test_a_zero_width_joiner_between_letters_is_an_accepted_name():
    wire, fine, _coarse = await _two_terrain_wire()
    await wire.ok("source.update", {"source_id": fine, "name": "  a\u200db  "})
    assert (await _record(wire, fine))["name"] == "a\u200db"


@pytest.mark.parametrize(
    "field,value",
    [
        ("attribution", "Survey\u202e text"),
        ("attribution", "Survey\u2029text"),
        ("licence", "CC\u2066 BY"),
        ("licence", "CC\u2028BY"),
    ],
)
async def test_an_attribution_or_licence_with_a_separator_or_bidi_control_is_refused(field, value):
    wire, fine, _coarse = await _two_terrain_wire()
    before = await _record(wire, fine)
    await wire.refused("source.update", {"source_id": fine, "name": "Valid name", field: value})
    assert await _record(wire, fine) == before
    assert not await wire.dirty()


async def test_an_attribution_of_501_characters_is_refused_and_500_is_accepted():
    wire, fine, _coarse = await _two_terrain_wire()
    before = await _record(wire, fine)
    await wire.refused("source.update", {"source_id": fine, "attribution": "a" * (ATTRIBUTION_LIMIT + 1)})
    assert await _record(wire, fine) == before and not await wire.dirty()
    await wire.ok("source.update", {"source_id": fine, "attribution": "a" * ATTRIBUTION_LIMIT})
    assert len((await _record(wire, fine))["attribution"]) == ATTRIBUTION_LIMIT


async def test_a_licence_of_121_characters_is_refused_and_120_is_accepted():
    wire, fine, _coarse = await _two_terrain_wire()
    before = await _record(wire, fine)
    await wire.refused("source.update", {"source_id": fine, "licence": "l" * (LICENCE_LIMIT + 1)})
    assert await _record(wire, fine) == before and not await wire.dirty()
    await wire.ok("source.update", {"source_id": fine, "licence": "l" * LICENCE_LIMIT})
    assert len((await _record(wire, fine))["licence"]) == LICENCE_LIMIT


async def test_a_name_of_120_characters_is_accepted_and_empty_attribution_and_licence_are_allowed():
    wire, fine, _coarse = await _two_terrain_wire()
    await wire.ok("source.update", {"source_id": fine, "name": "n" * TERRAIN_NAME_LIMIT})
    assert (await _record(wire, fine))["name"] == "n" * TERRAIN_NAME_LIMIT
    await wire.ok("source.update", {"source_id": fine, "attribution": "", "licence": ""})
    record = await _record(wire, fine)
    assert (record["attribution"], record["licence"]) == ("", "")


async def test_a_call_with_nothing_to_change_is_refused_and_leaves_the_project_clean():
    wire, fine, _coarse = await _two_terrain_wire()
    message = await wire.refused("source.update", {"source_id": fine})
    assert "nothing to change" in message
    assert not await wire.dirty()


async def test_an_unknown_source_is_not_found_and_naming_it_is_refused_with_no_project():
    wire, _fine, _coarse = await _two_terrain_wire()
    message = await wire.refused("source.update", {"source_id": "missing", "name": "X"}, "E_NOT_FOUND")
    assert "missing" in message
    bare = Wire()
    await bare.refused("source.update", {"source_id": "missing", "name": "X"}, "E_NO_PROJECT")


# --- criterion 6: hide a terrain source -----------------------------------------------------------


async def test_hiding_a_fine_terrain_source_gives_the_coarse_ground_and_showing_it_restores_the_heights():
    wire, fine, coarse = await _two_terrain_wire()
    _add_alignment(wire)
    _add_imagery(wire, "Synthetic orthophoto", 2.0)
    first = await wire.ok("terrain.tiles", {"level": 0})
    first_tiles = await _tile_blobs(wire, first)
    first_ground = (await _ground(wire))[1]["ground_h"].tobytes()
    first_imagery = await wire.ok("imagery.tiles", {"level": 0})
    assert first["source_ids"] == [fine, coarse]

    await wire.ok("source.update", {"source_id": fine, "shown": False})

    hidden = await wire.ok("terrain.tiles", {"level": 0})
    assert hidden["revision"] != first["revision"]
    assert hidden["source_ids"] == [coarse]
    assert (await wire.ok("imagery.tiles", {"level": 0}))["revision"] != first_imagery["revision"]
    alone = await _coarse_only_wire()
    alone_listing = await alone.ok("terrain.tiles", {"level": 0})
    alone_tiles = await _tile_blobs(alone, alone_listing)
    hidden_tiles = await _tile_blobs(wire, hidden)
    assert hidden_tiles == alone_tiles
    assert hidden_tiles != first_tiles  # the fine source did answer before it was hidden
    hidden_ground = (await _ground(wire))[1]["ground_h"].tobytes()
    assert hidden_ground == (await _ground(alone))[1]["ground_h"].tobytes()
    assert hidden_ground != first_ground

    await wire.ok("source.update", {"source_id": fine, "shown": True})

    shown = await wire.ok("terrain.tiles", {"level": 0})
    assert shown["source_ids"] == [fine, coarse]
    assert await _tile_blobs(wire, shown) == first_tiles
    assert (await _ground(wire))[1]["ground_h"].tobytes() == first_ground


async def _coarse_only_wire() -> Wire:
    wire = await _wire()
    _add_terrain(wire, "Coarse model", _points(BOX, 6.0, seed=3), 6.0)
    _add_alignment(wire)
    return wire


async def test_a_shown_flag_set_directly_still_gives_a_new_terrain_revision():
    wire, fine, _coarse = await _two_terrain_wire()
    first = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    wire.project.sources[fine].shown = False
    assert (await wire.ok("terrain.tiles", {"level": 0}))["revision"] != first


async def test_a_shown_change_replaces_the_terrain_cache_at_once():
    wire, fine, _coarse = await _two_terrain_wire()
    await wire.ok("terrain.tiles", {"level": 0})
    old = wire.project.terrain

    await wire.ok("source.update", {"source_id": fine, "shown": False})

    assert wire.project.terrain is not old and wire.project.terrain.revision != old.revision


# --- criterion 7: hide an imagery source ----------------------------------------------------------


async def test_hiding_an_imagery_source_gives_a_new_imagery_revision_and_keeps_the_terrain_revision():
    wire, _fine, _coarse = await _two_terrain_wire()
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    terrain_before = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    before = await wire.ok("imagery.tiles", {"level": 0})
    assert any(imagery in tile["source_ids"] for tile in before["tiles"])

    await wire.ok("source.update", {"source_id": imagery, "shown": False})

    after = await wire.ok("imagery.tiles", {"level": 0})
    assert after["revision"] != before["revision"]
    assert (await wire.ok("terrain.tiles", {"level": 0}))["revision"] == terrain_before
    assert not any(imagery in tile["source_ids"] for tile in after["tiles"])
    assert imagery not in after["attributions"]  # a hidden source contributes nothing to the view (review 3)


# --- criterion 8: the surface-model flag of a file terrain source ---------------------------------


async def test_the_surface_model_flag_gives_a_new_terrain_revision_and_flags_the_gap_it_fills():
    wire = await _wire()
    _add_alignment(wire)
    _add_terrain(wire, "Bare ground", _points((-100.0, -100.0, 300.0, 500.0), 6.0, seed=3), 6.0)
    model = _add_terrain(wire, "Surface model", _points(BOX, 6.0, seed=6), 6.0)
    first_revision = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    _result, blobs = await _ground(wire)
    first_flags = blobs["flags"].copy()  # as bare ground, the model covers the east end with no flags
    assert not (first_flags & 8).any()

    await wire.ok("source.update", {"source_id": model, "surface_model": True})
    on_revision = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    _result, blobs = await _ground(wire)
    gap = (blobs["flags"] & 1).astype(bool)  # the stations only the surface model covers: no bare ground
    assert on_revision != first_revision and gap.any()
    assert np.all(blobs["flags"][gap] & 9 == 9)  # flag 1 with flag 8: a surface model answers there
    assert not (blobs["flags"][~gap] & 8).any()

    await wire.ok("source.update", {"source_id": model, "surface_model": False})
    off_revision = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    _result, blobs = await _ground(wire)
    assert off_revision not in (first_revision, on_revision)
    assert np.array_equal(blobs["flags"], first_flags)  # switched off again, the flags go


# --- criterion 9: the same value gives no revision ------------------------------------------------


async def test_the_same_value_gives_no_new_revision():
    wire, fine, _coarse = await _two_terrain_wire()
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    terrain_before = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    imagery_before = (await wire.ok("imagery.tiles", {"level": 0}))["revision"]

    await wire.ok("source.update", {"source_id": fine, "shown": True})
    await wire.ok("source.update", {"source_id": fine, "surface_model": False})
    await wire.ok("source.update", {"source_id": imagery, "shown": True})

    assert (await wire.ok("terrain.tiles", {"level": 0}))["revision"] == terrain_before
    assert (await wire.ok("imagery.tiles", {"level": 0}))["revision"] == imagery_before


# --- criterion 10: remove -------------------------------------------------------------------------


async def test_removing_a_terrain_source_drops_it_from_the_list_and_gives_a_new_terrain_revision():
    wire, fine, coarse = await _two_terrain_wire()
    before = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]

    removed = await wire.ok("source.remove", {"source_id": fine})

    assert removed == {"source_id": fine, "kind": "terrain"}
    assert [entry["id"] for entry in await _listed(wire)] == [coarse]
    assert (await wire.ok("terrain.tiles", {"level": 0}))["revision"] != before


async def test_removing_an_imagery_source_gives_a_new_imagery_revision_and_keeps_the_terrain_revision():
    wire, _fine, _coarse = await _two_terrain_wire()
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    terrain_before = (await wire.ok("terrain.tiles", {"level": 0}))["revision"]
    imagery_before = (await wire.ok("imagery.tiles", {"level": 0}))["revision"]

    removed = await wire.ok("source.remove", {"source_id": imagery})

    assert removed["kind"] == "imagery"
    assert (await wire.ok("imagery.tiles", {"level": 0}))["revision"] != imagery_before
    assert (await wire.ok("terrain.tiles", {"level": 0}))["revision"] == terrain_before


async def test_a_removed_id_is_not_found_on_a_second_remove_and_on_source_get():
    wire, fine, _coarse = await _two_terrain_wire()
    await wire.ok("source.remove", {"source_id": fine})
    await wire.refused("source.remove", {"source_id": fine}, "E_NOT_FOUND")
    await wire.refused("source.get", {"source_id": fine}, "E_NOT_FOUND")
    assert await wire.dirty()


async def test_a_removed_file_source_is_not_in_the_saved_file(tmp_path, project_stores_in_tmp):
    wire = await _wire()
    las = _write_las(tmp_path / "kept.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    gone = _write_las(tmp_path / "gone.las", sample_irregular(LAS_BOX, 8.0, seed=4))
    kept_id = await _import_las(wire, las, "Kept")
    gone_id = await _import_las(wire, gone, "Gone")
    await wire.ok("source.remove", {"source_id": gone_id})
    target = tmp_path / "removed.coypub"
    await wire.ok("project.save", {"path": str(target)})

    with sqlite3.connect(target) as conn:
        datasets = [row[0] for row in conn.execute("SELECT id FROM source_dataset")]
        files = [row[0] for row in conn.execute("SELECT source_id FROM source_file")]
    assert datasets == [kept_id]
    assert set(files) == {kept_id}
    assert gone_id not in datasets + files


async def _import_las(
    wire: Wire, path: Path, name: str, settings: dict[str, Any] | None = None, reimport_of: str | None = None
) -> str:
    params: dict[str, Any] = {
        "paths": [str(path)],
        "kind": "terrain",
        "settings": {"horizontal_crs": "EPSG:5514", **(settings or {})},
        "name": name,
    }
    if reimport_of is not None:
        params["reimport_of"] = reimport_of
    result = await wire.ok("import.run", params)
    return result["source_id"]


# --- criterion 11: alignment.update ---------------------------------------------------------------


async def test_an_alignment_name_and_idealised_flag_show_and_its_frames_stay_bit_identical():
    wire = await _wire()
    heavy = _add_alignment(wire, "heavy", Mode.HEAVY_RAIL)
    tram = _add_alignment(wire, "tram", Mode.LIGHT_RAIL_TRAM)
    frames_before = {}
    for alignment_id in (heavy, tram):
        reply, blobs, _events = await wire.call(
            "alignment.frame_table", {"alignment_id": alignment_id, "spacing_m": 25.0}
        )
        assert reply.type == "res", reply.error
        frames_before[alignment_id] = (reply.result, {name: blob.tobytes() for name, blob in blobs.items()})
    track_before = await wire.call("alignment.track_mesh", {"alignment_id": heavy, "chunk_length_m": 250.0})

    summary = await wire.ok(
        "alignment.update", {"alignment_id": heavy, "name": " Main line ", "profile_idealised": True}
    )

    assert summary["name"] == "Main line" and summary["profile_idealised"] is True
    project = await wire.ok("project.get")
    shown = {entry["alignment_id"]: entry for entry in project["alignments"]}
    assert shown[heavy]["name"] == "Main line" and shown[heavy]["profile_idealised"] is True
    assert shown[tram]["name"] == "tram"
    for alignment_id in (heavy, tram):
        reply, blobs, _events = await wire.call(
            "alignment.frame_table", {"alignment_id": alignment_id, "spacing_m": 25.0}
        )
        assert (reply.result, {name: blob.tobytes() for name, blob in blobs.items()}) == frames_before[
            alignment_id
        ]
    track_after = await wire.call("alignment.track_mesh", {"alignment_id": heavy, "chunk_length_m": 250.0})
    assert track_after[0].result == track_before[0].result
    assert {n: b.tobytes() for n, b in track_after[1].items()} == {
        n: b.tobytes() for n, b in track_before[1].items()
    }

    tram_summary = await wire.ok(
        "alignment.update", {"alignment_id": tram, "name": "Tram", "profile_idealised": True}
    )
    assert (tram_summary["name"], tram_summary["profile_idealised"], tram_summary["mode"]) == (
        "Tram",
        True,
        Mode.LIGHT_RAIL_TRAM.value,
    )


async def test_alignment_update_refuses_bad_values_and_unknown_ids_and_changes_nothing():
    wire = await _wire()
    alignment = _add_alignment(wire)
    before = await wire.ok("project.get")
    await wire.refused("alignment.update", {"alignment_id": alignment, "name": "   "})
    await wire.refused("alignment.update", {"alignment_id": alignment, "name": "a\nb"})
    await wire.refused("alignment.update", {"alignment_id": alignment, "name": "\u200b"})
    await wire.refused("alignment.update", {"alignment_id": alignment, "name": "a\u2028b"})
    await wire.refused("alignment.update", {"alignment_id": alignment})
    await wire.refused("alignment.update", {"alignment_id": "missing", "name": "X"}, "E_NOT_FOUND")
    assert (await wire.ok("project.get"))["alignments"] == before["alignments"]
    assert not await wire.dirty()


# --- criterion 12: save and open ------------------------------------------------------------------


async def _edited_project(wire: Wire, folder: Path) -> dict[str, str]:
    """A project with two imported files and an alignment, each edited in every way the file keeps."""
    fine_las = _write_las(folder / "fine.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    model_las = _write_las(folder / "model.las", sample_irregular(LAS_BOX, 9.0, seed=5))
    third_las = _write_las(folder / "third.las", sample_irregular(LAS_BOX, 10.0, seed=7))
    ids = {
        "fine": await _import_las(wire, fine_las, "Terrain A"),
        "model": await _import_las(wire, model_las, "Surface", {"surface_model": True}),
        "third": await _import_las(wire, third_las, "Third"),
    }
    _add_alignment(wire, "line")
    await wire.ok("source.update", {"source_id": ids["fine"], "name": "Renamed A"})
    await wire.ok(
        "source.update",
        {
            "source_id": ids["fine"],
            "attribution": "Edited attribution",
            "licence": "CC BY 4.0",
            "surface_model": True,
        },
    )
    await wire.ok("source.update", {"source_id": ids["fine"], "shown": False})
    await wire.ok(
        "alignment.update", {"alignment_id": "line", "name": "Saved line", "profile_idealised": True}
    )
    await wire.ok("source.remove", {"source_id": ids["third"]})
    return ids


async def test_save_and_open_keep_every_edit_and_hidden_sources_stay_out_of_the_terrain(
    tmp_path, project_stores_in_tmp
):
    wire = await _wire()
    ids = await _edited_project(wire, tmp_path)
    target = tmp_path / "edits.coypub"
    await wire.ok("project.save", {"path": str(target)})
    expected = {entry["id"]: entry for entry in await _listed(wire)}

    await wire.ok("project.new", {})
    opened = await wire.ok("project.open", {"path": str(target)})

    assert opened["warnings"] == []
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert set(listed) == {ids["fine"], ids["model"]}
    for source_id in (ids["fine"], ids["model"]):
        for key in ("name", "attribution", "licence", "surface_model", "shown", "read_only"):
            assert listed[source_id][key] == expected[source_id][key], key
    assert listed[ids["fine"]]["name"] == "Renamed A" and listed[ids["fine"]]["shown"] is False
    assert listed[ids["fine"]]["surface_model"] is True and listed[ids["model"]]["surface_model"] is True
    terrain = await wire.ok("terrain.tiles", {"level": 0})
    assert ids["fine"] not in terrain["source_ids"] and ids["model"] in terrain["source_ids"]
    alignments = {entry["alignment_id"]: entry for entry in (await wire.ok("project.get"))["alignments"]}
    assert alignments["line"]["name"] == "Saved line" and alignments["line"]["profile_idealised"] is True
    assert not await wire.dirty()


async def test_a_file_from_before_t157_opens_with_every_source_shown(tmp_path, project_stores_in_tmp):
    wire = await _wire()
    ids = await _edited_project(wire, tmp_path)
    target = tmp_path / "old.coypub"
    await wire.ok("project.save", {"path": str(target)})
    with sqlite3.connect(target) as conn:
        for source_id, text in conn.execute("SELECT id, data FROM source_dataset").fetchall():
            data = json.loads(text)
            data.pop("shown", None)
            conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), source_id))

    await wire.ok("project.open", {"path": str(target)})

    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert listed[ids["fine"]]["shown"] is True and listed[ids["model"]]["shown"] is True


async def test_a_shown_flag_that_is_not_true_or_false_refuses_the_file_as_damaged(
    tmp_path, project_stores_in_tmp
):
    wire = await _wire()
    ids = await _edited_project(wire, tmp_path)
    target = tmp_path / "damaged.coypub"
    await wire.ok("project.save", {"path": str(target)})
    with sqlite3.connect(target) as conn:
        text = conn.execute("SELECT data FROM source_dataset WHERE id = ?", (ids["fine"],)).fetchone()[0]
        data = json.loads(text)
        data["shown"] = "no"
        conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), ids["fine"]))

    message = await wire.refused("project.open", {"path": str(target)})

    assert "a source's shown flag is not true or false" in message


def test_the_writer_and_reader_keep_the_shown_flag_in_source_dataset(tmp_path):
    dataset = _dataset("Hidden", SourceKind.TERRAIN, PROVIDER, (), ImportSettings())
    document = coypub.ProjectDocument(
        project_id="p",
        name="shown",
        created_at="2026-12-03T00:00:00+00:00",
        saved_at=None,
        crs=None,
        base_point=None,
        alignments={},
        runs={},
        trainsets={},
        stops=(),
        sources={dataset.id: coypub.StoredSource(dataset, (), None, (), False)},
    )
    target = tmp_path / "shown.coypub"
    coypub.write_document(target, document)
    with sqlite3.connect(target) as conn:
        (text,) = conn.execute("SELECT data FROM source_dataset").fetchone()
    assert json.loads(text)["shown"] is False
    assert coypub.read_document(target, None, readers=INSTALLED).sources[dataset.id].shown is False


# --- criterion 13: order of source.list -----------------------------------------------------------


async def test_source_list_puts_terrain_in_precedence_order_and_a_hidden_source_keeps_its_place():
    wire = await _wire()
    early = _add_terrain(wire, "Early fine", _points(BOX, 12.0, seed=8), 1.0)
    provider = _add_terrain(wire, "Provider", _points(BOX, 12.0, seed=9), 30.0, origin=PROVIDER)
    late = _add_terrain(wire, "Late fine", _points(BOX, 12.0, seed=10), 1.0)
    expected = [late, early, provider]
    listed = await _listed(wire)
    assert [entry["id"] for entry in listed] == expected
    assert [entry["resolution_m"] for entry in listed] == [1.0, 1.0, 30.0]

    await wire.ok("source.update", {"source_id": early, "shown": False})

    listed = await _listed(wire)
    assert [entry["id"] for entry in listed] == expected
    assert [entry["shown"] for entry in listed] == [True, False, True]


async def test_imagery_follows_terrain_finest_first_and_other_kinds_come_last_in_import_order():
    wire = await _wire()
    terrain = _add_terrain(wire, "Terrain", _points(BOX, 12.0, seed=11), 4.0)
    coarse = _add_imagery(wire, "Coarse ortho", 4.0)
    no_payload = _add_imagery(wire, "Empty ortho", None, payload=False)
    fine_early = _add_imagery(wire, "Fine ortho early", 1.0)
    fine_late = _add_imagery(wire, "Fine ortho late", 1.0)
    building = _add_other(wire, "Buildings")
    listed = await _listed(wire)
    assert [entry["id"] for entry in listed] == [terrain, fine_late, fine_early, coarse, no_payload, building]
    by_id = {entry["id"]: entry for entry in listed}
    assert by_id[terrain]["resolution_m"] == 4.0
    assert all(by_id[source]["resolution_m"] is None for source in (coarse, no_payload, fine_early, building))


def test_precedence_key_is_the_order_of_order_sources():
    sources = [
        StackSource("a", None, 1.0, 1, False),  # type: ignore[arg-type]
        StackSource("b", None, 30.0, 2, True),  # type: ignore[arg-type]
        StackSource("c", None, 1.0, 3, False),  # type: ignore[arg-type]
        StackSource("d", None, None, 4, False),  # type: ignore[arg-type]
    ]
    expected = sorted(sources, key=lambda s: precedence_key(s.resolution_m, s.from_provider, s.recency))
    assert (
        [s.source_id for s in order_sources(sources)]
        == [s.source_id for s in expected]
        == ["c", "a", "b", "d"]
    )


# --- review decisions of 2026-12-03 (round 2) -----------------------------------------------------


async def test_an_emptied_licence_and_attribution_survive_save_and_open(tmp_path, project_stores_in_tmp):
    """Review decision 1: open restores the recorded name, attribution and licence, empty text included."""
    wire = await _wire()
    las = _write_las(tmp_path / "bare.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    source = await _import_las(wire, las, "Bare survey")
    await wire.ok("source.update", {"source_id": source, "attribution": "", "licence": ""})
    target = tmp_path / "emptied.coypub"
    await wire.ok("project.save", {"path": str(target)})

    await wire.ok("project.new", {})
    await wire.ok("project.open", {"path": str(target)})

    record = await _record(wire, source)
    assert (record["name"], record["attribution"], record["licence"]) == ("Bare survey", "", "")
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert listed[source]["available"] is True and listed[source]["licence"] == ""


async def test_a_reimport_keeps_a_hidden_source_out_of_the_terrain(tmp_path, project_stores_in_tmp):
    """Review decision 2: a re-import replaces the entry, and the entry keeps its shown flag."""
    wire = await _wire()
    las = _write_las(tmp_path / "survey.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    other = _write_las(tmp_path / "other.las", sample_irregular(LAS_BOX, 9.0, seed=5))
    hidden = await _import_las(wire, las, "Hidden survey")
    kept = await _import_las(wire, other, "Other survey")
    await wire.ok("source.update", {"source_id": hidden, "shown": False})

    again = await _import_las(wire, las, "Hidden survey", reimport_of=hidden)

    assert again == hidden
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert listed[hidden]["shown"] is False and listed[kept]["shown"] is True
    terrain = await wire.ok("terrain.tiles", {"level": 0})
    assert hidden not in terrain["source_ids"] and kept in terrain["source_ids"]


async def test_hidden_sources_leave_the_attributions_and_notices_and_return_with_them():
    """Review decision 3: a hidden source contributes nothing to the imagery result, terrain or imagery."""
    wire, fine, coarse = await _two_terrain_wire()
    provider = _add_terrain(wire, "Provider model", _points(BOX, 12.0, seed=5), 30.0, origin=PROVIDER)
    imagery = _add_imagery(wire, "Synthetic orthophoto", 2.0)
    shown = await wire.ok("imagery.tiles", {"level": 0})
    assert {fine, coarse, provider, imagery} <= set(shown["attributions"])
    assert shown["notices"][provider] == [LIABILITY_NOTICE]

    for source_id in (fine, provider, imagery):
        await wire.ok("source.update", {"source_id": source_id, "shown": False})
    hidden = await wire.ok("imagery.tiles", {"level": 0})
    assert not {fine, provider, imagery} & set(hidden["attributions"])
    assert not {fine, provider, imagery} & set(hidden["notices"])
    assert coarse in hidden["attributions"]

    for source_id in (fine, provider, imagery):
        await wire.ok("source.update", {"source_id": source_id, "shown": True})
    back = await wire.ok("imagery.tiles", {"level": 0})
    assert back["attributions"] == shown["attributions"]
    assert back["notices"] == shown["notices"]


async def test_each_text_rule_refusal_names_its_field_and_a_lone_zero_width_name_is_refused():
    """Review decision 5: the refusal says which field is wrong, and a name needs a visible character."""
    wire, fine, _coarse = await _two_terrain_wire()
    message = await wire.refused("source.update", {"source_id": fine, "name": "\u200b"})
    assert message == "name must hold at least one visible character"
    message = await wire.refused("source.update", {"source_id": fine, "licence": "CC\u2029BY"})
    assert message.startswith("licence must not hold a control character")


async def test_removing_a_provider_source_unpins_its_cache_files_and_hiding_it_keeps_them():
    """Review decision 7: a hidden provider source keeps its cache files pinned; removing it releases them."""
    wire = await _wire()
    provider = _add_terrain(wire, "Provider model", _points(BOX, 12.0, seed=5), 30.0, origin=PROVIDER)
    cache = provider_cache.ProviderCache(provider_cache.provider_cache_dir(PROVIDER.provider_id))
    cache.pin(provider, ["copernicus/tile-a.tif"])

    await wire.ok("source.update", {"source_id": provider, "shown": False})
    assert cache.pinned() == frozenset({"copernicus/tile-a.tif"})

    await wire.ok("source.remove", {"source_id": provider})
    assert cache.pinned() == frozenset()


async def test_an_unavailable_source_can_be_hidden_and_the_flag_survives_save_and_open(
    tmp_path, project_stores_in_tmp
):
    """Review decision 9: a source opened without its files keeps the flag it was saved with."""
    wire = await _wire()
    las = _write_las(tmp_path / "lost.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    source = await _import_las(wire, las, "Lost data")
    await wire.ok("source.update", {"source_id": source, "shown": False})
    target = tmp_path / "lost.coypub"
    await wire.ok("project.save", {"path": str(target)})
    with sqlite3.connect(target) as conn:
        conn.execute("DELETE FROM source_file WHERE source_id = ?", (source,))  # the file has no data now

    await wire.ok("project.new", {})
    await wire.ok("project.open", {"path": str(target)})
    listed = {entry["id"]: entry for entry in await _listed(wire)}
    assert (listed[source]["available"], listed[source]["shown"]) == (False, False)

    resaved = tmp_path / "lost-resaved.coypub"
    await wire.ok("project.save", {"path": str(resaved)})
    with sqlite3.connect(resaved) as conn:
        (text,) = conn.execute("SELECT data FROM source_dataset WHERE id = ?", (source,)).fetchone()
    assert json.loads(text)["shown"] is False
