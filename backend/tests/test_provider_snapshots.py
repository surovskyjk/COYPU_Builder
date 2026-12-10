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

from coypu_builder.domain.sources import ProviderOrigin
from coypu_builder.io.gis import cuzk_atom
from coypu_builder.io.project import coypub
from coypu_builder.io.project.store import MARKER, StoredFile
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.io.providers import clip_to_query, is_snapshot, osm_overpass
from coypu_builder.io.sources.registry import SourceProvider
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
    from coypu_builder.io.providers import copernicus, cuzk_buildings, cuzk_terrain, cuzk_zabaged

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
    monkeypatch.setattr(provider_cache, "providers_cache_root", lambda: root)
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


def _embedded_copy(tmp_path: Path, data: bytes, recorded: bytes) -> StoredFile:
    """A body of an open project: `data` on disk, under the digest of the bytes `recorded`."""
    path = tmp_path / "store" / "body1.gml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return StoredFile("body1.gml", hashlib.sha256(recorded).hexdigest(), len(data), None, path)


_GOOD_BODY = b"<gml>good body</gml>"
_DAMAGED_BODY = b"X" + _GOOD_BODY[1:]  # the same length, one byte changed


def test_an_embedded_copy_that_does_not_match_its_digest_is_not_saved_and_the_cache_copy_is(
    cache_root, tmp_path
):
    cached = _cache_copy(_GOOD_BODY)
    embedded = _embedded_copy(tmp_path, _DAMAGED_BODY, recorded=_GOOD_BODY)
    (body,) = coypub._snapshot_bodies("snapshot", _origin_of(_GOOD_BODY), (embedded,), (".gml",))
    assert body.path == cached
    assert body.path.read_bytes() == _GOOD_BODY


def test_a_matching_embedded_copy_is_saved_before_the_cache_is_consulted(cache_root, tmp_path):
    _cache_copy(_GOOD_BODY)
    embedded = _embedded_copy(tmp_path, _GOOD_BODY, recorded=_GOOD_BODY)
    (body,) = coypub._snapshot_bodies("snapshot", _origin_of(_GOOD_BODY), (embedded,), (".gml",))
    assert body.path == embedded.path


def test_a_body_in_neither_place_fails_the_save_and_names_the_source(cache_root, tmp_path):
    embedded = _embedded_copy(tmp_path, _DAMAGED_BODY, recorded=_GOOD_BODY)
    with pytest.raises(coypub.ProjectFileError) as caught:
        coypub._snapshot_bodies("snapshot", _origin_of(_GOOD_BODY), (embedded,), (".gml",))
    assert str(caught.value).startswith("could not save: 'snapshot' has body 1 in neither")


def test_a_snapshot_over_the_project_cap_is_refused_by_the_save_itself(cache_root, tmp_path, monkeypatch):
    monkeypatch.setattr("coypu_builder.io.project.store.MAX_SOURCE_BYTES", 1)
    embedded = _embedded_copy(tmp_path, _GOOD_BODY, recorded=_GOOD_BODY)
    with pytest.raises(coypub.ProjectFileError) as caught:
        coypub._snapshot_bodies("snapshot", _origin_of(_GOOD_BODY), (embedded,), (".gml",))
    assert str(caught.value).startswith("could not save: ")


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


async def test_saving_a_snapshot_whose_cached_body_is_missing_fails_and_names_the_source(
    server_url,
    buildings,
    tmp_path,  # noqa: F811 (fixtures)
):
    target = tmp_path / "missing.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        for entry in _cache("cuzk-buildings").entries().values():
            _cache("cuzk-buildings").path(entry.file).unlink()
        reply, _ = await client.call("s", "project.save", {"path": str(target)})
        assert reply.type == "err", reply
        assert reply.error.message.startswith("could not save: ")
        assert "in neither the project file nor the provider cache" in reply.error.message
        assert imported["name"] in reply.error.message
        assert not target.exists()


async def test_saving_a_snapshot_whose_cached_body_changed_fails_and_names_the_source(
    server_url,
    buildings,
    tmp_path,  # noqa: F811 (fixtures)
):
    target = tmp_path / "changed.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        for entry in _cache("cuzk-buildings").entries().values():
            _cache("cuzk-buildings").path(entry.file).write_bytes(b"<changed/>")
        reply, _ = await client.call("s", "project.save", {"path": str(target)})
        assert reply.type == "err", reply
        assert imported["name"] in reply.error.message
        assert not target.exists()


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
        with closing(sqlite3.connect(target)) as conn:
            rowid, data = conn.execute(
                "SELECT rowid, data FROM source_file ORDER BY rowid LIMIT 1"
            ).fetchone()
            flipped = bytearray(data)
            flipped[0] ^= 0x01
            conn.execute("UPDATE source_file SET data = ? WHERE rowid = ?", (bytes(flipped), rowid))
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
        assert opened["warnings"] == [
            f"'{imported['name']}' opened from the cache; the service could not be reached."
        ]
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
