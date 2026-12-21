import json
import multiprocessing
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from websockets.asyncio.client import ClientConnection

from coypu_document import store as project_store
from coypu_io_coypu.archive import read_coypu
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_io_mesh import repair
from coypu_kernel.crs import ProjectCRS
from coypu_protocol import paths
from fixtures.synthetic.tram_loop import build_tram_loop
from network_guard import NetworkGuard

FIXTURES = Path(__file__).parent / "fixtures"
NETWORK_GUARD = NetworkGuard()


def _is_event(frame: object) -> bool:
    if not isinstance(frame, (bytes, bytearray)):
        return False
    header_len = int.from_bytes(frame[:4], "little")
    return json.loads(bytes(frame[4 : 4 + header_len])).get("type") == "evt"


@pytest.fixture(autouse=True, scope="session")
def coypu_builder_home(tmp_path_factory) -> Iterator[Path]:
    """Every per-user folder of the backend (config, runtime, caches, logs) lies under pytest's basetemp
    for the whole session, so no test writes to the user's own folders (T-160). Subprocesses inherit it."""
    home = tmp_path_factory.mktemp("coypu-home")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(paths.HOME_ENV, str(home))
        yield home


@pytest.fixture(autouse=True)
def skip_project_state_events(monkeypatch):
    """The `project.state` event (T-145) is pushed between replies. The wire tests read one frame per
    request, so the client's `recv` skips events for the length of each test. The unfiltered `recv` stays
    available as `ClientConnection.recv_unfiltered` for a test that needs the events. `monkeypatch` undoes
    both at teardown."""
    unfiltered = ClientConnection.recv

    async def recv(self, *args, **kwargs):
        while True:
            frame = await unfiltered(self, *args, **kwargs)
            if not _is_event(frame):
                return frame

    monkeypatch.setattr(ClientConnection, "recv", recv)
    monkeypatch.setattr(ClientConnection, "recv_unfiltered", unfiltered, raising=False)


@pytest.fixture(autouse=True)
def no_child_process_outlives_its_test():
    """A job child (`coypu_io_gis/jobs.py`, T-151 B) is joined before its call returns. A child still alive
    after a test
    is killed here, and the test fails."""
    yield
    # the repair worker (`coypu_io_mesh/repair.py`, T-163) is one long-lived child by design, not a job: it is
    # not a leftover, and it stops at exit
    worker = repair.worker_pid()
    leftover = [child for child in multiprocessing.active_children() if child.pid != worker]
    for child in leftover:
        child.kill()
        child.join(5)
    assert not leftover, f"child processes outlived their test: {[child.pid for child in leftover]}"


@pytest.fixture(autouse=True)
def parse_cache_empty():
    """The process's parse cache (T-163, F81) starts empty in every test, so a test's parse count never
    depends on the test before it."""
    from coypu_io_gis.sources import registry

    registry.PARSE_CACHE.clear()
    yield
    registry.PARSE_CACHE.clear()


@pytest.fixture(autouse=True)
def project_stores_in_tmp(monkeypatch, tmp_path_factory):
    """Every test's working stores of imported files go to a temporary folder, never to the user's cache
    (T-145, A2 decision 2). Each test gets its own folder, so one test's stores never show in another's."""
    root = tmp_path_factory.mktemp("project-stores")
    monkeypatch.setattr(project_store, "stores_root", lambda: root)
    yield root
    project_store.drain_deletions(10)  # the test's discarded stores are deleted before its folder is left
    for trash in root.glob(".trash-*"):  # a deletion that did not run in time is removed here
        shutil.rmtree(trash, ignore_errors=True)


@pytest.fixture(scope="session")
def kralupy_xml() -> Path:
    return FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"


@pytest.fixture(scope="session")
def kralupy_coypu() -> Path:
    return FIXTURES / "kralupy" / "kralupy_neratovice_092.coypu"


@pytest.fixture(scope="session")
def kralupy_stops_csv() -> Path:
    return FIXTURES / "kralupy" / "kralupy_neratovice_092_stops.csv"


@pytest.fixture(scope="session")
def krovak() -> ProjectCRS:
    return ProjectCRS("EPSG:5514")


@pytest.fixture(scope="session")
def kralupy_raw(kralupy_xml):
    raws = read_landxml(kralupy_xml)
    assert len(raws) == 1
    return raws[0]


@pytest.fixture(scope="session")
def kralupy(kralupy_raw, krovak):
    return to_alignment(kralupy_raw, krovak)


@pytest.fixture(scope="session")
def kralupy_project(kralupy_coypu):
    return read_coypu(kralupy_coypu)


@pytest.fixture(scope="session")
def tram_fixture():
    return build_tram_loop()


@pytest.fixture(scope="session")
def tram_network(tram_fixture):
    return tram_fixture[0]


@pytest.fixture(scope="session")
def tram_alignments(tram_fixture):
    return tram_fixture[1]


def pytest_configure(config):
    config.addinivalue_line("markers", "network: touches the live ČÚZK services; run with -m network")
    config.addinivalue_line(
        "markers",
        "slow: a long test (a 100 MB save, T-166 B1; a long walk's further seeds, T-200); run with -m slow",
    )
    config.addinivalue_line(
        "markers",
        "scenario: a scenario's full build and its checks (T-241); run with -m scenario, as CI does",
    )
    if not _selected("network", config.getoption("markexpr") or ""):
        NETWORK_GUARD.install()


def pytest_unconfigure(config):
    NETWORK_GUARD.remove()


@pytest.fixture(autouse=True)
def network_marker_lifts_the_guard(request) -> Iterator[None]:
    """A run reaches no host but loopback unless it selects `network` (T-242, `network_guard`); a test marked
    `network` is let through."""
    if request.node.get_closest_marker("network") is None:
        yield
        return
    with NETWORK_GUARD.lifted():
        yield


@pytest.fixture
def network_guard() -> NetworkGuard:
    return NETWORK_GUARD


def pytest_addoption(parser):
    parser.addoption(
        "--update-expected",
        action="store_true",
        default=False,
        help="write a scenario's expected.json from its build instead of comparing with it (T-241)",
    )


def _selected(marker: str, expression: str) -> bool:
    return marker in expression and f"not {marker}" not in expression


def pytest_collection_modifyitems(config, items):
    """Network, slow and scenario tests run only when `-m` selects them. CI runs the scenarios in a step of
    their own, and never the network or slow tests."""
    expression = config.getoption("markexpr") or ""
    if _selected("network", expression):
        return
    kept, deselected = [], []
    for item in items:
        if item.get_closest_marker("slow") and not _selected("slow", expression):
            deselected.append(item)
        elif item.get_closest_marker("scenario") and not _selected("scenario", expression):
            deselected.append(item)
        elif item.get_closest_marker("network"):
            deselected.append(item)
        else:
            kept.append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = kept
