"""T-156 A2, fix round 5: a partial repeat in a file import and in a snapshot keeps the counts of one
report per listed position, the digest cap refuses every spelling of a long list and decodes a damaged row
once, an anchor a project file cannot keep is none, a lone surrogate is refused at intake and names its
field at save, the registry refuses the ids the reader would refuse on open, and the writer refuses what
the reader would refuse. The services are the loopback fakes of the provider tests, and every request is
refused."""

# The pytest fixtures imported from the provider test modules are passed by name: F811 is expected here.
# ruff: noqa: F811
from __future__ import annotations

import hashlib
import json
import math
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_document import cache as provider_cache
from coypu_document import coypub
from coypu_document import store as project_store
from coypu_io_gis.catalogue import INSTALLED
from coypu_io_gis.providers import register_builtin_providers
from coypu_io_gis.sources import registry, runner
from coypu_io_gis.terrain import register_builtin_readers
from coypu_kernel.ids import new_id
from coypu_model.sources import ChangedObject, ChangeReport
from coypu_server import handlers
from fixtures.synthetic.project_wire import LAS_BOX, Client, _write_las
from fixtures.synthetic.terrain import sample_irregular
from test_project_sources import (  # noqa: F401 (fixtures: the local services and the loopback server)
    _write_tif,
    isolated_providers,
    server,
    server_url,
)
from test_provider_buildings import _place_four, buildings, gml_server  # noqa: F401 (the loopback WFS)
from test_provider_snapshots import BUILDINGS_PARAMS, _no_request, offline  # noqa: F401 (fixture)
from test_provider_snapshots_round2 import (
    _cache,
    _origin_digests,
    _saved_row,
    _set_origin_digests,
    _strip_bodies,
)

MAX_DIGESTS = project_store.MAX_FILES_PER_SOURCE
EMPTY_PAGE = b'{"type": "FeatureCollection", "features": []}'
EMPTY_PAGE_NAME = "empty-page.geojson"


def _spy_merges(monkeypatch) -> list[tuple[int, object]]:
    """Records (the number of paths, the report) of every merge the runner makes, in order."""
    merged: list[tuple[int, object]] = []
    real_merge = runner._merge_reports

    def recording_merge(paths, reports):
        report = real_merge(paths, reports)
        merged.append((len(paths), report))
        return report

    monkeypatch.setattr(runner, "_merge_reports", recording_merge)
    return merged


def _empty_page_digest() -> str:
    """Caches an empty GeoJSON page for the buildings provider and returns its digest (the body E)."""
    cache = _cache("cuzk-buildings")
    cache.path(EMPTY_PAGE_NAME).parent.mkdir(parents=True, exist_ok=True)
    cache.path(EMPTY_PAGE_NAME).write_bytes(EMPTY_PAGE)
    cache.record(EMPTY_PAGE_NAME, url="https://example.invalid/empty-page")
    return hashlib.sha256(EMPTY_PAGE).hexdigest()


def _cached_body_path(digest: str) -> Path:
    cache = _cache("cuzk-buildings")
    (entry,) = cache.by_sha256([digest])
    return cache.path(entry.file)


async def _legacy_buildings_project(server_url, buildings, tmp_path, name) -> tuple[Path, str]:
    """A buildings project saved before A2: its one body is listed by digest and has no embedded row."""
    target = tmp_path / name
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(target)})
    _strip_bodies(target)
    (digest, *_rest) = _origin_digests(target)
    return target, digest


def _respelled(target: Path, digest: str, spelled: str) -> None:
    """Replaces the one digest list of the source's origin with `spelled`, the text a row would hold."""
    original = f'"sha256": ["{digest}"]'
    with closing(sqlite3.connect(target)) as conn:
        (text,) = conn.execute("SELECT data FROM source_dataset").fetchone()
        assert text.count(original) == 1
        conn.execute("UPDATE source_dataset SET data = ?", (text.replace(original, spelled, 1),))
        conn.commit()


def _digest_items(digest: str, count: int) -> str:
    return ", ".join(f'"{digest}"' for _ in range(count))


# --- a partial repeat keeps the counts of one report per listed position (item 1) --------------------------


@pytest.mark.parametrize("pattern", ["aba", "abab"])
async def test_a_file_import_with_a_partial_repeat_keeps_one_report_per_listed_file(
    server_url, tmp_path, monkeypatch, pattern
):
    folder = tmp_path / "repeats"
    folder.mkdir()
    originals = {
        "a": _write_las(folder / "a.las", sample_irregular(LAS_BOX, 8.0, seed=3)),
        "b": _write_las(folder / "b.las", sample_irregular(LAS_BOX, 8.0, seed=5)),
    }
    seen: Counter[str] = Counter()
    paths: list[Path] = []
    for letter in pattern:
        seen[letter] += 1
        if seen[letter] == 1:
            paths.append(originals[letter])
        else:  # a copy with the same bytes, under its own name
            copy = folder / f"{letter}-copy-{seen[letter]}.las"
            shutil.copyfile(originals[letter], copy)
            paths.append(copy)
    expected: Counter[str] = Counter()
    for path in paths:  # one report per listed file, as round 3 merged them
        expected.update(runner.inspect_source(path)[1].counts)
    merged = _spy_merges(monkeypatch)
    target = tmp_path / "repeats.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(p) for p in paths],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "repeats",
            },
        )
        objects = (await client.ok("g", "source.get", {"source_id": imported["source_id"]}))["objects"]
        await client.ok("s", "project.save", {"path": str(target)})
    assert imported["added"] == len(paths) == len(objects)
    listed = [report for count, report in merged if count == len(paths)]
    assert listed, "the import merged one report over every listed file"
    assert all(dict(report.counts) == dict(expected) for report in listed)


@pytest.mark.parametrize("pattern", ["EXE", "XEE", "EEX", "EXEX"])
async def test_a_snapshot_with_a_partial_repeat_keeps_one_report_per_listed_body(
    server_url, buildings, tmp_path, offline, monkeypatch, pattern
):
    """E is an empty page, X the buildings body. A body listed again repeats its keys, so the second X of
    EXEX is refused, and the other patterns open with the object count and the report counts of round 3."""
    target, body = await _legacy_buildings_project(server_url, buildings, tmp_path, "partial.coypub")
    empty = _empty_page_digest()
    _set_origin_digests(target, [{"E": empty, "X": body}[letter] for letter in pattern])
    expected: Counter[str] = Counter()
    for letter in pattern:
        path = _cached_body_path(body) if letter == "X" else _cache("cuzk-buildings").path(EMPTY_PAGE_NAME)
        expected.update(runner.inspect_source(path, format_id="geojson")[1].counts)
    merged = _spy_merges(monkeypatch)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(target)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        objects = []
        if summary["available"]:
            objects = (await client.ok("g", "source.get", {"source_id": summary["id"]}))["objects"]
    listed = [report for count, report in merged if count == len(pattern)]
    assert listed, "the open merged one report over every listed body"
    assert all(dict(report.counts) == dict(expected) for report in listed)
    if pattern == "EXEX":
        assert summary["available"] is False
        assert summary["unavailable_reason"] == "embedded body 4 (geojson) could not be read"
    else:
        assert summary["available"] is True
        assert len(objects) == 4


# --- the digest cap in every spelling, and a damaged row decoded once (item 2) -----------------------------

SPELLINGS = {
    "as written": lambda d: f'"sha256": [{_digest_items(d, MAX_DIGESTS + 1)}]',
    "space before the colon": lambda d: f'"sha256" : [{_digest_items(d, MAX_DIGESTS + 1)}]',
    "tab before the colon": lambda d: f'"sha256"\t: [{_digest_items(d, MAX_DIGESTS + 1)}]',
    "escaped key": lambda d: f'"sha\\u0032\\u0035\\u0036": [{_digest_items(d, MAX_DIGESTS + 1)}]',
    "escaped digest characters": lambda d: (
        '"sha256": [' + ", ".join(f'"{d[:-1]}\\u{ord(d[-1]):04x}"' for _ in range(MAX_DIGESTS + 1)) + "]"
    ),
    "a bracket string as the first element": lambda d: (
        '"sha256": ["]", ' + _digest_items(d, MAX_DIGESTS) + "]"
    ),
}


@pytest.mark.parametrize("spelling", list(SPELLINGS))
async def test_a_digest_list_past_the_cap_is_refused_in_every_spelling(
    server_url, buildings, tmp_path, offline, spelling
):
    target, digest = await _legacy_buildings_project(server_url, buildings, tmp_path, "spelled.coypub")
    _respelled(target, digest, SPELLINGS[spelling](digest))
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert reply.type == "err", spelling
    assert (
        f"is damaged in table 'source_dataset': a source lists more than {MAX_DIGESTS} digests"
        in reply.error.message
    ), spelling


async def test_a_damaged_400_kb_digest_row_is_decoded_once_and_refused(
    server_url, buildings, tmp_path, offline, monkeypatch
):
    """Work is counted, not timed: the row is decoded by one JSON call over its whole text, and no other code
    scans its digests. The row has a trailing comma, so it is not valid JSON, and only the decode finds it."""
    target, digest = await _legacy_buildings_project(server_url, buildings, tmp_path, "damaged.coypub")
    _respelled(target, digest, f'"sha256": [{_digest_items(digest, 6000)}, ]')
    with closing(sqlite3.connect(target)) as conn:
        (row,) = conn.execute("SELECT data FROM source_dataset").fetchone()
    assert len(row) >= 400_000
    decoded: list[int] = []
    real_loads = json.loads

    def counting_loads(text, *args, **kwargs):
        if isinstance(text, str) and len(text) >= 100_000:
            decoded.append(len(text))
        return real_loads(text, *args, **kwargs)

    monkeypatch.setattr(json, "loads", counting_loads)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        reply, _ = await client.call("o", "project.open", {"path": str(target)})
    assert reply.type == "err"
    assert "is damaged in table 'source_dataset': a row is not valid JSON" in reply.error.message
    assert decoded == [len(row)]
    assert not hasattr(coypub, "_DIGEST_LIST") and not hasattr(coypub, "_DIGEST_TEXT")


# --- an anchor a project file cannot keep is none (item 5) --------------------------------------------------


@pytest.mark.parametrize(
    ("place", "height", "anchored"),
    [
        ((math.nan, 1.0), 5.0, False),
        ((1.0, math.inf), 5.0, False),
        ((-math.inf, 1.0), 5.0, False),
        ((1.0, 2.0), 2e8, False),  # a height over the bound
        ((1e8 + 1.0, 0.0), 5.0, False),  # a coordinate over the bound
        ((1e8, -1e8), 5.0, True),  # exactly on the bound is kept
        ((2.0, 3.0), 4.0, True),
    ],
)
def test_an_anchor_a_project_file_cannot_keep_is_none_and_the_object_is_kept(
    monkeypatch, place, height, anchored
):
    monkeypatch.setattr(runner, "_place_of", lambda payload: ("building", place))

    def height_at(east, north):
        return np.full(len(east), height)

    described = runner._described_objects([("object", object(), height_at)])
    subclass, anchor = described["object"]
    assert subclass == "building"
    if anchored:
        assert anchor == (place[0], place[1], height)
    else:
        assert anchor is None


# --- a lone surrogate is refused at intake and named at save (item 6) ---------------------------------------


def test_a_lone_surrogate_in_a_note_or_a_name_is_bad_params_at_intake():
    with pytest.raises(handlers.ProtocolError) as caught:
        handlers._checked_text("note\ud800", "note", minimum=0, maximum=200)
    assert "must not hold a lone surrogate" in str(caught.value)
    with pytest.raises(handlers.ProtocolError):
        handlers._checked_text("Buildings\ud800", "name", minimum=1, maximum=120, visible=True)


async def test_import_run_refuses_a_name_attribution_or_licence_with_a_lone_surrogate(monkeypatch):
    """The request is decoded and checked before anything is read, so no project or source is needed."""
    monkeypatch.setattr(handlers, "_require_project", lambda session: object())
    for field in ("name", "attribution", "licence"):
        with pytest.raises(handlers.ProtocolError, match="must not hold a lone surrogate"):
            await handlers.handle_import_run(None, {**BUILDINGS_PARAMS, field: "text\ud800"})


@pytest.mark.parametrize(
    ("field", "phrase"),
    [
        ("name", "a source's name"),
        ("attribution", "a source's attribution or licence"),
        ("key", "an object's key"),
    ],
)
async def test_a_change_holding_a_lone_surrogate_names_the_field_records_nothing_and_keeps_the_project_open(
    server_url, buildings, tmp_path, monkeypatch, field, phrase
):
    """T-166 B2: each change is written when it is made, so the writer's refusal comes from the import's
    commit, not from a later save. It names the field, records nothing and keeps the project open."""
    again = tmp_path / "surrogate-clean.coypub"
    _place_four(buildings)
    real_document_of = handlers._document_of

    def damaged(project, name):
        document = real_document_of(project, name)
        sources = {}
        for source_id, stored in document.sources.items():
            dataset = stored.dataset
            if field == "name":
                dataset = replace(dataset, name="Buildings\ud800")
            elif field == "attribution":
                dataset = replace(dataset, attribution="Source\ud800")
            else:
                first, *rest = dataset.objects
                dataset = replace(dataset, objects=(replace(first, key="k\ud800"), *rest))
            sources[source_id] = replace(stored, dataset=dataset)
        return replace(document, sources=sources)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        monkeypatch.setattr(handlers, "_document_of", damaged)
        reply, _ = await client.call("i", "import.run", BUILDINGS_PARAMS)
        assert reply.type == "err"
        assert reply.error.message == (
            f"could not record the change: {phrase} holds a character the file cannot store"
        )
        assert (await client.ok("l0", "source.list"))["sources"] == []  # nothing was kept
        assert (await client.ok("h", "history.list"))["entries"] == []
        monkeypatch.setattr(handlers, "_document_of", real_document_of)
        await client.ok("i2", "import.run", BUILDINGS_PARAMS)  # the project is still open
        (listed,) = (await client.ok("l", "source.list"))["sources"]
        assert listed["available"] is True
        await client.ok("s2", "project.save", {"path": str(again)})
    assert again.exists()


# --- the writer refuses what the reader would refuse (round 5 audit) ----------------------------------------


@pytest.mark.parametrize(
    ("case", "phrase"),
    [
        ("digests", "lists more than 1000 digests"),
        ("id", "is not stored under its own id"),
    ],
)
async def test_a_change_the_reader_would_refuse_records_nothing(
    server_url, buildings, tmp_path, monkeypatch, case, phrase
):
    """T-166 B2: the writer's guards refuse the import's commit, so nothing reaches the working copy or a
    later save, which then writes a file the reader opens."""
    target = tmp_path / "refused.coypub"
    _place_four(buildings)
    real_document_of = handlers._document_of

    def damaged(project, name):
        document = real_document_of(project, name)
        sources = {}
        for source_id, stored in document.sources.items():
            if case == "digests":
                origin = stored.dataset.origin
                listed = replace(origin, sha256=(origin.sha256[0],) * (MAX_DIGESTS + 1))
                stored = replace(stored, dataset=replace(stored.dataset, origin=listed))
            else:
                stored = replace(stored, dataset=replace(stored.dataset, id="someone-else"))
            sources[source_id] = stored
        return replace(document, sources=sources)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        monkeypatch.setattr(handlers, "_document_of", damaged)
        reply, _ = await client.call("i", "import.run", BUILDINGS_PARAMS)
        monkeypatch.setattr(handlers, "_document_of", real_document_of)
        assert reply.type == "err"
        assert phrase in reply.error.message
        assert (await client.ok("l", "source.list"))["sources"] == []
        await client.ok("s", "project.save", {"path": str(target)})
        await client.ok("o", "project.open", {"path": str(target)})  # the saved file opens


# --- a fetch time the reader cannot keep is null, and never fails an open or a save (item 4) ----------------


async def test_a_fetch_time_saved_three_days_ahead_opens_as_null_with_one_warning(
    server_url, buildings, tmp_path, monkeypatch, offline
):
    first = tmp_path / "ahead.coypub"
    again = tmp_path / "ahead-again.coypub"
    real_datetime = provider_cache.datetime

    class AheadClock(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) + timedelta(days=3)

    _place_four(buildings)
    monkeypatch.setattr(provider_cache, "datetime", AheadClock)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        await client.ok("s", "project.save", {"path": str(first)})
    saved = _saved_row(first)["fetched_at"]
    assert saved is not None
    monkeypatch.setattr(provider_cache, "datetime", real_datetime)  # the clock is set back
    assert not provider_cache.fetched_at_ok(saved)
    offline(_no_request())
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        opened = await client.ok("o", "project.open", {"path": str(first)})
        (summary,) = (await client.ok("l", "source.list"))["sources"]
        assert summary["available"] is True
        assert summary["fetched_at"] is None
        await client.ok("s2", "project.save", {"path": str(again)})
    fetch_warnings = [w for w in opened["warnings"] if "fetch time" in w]
    assert len(fetch_warnings) == 1
    assert f"'{imported['name']}'" in fetch_warnings[0]
    assert _saved_row(again)["fetched_at"] is None


# --- the registry refuses the ids the reader would refuse on open (item 7) ---------------------------------


class _Reader:
    kinds: frozenset = frozenset()
    suffixes = (".xyz",)

    def __init__(self, format_id: str) -> None:
        self.format_id = format_id

    def sniff(self, path):
        return False

    def inspect(self, path):
        raise NotImplementedError

    def read(self, path, *args, **kwargs):
        raise NotImplementedError


class _Provider:
    kinds: frozenset = frozenset()
    licence = ""
    attribution = ""

    def __init__(self, provider_id: str) -> None:
        self.provider_id = provider_id

    def inspect(self, *args, **kwargs):
        raise NotImplementedError

    def fetch(self, *args, **kwargs):
        raise NotImplementedError


@pytest.fixture
def empty_registry(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    monkeypatch.setattr(registry, "_PROVIDERS", {})


@pytest.mark.parametrize("format_id", ["r" * 81, "bad\tname", "bad\x7fname"])
def test_a_reader_name_the_project_refuses_is_not_registered(empty_registry, format_id):
    with pytest.raises(ValueError, match="printable characters"):
        registry.register_reader(_Reader(format_id))
    assert not registry.readers()


def test_a_reader_name_of_80_printable_characters_is_registered(empty_registry):
    registry.register_reader(_Reader("r" * 80))
    assert [reader.format_id for reader in registry.readers()] == ["r" * 80]


@pytest.mark.parametrize(
    "provider_id", ["My Provider", "a/b", ".hidden", "p:q", "a" * 65, "UPPER", "tab\there", ""]
)
def test_a_provider_id_the_project_reader_refuses_is_not_registered(empty_registry, provider_id):
    with pytest.raises(ValueError):
        registry.register_provider(_Provider(provider_id))
    assert not registry.providers()


@pytest.mark.parametrize("provider_id", ["a" * 64, "cuzk-buildings"])
def test_a_provider_id_the_project_reader_keeps_is_registered(empty_registry, provider_id):
    registry.register_provider(_Provider(provider_id))
    assert [provider.provider_id for provider in registry.providers()] == [provider_id]


def test_every_built_in_provider_and_terrain_reader_still_registers(empty_registry):
    register_builtin_providers()
    register_builtin_readers()
    providers = [provider.provider_id for provider in registry.providers()]
    assert providers
    assert all(registry.PROVIDER_ID_FORM.fullmatch(provider_id) for provider_id in providers)
    readers = [reader.format_id for reader in registry.readers()]
    assert readers
    assert all(registry.reader_name_usable(format_id) for format_id in readers)


# --- a re-import keeps the origin kind (round 5b, item 1) ---------------------------------------------


def _strict_source_row(path: Path) -> dict:
    """The saved source row, read so that a NaN or Infinity token in it fails the test."""

    def refuse(token: str) -> None:
        raise AssertionError(f"the saved row holds the token {token}")

    with closing(sqlite3.connect(path)) as conn:
        (raw,) = conn.execute("SELECT data FROM source_dataset").fetchone()
    return json.loads(raw, parse_constant=refuse)


def _source_list_before_and_after_a_refusal(params: dict):
    """Asserts that `import.run` with `params` is refused as E_BAD_PARAMS and changes no source; returns the
    refusal's message."""

    async def refused(client: Client):
        before = (await client.ok("before", "source.list"))["sources"]
        reply, _ = await client.call("r", "import.run", params)
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert (await client.ok("after", "source.list"))["sources"] == before
        return reply.error.message

    return refused


async def test_a_provider_source_is_not_reimported_from_a_geojson_file(server_url, buildings, tmp_path):
    _place_four(buildings)
    geojson = tmp_path / "again.geojson"
    geojson.write_bytes(EMPTY_PAGE)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        refuse = _source_list_before_and_after_a_refusal(
            {
                "paths": [str(geojson)],
                "kind": "buildings",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "again",
                "reimport_of": imported["source_id"],
            }
        )
        message = await refuse(client)
    assert "a provider source" in message and "a file import" in message


async def test_a_file_source_is_not_reimported_from_a_provider(server_url, tmp_path):
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "t",
            },
        )
        refuse = _source_list_before_and_after_a_refusal(
            {**BUILDINGS_PARAMS, "reimport_of": imported["source_id"]}
        )
        message = await refuse(client)
    assert "a file source" in message and "a provider import" in message


async def test_a_provider_source_is_not_reimported_from_another_provider(server_url, buildings, tmp_path):
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        refuse = _source_list_before_and_after_a_refusal(
            {**BUILDINGS_PARAMS, "provider": "osm-overpass", "reimport_of": imported["source_id"]}
        )
        message = await refuse(client)
    assert f"'{BUILDINGS_PARAMS['provider']}'" in message and "'osm-overpass'" in message


# --- a non-finite optional number is read as none and written as null (round 5b, item 2) --------------------


def _set_optional_number(path: Path, field: str, value: float) -> None:
    """Writes `value` into the saved source row as `field`; json writes NaN and Infinity as tokens."""
    with closing(sqlite3.connect(path)) as conn:
        (source_id, raw) = conn.execute("SELECT id, data FROM source_dataset").fetchone()
        data = json.loads(raw)
        if field == "resolution_m":
            data["resolution_m"] = value
        else:
            data["dataset"]["transformation_accuracy_m"] = value
        conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), source_id))
        conn.commit()


@pytest.mark.parametrize("field", ["resolution_m", "transformation_accuracy_m"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf], ids=["nan", "inf", "minus-inf"])
async def test_a_non_finite_optional_number_is_read_as_none_with_one_warning(
    server_url, tmp_path, field, value
):
    # the file reader alone: an open re-reads each source from its working copy, which recomputes both numbers
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    first = tmp_path / "non-finite.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "t",
            },
        )
        await client.ok("s", "project.save", {"path": str(first)})
    _set_optional_number(first, field, value)
    document = coypub.read_document(first, readers=INSTALLED)
    stored = document.sources[imported["source_id"]]
    number = (
        stored.dataset.transformation_accuracy_m
        if field == "transformation_accuracy_m"
        else stored.resolution_m
    )
    assert number is None
    assert [w for w in document.report_warnings if "not a finite number" in w] == [
        f"the {field} of '{imported['name']}' is not kept: it is not a finite number"
    ]


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf], ids=["nan", "inf", "minus-inf"])
async def test_a_save_writes_a_non_finite_optional_number_as_null(server_url, tmp_path, monkeypatch, value):
    target = tmp_path / "saved-null.coypub"
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    real_document_of = handlers._document_of

    def non_finite(project, name):
        document = real_document_of(project, name)
        sources = {}
        for source_id, stored in document.sources.items():
            dataset = replace(stored.dataset, transformation_accuracy_m=value)
            sources[source_id] = replace(stored, dataset=dataset, resolution_m=value)
        return replace(document, sources=sources)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        # the file is written at each change (T-166 B1), so the number is in place before the import writes it
        monkeypatch.setattr(handlers, "_document_of", non_finite)
        await client.ok(
            "i",
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "t",
            },
        )
        monkeypatch.setattr(handlers, "_document_of", real_document_of)
        await client.ok(
            "s", "project.save", {"path": str(target)}
        )  # a save never fails for a non-finite number
    saved = _strict_source_row(target)
    assert saved["resolution_m"] is None
    assert saved["dataset"]["transformation_accuracy_m"] is None
    document = coypub.read_document(
        target, readers=INSTALLED
    )  # the saved file reopens with none, and without a warning
    (stored,) = document.sources.values()
    assert stored.resolution_m is None
    assert stored.dataset.transformation_accuracy_m is None
    assert not [w for w in document.report_warnings if "not a finite number" in w]


# --- round 6: a NaN outside the optional numbers refuses the open; advisory values open (items 1-5) ---

WORLD_FILE = b"1.0\n0.0\n0.0\n-1.0\n-746899.5\n-1024459.5\n"


def _terrain_params(las: Path) -> dict:
    return {"paths": [str(las)], "kind": "terrain", "settings": {"horizontal_crs": "EPSG:5514"}, "name": "t"}


def _report_with(anchor) -> ChangeReport:
    """A change report of one added object at `anchor`."""
    added = ChangedObject(key="k1", id=new_id().hex, subclass="Building", anchor=anchor)
    return ChangeReport(
        added=(added,),
        changed=(),
        removed=(),
        added_count=1,
        changed_count=0,
        removed_count=0,
        unchanged_count=0,
        orphaned_count=0,
        orphaned_overrides=(),
        truncated=False,
    )


def _edit_saved_row(path: Path, edit) -> None:
    """Rewrites the saved source row through `edit`, which changes the decoded JSON in place; json writes NaN
    and Infinity as tokens."""
    with closing(sqlite3.connect(path)) as conn:
        (source_id, raw) = conn.execute("SELECT id, data FROM source_dataset").fetchone()
        data = json.loads(raw)
        edit(data)
        conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), source_id))
        conn.commit()


async def _import_and_save(server_url, las: Path, target: Path, monkeypatch=None, anchor=None) -> str:
    """Imports the LAS file and saves it. With `anchor`, the save holds a change report of one object there.
    Returns the source's name."""
    real_document_of = handlers._document_of

    def with_report(project, name):
        document = real_document_of(project, name)
        sources = {
            source_id: replace(stored, changes=_report_with(anchor))
            for source_id, stored in document.sources.items()
        }
        return replace(document, sources=sources)

    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        # the file is written at each change (T-166 B1): the report is in place before the import's write
        if anchor is not None:
            monkeypatch.setattr(handlers, "_document_of", with_report)
        imported = await client.ok("i", "import.run", _terrain_params(las))
        if anchor is not None:
            monkeypatch.setattr(handlers, "_document_of", real_document_of)
        await client.ok("s", "project.save", {"path": str(target)})
    return imported["name"]


@pytest.mark.parametrize("target", ["anchor", "added_count", "shown"])
async def test_a_nan_outside_the_optional_numbers_refuses_the_open(server_url, tmp_path, monkeypatch, target):
    """Item 1: a NaN token in a non-optional position of a source row refuses the open.
    The mutant that removes `_refuse_nan_tokens` must die here."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    saved = tmp_path / "nan-refused.coypub"
    await _import_and_save(server_url, las, saved, monkeypatch, anchor=(1.0, 2.0, 3.0))

    def poison(data: dict) -> None:
        if target == "anchor":
            data["changes"]["added"][0]["anchor"][0] = math.nan
        elif target == "added_count":
            data["changes"]["added_count"] = math.nan
        else:
            data["shown"] = math.nan

    _edit_saved_row(saved, poison)
    with pytest.raises(coypub.ProjectFileError, match="a number is not finite"):
        coypub.read_document(saved, readers=INSTALLED)


@pytest.mark.parametrize(
    "value",
    [math.nan, math.inf, 7, True, [math.nan], {"when": math.nan}],
    ids=["nan", "infinity", "integer", "true", "list-with-nan", "object-with-nan"],
)
async def test_a_fetch_time_that_is_not_text_reads_as_none_with_one_warning(server_url, tmp_path, value):
    """Item 2: any value that is not text, a bare NaN included, is a fetch time the reader does not keep."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    saved = tmp_path / "fetch-time.coypub"
    name = await _import_and_save(server_url, las, saved)

    def set_time(data: dict) -> None:
        data["fetched_at"] = value

    _edit_saved_row(saved, set_time)
    document = coypub.read_document(saved, readers=INSTALLED)
    (stored,) = document.sources.values()
    assert stored.fetched_at is None
    assert [w for w in document.report_warnings if "fetch time" in w] == [
        f"the fetch time of '{name}' is not kept: it is not a time this build accepts"
    ]


@pytest.mark.parametrize("field", ["resolution_m", "transformation_accuracy_m"])
async def test_an_integer_too_large_for_a_float_reads_as_none_with_one_warning(server_url, tmp_path, field):
    """Item 2: an integer that overflows float() reads as none with the not-finite warning, as 1e999 does."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    saved = tmp_path / "overflow.coypub"
    name = await _import_and_save(server_url, las, saved)

    def overflow(data: dict) -> None:
        if field == "resolution_m":
            data["resolution_m"] = 10**400
        else:
            data["dataset"]["transformation_accuracy_m"] = 10**400

    _edit_saved_row(saved, overflow)
    document = coypub.read_document(saved, readers=INSTALLED)
    (stored,) = document.sources.values()
    number = (
        stored.dataset.transformation_accuracy_m
        if field == "transformation_accuracy_m"
        else stored.resolution_m
    )
    assert number is None
    assert [w for w in document.report_warnings if "not a finite number" in w] == [
        f"the {field} of '{name}' is not kept: it is not a finite number"
    ]


@pytest.mark.parametrize(
    ("anchor", "kept"),
    [
        ((math.nan, 1.0, 2.0), None),
        ((1.0, math.inf, 2.0), None),
        ((1.0, 2.0, 2e8), None),
        ((1.0, 2.0, 3.0), (1.0, 2.0, 3.0)),
    ],
    ids=["nan-east", "infinite-north", "over-bound-height", "finite"],
)
async def test_a_change_report_anchor_the_reader_would_refuse_is_saved_as_none(
    server_url, tmp_path, monkeypatch, anchor, kept
):
    """Item 3: the writer applies the import's anchor rule, so the report is kept with the anchor as none, and
    the file reopens."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    saved = tmp_path / "anchor.coypub"
    await _import_and_save(server_url, las, saved, monkeypatch, anchor=anchor)
    document = coypub.read_document(saved, readers=INSTALLED)
    (stored,) = document.sources.values()
    assert stored.changes is not None
    (item,) = stored.changes.added
    assert item.anchor == kept
    assert not [w for w in document.report_warnings if "change report" in w]


async def test_the_advisory_warnings_of_an_open_are_bounded(server_url, tmp_path):
    """Item 4: the fetch-time warnings of an open go through BoundedWarnings, so a crafted file cannot flood
    them: 25 rows with a bad time give the first 20 lines and one summary line."""
    las = _write_las(tmp_path / "terrain.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    saved = tmp_path / "bounded.coypub"
    await _import_and_save(server_url, las, saved)
    count = 25
    with closing(sqlite3.connect(saved)) as conn:
        (_source_id, raw) = conn.execute("SELECT id, data FROM source_dataset").fetchone()
        template = json.loads(raw)
        template["fetched_at"] = "not a time"
        for _ in range(count):
            copy_id = new_id().hex
            data = json.loads(json.dumps(template))
            data["dataset"]["id"] = copy_id
            conn.execute("INSERT INTO source_dataset (id, data) VALUES (?, ?)", (copy_id, json.dumps(data)))
        conn.commit()
    document = coypub.read_document(saved, readers=INSTALLED)
    fetch_lines = [w for w in document.report_warnings if w.startswith("the fetch time of")]
    assert len(fetch_lines) == coypub.WARNINGS_PER_REASON
    summary = [w for w in document.report_warnings if "more source warnings" in w]
    assert summary == [
        f"and {count - coypub.WARNINGS_PER_REASON} more source warnings are dropped: a fetch time is not kept"
    ]


async def test_identical_geotiffs_are_each_inspected_when_only_one_has_a_world_file(
    server_url, tmp_path, monkeypatch
):
    """Item 5: two byte-identical GeoTIFFs, one with a `.tfw` beside it and one without, read differently, so
    each listed position is inspected on its own."""
    with_world = tmp_path / "with-world"
    without = tmp_path / "without"
    with_world.mkdir()
    without.mkdir()
    first = _write_tif(with_world / "terrain.tif", georeferenced=False)
    (with_world / "terrain.tfw").write_bytes(WORLD_FILE)
    second = without / "terrain.tif"
    second.write_bytes(first.read_bytes())
    inspected: list[Path] = []
    real_inspect = runner._inspect

    def recording(reader, path):
        inspected.append(path)
        return real_inspect(reader, path)

    monkeypatch.setattr(runner, "_inspect", recording)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.call(
            "r",
            "import.run",
            {
                "paths": [str(first), str(second)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "t",
            },
        )
    assert len(inspected) == 2
