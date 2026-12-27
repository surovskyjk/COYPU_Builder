"""T-156 A2: provider snapshots (Part A, criteria 3 and 4), the offline open of a non-snapshot provider (F58),
and the Overpass endpoint on re-import (decision 5). The services are the loopback fakes of the provider
tests, the data is synthetic, and no request leaves the machine."""

# The pytest fixtures imported from the provider test modules are passed by name: F811 is expected here.
# ruff: noqa: F811
from __future__ import annotations

import hashlib
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
import requests
from websockets.asyncio.client import connect

from coypu_document import cache as provider_cache
from coypu_document.store import MARKER
from coypu_io_gis import cuzk_atom
from coypu_io_gis.providers import clip_to_query, is_snapshot, osm_overpass
from coypu_io_gis.sources.registry import SourceProvider
from coypu_model.sources import ProviderOrigin
from coypu_server import handlers
from fixtures.synthetic.project_wire import Client
from test_project_sources import (  # noqa: F401 (fixtures: the local services and the loopback server)
    PROVIDER_PARAMS,
    atom,
    cuzk,
    isolated_providers,
    server,
    server_url,
)
from test_provider_buildings import CLIP as BUILDINGS_CLIP
from test_provider_buildings import _place_four, buildings, gml_server  # noqa: F401 (the loopback WFS)
from test_provider_overpass import _cell_box, _inset_clip, _kralupy_cell, overpass  # noqa: F401

BUILDINGS_PARAMS = {
    "provider": "cuzk-buildings",
    "query": BUILDINGS_CLIP,
    "kind": "buildings",
    "settings": {"horizontal_crs": "EPSG:5514"},
}
ENDPOINT_KEY = f"{MARKER}-endpoint-key"


@pytest.fixture
def offline(monkeypatch):
    """Returns a function that makes every request through a requests session raise `error`. The test calls it
    after its import is saved, so only the open is tested: an open that sends a request then fails."""

    def go(error: BaseException) -> None:
        def refuse(self, request, **kwargs):
            raise error

        monkeypatch.setattr(requests.sessions.Session, "send", refuse)

    return go


def _no_request() -> AssertionError:
    return AssertionError("a request was sent: an open of a snapshot must send none")


def _unreachable() -> requests.ConnectionError:
    return requests.ConnectionError("connection refused")


def _cache(provider_id: str) -> provider_cache.ProviderCache:
    return provider_cache.ProviderCache(provider_cache.provider_cache_dir(provider_id))


# --- the seam and the cache ----------------------------------------------------------------------------


def test_the_snapshot_flag_is_on_the_three_providers_that_embed_their_bodies_and_off_the_others():
    from coypu_io_gis.providers import copernicus, cuzk_buildings, cuzk_terrain, cuzk_zabaged

    assert is_snapshot(cuzk_buildings.CuzkBuildingsProvider)
    assert is_snapshot(osm_overpass.OsmOverpassProvider)
    assert is_snapshot(cuzk_zabaged.CuzkZabagedProvider)
    assert not is_snapshot(cuzk_terrain.CuzkTerrainProvider)
    assert not is_snapshot(copernicus.CopernicusGlo30Provider)


def test_a_provider_without_the_flag_is_not_a_snapshot():
    class Bare:
        provider_id = "bare"

    assert not is_snapshot(Bare())
    assert "snapshot" in SourceProvider.__annotations__


def test_by_sha256_gives_the_entry_of_each_digest_in_order_or_none(tmp_path):
    import hashlib

    cache = provider_cache.ProviderCache(tmp_path / "cache")
    first = b"<a/>"
    second = b'{"type": "FeatureCollection"}'
    for name, data in (("features/one.gml", first), ("features/two.geojson", second)):
        target = cache.path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        cache.record(name, url="https://example.invalid/x")
    one = hashlib.sha256(first).hexdigest()
    two = hashlib.sha256(second).hexdigest()
    found = cache.by_sha256([two, one, two])
    assert found is not None and [entry.file for entry in found] == [
        "features/two.geojson",
        "features/one.gml",
        "features/two.geojson",
    ]
    assert cache.by_sha256([one, "0" * 64]) is None


# --- the save's choice of each body (fix round 1) ------------------------------------------------------


@pytest.fixture
def cache_root(tmp_path, monkeypatch):
    root = tmp_path / "providers"
    monkeypatch.setattr("coypu_document.locations.providers_cache_root", lambda: root)
    return root


def _origin_of(*bodies: bytes) -> ProviderOrigin:
    return ProviderOrigin("cuzk-buildings", "{}", tuple(hashlib.sha256(body).hexdigest() for body in bodies))


def _cache_copy(data: bytes, name: str = "features/one.gml") -> Path:
    cache = _cache("cuzk-buildings")
    path = cache.path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    cache.record(name, url="https://example.invalid/body")
    return path


_GOOD_BODY = b"<gml>good body</gml>"
_DAMAGED_BODY = b"X" + _GOOD_BODY[1:]  # the same length, one byte changed


# T-166 B2: a snapshot's bodies enter the working copy at its import (`handlers._with_snapshot_bodies`),
# from the cache the import has just filled, and a save copies the working copy; it no longer picks bodies
# itself. These tests hold the B1 guarantees of the save's picking (`coypub._snapshot_bodies`, removed) on
# the import's.


def test_a_cached_body_that_does_not_match_its_digest_is_not_kept(cache_root):
    path = _cache_copy(_GOOD_BODY)
    path.write_bytes(_DAMAGED_BODY)  # changed in the cache after it was recorded
    assert handlers._cached_bodies(_origin_of(_GOOD_BODY), None, {}) is None


def test_a_cached_body_that_matches_its_digest_is_kept_from_the_cache(cache_root):
    cached = _cache_copy(_GOOD_BODY)
    files, _fetched_at = handlers._cached_bodies(_origin_of(_GOOD_BODY), None, {})
    (body,) = files
    assert body.path == cached
    assert body.sha256 == hashlib.sha256(_GOOD_BODY).hexdigest()
    assert body.path.read_bytes() == _GOOD_BODY


def test_a_body_the_cache_does_not_hold_is_not_kept(cache_root):
    _cache_copy(_DAMAGED_BODY)
    assert handlers._cached_bodies(_origin_of(_GOOD_BODY), None, {}) is None


def test_a_snapshot_over_the_project_cap_is_refused_before_anything_is_kept(cache_root, monkeypatch):
    _cache_copy(_GOOD_BODY)
    monkeypatch.setattr("coypu_document.store.MAX_SOURCE_BYTES", 1)
    with pytest.raises(handlers._CachedTooLarge):
        handlers._cached_bodies(_origin_of(_GOOD_BODY), None, {})


# --- snapshot save and open ----------------------------------------------------------------------------


async def test_a_snapshot_opens_with_no_request_and_keeps_its_objects_and_fetch_time(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "snapshot.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        (listed,) = (await client.ok("l0", "source.list"))["sources"]
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_no_request())
        sent = len(buildings.requests)
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert len(buildings.requests) == sent
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
        assert summary["unavailable_reason"] is None
        fetched = summary["fetched_at"]
        assert fetched == listed["fetched_at"]  # the time the responses were fetched, kept through the save
        assert (
            fetched is not None
            and fetched.endswith("+00:00")
            and len(fetched) == len("2026-12-09T10:00:00+00:00")
        )


async def test_a_snapshot_opens_after_the_provider_cache_is_gone(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "embedded.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_no_request())
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-buildings"))
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]


def _saved_bodies(path: Path) -> list[tuple[str, str, bytes]]:
    """Each file row of the saved file: its recorded digest, its body key and the bytes kept under the key."""
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(
            "SELECT s.sha256, s.body, f.data FROM source_file s JOIN file_body f ON f.sha256 = s.body"
        ).fetchall()


@pytest.mark.parametrize("change", ["deleted", "changed"])
async def test_a_snapshot_saves_the_bodies_its_import_kept_whatever_the_cache_holds_later(
    server_url,
    buildings,
    tmp_path,  # noqa: F811 (fixtures)
    change,
):
    """T-166 B2 (amendment item 3): the import keeps the bodies in the working copy, so a save no longer
    reads the cache. Before B2 a save whose cached body was deleted or changed failed, naming the source
    (T-156 A2); now it writes the bodies the import read, each under its recorded digest."""
    target = tmp_path / f"{change}.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        for entry in _cache("cuzk-buildings").entries().values():
            path = _cache("cuzk-buildings").path(entry.file)
            if change == "deleted":
                path.unlink()
            else:
                path.write_bytes(b"<changed/>")
        await client.ok("s", "project.save", {"path": str(target)})
    bodies = _saved_bodies(target)
    assert bodies
    for recorded, key, data in bodies:
        assert key == recorded == hashlib.sha256(data).hexdigest()
        assert data != b"<changed/>"


async def test_a_snapshot_opened_with_its_cache_gone_saves_again_and_reopens_with_no_request(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    first = tmp_path / "first.coypub"
    second = tmp_path / "second.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(first)})
        await client.ok("n", "project.new", {})
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-buildings"))
        offline(_no_request())
        sent = len(buildings.requests)
        await client.ok("o", "project.open", {"path": str(first)})
        await client.ok("s2", "project.save", {"path": str(second)})
        await client.ok("n2", "project.new", {})
        reopened = await client.ok("o2", "project.open", {"path": str(second)})
        assert reopened["warnings"] == []
        assert len(buildings.requests) == sent
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
    assert second.exists()


async def test_a_reimport_of_a_snapshot_fetches_again_and_does_not_read_the_cache_alone(
    server_url,
    buildings,
    tmp_path,  # noqa: F811 (fixtures)
):
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        sent = len(buildings.requests)
        again = {**BUILDINGS_PARAMS, "reimport_of": imported["source_id"]}
        await client.ok("r", "import.run", again)
        assert len(buildings.requests) > sent


async def test_a_body_whose_bytes_do_not_match_its_digest_leaves_only_its_source_unavailable(
    server_url,
    buildings,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "damaged.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_no_request())
        with closing(sqlite3.connect(target)) as conn:  # schema 2 keeps the bytes in `file_body` (T-166 B2)
            key, data = conn.execute(
                "SELECT f.sha256, f.data FROM file_body f JOIN source_file s ON f.sha256 = s.body "
                "ORDER BY s.rowid LIMIT 1"
            ).fetchone()
            flipped = bytearray(data)
            flipped[0] ^= 0x01
            conn.execute("UPDATE file_body SET data = ? WHERE sha256 = ?", (bytes(flipped), key))
            conn.commit()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert len(opened["warnings"]) == 1
        assert opened["warnings"][0].startswith(f"'{imported['name']}' is not available: ")
        assert "embedded body 1 (" in opened["warnings"][0]
        assert "does not match its SHA-256" in opened["warnings"][0]
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False
        assert summary["unavailable_reason"].startswith("embedded body 1 (")


async def test_a_file_with_a_bad_fetch_time_opens_with_no_time_and_one_warning(
    server_url,
    buildings,
    tmp_path,
):
    """A fetch time is advisory: one the reader cannot keep is dropped with one warning naming the source, and
    the open goes on (T-156 A2 round 5)."""
    target = tmp_path / "time.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        with closing(sqlite3.connect(target)) as conn:
            text = conn.execute("SELECT data FROM source_dataset").fetchone()[0]
            conn.execute(
                "UPDATE source_dataset SET data = ?",
                (text.replace('"fetched_at": "', '"fetched_at": "not a time ', 1),),
            )
            conn.commit()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
    fetch_warnings = [w for w in opened["warnings"] if "fetch time" in w]
    assert len(fetch_warnings) == 1
    assert f"'{imported['name']}'" in fetch_warnings[0]
    assert summary["available"] is True
    assert summary["fetched_at"] is None


# --- the F58 fallback of a non-snapshot provider -------------------------------------------------------


async def test_a_dmr_source_opens_from_the_cache_when_the_service_cannot_be_reached(
    server_url,
    cuzk,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "offline.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        before = await client.ok("g0", "source.get", {"source_id": imported["source_id"]})
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_unreachable())
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert opened["warnings"] == []  # T-302: the very sheets the import read, so there is nothing to say
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
        after = await client.ok("g1", "source.get", {"source_id": imported["source_id"]})
        assert after["objects"] == before["objects"]


async def test_a_missing_sheet_in_the_cache_leaves_the_source_unavailable_and_names_the_sheet(
    server_url,
    cuzk,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "missing-sheet.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        offline(_unreachable())
        zips = sorted(
            name
            for name in _cache("cuzk-dmr5g").entries()
            if name.startswith("DMR5G/") and name.endswith(".zip")
        )
        assert zips
        code = Path(zips[0]).stem
        _cache("cuzk-dmr5g").path(zips[0]).unlink()
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert len(opened["warnings"]) == 1
        assert opened["warnings"][0].startswith(f"'{imported['name']}' is not available: ")
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False
        assert code in summary["unavailable_reason"]
        assert str(tmp_path) not in summary["unavailable_reason"]
        assert "provider-cache" not in summary["unavailable_reason"]


async def test_a_cached_sheet_whose_bytes_changed_is_not_read_on_the_fallback(
    server_url,
    cuzk,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    target = tmp_path / "changed-sheet.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        zips = sorted(
            name
            for name in _cache("cuzk-dmr5g").entries()
            if name.startswith("DMR5G/") and name.endswith(".zip")
        )
        code = Path(zips[0]).stem
        _cache("cuzk-dmr5g").path(zips[0]).write_bytes(b"not the sheet the import read")
        offline(_unreachable())
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert len(opened["warnings"]) == 1
        assert opened["warnings"][0].startswith(f"'{imported['name']}' is not available: ")
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False
        assert summary["unavailable_reason"] == f"sheet {code} is not in the cache"


async def test_a_cached_sheet_reindexed_with_other_bytes_is_refused_by_its_recorded_digest(
    server_url,
    cuzk,
    tmp_path,
    offline,  # noqa: F811 (fixtures)
):
    """The cache holds other bytes under the name, indexed as they are: the file checks out against its index,
    so only the digest the import recorded can refuse it."""
    target = tmp_path / "reindexed-sheet.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", PROVIDER_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        zips = sorted(
            name
            for name in _cache("cuzk-dmr5g").entries()
            if name.startswith("DMR5G/") and name.endswith(".zip")
        )
        code = Path(zips[0]).stem
        _cache("cuzk-dmr5g").path(zips[0]).write_bytes(b"other bytes, indexed as they are")
        _cache("cuzk-dmr5g").record(zips[0], url="https://example.invalid/sheet.zip")
        offline(_unreachable())
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert len(opened["warnings"]) == 1
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False
        assert summary["unavailable_reason"] == f"sheet {code} in the cache is not the one the import read"


async def test_a_client_error_from_the_service_is_not_a_cache_fallback(
    server_url,
    cuzk,
    tmp_path,
    monkeypatch,  # noqa: F811 (fixtures)
):
    target = tmp_path / "client-error.coypub"

    def refuse(*args, **kwargs):
        raise cuzk_atom.CuzkHTTPError(cuzk.base + "/DMR5G.xml", 404)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", PROVIDER_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("n", "project.new", {})
        # T-302: the service is asked only when the cache lacks a sheet; the 404 is then the reason
        sheet = next(name for name in sorted(_cache("cuzk-dmr5g").entries()) if name.endswith(".zip"))
        _cache("cuzk-dmr5g").path(sheet).unlink()
        monkeypatch.setattr(cuzk_atom, "load_sheet_index", refuse)
        opened = await client.ok("o", "project.open", {"path": str(target)})
        assert len(opened["warnings"]) == 1
        assert opened["warnings"][0].startswith(f"'{imported['name']}' is not available: ")
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is False
        assert "404" in summary["unavailable_reason"]


# --- the Overpass endpoint on re-import (decision 5) ---------------------------------------------------


async def test_an_overpass_reimport_keeps_its_endpoint_out_of_the_file_and_the_listings(
    server_url,
    overpass,
    tmp_path,  # noqa: F811 (fixtures)
):
    base, _script, _sleeps = overpass
    target = tmp_path / "overpass-reimport.coypub"  # the project's name is this stem, so no key word here
    clip = _inset_clip(_cell_box(*_kralupy_cell()))
    params = {
        "provider": "osm-overpass",
        "query": {"clip": clip_to_query(clip), "endpoint": f"{base}/api/interpreter?key={ENDPOINT_KEY}"},
        "kind": "buildings",
        "settings": {"horizontal_crs": "EPSG:5514"},
    }
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", params)
        again = {**params, "reimport_of": imported["source_id"]}
        reimported = await client.ok("r", "import.run", again)
        await client.ok("s", "project.save", {"path": str(target)})
        listed = await client.ok("l", "source.list")
        shown = repr(listed) + repr(reimported.get("warnings", [])) + repr(reimported.get("report", ""))
        assert "/api/interpreter" not in shown and ENDPOINT_KEY not in shown
        raw = target.read_bytes()
        assert b"/api/interpreter" not in raw and ENDPOINT_KEY.encode() not in raw
        assert b"endpoint" not in raw
