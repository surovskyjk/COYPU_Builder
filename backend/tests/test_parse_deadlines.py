"""Every reader that takes a token checks it while it reads (T-163 contract 2, F87).

An expired deadline refuses the read with its name, a cancel raises `Cancelled`, and the default deadline is
`jobs.PARSE_DEADLINE_S` from the call. A parse that knows its file's size takes the larger of that and a time
per MiB (T-251 contract 4), in this thread and in a child alike.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from rasterio.transform import Affine

from coypu_io_gis import jobs
from coypu_io_gis.terrain.landxml_surface import LandXmlSurfaceReader
from coypu_io_gis.terrain.las import LasReader
from coypu_io_gis.terrain.raster import GeoTiffReader
from coypu_io_gis.vector import cityjson, geojson, osm_xml, packed
from coypu_io_gis.vector.citygml import CityGmlReader
from coypu_io_gis.vector.cityjson import CityJsonReader
from coypu_io_gis.vector.geopackage import GeoPackageReader
from coypu_io_gis.vector.inspire_bu import InspireBuReader
from coypu_io_landxml import reader as landxml_reader
from coypu_kernel.cancel import Cancelled, CancelToken, DeadlineExceeded
from coypu_model.sources import ImportSettings
from timing_budget import assert_within_budget, measuring, timing_scale

FIXTURE = Path(__file__).parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
# A refusal may come a little after its deadline (one check) but never seconds after it. A read refused before
# it starts takes milliseconds: there this is a guard against one that runs on, so it stays unscaled.
PROMPT_S = 1.0
SLOW_READS = 10


def _feature_collection(count: int) -> bytes:
    features = [
        {
            "type": "Feature",
            "properties": {"name": f"point {index}"},
            "geometry": {"type": "Point", "coordinates": [14.0 + index * 1e-5, 50.0]},
        }
        for index in range(count)
    ]
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


def _osm_with_nodes(count: int) -> bytes:
    nodes = "".join(f'<node id="{index}" lat="50.0" lon="14.0"/>' for index in range(count))
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="test">\n{nodes}</osm>\n'
    ).encode()


def test_an_expired_token_refuses_a_geojson_read_by_name_before_it_decodes(tmp_path):
    source = tmp_path / "late.geojson"
    source.write_bytes(_feature_collection(10))
    expired = CancelToken(0.0, "late.geojson")
    started = time.monotonic()
    with pytest.raises(ValueError, match="'late.geojson' took longer than 0 s to read"):
        geojson.parse_file(source, token=expired)
    assert time.monotonic() - started < PROMPT_S


def test_a_geojson_read_refused_by_its_deadline_names_the_file_only(tmp_path):
    source = tmp_path / "late.geojson"
    source.write_bytes(_feature_collection(10))
    with pytest.raises(ValueError) as info:
        geojson.parse_file(source, token=CancelToken(0.0, "late.geojson"))
    assert str(tmp_path) not in str(info.value)


def test_a_cancelled_token_refuses_a_geojson_read_with_cancelled(tmp_path):
    source = tmp_path / "cancelled.geojson"
    source.write_bytes(_feature_collection(10))
    token = CancelToken(label="cancelled.geojson")
    token.cancel()
    with pytest.raises(Cancelled):
        geojson.parse_file(source, token=token)


def test_the_default_deadline_is_read_at_the_call_and_refuses_a_slow_read_promptly(tmp_path, monkeypatch):
    source = tmp_path / "slow.geojson"
    source.write_bytes(_feature_collection(50_000))
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", 0.05)
    late_ms: list[float] = []
    with measuring():
        for _ in range(SLOW_READS):
            started = time.monotonic()
            with pytest.raises(ValueError, match="took longer than 0.05 s to read"):
                geojson.parse_file(source)
            late_ms.append((time.monotonic() - started - 0.05) * 1000.0)
    # the decode is the one stretch without a check: the walk that measures the nesting checks as it goes
    assert_within_budget(late_ms, PROMPT_S * 1000.0, "a slow read's refusal after its deadline")


def test_the_walk_that_measures_the_nesting_checks_every_stride_of_containers():
    document = [[index] for index in range(3 * packed.CONTAINERS_PER_CHECK)]
    checks: list[None] = []
    assert packed.nesting_depth(document, lambda: checks.append(None)) == 2
    assert len(checks) == 4  # one before each stride of the 3 x stride + 1 containers


@pytest.mark.parametrize(
    ("parse", "write", "name"),
    [
        pytest.param(geojson.parse_file, lambda path: _points(path), "slow.geojson", id="geojson"),
        pytest.param(cityjson.parse_file, lambda path: _cityjson(path), "slow.city.json", id="cityjson"),
    ],
)
def test_a_read_that_expires_while_its_nesting_is_measured_is_refused_there(
    parse, write, name, tmp_path, monkeypatch
):
    monkeypatch.setattr(packed, "CONTAINERS_PER_CHECK", 2)
    token = _ExpiresAtCall(raise_on=4)
    with pytest.raises(ValueError, match="took longer than its limit"):
        parse(write(tmp_path / name), token=token)
    # the start and three strides of the walk; the GeoJSON loop's one feature would only be the third check
    assert token.calls == 4


def test_a_slow_osm_scan_is_refused_by_its_token_at_the_stride(tmp_path):
    source = tmp_path / "late-answer.osm"
    source.write_bytes(_osm_with_nodes(6000))
    token = CancelToken(0.0, "test box")
    # the reader checks the token every `_EVENTS_PER_DEADLINE_CHECK` events; an expired one is refused
    with pytest.raises(ValueError, match="'test box' took longer than 0 s to read"):
        osm_xml._parse_document(source, None, token)


def test_a_small_osm_read_with_a_live_token_is_read_in_full(tmp_path):
    source = tmp_path / "small.osm"
    source.write_bytes(_osm_with_nodes(3))
    parsed = osm_xml._parse_document(source, None, CancelToken(60.0, "small"))
    assert parsed is not None


def test_an_expired_token_refuses_a_landxml_read_by_its_label():
    token = CancelToken(0.0, "kralupy.xml")
    with pytest.raises(ValueError, match="'kralupy.xml' took longer than 0 s to read"):
        landxml_reader.read_landxml(FIXTURE.read_bytes(), token=token)


def test_a_cancelled_token_refuses_a_landxml_read_with_cancelled():
    token = CancelToken(label="kralupy.xml")
    token.cancel()
    with pytest.raises(Cancelled):
        landxml_reader.read_landxml(FIXTURE.read_bytes(), token=token)


def test_the_landxml_reader_uses_the_one_deadline_constant():
    # one constant, in the tier-0 kernel, for every parse and read (T-163 fix 1)
    from coypu_kernel import cancel

    assert jobs.PARSE_DEADLINE_S is cancel.PARSE_DEADLINE_S
    assert landxml_reader.PARSE_DEADLINE_S is cancel.PARSE_DEADLINE_S
    assert not hasattr(landxml_reader, "READ_DEADLINE_S")


def test_a_deadline_is_not_a_cancel():
    expired = CancelToken(0.0, "x")
    with pytest.raises(DeadlineExceeded):
        expired.check()
    assert not expired.cancelled


# --- the start of each reader: an already-expired deadline refuses before the file is read (T-163, fix 2)


def _las(path: Path) -> Path:
    import laspy

    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [0.01, 0.01, 0.01]
    header.offsets = [0.0, 0.0, 0.0]
    las = laspy.LasData(header)
    las.x, las.y, las.z = np.array([1.0]), np.array([2.0]), np.array([3.0])
    las.write(path)
    return path


def _tif(path: Path) -> Path:
    import rasterio

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=2,
        width=2,
        count=1,
        dtype="float64",
        crs="EPSG:5514",
        transform=Affine(5.0, 0.0, 0.0, 0.0, -5.0, 10.0),
        nodata=-9999.0,
    ) as ds:
        ds.write(np.zeros((2, 2), dtype="float64"), 1)
    return path


def _gpkg(path: Path) -> Path:
    # an empty SQLite file: the refusal comes before SQLite reads any table
    sqlite3.connect(path).close()
    return path


def _landxml_surface(path: Path) -> Path:
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2">\n'
        '<Surfaces><Surface name="ground"><Definition surfType="TIN">\n'
        '<Pnts><P id="1">0 0 0</P><P id="2">10 0 0</P><P id="3">0 10 0</P></Pnts>\n'
        "<Faces><F>1 2 3</F></Faces>\n"
        "</Definition></Surface></Surfaces>\n</LandXML>\n",
        encoding="utf-8",
    )
    return path


def _citygml(path: Path) -> Path:
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<core:CityModel xmlns:core="http://www.opengis.net/citygml/2.0"/>\n',
        encoding="utf-8",
    )
    return path


def _points(path: Path) -> Path:
    path.write_bytes(_feature_collection(1))
    return path


def _cityjson(path: Path) -> Path:
    document = {
        "type": "CityJSON",
        "version": "1.1",
        "transform": {"scale": [1.0, 1.0, 1.0], "translate": [0.0, 0.0, 0.0]},
        "vertices": [],
        "CityObjects": {},
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _inspire(path: Path) -> Path:
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"/>\n',
        encoding="utf-8",
    )
    return path


START_CASES = [
    pytest.param(LasReader, _las, "sample.las", id="las"),
    pytest.param(GeoTiffReader, _tif, "sample.tif", id="geotiff"),
    pytest.param(GeoPackageReader, _gpkg, "sample.gpkg", id="geopackage"),
    pytest.param(LandXmlSurfaceReader, _landxml_surface, "sample.xml", id="landxml-surface"),
    pytest.param(CityGmlReader, _citygml, "sample.gml", id="citygml"),
    pytest.param(CityJsonReader, _cityjson, "sample.city.json", id="cityjson"),
    pytest.param(InspireBuReader, _inspire, "sample-bu.gml", id="inspire"),
]


@pytest.mark.parametrize(("reader_class", "write", "name"), START_CASES)
def test_an_expired_deadline_refuses_each_reader_at_its_start_by_file_name_only(
    reader_class, write, name, tmp_path, monkeypatch
):
    path = write(tmp_path / name)
    # every reader's default token is built from `jobs.PARSE_DEADLINE_S`, so 0 makes it expired at the call
    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", 0.0)
    started = time.monotonic()
    with pytest.raises(ValueError, match=f"'{name}' took longer than 0 s to read") as info:
        list(reader_class().read(path, ImportSettings(), None, None))
    assert time.monotonic() - started < PROMPT_S
    assert str(tmp_path) not in str(info.value)


class _ExpiresAtCall(CancelToken):
    """A token that is expired from its `raise_on`-th check on. Before the GeoJSON loop a read checks twice
    (before and after the decode), so with `raise_on` = 4 only a check inside the feature loop can refuse the
    read: the tests that need the loop's own check (T-163, item 6) use it."""

    def __init__(self, raise_on: int) -> None:
        super().__init__(None, "the GeoJSON read")
        self.raise_on = raise_on
        self.calls = 0

    def check(self) -> None:
        self.calls += 1
        if self.calls >= self.raise_on:
            raise DeadlineExceeded("the GeoJSON read took longer than its limit")


def test_a_geojson_read_that_expires_inside_its_feature_loop_is_refused_by_the_loop(tmp_path):
    source = tmp_path / "loop.geojson"
    source.write_bytes(_feature_collection(5))
    token = _ExpiresAtCall(raise_on=4)
    with pytest.raises(ValueError, match="took longer than its limit"):
        geojson.parse_file(source, token=token)
    assert token.calls == 4  # the check of the second feature refused it: the loop checks every feature


def _osm_buildings(count: int) -> bytes:
    """`count` closed building ways, each on four nodes of its own."""
    nodes: list[str] = []
    ways: list[str] = []
    for index in range(count):
        base = index * 4
        for offset in range(4):
            nodes.append(f'<node id="{base + offset + 1}" lat="50.{index:03d}" lon="14.{offset:03d}"/>')
        refs = "".join(f'<nd ref="{base + offset + 1}"/>' for offset in range(4)) + f'<nd ref="{base + 1}"/>'
        ways.append(f'<way id="{count * 4 + index + 1}">{refs}<tag k="building" v="yes"/></way>')
    body = "".join(nodes) + "".join(ways)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6">{body}</osm>\n').encode()


class _Expired(CancelToken):
    """A token whose check always refuses: with the stride out of reach, only `finish` checks it."""

    def __init__(self) -> None:
        super().__init__(None, "the OSM read")

    def check(self) -> None:
        raise Cancelled("the OSM read was cancelled once its stream was read")


def test_the_osm_finish_checks_the_token_once_the_stream_is_read(tmp_path, monkeypatch):
    source = tmp_path / "buildings.osm"
    source.write_bytes(_osm_buildings(5))
    # the stride is out of reach, so the stream does not check: the one check left is `finish`'s (T-163,
    # item 6)
    monkeypatch.setattr(osm_xml, "_EVENTS_PER_DEADLINE_CHECK", 10**9)
    with pytest.raises(Cancelled):
        osm_xml._parse_document(source, None, _Expired())


def _sleeping_child_report(tmp_path: Path) -> Path:
    return tmp_path / "child.pid"


def test_a_cancel_of_the_callers_token_ends_a_job_child_within_a_second(tmp_path):
    # the child is a minute of sleep: only the cancel can end it in time, so a fresh token instead of the
    # caller's (T-163, item 6) leaves the thread running past the bound
    report = _sleeping_child_report(tmp_path)
    token = CancelToken(label="the import")
    outcome: list[BaseException | None] = []

    def run() -> None:
        try:
            jobs.run_job("coypu_io_gis.job_probes:sleep_and_report", (str(report),), 120.0, token=token)
        except BaseException as exc:  # the outcome is the point of the test
            outcome.append(exc)
        else:
            outcome.append(None)

    thread = threading.Thread(target=run)
    thread.start()
    waited_until = time.monotonic() + 30.0
    while not report.exists() and time.monotonic() < waited_until:
        time.sleep(0.05)
    assert report.exists(), "the job child never started"
    cancelled_at = time.monotonic()
    token.cancel()
    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert time.monotonic() - cancelled_at < 1.0 * timing_scale()
    assert len(outcome) == 1 and isinstance(outcome[0], Cancelled)


# --- T-251 contract 4: a deadline that follows the file's size ----------------------------------------------

DEFAULT_LIMIT = "coypu_io_gis.job_probes:default_limit"


def test_a_large_file_gets_the_per_mib_deadline_and_a_small_one_keeps_the_constant(monkeypatch):
    from coypu_kernel import cancel

    monkeypatch.setattr(cancel, "PARSE_S_PER_MIB", 0.5)
    assert cancel.parse_deadline_s(400 * cancel.MIB) == pytest.approx(200.0)
    assert cancel.parse_deadline_s(400 * cancel.MIB + cancel.MIB - 1) == pytest.approx(200.0)
    assert cancel.parse_deadline_s(10 * cancel.MIB) == cancel.PARSE_DEADLINE_S
    assert cancel.parse_deadline_s(1000) == cancel.PARSE_DEADLINE_S
    assert cancel.parse_deadline_s(0) == cancel.PARSE_DEADLINE_S


def test_a_file_under_a_mib_keeps_a_shortened_floor_as_it_is(monkeypatch):
    """The tests that shorten `jobs.PARSE_DEADLINE_S` to -1 or 0 refuse a small file with that limit."""
    from coypu_kernel import cancel

    monkeypatch.setattr(jobs, "PARSE_DEADLINE_S", -1.0)
    assert jobs.deadline_of(cancel.MIB - 1) == -1.0
    assert jobs.deadline_of(4 * cancel.MIB) == pytest.approx(4 * cancel.PARSE_S_PER_MIB)


def test_the_fixtures_81_MB_export_has_more_than_the_constant():
    from coypu_kernel import cancel

    assert cancel.parse_deadline_s(81_000_000) > 1.5 * 210.0
    assert cancel.parse_deadline_s(81_000_000) > cancel.PARSE_DEADLINE_S


def test_a_large_file_goes_to_its_child_with_the_size_deadline(tmp_path, monkeypatch):
    from coypu_kernel import cancel

    path = tmp_path / "large.geojson"
    path.write_bytes(b" " * (3 * cancel.MIB))
    seen: list[float] = []

    def spy(target, args, deadline_s, label=None, token=None):
        seen.append(deadline_s)
        return "parsed"

    monkeypatch.setattr(cancel, "PARSE_S_PER_MIB", 50.0)
    monkeypatch.setattr(jobs, "PROCESS_PARSE_BYTES", 1)
    monkeypatch.setattr(jobs, "run_job", spy)
    assert jobs.run_parse("coypu_io_gis.vector.geojson:parse_file", path) == "parsed"
    assert seen == [pytest.approx(150.0)]


def test_a_large_file_parsed_in_this_thread_takes_the_size_deadline(tmp_path, monkeypatch):
    from coypu_kernel import cancel

    path = tmp_path / "large.geojson"
    path.write_bytes(b" " * (3 * cancel.MIB))
    seen: list[float | None] = []

    def target(_path, *, token):
        seen.append(token.remaining_s())
        return "parsed"

    monkeypatch.setattr(cancel, "PARSE_S_PER_MIB", 50.0)
    monkeypatch.setattr(jobs, "_resolve", lambda _target: target)
    assert jobs.run_parse("coypu_io_gis.vector.geojson:parse_file", path) == "parsed"
    assert seen[0] is not None and 140.0 < seen[0] <= 150.0


def test_the_ifc_context_reader_gives_its_child_the_size_deadline(tmp_path, monkeypatch):
    pytest.importorskip("ifcopenshell")
    from coypu_io_gis.models import ifc_reader
    from coypu_kernel import cancel

    path = tmp_path / "large.ifc"
    path.write_bytes(b" " * (3 * cancel.MIB))
    seen: list[float] = []

    class Seen(Exception):
        pass

    def spy(target, args, deadline_s, label=None, token=None):
        seen.append(deadline_s)
        raise Seen

    monkeypatch.setattr(cancel, "PARSE_S_PER_MIB", 50.0)
    monkeypatch.setattr(jobs, "run_job", spy)
    with pytest.raises(Seen):
        ifc_reader._run(ifc_reader.READ_TARGET, path, False)
    assert seen == [pytest.approx(150.0)]


def test_a_child_makes_its_own_parse_token_with_its_parents_deadline():
    remaining = jobs.run_job(DEFAULT_LIMIT, (), 900.0)
    assert jobs.PARSE_DEADLINE_S < remaining <= 900.0
    assert jobs.run_job(DEFAULT_LIMIT, (), 30.0) <= jobs.PARSE_DEADLINE_S


def test_a_cancel_still_ends_a_child_with_a_size_deadline_within_a_second(tmp_path):
    from coypu_kernel import cancel

    deadline = jobs.deadline_of(400 * cancel.MIB)
    assert deadline > 10 * jobs.PARSE_DEADLINE_S
    report = _sleeping_child_report(tmp_path)
    token = CancelToken(label="the import")
    outcome: list[BaseException | None] = []

    def run() -> None:
        try:
            jobs.run_job("coypu_io_gis.job_probes:sleep_and_report", (str(report),), deadline, token=token)
        except BaseException as exc:  # the outcome is the point of the test
            outcome.append(exc)
        else:
            outcome.append(None)

    thread = threading.Thread(target=run)
    thread.start()
    waited_until = time.monotonic() + 30.0
    while not report.exists() and time.monotonic() < waited_until:
        time.sleep(0.05)
    assert report.exists(), "the job child never started"
    cancelled_at = time.monotonic()
    token.cancel()
    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert time.monotonic() - cancelled_at < 1.0 * timing_scale()
    assert len(outcome) == 1 and isinstance(outcome[0], Cancelled)
