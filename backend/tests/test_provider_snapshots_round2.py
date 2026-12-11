"""T-156 A2, fix round 2: a snapshot saved before its bodies were kept, an unknown provider, the reader a
snapshot is read with, the bodies of an unavailable source kept as read, a re-import that keeps its bodies,
the tile blobs of a snapshot with no network, the Overpass and ZABAGED opens, the Copernicus cache check,
and the rules the wire tests do not reach directly (the fetch time, the keys of a body, the warning of an
open from the cache, and the provider of a source). The services are the loopback fakes of the provider
tests, and every connection that is not to the loopback host is refused."""

# The pytest fixtures imported from the provider test modules are passed by name: F811 is expected here.
# ruff: noqa: F811
from __future__ import annotations

import hashlib
import json
import shutil
import socket
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from coypu_document import cache as provider_cache
from coypu_document import coypub
from coypu_document import store as project_store
from coypu_io_gis.providers import clip_to_query, copernicus, cuzk_buildings, fetch, wfs
from coypu_io_gis.sources import runner
from coypu_io_gis.vector import geojson
from coypu_model.sources import ProviderOrigin
from coypu_server import handlers
from fixtures.synthetic.project_wire import Client
from test_project_sources import (  # noqa: F401 (fixtures: the local services and the loopback server)
    isolated_providers,
    server,
    server_url,
)
from test_provider_buildings import _place_four, buildings, gml_server  # noqa: F401 (the loopback WFS)
from test_provider_overpass import _cell_box, _inset_clip, _kralupy_cell, overpass  # noqa: F401
from test_provider_snapshots import BUILDINGS_PARAMS, _no_request, offline  # noqa: F401 (fixture)
from test_provider_wfs import wfs_server  # noqa: F401 (the loopback WFS fixture)
from test_provider_zabaged import CLIP as ZABAGED_CLIP  # noqa: F401
from test_provider_zabaged import zabaged  # noqa: F401 (fixture)

ZABAGED_PARAMS = {
    "provider": "cuzk-zabaged",
    "query": ZABAGED_CLIP,
    "kind": "vegetation",
    "settings": {"horizontal_crs": "EPSG:5514", "coordinate_order": "EN"},
}
LEGACY_NOTICE = "was saved before its data was kept in the project"
LEGACY_REASON = "saved before its data was kept in the project; re-import it to fetch and keep its data"
UNKNOWN_REASON = "made by a newer version: the provider '{provider}' is unknown"
READER_REASON = "the project file names another reader for this source"
KEPT_NOTICE = "is not available, so it was saved as it was read"


def _cache(provider_id: str) -> provider_cache.ProviderCache:
    return provider_cache.ProviderCache(provider_cache.provider_cache_dir(provider_id))


def _rows_of(path: Path, sql: str, params: tuple = ()) -> int:
    with closing(sqlite3.connect(path)) as conn:
        cursor = conn.execute(sql, params)
        conn.commit()
        return cursor.rowcount


def _strip_bodies(path: Path) -> None:
    """Makes the file a project saved before A2: the source has no embedded body rows."""
    assert _rows_of(path, "DELETE FROM source_file") >= 1


def _age_cache(provider_id: str, days: int) -> str:
    """Sets every index entry of the provider's cache to `days` ago (UTC, to the second) and returns the time.
    The index is the cache's own file, so the test edits it through the cache's private load and save."""
    cache = _cache(provider_id)
    when = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
    entries = cache._load()
    for name, entry in entries.items():
        entries[name] = replace(entry, fetched_at=when)
    cache._save(entries)
    return when


def _blob_bytes(blobs: dict) -> dict[str, tuple[str, bytes]]:
    """Each blob as its dtype and bytes, so two replies compare exactly (an array has no truth value)."""
    return {name: (str(array.dtype) + str(array.shape), array.tobytes()) for name, array in blobs.items()}


@pytest.fixture
def no_sockets(monkeypatch):
    """Refuses every connection that is not to the loopback host, so a test that must need no network fails
    if it reaches for one."""
    real_connect = socket.socket.connect

    def connect_locally_only(self, address):
        host = address[0] if isinstance(address, tuple) else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise OSError("sockets are blocked in this test")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect_locally_only)


# --- a project saved before A2 (no body rows) ---------------------------------------------------------------


async def test_a_buildings_project_saved_before_a2_opens_from_the_cache_saves_and_reopens_with_no_request(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "before-a2.coypub"
    second = tmp_path / "after-a2.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(first)})
        _strip_bodies(first)
        await client.ok("n", "project.new", {})
        offline(_no_request())
        sent = len(buildings.requests)
        opened = await client.ok("o", "project.open", {"path": str(first)})
        assert any(LEGACY_NOTICE in w for w in opened["warnings"])
        assert opened["dirty"] is True  # unsaved until its bodies are kept
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
        await client.ok("s2", "project.save", {"path": str(second)})
        await client.ok("n2", "project.new", {})
        reopened = await client.ok("o2", "project.open", {"path": str(second)})
        assert reopened["warnings"] == [] and reopened["dirty"] is False
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]
        assert len(buildings.requests) == sent


async def test_a_buildings_project_saved_before_a2_with_no_cache_opens_unavailable_and_saves_as_read(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "before-a2-lost.coypub"
    second = tmp_path / "after-a2-lost.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(first)})
        _strip_bodies(first)
        await client.ok("n", "project.new", {})
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-buildings"))
        offline(_no_request())
        await client.ok("o", "project.open", {"path": str(first)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False and summary["unavailable_reason"] == LEGACY_REASON
        saved = await client.ok("s2", "project.save", {"path": str(second)})
        assert any(KEPT_NOTICE in w and imported["name"] in w for w in saved["warnings"])
        await client.ok("n2", "project.new", {})
        await client.ok("o2", "project.open", {"path": str(second)})
        (again,) = (await client.ok("l2", "source.list"))["sources"]
        assert again["unavailable_reason"] == LEGACY_REASON


async def test_an_overpass_project_saved_before_a2_opens_from_the_cache_and_saves_again(
    server_url,
    overpass,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "overpass-before-a2.coypub"
    second = tmp_path / "overpass-after-a2.coypub"
    base, _script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    params = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": f"{base}/api/interpreter"},
        "kind": "buildings",
        "settings": {"horizontal_crs": "EPSG:5514"},
    }
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", params)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(first)})
        _strip_bodies(first)
        await client.ok("n", "project.new", {})
        offline(_no_request())
        opened = await client.ok("o", "project.open", {"path": str(first)})
        assert any(LEGACY_NOTICE in w for w in opened["warnings"])
        await client.ok("s2", "project.save", {"path": str(second)})
        await client.ok("n2", "project.new", {})
        reopened = await client.ok("o2", "project.open", {"path": str(second)})
        assert reopened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]


# --- a provider this build does not know, and the reader a snapshot is read with ---------------------------


async def test_a_source_of_an_unknown_provider_opens_unavailable_and_saves_as_read(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "future.coypub"
    second = tmp_path / "future-again.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(first)})
        assert (
            _rows_of(
                first,
                "UPDATE source_dataset SET data = replace(data, ?, ?)",
                (
                    '"provider_id": "cuzk-buildings"',
                    '"provider_id": "future-provider"',
                ),
            )
            >= 1
        )
        await client.ok("n", "project.new", {})
        offline(_no_request())
        await client.ok("o", "project.open", {"path": str(first)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        reason = UNKNOWN_REASON.format(provider="future-provider")
        assert summary["available"] is False and summary["unavailable_reason"] == reason
        saved = await client.ok("s2", "project.save", {"path": str(second)})
        assert any(KEPT_NOTICE in w for w in saved["warnings"])
        await client.ok("n2", "project.new", {})
        await client.ok("o2", "project.open", {"path": str(second)})
        (again,) = (await client.ok("l2", "source.list"))["sources"]
        assert again["unavailable_reason"] == reason


async def test_a_snapshot_is_read_with_its_providers_reader_not_the_format_the_file_names(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "reader.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        assert (
            _rows_of(
                target,
                "UPDATE source_dataset SET data = replace(data, ?, ?)",
                (f'"format_id": "{cuzk_buildings.FORMAT_ID}"', '"format_id": "osm-xml"'),
            )
            >= 1
        )
        await client.ok("n", "project.new", {})
        offline(_no_request())
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False and summary["unavailable_reason"] == READER_REASON


async def test_a_snapshot_body_the_reader_cannot_read_is_named_as_that_body(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    monkeypatch,
):
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    target = tmp_path / "unreadable.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        junk = b"this is not a GML document at all"
        with closing(sqlite3.connect(target)) as conn:  # the bytes are in `file_body` (T-166 B2)
            (old,) = conn.execute("SELECT sha256 FROM source_file ORDER BY rowid LIMIT 1").fetchone()
            new = hashlib.sha256(junk).hexdigest()
            conn.execute(
                "UPDATE file_body SET sha256 = ?, size = ?, data = ? WHERE sha256 = ?",
                (new, len(junk), junk, old),
            )
            conn.execute(
                "UPDATE source_file SET size = ?, sha256 = ?, body = ? WHERE sha256 = ?",
                (len(junk), new, new, old),
            )
            conn.execute(
                "UPDATE source_dataset SET data = replace(data, ?, ?)",
                (old, hashlib.sha256(junk).hexdigest()),
            )
            conn.commit()
        await client.ok("n", "project.new", {})
        offline(_no_request())
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        # the body is cached as a GeoJSON file, so its reader is named by that type
        assert summary["unavailable_reason"] == "embedded body 1 (geojson) could not be read"
        assert "not a GML" not in summary["unavailable_reason"]


async def test_a_file_whose_body_digest_differs_from_the_origin_is_refused(
    server_url,
    buildings,
    tmp_path,
):
    target = tmp_path / "row-digest.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        with closing(sqlite3.connect(target)) as conn:
            conn.execute("UPDATE source_file SET sha256 = ? WHERE ordinal = 0", ("0" * 64,))
            conn.commit()
        await client.ok("n", "project.new", {})
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
        assert reply.type == "err"


# --- a damaged body is kept as it was read, and a re-import keeps its bodies -------------------------------


async def test_a_damaged_body_is_saved_as_it_was_read_and_stays_unavailable(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "damaged.coypub"
    second = tmp_path / "damaged-again.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(first)})
        with closing(sqlite3.connect(first)) as conn:  # the bytes are in `file_body` (T-166 B2)
            key, data = conn.execute(
                "SELECT f.sha256, f.data FROM file_body f JOIN source_file s ON f.sha256 = s.body "
                "ORDER BY s.rowid LIMIT 1"
            ).fetchone()
            flipped = bytearray(data)
            flipped[0] ^= 0x01
            conn.execute("UPDATE file_body SET data = ? WHERE sha256 = ?", (bytes(flipped), key))
            conn.commit()
        await client.ok("o", "project.open", {"path": str(first)})
        saved = await client.ok("s2", "project.save", {"path": str(second)})
        assert any(KEPT_NOTICE in w and imported["name"] in w for w in saved["warnings"])
        with closing(sqlite3.connect(second)) as conn:
            kept, key, recorded = conn.execute(
                "SELECT f.data, s.body, s.sha256 FROM file_body f JOIN source_file s ON f.sha256 = s.body "
                "ORDER BY s.rowid LIMIT 1"
            ).fetchone()
        # kept under the digest of its own bytes, beside the digest it was recorded with (T-166 B2)
        assert key == hashlib.sha256(bytes(flipped)).hexdigest() and recorded != key
        assert bytes(kept) == bytes(flipped)  # byte for byte as it was read
        await client.ok("n", "project.new", {})
        await client.ok("o2", "project.open", {"path": str(second)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False
        assert summary["unavailable_reason"].startswith("embedded body 1 (")


async def test_a_reimport_with_unchanged_digests_keeps_its_bodies_when_the_cache_is_lost(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "reimport-first.coypub"
    second = tmp_path / "reimport-second.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(first)})
        await client.ok("n", "project.new", {})
        await client.ok("o", "project.open", {"path": str(first)})
        again = {**BUILDINGS_PARAMS, "reimport_of": imported["source_id"]}
        await client.ok("r", "import.run", again)
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-buildings"))
        await client.ok("s2", "project.save", {"path": str(second)})
        await client.ok("n2", "project.new", {})
        offline(_no_request())
        reopened = await client.ok("o2", "project.open", {"path": str(second)})
        assert reopened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]


async def test_an_import_that_reads_cached_responses_keeps_their_fetch_time_not_the_derived_files(
    server_url,
    buildings,
    offline,  # noqa: F811 (fixtures)
):
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        aged = _age_cache("cuzk-buildings", 5)  # five days old: still fresh under the 30-day page limit
        second = await client.ok("i2", "import.run", BUILDINGS_PARAMS)  # reads the cached pages, no refresh
        listed = (await client.ok("l", "source.list"))["sources"]
        (newest,) = [summary for summary in listed if summary["id"] == second["source_id"]]
        assert newest["fetched_at"] == aged


def test_a_cached_wfs_page_reused_is_noted_as_a_response_with_its_own_fetch_time(tmp_path):
    cache = provider_cache.ProviderCache(tmp_path)
    url = "https://example.invalid/wfs?page=1"
    name = wfs.page_name("cuzk-buildings", url)
    cache.path(name).parent.mkdir(parents=True, exist_ok=True)
    cache.path(name).write_bytes(b'{"type": "FeatureCollection", "features": []}')
    cache.record(name, url=url)
    aged = (datetime.now(UTC) - timedelta(days=5)).isoformat(timespec="seconds")
    entries = cache._load()
    entries[name] = replace(entries[name], fetched_at=aged)
    cache._save(entries)
    with fetch.responses_read() as responses:
        wfs.fetch_page(
            None,
            cache,
            "cuzk-buildings",
            url,
            check=str,
            budget=fetch.FetchBudget(),
            server="test",
            sleep=lambda seconds: None,
        )
    assert responses == [name]
    assert runner._newest_fetch(cache, responses) == aged


async def test_a_save_larger_than_the_cap_is_refused_and_writes_nothing(
    server_url,
    buildings,
    tmp_path,
    monkeypatch,
):
    target = tmp_path / "capped.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        monkeypatch.setattr(project_store, "MAX_SOURCE_BYTES", 1)
        reply, _ = await client.call("s", "project.save", {"path": str(target)})
        assert reply.type == "err" and reply.error.message.startswith("could not save: ")
        assert not target.exists()


# --- the tile blobs of a snapshot, with no network ----------------------------------------------------------


async def test_the_tile_blobs_of_a_snapshot_are_byte_equal_after_save_and_reopen_with_sockets_blocked(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    no_sockets,
):
    target = tmp_path / "tiles.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        listed = await client.ok("t0", "context.tiles", {"kind": "buildings"})
        tiles = [(t["kind"], t["tx"], t["ty"]) for t in listed["tiles"]]
        assert tiles
        first = {}
        for number, (kind, tx, ty) in enumerate(tiles):
            reply, tail = await client.call(f"c{number}", "context.tile", {"kind": kind, "tx": tx, "ty": ty})
            assert reply.type == "res"
            first[(kind, tx, ty)] = (reply.result, tail)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_no_request())
        await client.ok("o", "project.open", {"path": str(target)})
        for number, (kind, tx, ty) in enumerate(tiles):
            reply, tail = await client.call(f"d{number}", "context.tile", {"kind": kind, "tx": tx, "ty": ty})
            assert reply.type == "res"
            assert reply.result == first[(kind, tx, ty)][0]
            assert _blob_bytes(tail) == _blob_bytes(first[(kind, tx, ty)][1])


# --- the Overpass and ZABAGED opens ------------------------------------------------------------------------


async def test_a_zabaged_snapshot_opens_with_no_request_and_keeps_its_objects_and_fetch_time(
    server_url,
    zabaged,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "zabaged.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", ZABAGED_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        listed = (await client.ok("l0", "source.list"))["sources"]
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        sent = len(zabaged.requests)
        offline(_no_request())
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
        assert summary["fetched_at"] == listed[0]["fetched_at"] and summary["fetched_at"] is not None
        assert len(zabaged.requests) == sent


async def test_an_overpass_snapshot_opens_with_no_request_and_keeps_its_objects_and_fetch_time(
    server_url,
    overpass,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "overpass-open.coypub"
    base, _script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    params = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": f"{base}/api/interpreter"},
        "kind": "buildings",
        "settings": {"horizontal_crs": "EPSG:5514"},
    }
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", params)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        (listed,) = (await client.ok("l0", "source.list"))["sources"]
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_no_request())
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["fetched_at"] == listed["fetched_at"] and summary["fetched_at"] is not None


# --- the Copernicus cache check -----------------------------------------------------------------------------

COP_BOUNDS = (14.2, 50.2, 15.4, 50.6)  # two 1-degree tiles, (50, 14) and (50, 15)


def _copernicus(monkeypatch):
    provider = copernicus.CopernicusGlo30Provider()
    tiles = copernicus._tiles_for(COP_BOUNDS)
    monkeypatch.setattr(
        copernicus.CopernicusGlo30Provider, "_plan", lambda self, query: (None, COP_BOUNDS, tiles)
    )
    return provider, tiles


def _seed_window(cache: provider_cache.ProviderCache, tile: tuple[int, int], data: bytes) -> str:
    """Writes one tile's window into the cache, indexed, and returns its SHA-256."""
    key = copernicus._window_key(
        copernicus.tile_name(*tile), copernicus._wanted(COP_BOUNDS, tile[0], tile[1])
    )
    path = cache.path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    cache.record(key, url="https://example.invalid/window")
    return hashlib.sha256(data).hexdigest()


def test_copernicus_cached_returns_the_windows_whose_recorded_digests_match(tmp_path, monkeypatch):
    provider, (first, second) = _copernicus(monkeypatch)
    cache = provider_cache.ProviderCache(tmp_path)
    recorded = [_seed_window(cache, first, b"A" * 8), _seed_window(cache, second, b"B" * 8)]
    paths = provider.cached({}, tmp_path, recorded)
    assert paths == [
        cache.path(copernicus._window_key(copernicus.tile_name(*t), copernicus._wanted(COP_BOUNDS, *t)))
        for t in (first, second)
    ]


def test_copernicus_cached_counts_the_recorded_windows_a_missing_one_leaves_out(tmp_path, monkeypatch):
    provider, (first, second) = _copernicus(monkeypatch)
    cache = provider_cache.ProviderCache(tmp_path)
    recorded = [_seed_window(cache, first, b"A" * 8), _seed_window(cache, second, b"B" * 8)]
    cache.path(
        copernicus._window_key(copernicus.tile_name(*first), copernicus._wanted(COP_BOUNDS, *first))
    ).unlink()
    with pytest.raises(copernicus.CacheMiss) as caught:
        provider.cached({}, tmp_path, recorded)
    assert str(caught.value) == "the cache lacks 1 of the 2 windows the import read"  # no tile is named


def test_copernicus_cached_counts_a_window_whose_bytes_changed_and_reads_nothing_else(tmp_path, monkeypatch):
    provider, (first, second) = _copernicus(monkeypatch)
    cache = provider_cache.ProviderCache(tmp_path)
    recorded = [_seed_window(cache, first, b"A" * 8), _seed_window(cache, second, b"B" * 8)]
    changed = cache.path(
        copernicus._window_key(copernicus.tile_name(*first), copernicus._wanted(COP_BOUNDS, *first))
    )
    changed.write_bytes(b"C" * 8)
    with pytest.raises(copernicus.CacheMiss) as caught:
        provider.cached({}, tmp_path, recorded)
    assert str(caught.value) == "the cache lacks 1 of the 2 windows the import read"


def test_copernicus_cached_refuses_a_recorded_digest_the_index_does_not_hold(tmp_path, monkeypatch):
    provider, (first, second) = _copernicus(monkeypatch)
    cache = provider_cache.ProviderCache(tmp_path)
    recorded = [_seed_window(cache, first, b"A" * 8), "0" * 64]
    _seed_window(cache, second, b"B" * 8)
    with pytest.raises(copernicus.CacheMiss) as caught:
        provider.cached({}, tmp_path, recorded)
    assert str(caught.value) == "the cache lacks 1 of the 2 windows the import read"


# --- the rules themselves ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        ("2026-12-09T10:00:00+00:00", True),
        ("2026-99-99T99:99:99+00:00", False),
        ("0000-00-00T00:00:00+00:00", False),
        ("2026-12-09T10:00:00+01:00", False),
        ("2026-12-09T10:00:00", False),
        ("2026-12-09T10:00:00+00:00\n", False),
        ("٢٠٢٦-١٢-٠٩T10:00:00+00:00", False),
        ("9999-12-31T23:59:59+00:00", False),
        (None, False),
        (1786000000, False),
    ],
)
def test_a_fetch_time_is_ascii_utc_and_at_most_a_day_ahead(value, accepted):
    assert coypub._fetched_at_ok(value) is accepted


def test_a_fetch_time_up_to_a_day_ahead_is_accepted_and_two_days_ahead_is_not():
    now = datetime.now(UTC)
    assert coypub._fetched_at_ok((now + timedelta(hours=12)).isoformat(timespec="seconds"))
    assert not coypub._fetched_at_ok((now + timedelta(days=2)).isoformat(timespec="seconds"))


def _dicts(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _dicts(value)


def _origin_of_file(path: Path) -> dict:
    with closing(sqlite3.connect(path)) as conn:
        (raw,) = conn.execute("SELECT data FROM source_dataset").fetchone()
    (origin,) = [node for node in _dicts(json.loads(raw)) if "provider_id" in node]
    return origin


def _origin_digests(path: Path) -> list[str]:
    origin = _origin_of_file(path)
    (digests,) = [value for value in origin.values() if isinstance(value, list)]
    return list(digests)


def _set_origin_digests(path: Path, digests: list[str]) -> None:
    """Rewrites the digest list of the one source's origin, as a crafted file would (fix round 3)."""
    with closing(sqlite3.connect(path)) as conn:
        (raw,) = conn.execute("SELECT data FROM source_dataset").fetchone()
        data = json.loads(raw)
        (origin,) = [node for node in _dicts(data) if "provider_id" in node]
        key = next(k for k, v in origin.items() if isinstance(v, list))
        origin[key] = digests
        conn.execute("UPDATE source_dataset SET data = ?", (json.dumps(data),))
        conn.commit()


async def test_a_legacy_origin_listing_more_than_the_cap_of_digests_is_refused(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "digest-cap.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    _set_origin_digests(target, _origin_digests(target) * 1001)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert reply.type == "err"
    assert (
        "is damaged in table 'source_dataset': a source lists more than 1000 digests" in reply.error.message
    )


async def test_a_legacy_origin_repeating_one_digest_is_verified_once_and_not_copied_by_the_open(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    monkeypatch,
):
    """Before T-166 B2 the open copied the one body into the project's store (once); now the reader reads the
    verified cache copy in place and a body is copied only when the working copy keeps it (`write_body`, once
    per key). This source opens unavailable, so nothing is copied."""
    target = tmp_path / "digest-repeat.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    (digest, *_rest) = _origin_digests(target)
    _set_origin_digests(target, [digest] * 1000)
    verified: list[str] = []
    copied: list[str] = []
    real_verify = provider_cache.ProviderCache.verify
    real_chunks = project_store.file_chunks

    def counting_verify(self, name):
        verified.append(name)
        return real_verify(self, name)

    def counting_chunks(path):
        copied.append(Path(path).name)
        return real_chunks(path)

    monkeypatch.setattr(provider_cache.ProviderCache, "verify", counting_verify)
    monkeypatch.setattr(project_store, "file_chunks", counting_chunks)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert len(verified) == 1
    assert copied == []
    # the bodies are one object set, so the repeated body repeats an object key: the reader names that body
    assert summary["available"] is False
    assert summary["unavailable_reason"].startswith("embedded body 2 (")


async def test_a_legacy_origin_whose_cached_bodies_are_over_the_source_cap_copies_nothing(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    monkeypatch,
):
    target = tmp_path / "oversize-cache.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    copied: list[str] = []
    real_chunks = project_store.file_chunks

    def counting_chunks(path):
        copied.append(Path(path).name)
        return real_chunks(path)

    monkeypatch.setattr(project_store, "file_chunks", counting_chunks)
    monkeypatch.setattr(project_store, "MAX_SOURCE_BYTES", 1)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert summary["available"] is False
    assert summary["unavailable_reason"] == handlers.CACHED_TOO_LARGE_REASON
    assert copied == []


async def test_a_legacy_origin_with_a_tampered_cache_copy_is_unavailable_with_no_request_and_not_dirty(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "tampered.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    cache = _cache("cuzk-buildings")
    (entry, *_rest) = cache.by_sha256(_origin_digests(target))
    path = cache.path(entry.file)
    data = path.read_bytes()
    path.write_bytes(bytes([data[0] ^ 0x01]) + data[1:])  # the same size, and the same index entry
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert summary["available"] is False
    assert summary["unavailable_reason"] == handlers.LEGACY_REASON
    assert opened["dirty"] is False


async def test_an_adopted_legacy_source_keeps_the_fetch_time_of_its_cache_copies_through_a_save(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "adopted-first.coypub"
    second = tmp_path / "adopted-second.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(first)})
    _strip_bodies(first)
    aged = _age_cache("cuzk-buildings", 5)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(first)})
        (opened,) = (await client.ok("l", "source.list"))["sources"]
        assert opened["fetched_at"] == aged
        saved = await client.ok("s2", "project.save", {"path": str(second)})
        assert not any("kept from the next save" in w for w in saved["warnings"])
        await client.ok("n", "project.new", {})
        await client.ok("o2", "project.open", {"path": str(second)})
        (again,) = (await client.ok("l2", "source.list"))["sources"]
        assert again["fetched_at"] == aged and again["available"] is True


async def test_an_overpass_import_served_from_cached_answers_keeps_their_fetch_time(
    server_url,
    overpass,
    offline,  # noqa: F811 (fixtures)
):
    base, _script, _sleeps = overpass
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    params = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": f"{base}/api/interpreter"},
        "kind": "buildings",
        "settings": {"horizontal_crs": "EPSG:5514"},
    }
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", params)
        aged = _age_cache("osm-overpass", 3)  # the answers are three days old: still fresh
        second = await client.ok("i2", "import.run", params)
        listed = (await client.ok("l", "source.list"))["sources"]
        (newest,) = [summary for summary in listed if summary["id"] == second["source_id"]]
        assert newest["fetched_at"] == aged


async def test_a_body_named_out_of_its_place_in_the_read_order_is_refused(
    server_url,
    buildings,
    tmp_path,
):
    target = tmp_path / "out-of-order.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    assert _rows_of(
        target,
        "UPDATE source_file SET name = 'body2' || substr(name, 6) WHERE name LIKE 'body1%'",
    )
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert reply.type == "err"
    assert "a body is not named for its place in the read order" in reply.error.message


async def test_an_unknown_provider_id_outside_the_provider_id_form_is_not_quoted(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "unknown-form.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    assert _rows_of(
        target,
        "UPDATE source_dataset SET data = replace(data, ?, ?)",
        ('"provider_id": "cuzk-buildings"', '"provider_id": "Future_Provider"'),
    )
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert summary["unavailable_reason"] == "made by a newer version: an unknown provider"


def test_the_newest_fetch_time_of_the_named_entries_is_the_one_taken(tmp_path):
    cache = provider_cache.ProviderCache(tmp_path)
    for name in ("pages/old.gml", "pages/new.gml"):
        cache.path(name).parent.mkdir(parents=True, exist_ok=True)
        cache.path(name).write_bytes(name.encode())
        cache.record(name, url="https://example.invalid/page")
    entries = cache._load()
    entries["pages/old.gml"] = replace(entries["pages/old.gml"], fetched_at="2026-11-01T00:00:00+00:00")
    entries["pages/new.gml"] = replace(entries["pages/new.gml"], fetched_at="2026-12-01T00:00:00+00:00")
    cache._save(entries)
    assert runner._newest_fetch(cache, ["pages/old.gml", "pages/new.gml"]) == "2026-12-01T00:00:00+00:00"
    assert runner._newest_fetch(cache, ["pages/old.gml"]) == "2026-11-01T00:00:00+00:00"
    assert runner._newest_fetch(cache, ["missing.gml"]) is None


def test_a_duplicate_key_is_the_failure_of_the_body_that_repeats_it():
    keys: set[str] = set()
    labels = ("embedded body 1 (gml)", "embedded body 2 (gml)")

    class Item:
        def __init__(self, key: str) -> None:
            self.key = key

    runner._unique_keys(labels, 0, [Item("a")], keys)
    with pytest.raises(runner.SnapshotBodyUnreadable) as caught:
        runner._unique_keys(labels, 1, [Item("b"), Item("a")], keys)
    assert str(caught.value) == "embedded body 2 (gml) could not be read"


def test_an_unknown_provider_is_not_a_snapshot():
    assert handlers._is_snapshot("no-such-provider") is False


def test_an_open_from_the_cache_warning_is_not_kept_from_a_file():
    name = "ČÚZK buildings"  # quoted() gives the bare name; the messages add the quotes
    warning = f"'{name}' opened from the cache; the service could not be reached."
    assert handlers._regenerated(warning, name)
    assert handlers._regenerated(f"'{name}' was saved before its data was kept in the project; it", name)


# --- fix round 4: the repeats, the listed sum, the fetch times, the saved warnings --------------------------


def _set_origin_field(path: Path, key: str, value: object) -> None:
    """Rewrites one field of the one source's origin, as a crafted file would (fix round 4)."""
    with closing(sqlite3.connect(path)) as conn:
        (raw,) = conn.execute("SELECT data FROM source_dataset").fetchone()
        data = json.loads(raw)
        (origin,) = [node for node in _dicts(data) if "provider_id" in node]
        origin[key] = value
        conn.execute("UPDATE source_dataset SET data = ?", (json.dumps(data),))
        conn.commit()


def _saved_row(path: Path) -> dict:
    with closing(sqlite3.connect(path)) as conn:
        (raw,) = conn.execute("SELECT data FROM source_dataset").fetchone()
    return json.loads(raw)


def _set_cache_times(provider_id: str, when: str) -> None:
    """Sets the fetch time of every index entry of the provider's cache, as a stored index may hold it."""
    cache = _cache(provider_id)
    entries = cache._load()
    for name, entry in entries.items():
        entries[name] = replace(entry, fetched_at=when)
    cache._save(entries)


def _bad_time(kind: str) -> str:
    """A fetch time the project reader refuses: naive (no zone), more than a day ahead, or not a time."""
    if kind == "naive":
        return (datetime.now(UTC) - timedelta(hours=1)).replace(tzinfo=None).isoformat(timespec="seconds")
    if kind == "ahead":
        return (datetime.now(UTC) + timedelta(days=14)).isoformat(timespec="seconds")
    return "last tuesday, roughly"


def _spy_on_inspect_and_parse(monkeypatch) -> tuple[list[Path], list[Path]]:
    """Counts the inspect and the parse of each body the snapshot read makes (fix round 4)."""
    inspected: list[Path] = []
    parsed: list[Path] = []
    real_inspect = runner._inspect
    real_read = geojson.GeoJsonReader.read

    def counting_inspect(reader, path):
        inspected.append(Path(path))
        return real_inspect(reader, path)

    def counting_read(self, path, *args, **kwargs):
        parsed.append(Path(path))
        return real_read(self, path, *args, **kwargs)

    monkeypatch.setattr(runner, "_inspect", counting_inspect)
    monkeypatch.setattr(geojson.GeoJsonReader, "read", counting_read)
    return inspected, parsed


async def test_a_repeated_body_with_objects_is_inspected_and_parsed_once_and_refused_at_once(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    monkeypatch,
):
    target = tmp_path / "repeat-spy.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    (digest, *_rest) = _origin_digests(target)
    _set_origin_digests(target, [digest] * 20)
    inspected, parsed = _spy_on_inspect_and_parse(monkeypatch)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert len(inspected) == 1
    assert len(parsed) == 1
    assert summary["available"] is False
    assert summary["unavailable_reason"].startswith("embedded body 2 (")


async def test_a_repeated_empty_body_is_accepted_and_each_row_keeps_its_own_name_in_order(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "empty-repeat.coypub"
    again = tmp_path / "empty-repeat-again.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    empty = b'{"type": "FeatureCollection", "features": []}'
    cache = _cache("cuzk-buildings")
    cache.path("empty-page.geojson").parent.mkdir(parents=True, exist_ok=True)
    cache.path("empty-page.geojson").write_bytes(empty)
    cache.record("empty-page.geojson", url="https://example.invalid/empty-page")
    digest = hashlib.sha256(empty).hexdigest()
    _set_origin_digests(target, [digest, digest])
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
        await client.ok("s2", "project.save", {"path": str(again)})
    with closing(sqlite3.connect(again)) as conn:
        names = [row[0] for row in conn.execute("SELECT name FROM source_file ORDER BY ordinal").fetchall()]
    assert names == [coypub.body_name(0, ".geojson"), coypub.body_name(1, ".geojson")]


async def test_a_repeated_body_is_refused_when_its_listed_total_is_over_the_cap_though_its_distinct_size_fits(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    monkeypatch,
):
    target = tmp_path / "listed-sum.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    (digest, *_rest) = _origin_digests(target)
    size = (
        provider_cache.ProviderCache(provider_cache.provider_cache_dir("cuzk-buildings"))
        .by_sha256([digest])[0]
        .size
    )
    _set_origin_digests(target, [digest] * 3)
    copied: list[str] = []
    real_chunks = project_store.file_chunks

    def counting_chunks(path):
        copied.append(Path(path).name)
        return real_chunks(path)

    monkeypatch.setattr(project_store, "file_chunks", counting_chunks)
    monkeypatch.setattr(
        project_store, "MAX_SOURCE_BYTES", 2 * size
    )  # the distinct body fits, three rows do not
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert summary["unavailable_reason"] == handlers.CACHED_TOO_LARGE_REASON
    assert copied == []


async def test_the_newest_valid_fetch_time_of_the_adopted_bodies_is_the_one_kept(tmp_path, monkeypatch):
    """Of several cached bodies the newest fetch time is kept; a time the reader refuses is never chosen."""
    older, newer = "2026-12-01T08:00:00+00:00", "2026-12-08T09:00:00+00:00"
    digests = ["a" * 64, "b" * 64, "c" * 64]
    times = [older, newer, "last tuesday, roughly"]
    listed = {
        digest: provider_cache.CacheEntry(
            file=f"body-{index}.geojson",
            size=4,
            sha256=digest,
            url="https://example.invalid/body",
            etag=None,
            last_modified=None,
            fetched_at=time,
            last_used=0.0,
        )
        for index, (digest, time) in enumerate(zip(digests, times, strict=True))
    }
    monkeypatch.setattr(
        provider_cache.ProviderCache, "by_sha256", lambda self, wanted: [listed[d] for d in wanted]
    )
    monkeypatch.setattr(provider_cache.ProviderCache, "verify", lambda self, name: True)
    monkeypatch.setattr(provider_cache.ProviderCache, "path", lambda self, name: tmp_path / name)
    origin = ProviderOrigin(provider_id="cuzk-buildings", query={}, sha256=tuple(digests))
    _files, newest = handlers._cached_bodies(origin, None, {})
    assert newest == newer


@pytest.mark.parametrize("provider_id", ["abc'x", "abc\n", "a" * 65])
async def test_an_unknown_provider_id_outside_the_provider_id_form_is_not_shown(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    provider_id,
):
    target = tmp_path / "odd-id.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _set_origin_field(target, "provider_id", provider_id)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert summary["available"] is False
    assert summary["unavailable_reason"] == handlers.UNKNOWN_PROVIDER_ANY_REASON


async def test_an_unknown_provider_id_of_sixty_four_characters_is_shown(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "long-id.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _set_origin_field(target, "provider_id", "a" * 64)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    assert summary["unavailable_reason"] == UNKNOWN_REASON.format(provider="a" * 64)


@pytest.mark.parametrize("kind", ["naive", "ahead", "garbage"])
async def test_a_fresh_import_saves_no_fetch_time_the_reader_refuses(
    server_url,
    buildings,
    tmp_path,
    kind,
):
    """A naive time is read as UTC, so the cache reuses the page and its time reaches the writer: it is saved
    as null. A time a day ahead or unreadable makes the page stale, so it is fetched again, and the import
    keeps the new, accepted time (fix round 4)."""
    first = tmp_path / "bad-time.coypub"
    second = tmp_path / "bad-time-again.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        _set_cache_times("cuzk-buildings", _bad_time(kind))
        await client.new_project()
        await client.ok("i2", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(first)})
        await client.ok("n", "project.new", {})
        await client.ok("o", "project.open", {"path": str(first)})
        await client.ok("s2", "project.save", {"path": str(second)})
    saved = _saved_row(first)["fetched_at"]
    if kind == "naive":
        assert saved is None
    else:
        assert provider_cache.fetched_at_ok(saved)
    assert _saved_row(second)["fetched_at"] == saved


@pytest.mark.parametrize("kind", ["naive", "ahead", "garbage"])
async def test_a_legacy_adoption_keeps_no_fetch_time_the_reader_refuses_and_saves_it_as_null(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
    kind,
):
    target = tmp_path / "legacy-bad-time.coypub"
    resaved = tmp_path / "legacy-bad-time-again.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    _set_cache_times("cuzk-buildings", _bad_time(kind))
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        await client.ok("s2", "project.save", {"path": str(resaved)})
    assert _saved_row(resaved)["fetched_at"] is None


@pytest.mark.parametrize("kind", ["naive", "ahead", "garbage"])
async def test_the_writer_saves_null_for_a_fetch_time_the_reader_would_refuse_and_still_saves(
    server_url,
    buildings,
    tmp_path,
    monkeypatch,
    kind,
):
    """A document holding a time the reader refuses is saved with that time as null, and the save succeeds:
    a fetch time is advisory, so it never fails a save (T-156 A2 round 5). The file opens with no warning.
    T-166 B2 writes the row when the import is recorded, so the time is refused there, not at the save."""
    target = tmp_path / "writer-nulls.coypub"
    again = tmp_path / "writer-nulls-again.coypub"
    _place_four(buildings)
    real_document_of = handlers._document_of
    refused = _bad_time(kind)

    def refused_time_document(project, name):
        document = real_document_of(project, name)
        sources = {sid: replace(stored, fetched_at=refused) for sid, stored in document.sources.items()}
        return replace(document, sources=sources)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        monkeypatch.setattr(handlers, "_document_of", refused_time_document)
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        monkeypatch.setattr(handlers, "_document_of", real_document_of)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        opened = await client.ok("o", "project.open", {"path": str(target)})
        await client.ok("s2", "project.save", {"path": str(again)})
    assert _saved_row(target)["fetched_at"] is None
    assert _saved_row(again)["fetched_at"] is None
    assert not [w for w in opened["warnings"] if "fetch time" in w]


async def test_a_legacy_open_notice_is_not_kept_in_the_source_once_saved(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "notice.coypub"
    resaved = tmp_path / "notice-again.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert any(LEGACY_NOTICE in w for w in opened["warnings"])
        (listed,) = (await client.ok("l", "source.list"))["sources"]
        before = await client.ok("g0", "source.get", {"source_id": listed["id"]})
        assert any(LEGACY_NOTICE in w for w in before["warnings"])
        saved = await client.ok("s2", "project.save", {"path": str(resaved)})
        after = await client.ok("g1", "source.get", {"source_id": listed["id"]})
    assert not any(LEGACY_NOTICE in w for w in saved["warnings"])
    assert not any(LEGACY_NOTICE in w for w in after["warnings"])  # the source's own, once saved
    assert not any(LEGACY_NOTICE in w for w in _saved_row(resaved)["warnings"])


def test_a_repeated_body_is_listed_under_its_own_row_name_by_position(tmp_path, monkeypatch):
    """Every listed body takes the row name of its position, though its copy is the first body's."""
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")
    digest = "d" * 64
    entry = provider_cache.CacheEntry(
        file="empty.geojson",
        size=2,
        sha256=digest,
        url="https://example.invalid/empty",
        etag=None,
        last_modified=None,
        fetched_at="2026-12-08T09:00:00+00:00",
        last_used=0.0,
    )
    monkeypatch.setattr(
        provider_cache.ProviderCache, "by_sha256", lambda self, wanted: [entry for _ in wanted]
    )
    monkeypatch.setattr(provider_cache.ProviderCache, "verify", lambda self, name: True)
    monkeypatch.setattr(provider_cache.ProviderCache, "path", lambda self, name: tmp_path / name)
    origin = ProviderOrigin(provider_id="cuzk-buildings", query={}, sha256=(digest, digest))
    files, _newest = handlers._cached_bodies(origin, None, {})
    assert [f.name for f in files] == [coypub.body_name(0, ".geojson"), coypub.body_name(1, ".geojson")]


def test_a_naive_fetch_time_is_not_the_fetch_time_an_import_keeps(tmp_path, monkeypatch):
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: tmp_path / "provider-cache")
    cache = _cache("cuzk-buildings")
    path = cache.path("naive-page.geojson")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'{"type": "FeatureCollection", "features": []}')
    cache.record("naive-page.geojson", url="https://example.invalid/naive-page")
    _set_cache_times("cuzk-buildings", _bad_time("naive"))
    assert runner._newest_fetch(cache, ["naive-page.geojson"]) is None


def test_copernicus_cached_says_the_windows_are_out_of_order_when_the_recorded_order_differs(
    tmp_path, monkeypatch
):
    provider, (first, second) = _copernicus(monkeypatch)
    cache = provider_cache.ProviderCache(tmp_path)
    first_digest = _seed_window(cache, first, b"A" * 8)
    second_digest = _seed_window(cache, second, b"B" * 8)
    with pytest.raises(copernicus.CacheMiss) as caught:
        provider.cached({}, tmp_path, [second_digest, first_digest])
    assert (
        str(caught.value) == "the cache holds the windows the import read, but not in the order it read them"
    )


def test_copernicus_cached_counts_each_occurrence_of_a_repeated_digest(tmp_path, monkeypatch):
    provider, (first, _second) = _copernicus(monkeypatch)
    cache = provider_cache.ProviderCache(tmp_path)
    digest = _seed_window(cache, first, b"A" * 8)  # one copy of the window is cached, two were read
    with pytest.raises(copernicus.CacheMiss) as caught:
        provider.cached({}, tmp_path, [digest, digest])
    assert str(caught.value) == "the cache lacks 1 of the 2 windows the import read"
