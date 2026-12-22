"""T-156 B2: what the client reads for a provider source.

Each built-in provider names its own allow-listed server (`import.formats`), and Overpass names none,
since its server is the user's choice in Settings. A re-import that repairs an unavailable source drops
the warning that named it from `project.get`, because the repaired source is a new entry that raised
nothing on open. The services are the loopback fakes of the provider tests, and no request leaves the
loopback host.
"""

# The pytest fixtures imported from the provider test modules are passed by name: F811 is expected here.
# ruff: noqa: F811
from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import requests
from websockets.asyncio.client import connect

from coypu_document import cache as provider_cache
from coypu_io_gis import providers
from coypu_io_gis.sources import registry, runner
from coypu_kernel.crs import ProjectCRS
from coypu_server import handlers
from fixtures.synthetic.project_wire import Client
from test_project_sources import (  # noqa: F401 (fixtures: the local services and the loopback server)
    isolated_providers,
    server,
    server_url,
)
from test_provider_buildings import _place_four, buildings, gml_server  # noqa: F401 (the loopback WFS)
from test_provider_snapshots import BUILDINGS_PARAMS

UNAVAILABLE_MARK = "is not available: "

# The allow-listed host each built-in provider fetches from, as the client receives it (T-156 B2).
SERVERS = {
    "copernicus-glo30": "https://copernicus-dem-30m.s3.amazonaws.com",
    "cuzk-buildings": "https://services.cuzk.gov.cz",
    "cuzk-zabaged": "https://ags.cuzk.gov.cz",
    "cuzk-dmr5g": "https://atom.cuzk.gov.cz",
    "cuzk-dmr4g": "https://atom.cuzk.gov.cz",
    "cuzk-dmp1g": "https://atom.cuzk.gov.cz",
    "cuzk-cadastre-wms": "https://services.cuzk.gov.cz",
    "cuzk-parcels-wfs": "https://services.cuzk.gov.cz",
    "osm-overpass": "",
}


def test_each_builtin_provider_names_its_allow_listed_scheme_and_host_and_overpass_none():
    providers.register_builtin_providers()
    by_id = {provider.provider_id: handlers._provider_dto(provider) for provider in registry.providers()}
    assert set(SERVERS) <= set(by_id), "every built-in provider is listed"
    assert {provider_id: by_id[provider_id].server for provider_id in SERVERS} == SERVERS


def test_each_provider_sends_its_first_request_to_the_host_its_server_names(monkeypatch, tmp_path):
    """A fake transport records the first URL each provider's fetch sends, and refuses it.

    The host must be the one `server` names (T-156 B2, fix round 1, N4). The fetch runs inside a project
    import, with a box in the project CRS as its clip, so a provider that needs a project reaches the network.
    A provider that sends nothing before it fails here.
    """
    providers.register_builtin_providers()
    sent: list[str] = []

    def record(self, request, **kwargs):
        sent.append(request.url)
        raise requests.ConnectionError("offline test: the request is recorded, not sent")

    monkeypatch.setattr(requests.sessions.Session, "send", record)
    box = {
        "clip": {
            "type": "bbox",
            "min_e": -739600.0,
            "min_n": -1045300.0,
            "max_e": -739400.0,
            "max_n": -1045100.0,
        },
    }
    context = runner.ProviderContext(project_crs=ProjectCRS("EPSG:5514"), alignments={})
    checked = 0
    for provider in registry.providers():
        server = getattr(provider, "server", "")
        if not server:
            continue
        sent.clear()
        token = runner._PROVIDER_CONTEXT.set(context)
        try:
            query = dict(provider.normalise_query(box))
            provider.fetch(query, tmp_path / provider.provider_id)
        except Exception:  # the refused request fails the fetch, as an offline run does
            pass
        finally:
            runner._PROVIDER_CONTEXT.reset(token)
        assert sent, f"{provider.provider_id} sent no request"
        assert urlsplit(sent[0]).scheme == "https"
        assert urlsplit(sent[0]).hostname == urlsplit(server).hostname, f"{provider.provider_id}: {sent[0]}"
        checked += 1
    assert checked == len([row for row in SERVERS.values() if row])


def test_the_server_of_a_provider_is_a_scheme_and_host_with_no_path_or_user_information():
    providers.register_builtin_providers()
    for provider in registry.providers():
        server = getattr(provider, "server", "")
        if not server:
            continue
        assert server.startswith("https://")
        host = server[len("https://") :]
        assert host and "/" not in host and "@" not in host and "?" not in host and "#" not in host


async def test_a_repairing_reimport_drops_the_unavailable_warning_from_project_get(
    server_url,
    buildings,
    tmp_path,
):
    saved = tmp_path / "unavailable-then-repaired.coypub"
    _place_four(buildings)
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        imported = await client.ok("i", "import.run", BUILDINGS_PARAMS)
        source_id = imported["source_id"]
        await client.ok("s", "project.save", {"path": str(saved)})
        # A project saved before A2 has no body rows, and with no cache copy the source opens unavailable.
        assert _rows_of(saved, "DELETE FROM source_file") >= 1
        await client.ok("n", "project.new", {})
        shutil.rmtree(provider_cache.provider_cache_dir("cuzk-buildings"))
        await client.ok("o", "project.open", {"path": str(saved)})
        opened = await client.ok("g0", "project.get", {})
        assert [w for w in opened["warnings"] if UNAVAILABLE_MARK in w and imported["name"] in w]
        (before,) = (await client.ok("l0", "source.list"))["sources"]
        assert before["available"] is False and before["unavailable_reason"]

        repaired = await client.ok("r", "import.run", {**BUILDINGS_PARAMS, "reimport_of": source_id})
        assert repaired["source_id"] == source_id

        after = await client.ok("g1", "project.get", {})
        assert not [w for w in after["warnings"] if UNAVAILABLE_MARK in w]
        (now,) = (await client.ok("l1", "source.list"))["sources"]
        assert now["available"] is True and now["unavailable_reason"] is None


def _rows_of(path: Path, sql: str) -> int:
    with closing(sqlite3.connect(path)) as conn:
        cursor = conn.execute(sql)
        conn.commit()
        return cursor.rowcount
