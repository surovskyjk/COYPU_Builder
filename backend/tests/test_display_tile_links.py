"""The sources of display tiles (T-314, T-319) as linked files (ADR 0032): a scan and a photogrammetric mesh
whose tiles this computer's cache does not hold are made again from the linked file, wherever the project and
the file are now; a mesh's companions travel with it."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from coypu_io_gis.pointcloud import build as scan_build
from coypu_io_gis.pointcloud import store as scan_store
from coypu_io_gis.realitymesh import build as mesh_build
from coypu_io_gis.realitymesh import store as mesh_store
from coypu_server import handlers
from fixtures.synthetic.placement import call, ok, refused
from fixtures.synthetic.scan import station_scan, write_las
from fixtures.synthetic.survey_mesh import survey, write_obj
from test_references import (  # noqa: F401 (the first two are fixtures of every test here)
    _new,
    _open,
    _sha,
    _state,
    _step,
    computer,
    ended_sessions,
    first_computer,
)

ORIGIN = (-740_000.0, -1_040_000.0, 200.0)
MESH = survey(20, 40.0, 64)
KINDS = {"pointcloud": ("cloud", scan_store.CACHE), "realitymesh": ("mesh", mesh_store.CACHE)}


def _another(monkeypatch, tmp_path: Path, name: str) -> None:
    """The test goes on at another computer, which holds no tile."""
    computer(monkeypatch, tmp_path, name)
    for _word, cache in KINDS.values():
        cache.forget()


def _scan(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    write_las(folder / "station.las", [station_scan(2_000, origin=ORIGIN)])
    return folder / "station.las"


def _mesh(folder: Path) -> Path:
    path = write_obj(folder / "block.obj", MESH)
    text = "<ModelMetadata><SRS>EPSG:5514</SRS><SRSOrigin>{},{},{}</SRSOrigin></ModelMetadata>"
    (folder / "metadata.xml").write_bytes(text.format(*ORIGIN).encode())
    return path


async def _import(wire: Any, path: Path, kind: str, **params: Any) -> str:
    params = {"path": str(path), "kind": kind, "settings": {"horizontal_crs": "EPSG:5514"}, **params}
    return (await wire.ok("import.run", params))["source_id"]


async def _tiles(wire: Any, method: str) -> list[dict[str, bytes]]:
    """Every display tile of the project's one scan or mesh, byte for byte."""
    word, _cache = KINDS[method]
    (item,) = (await ok(wire.session, f"{method}.list"))[f"{word}s"] if method != "realitymesh" else (
        await ok(wire.session, "realitymesh.list"))["meshes"]  # fmt: skip
    reply = await ok(wire.session, f"{method}.tiles", {f"{word}_id": item["id"]})
    found = []
    for index in range(reply["tiles"]):
        _tile, blobs = await call(wire.session, f"{method}.tile", {f"{word}_id": item["id"], "tile": index})
        found.append({name: blob.tobytes() for name, blob in blobs.items()})
    return found


@pytest.mark.parametrize("other_computer", [False, True])
@pytest.mark.parametrize(
    ("method", "kind", "make"), [("pointcloud", "pointcloud", _scan), ("realitymesh", "reality_mesh", _mesh)]
)
async def test_the_tiles_are_made_again_from_the_linked_file_where_it_is_now(
    monkeypatch, tmp_path, method, kind, make, other_computer
):
    """The project and its linked file move together, to a computer that has read neither, or on this one,
    which still has the reading but not the tiles: it drops the ones used longest ago."""
    old = tmp_path / "old"
    path = make(old / "data")
    wire = await _new()
    source = await _import(wire, path, kind, storage="linked")
    await wire.ok("project.save", {"path": str(old / "p.coypub")})
    tiles = await _tiles(wire, method)
    # no session holds the project now, and nothing is left where the file was when it was imported
    old_project = tmp_path / "new" / "p.coypub"
    handlers.release_project(wire.session.project)
    old.rename(tmp_path / "new")
    if other_computer:
        _another(monkeypatch, tmp_path, "second")
    else:
        KINDS[method][1].forget()
        shutil.rmtree(KINDS[method][1].root())
    wire = await _open(old_project)
    assert await _state(wire, source) == "ok" and wire.session.project.base_point is None
    assert await _tiles(wire, method) == tiles
    # a linked file with another content is not shown in the old one's name
    _another(monkeypatch, tmp_path, "third")
    moved = tmp_path / "new" / "data" / path.name
    moved.write_bytes(moved.read_bytes() + b"\n")
    wire = await _open(old_project)
    assert await _state(wire, source) == "changed"
    moved.unlink()
    _another(monkeypatch, tmp_path, "fourth")
    wire = await _open(old_project)
    assert await _state(wire, source) == "missing"


async def _mesh_project(tmp_path: Path, **params: Any) -> tuple[Path, Path, str, list]:
    path = _mesh(tmp_path / "data")
    wire = await _new()
    source = await _import(wire, path, "reality_mesh", **params)
    target = tmp_path / "p.coypub"
    await wire.ok("project.save", {"path": str(target)})
    return target, path, source, await _tiles(wire, "realitymesh")


async def test_a_linked_mesh_holds_its_companions_changes_and_reloads(monkeypatch, tmp_path):
    target, path, source, tiles = await _mesh_project(tmp_path, storage="linked")
    wire = await _open(target)
    (reference,) = (await wire.ok("reference.list"))["references"]
    assert {file["name"] for file in reference["files"]} == {
        "block.obj", "block.mtl", "west.jpg", "east.jpg", "metadata.xml",
    }  # fmt: skip
    # another picture is another mesh: the old one stays until the user loads the new one
    picture = path.with_name("west.jpg")
    picture.write_bytes(MESH.pictures["east.jpg"])
    wire = await _open(target)
    assert await _state(wire, source) == "changed" and await _tiles(wire, "realitymesh") == tiles
    await wire.ok("reference.reload", {"source_id": source})
    assert await _state(wire, source) == "ok"
    new = await _tiles(wire, "realitymesh")
    assert new[0]["picture"] != tiles[0]["picture"] and new[0]["xyz"] == tiles[0]["xyz"]
    await _step(wire, "undo")
    assert await _tiles(wire, "realitymesh") == tiles, "the earlier tiles are in this computer's cache"
    picture.unlink()
    wire = await _open(target)
    assert await _state(wire, source) == "missing"


async def test_an_embedded_mesh_travels_whole_in_the_project(monkeypatch, tmp_path):
    target, path, source, tiles = await _mesh_project(tmp_path, storage="embedded")
    shutil.rmtree(path.parent)
    _another(monkeypatch, tmp_path, "second")
    wire = await _open(target)
    assert await _state(wire, source) == "embedded"
    assert await _tiles(wire, "realitymesh") == tiles


@pytest.mark.parametrize("form", ["folder", "single"])
async def test_a_packed_mesh_opens_on_an_empty_computer(monkeypatch, tmp_path, form):
    """Two meshes whose offset files have one name: neither is placed by the other's."""
    _target, path, source, _tiles_before = await _mesh_project(tmp_path, storage="linked")
    wire = await _open(_target)
    other = write_obj(tmp_path / "other" / "yard.obj", MESH)
    text = "<ModelMetadata><SRS>EPSG:5514</SRS><SRSOrigin>-739000,-1040000,300</SRSOrigin></ModelMetadata>"
    (other.parent / "metadata.xml").write_bytes(text.encode())
    second = await _import(wire, other, "reality_mesh", storage="linked")
    await wire.ok("project.save", {"path": str(_target)})
    bounds = {item["name"]: item["bounds"] for item in (await wire.ok("realitymesh.list"))["meshes"]}
    assert bounds["yard"] != bounds["block"]
    packed = tmp_path / "out" / ("pack" if form == "folder" else "pack.coypub")
    packed.parent.mkdir()
    answer = await wire.ok("project.pack", {"path": str(packed), "form": form})
    assert not answer["left_out"]
    shutil.rmtree(path.parent)
    shutil.rmtree(other.parent)
    _another(monkeypatch, tmp_path, "second")
    wire = await _open(packed / "p.coypub" if form == "folder" else packed)
    wanted = "ok" if form == "folder" else "embedded"
    assert [await _state(wire, item) for item in (source, second)] == [wanted, wanted]
    listed = (await wire.ok("realitymesh.list"))["meshes"]
    assert {item["name"]: item["bounds"] for item in listed} == bounds
    for item in listed:
        reply = await ok(wire.session, "realitymesh.tiles", {"mesh_id": item["id"]})
        assert reply["triangles"] == MESH.triangles


async def test_a_copy_beside_the_project_keeps_two_meshes_apart(monkeypatch, tmp_path):
    wire = await _new()
    project = tmp_path / "work" / "p.coypub"
    project.parent.mkdir()
    await wire.ok("project.save", {"path": str(project)})
    first = _mesh(tmp_path / "a")
    second = write_obj(tmp_path / "b" / "yard.obj", MESH)
    text = "<ModelMetadata><SRS>EPSG:5514</SRS><SRSOrigin>-739000,-1040000,300</SRSOrigin></ModelMetadata>"
    (second.parent / "metadata.xml").write_bytes(text.encode())
    for path in (first, second):
        source = await _import(wire, path, "reality_mesh", storage="linked", place="beside")
        assert await _state(wire, source) == "ok"
    copies = sorted(p.relative_to(project.parent).as_posix() for p in project.parent.rglob("metadata.xml"))
    assert len(copies) == 2 and len({_sha(project.parent / copy) for copy in copies}) == 2
    bounds = {item["name"]: item["bounds"] for item in (await wire.ok("realitymesh.list"))["meshes"]}
    assert bounds["yard"][0] - bounds["block"][0] == pytest.approx(1000.0, abs=1e-3)


async def test_a_mesh_whose_linked_file_changed_shows_no_other_in_its_name(monkeypatch, tmp_path):
    target, path, source, _tiles_before = await _mesh_project(tmp_path, storage="linked")
    path.with_name("west.jpg").write_bytes(MESH.pictures["east.jpg"])
    mesh_store.CACHE.forget()
    shutil.rmtree(mesh_store.CACHE.root())  # the readings stay, the tiles are gone
    wire = await _open(target)
    assert await _state(wire, source) == "changed"
    (item,) = (await ok(wire.session, "realitymesh.list"))["meshes"]
    refusal = await refused(wire.session, "realitymesh.tiles", {"mesh_id": item["id"]})
    assert refusal.key == "reference.file_changed"


RACES = [
    ("pointcloud", "pointcloud", _scan, "station.las", scan_build),
    ("realitymesh", "reality_mesh", _mesh, "block.obj", mesh_build),
    ("realitymesh", "reality_mesh", _mesh, "west.jpg", mesh_build),
]


def _written_meanwhile(monkeypatch, module: Any, path: Path) -> None:
    """The surveyor saves another file at `path` while the display tiles are made."""
    if path.suffix == ".las":
        write_las(path, [station_scan(2_000, origin=(ORIGIN[0] + 500.0, ORIGIN[1], ORIGIN[2]))])
        other = path.read_bytes()
    elif path.suffix == ".obj":
        other = path.read_bytes().replace(b"\nv ", b"\nv 1")
    else:
        other = MESH.pictures["east.jpg"]
    real = module.build_job

    def job(*args: Any, **kwargs: Any) -> Any:
        path.write_bytes(other)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "build_job", job)


@pytest.mark.parametrize(("method", "kind", "make", "changing", "module"), RACES)
async def test_a_file_that_changes_while_it_is_imported_leaves_no_tiles(
    tmp_path, method, kind, make, changing, module
):
    path = make(tmp_path / "data")
    wire = await _new()
    await _import(wire, path, kind, storage="linked")
    good = await _tiles(wire, method)
    cache = KINDS[method][1]
    cache.forget()
    shutil.rmtree(cache.root())
    before = path.with_name(changing).read_bytes()
    with pytest.MonkeyPatch.context() as patch:
        _written_meanwhile(patch, module, path.with_name(changing))
        path.with_name(changing).write_bytes(before)
        wire = await _new()
        params = {
            "path": str(path),
            "kind": kind,
            "settings": {"horizontal_crs": "EPSG:5514"},
            "storage": "linked",
        }
        assert (await refused(wire.session, "import.run", params)).key == f"{method}.changed"
    assert not cache.root().exists() or list(cache.root().iterdir()) == []
    path.with_name(changing).write_bytes(before)
    wire = await _new()
    await _import(wire, path, kind, storage="linked")
    assert await _tiles(wire, method) == good


@pytest.mark.parametrize(("method", "kind", "make", "changing", "module"), RACES)
async def test_a_file_that_changes_while_its_tiles_are_made_again_leaves_none(
    tmp_path, method, kind, make, changing, module
):
    path = make(tmp_path / "data")
    wire = await _new()
    source = await _import(wire, path, kind, storage="linked")
    good = await _tiles(wire, method)
    word, cache = KINDS[method]
    (payload,) = wire.session.project.sources[source].payloads
    cache.forget()
    shutil.rmtree(cache.root())
    before = path.with_name(changing).read_bytes()
    with pytest.MonkeyPatch.context() as patch:
        _written_meanwhile(patch, module, path.with_name(changing))
        path.with_name(changing).write_bytes(before)
        said = await refused(wire.session, f"{method}.tiles", {f"{word}_id": payload})
        assert said.key == f"{method}.changed"
    assert not cache.root().exists() or list(cache.root().iterdir()) == []
    path.with_name(changing).write_bytes(before)
    assert await _tiles(wire, method) == good


@pytest.mark.parametrize(
    ("method", "kind", "make"), [("pointcloud", "pointcloud", _scan), ("realitymesh", "reality_mesh", _mesh)]
)
async def test_a_reload_of_an_unchanged_file_makes_its_tiles_again(tmp_path, method, kind, make):
    """The way out of a cache that holds other tiles than the file's."""
    wire = await _new()
    source = await _import(wire, make(tmp_path / "data"), kind, storage="linked")
    good = await _tiles(wire, method)
    cache = KINDS[method][1]
    (folder,) = cache.root().iterdir()
    was = {file.name: file.read_bytes() for file in folder.iterdir()}
    cache.forget()
    largest = max(folder.iterdir(), key=lambda file: file.stat().st_size)
    largest.write_bytes(bytes(len(was[largest.name])))  # as long as before, so nothing notices
    assert await _tiles(wire, method) != good
    await wire.ok("reference.reload", {"source_id": source})
    assert await _state(wire, source) == "ok"
    assert await _tiles(wire, method) == good
