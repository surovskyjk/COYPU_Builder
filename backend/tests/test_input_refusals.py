"""Refusals that say what to do (T-297, the audit of 2026-12-23): a CRS that is unknown or not in metres, a
file in another CRS than the project's, a folder or an empty or broken file as input, a read-only project
file, and a design's name."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from coypu_server import input_checks
from coypu_server.inproc import InProcessError, InProcessSession
from coypu_server.message_keys import MESSAGES

KRALUPY = Path(__file__).resolve().parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
TWO_PIS = [{"e": 0.0, "n": 0.0}, {"e": 300.0, "n": 0.0}]
LEVEL = [{"station": 0.0, "height": 200.0}, {"station": 300.0, "height": 200.0}]


@pytest.fixture
def session():
    held = InProcessSession()
    yield held
    held.close()


def refused(session, method, params) -> InProcessError:
    with pytest.raises(InProcessError) as caught:
        session.call(method, params)
    return caught.value


@pytest.mark.parametrize(
    ("crs", "key"),
    [
        ("EPSG:999999", "crs.unknown"),
        ("not a system", "crs.unknown"),
        ("EPSG:4326", "crs.not_metres"),  # degrees
        ("EPSG:2263", "crs.not_metres"),  # projected, in feet
    ],
)
def test_a_project_is_refused_a_crs_it_cannot_be_built_in(session, crs, key):
    error = refused(session, "project.new", {"crs": crs})
    assert (error.code, error.key) == ("E_BAD_PARAMS", key)
    assert crs in error.message


def test_a_project_takes_a_projected_crs_in_metres(session):
    for crs in ("EPSG:5514", "EPSG:32633", "EPSG:3857"):
        assert session.call("project.new", {"crs": crs})["crs"] == crs


def test_a_landxml_in_another_crs_is_imported_with_a_keyed_warning(session):
    session.new_project(crs="EPSG:32633")
    summary = session.call("import.landxml", {"path": str(KRALUPY)})["alignments"][0]
    ref = summary["warning_refs"][0]
    assert ref["key"] == "import.other_crs"
    assert ref["args"] == {"declared": "EPSG:5514", "used": "EPSG:32633"}
    assert summary["warnings"][0] == ref["message"]


@pytest.mark.parametrize("crs", ["EPSG:5514", "EPSG:5513", None])
def test_a_landxml_in_the_projects_crs_gives_no_warning(session, crs):
    """5513 is the same system with its axes the other way, and a project without a CRS takes the file's."""
    session.call("project.new", {} if crs is None else {"crs": crs})
    summary = session.call("import.landxml", {"path": str(KRALUPY)})["alignments"][0]
    assert "import.other_crs" not in [ref["key"] for ref in summary.get("warning_refs", ())]
    assert session.call("project.get", {})["crs"] == (crs or "EPSG:5514")


@pytest.mark.parametrize(
    ("data", "code", "key"),
    [
        (b"", "E_EMPTY", "file.empty"),
        (b" \n", "E_EMPTY", "file.empty"),
        (KRALUPY.read_bytes()[:5000], "E_BAD_PARAMS", "landxml.not_xml"),
    ],
)
def test_an_empty_or_broken_landxml_is_refused_by_name(session, tmp_path, data, code, key):
    session.new_project(crs="EPSG:5514")
    path = tmp_path / "track.xml"
    path.write_bytes(data)
    error = refused(session, "import.landxml", {"path": str(path)})
    assert (error.code, error.key) == (code, key)
    assert "track.xml" in error.message


@pytest.mark.parametrize("name", ["empty.tif", "empty.geojson"])
def test_an_empty_raster_or_vector_file_is_refused_as_empty(session, tmp_path, name):
    session.new_project(crs="EPSG:5514")
    (tmp_path / name).write_bytes(b"")
    error = refused(session, "import.inspect", {"path": str(tmp_path / name)})
    assert (error.code, error.key) == ("E_BAD_PARAMS", "source.empty_file")


@pytest.mark.parametrize("method", ["import.landxml", "import.coypu", "import.inspect", "project.open"])
def test_a_folder_is_refused_as_a_folder(session, tmp_path, method):
    session.new_project(crs="EPSG:5514")
    (tmp_path / "survey").mkdir()
    error = refused(session, method, {"path": str(tmp_path / "survey")})
    assert (error.code, error.key) == ("E_BAD_PARAMS", "file.is_folder")
    assert "survey" in error.message


@pytest.fixture
def marks_count(monkeypatch):
    """The system lets an administrator write a file marked read-only, so for one the mark itself is read."""
    if getattr(os, "geteuid", lambda: 1)() == 0:
        monkeypatch.setattr(
            input_checks,
            "is_read_only",
            lambda path: path.is_file() and not path.stat().st_mode & stat.S_IWUSR,
        )


@pytest.mark.usefixtures("marks_count")
def test_a_read_only_file_opens_read_only_and_is_saved_under_another_name(session, tmp_path):
    path = tmp_path / "line.coypub"
    session.new_project(crs="EPSG:5514")
    session.call("project.save", {"path": str(path)})
    path.chmod(stat.S_IREAD)
    try:
        error = refused(session, "project.save", {})
        assert (error.code, error.key) == ("E_BAD_PARAMS", "project.file_read_only")
        opened = session.call("project.open", {"path": str(path)})
        assert opened["read_only"] is True
        assert [ref["key"] for ref in opened["warning_refs"]] == ["open.read_only_file"]
        assert MESSAGES["open.read_only_file"].format(name=path.name) in opened["warnings"]
        create = {"name": "A", "mode": "heavy_rail", "pis": TWO_PIS, "vpis": LEVEL}
        saved = session.call("project.save", {"path": str(tmp_path / "copy.coypub")})
        assert saved["read_only"] is False
        assert session.call("design.create", create)["design_id"]
    finally:
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.parametrize("name", ["", "   ", "two\nlines", "a\x00b", "x" * 81])
def test_a_design_needs_a_name_of_one_line(session, name):
    session.new_project(crs="EPSG:5514")
    create = {"name": name, "mode": "heavy_rail", "pis": TWO_PIS, "vpis": LEVEL}
    error = refused(session, "design.create", create)
    assert (error.code, error.key) == ("E_BAD_PARAMS", "design.bad_name")
    drawn = refused(
        session, "design.create_from_points", {"name": name, "points": [[0.0, 0.0], [300.0, 0.0]]}
    )
    assert drawn.key == "design.bad_name"


def test_a_design_name_is_trimmed_and_a_parallel_tracks_name_fits(session):
    session.new_project(crs="EPSG:5514")
    made = session.call(
        "design.create", {"name": f"  {'x' * 80} ", "mode": "heavy_rail", "pis": TWO_PIS, "vpis": LEVEL}
    )
    names = {item["name"] for item in session.call("project.get", {})["alignments"]}
    assert names == {"x" * 80}
    session.call("design.add_parallel", {"reference_id": made["design_id"], "side": 1, "rule": {"d": 4.0}})
    names = {item["name"] for item in session.call("project.get", {})["alignments"]}
    assert {len(name) for name in names} == {80}


def test_a_held_section_is_read_once_for_every_listing(session, monkeypatch):
    from coypu_server import sections

    packs = {pack["name"]: pack["path"] for pack in session.call("catalogue.bundled_packs", {})["packs"]}
    session.new_project(crs="EPSG:5514")
    session.call("catalogue.import_pack", {"path": packs["cz_rail"], "activate": True})
    first = session.call("section.list", {})
    read = []
    load = sections._load
    monkeypatch.setattr(sections, "_load", lambda *args: read.append(args[0]) or load(*args))
    assert session.call("section.list", {}) == first
    assert read == []
    assert sum(item["name"].startswith("cz_hr_") for item in first["sections"]) == 8
