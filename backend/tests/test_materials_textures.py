"""T-278 criterion 1: materials with textures on the backend.

An image is refused for its type, its size, its sides or a broken file, and kept unchanged, once by its
content, without its path. A material is imported from a file or a folder, changed, put in place of a material
name or on one object, and removed; each is one undo step. The project file and a catalogue pack carry
materials with their images. The example images are what their tool makes."""

from __future__ import annotations

import hashlib
import shutil
import struct
import sys
import zlib
from pathlib import Path

import pytest

from coypu_design.materials import Material, image_ref, inspect_image, load_material, material_text
from coypu_design.materials.images import role_of_name
from coypu_document import settings as project_settings
from coypu_kernel.messages import MessageError
from coypu_params.errors import DefinitionError
from coypu_server import material_views, source_views
from coypu_server.session import Session
from fixtures.synthetic.placement import call, ok, refused, saved
from fixtures.synthetic.systems import new_project

ROOT = Path(__file__).resolve().parents[2]
CREDIT = {"licence": "CC0-1.0", "source": "drawn for this test"}


# --- images made here ---------------------------------------------------------------------------------------


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width: int = 4, height: int = 4, shade: int = 90, rows: int | None = None) -> bytes:
    """A grey 8-bit PNG; `rows` packs another number of rows than the header says."""
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    data = (b"\x00" + bytes([shade]) * width) * (height if rows is None else rows)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(data))
        + _chunk(b"IEND", b"")
    )


def jpeg(width: int = 640, height: int = 480, frame: int = 0xC0) -> bytes:
    """The segments of a JPEG, with pixels that are only a stand-in: the backend does not decode them."""

    def segment(marker: int, body: bytes) -> bytes:
        return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body

    header = struct.pack(">BHHB", 8, height, width, 3) + bytes(9)
    return (
        b"\xff\xd8"
        + segment(0xE0, b"JFIF\x00")
        + segment(frame, header)
        + segment(0xDA, bytes(10))
        + b"\x12\x34\xff\xd9"
    )


def write(folder: Path, name: str, data: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    return path


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def imported(session: Session, path: Path, **more) -> dict:
    return await ok(session, "material.import", {"path": str(path), **CREDIT, **more})


async def listed(session: Session) -> dict[str, dict]:
    return {item["name"]: item for item in (await ok(session, "material.list"))["materials"]}


async def placed(session: Session) -> str:
    """A placed object's id."""
    params = {
        "placement": {"kind": "world", "e": -768300.0, "n": -1030500.0, "h": 200.0, "yaw": 0.0},
        "parameters": {},
    }
    entries = (await ok(session, "catalogue.list"))["entries"]
    worldly = [e for e in entries if e["definition"] == "item" and e["anchoring"] == "world"]
    params["ref"] = worldly[0]["sha256"]
    return (await ok(session, "object.place", params))["object_id"]


async def object_materials(session: Session, object_id: str) -> dict[str, str]:
    return (await ok(session, "object.get", {"id": object_id}))["object"]["materials"]


# --- the images' checks -------------------------------------------------------------------------------------


def test_a_png_and_a_jpeg_give_their_type_and_dimensions():
    found = inspect_image(png(7, 5))
    assert (found.media_type, found.width, found.height) == ("image/png", 7, 5)
    found = inspect_image(jpeg(640, 480))
    assert (found.media_type, found.width, found.height) == ("image/jpeg", 640, 480)


def test_a_wrong_checksum_and_a_missing_end_are_broken():
    good = png()
    flipped = bytearray(good)
    flipped[45] ^= 0xFF
    for data in (bytes(flipped), good[:-12], good[:30], jpeg()[:-2], jpeg()[:12]):
        with pytest.raises(MessageError) as refusal:
            inspect_image(data)
        assert refusal.value.key == "material.image_broken"


@pytest.mark.parametrize("rows", [3, 5, 200_000])
def test_a_png_whose_data_does_not_fill_its_pixels_is_broken(rows):
    """Too few rows, one too many, and a small file that unpacks to far more than its pixels."""
    with pytest.raises(MessageError) as refusal:
        inspect_image(png(4, 4, rows=rows))
    assert refusal.value.key == "material.image_broken"


@pytest.mark.parametrize(
    ("data", "key"),
    [
        (b"GIF89a" + bytes(40), "material.image_type"),
        (b"", "material.image_type"),
        (png(4097, 1), "material.image_side"),
        (jpeg(100, 5000), "material.image_side"),
        (png() + bytes(16_000_000), "material.image_too_large"),
        (jpeg(frame=0xC3), "material.image_broken"),
    ],
    ids=["gif", "empty", "wide", "tall", "heavy", "lossless"],
)
async def test_an_import_refuses_the_image_and_keeps_nothing(tmp_path, data, key):
    session = await new_project()
    path = write(tmp_path, "wall.png", data)
    before = session.project.revision
    error = await refused(session, "material.import", {"path": str(path), **CREDIT})
    assert error.key == key
    assert (await refused(session, "material.inspect", {"path": str(path)})).key == key
    assert session.project.revision == before
    assert await listed(session) == {}


def test_a_name_gives_the_image_its_role():
    assert role_of_name("red_brick_color") == ("red_brick", "colour")
    assert role_of_name("Bricks-Normal") == ("Bricks", "normal")
    assert role_of_name("bricks_ROUGHNESS") == ("bricks", "roughness")
    assert role_of_name("normal") == ("", "normal")
    assert role_of_name("wall_2") == ("wall_2", None)


# --- the definition -----------------------------------------------------------------------------------------


def test_the_canonical_text_reads_back_as_the_same_material():
    material = Material(
        name='Bricks "red": 1 # not a comment',
        licence="CC0-1.0",
        source="žluťoučký kůň",
        base_colour=(1.0, 0.5, 0.25),
        roughness=0.75,
        metallic=0.125,
        opacity=0.5,
        glow=2.0,
        images={"colour": image_ref("a" * 64), "roughness": image_ref("b" * 64)},
        size_m=0.25,
        mapping="surface",
    )
    text = material_text(material)
    assert load_material(text) == material
    assert material_text(load_material(text)) == text


@pytest.mark.parametrize(
    "change",
    [
        "size_m: 0",
        "size_m: 1001",
        "mapping: sideways",
        "opacity: 1.5",
        "images: {colour: /pictures/wall.png}",
        "images: {height: texture:" + "a" * 64 + "}",
        "folder: x",
    ],
)
def test_a_definition_with_a_bad_value_does_not_load(change):
    text = "schema: coypu/material/1\nname: x\nlicence: CC0-1.0\nsource: made here\n"
    assert load_material(text).mapping == "world"
    with pytest.raises(DefinitionError):
        load_material(text + change + "\n")


# --- import, blobs, undo ------------------------------------------------------------------------------------


async def test_a_folder_is_one_material_with_its_images_by_role_and_no_path(tmp_path):
    folder = tmp_path / "secret_folder"
    data = {"color": png(shade=10), "normal": png(shade=20), "roughness": jpeg(8, 8)}
    write(folder, "red_brick_color.png", data["color"])
    write(folder, "red_brick_normal.png", data["normal"])
    write(folder, "red_brick_roughness.jpg", data["roughness"])
    write(folder, "readme.png", png())
    session = await new_project()
    seen = await ok(session, "material.inspect", {"path": str(folder)})
    assert seen["name"] == "red brick" and list(seen["ignored"]) == ["readme.png"]
    assert [item["role"] for item in seen["images"]] == ["colour", "normal", "roughness"]
    reply = await imported(session, folder, size_m=1.5)
    assert reply["stored"] is True and reply["name"] == "red brick"
    (item,) = (await listed(session)).values()
    assert item["size_m"] == 1.5 and item["roughness"] == 1.0
    assert [image["sha256"] for image in item["images"]] == [sha(value) for value in data.values()]
    path = tmp_path / "saved.coypub"
    await saved(session, path)
    assert b"secret_folder" not in path.read_bytes()


async def test_two_images_for_one_role_are_refused(tmp_path):
    write(tmp_path, "a_color.png", png(shade=1))
    write(tmp_path, "b_color.png", png(shade=2))
    error = await refused(await new_project(), "material.inspect", {"path": str(tmp_path)})
    assert error.key == "material.two_for_role"
    assert error.message_args["role"] == "colour"


async def test_an_image_two_materials_use_is_kept_once_and_unchanged(tmp_path):
    data = png(9, 3)
    path = write(tmp_path, "wall.png", data)
    session = await new_project()
    await imported(session, path, name="Wall")
    second = await imported(session, path, name="Wall", size_m=2.0)
    assert second["name"] == "Wall 2"  # a name in use gets a number
    again = await imported(session, path, name="Wall")
    assert again["stored"] is False
    rows = (await saved(session, tmp_path / "one.coypub"))["blob"]
    kept = [row for row in rows if row[0] == image_ref(sha(data))]
    assert len(kept) == 1 and data in kept[0]


@pytest.mark.parametrize("field", ["licence", "source"])
async def test_a_material_needs_its_licence_and_its_source(tmp_path, field):
    path = write(tmp_path, "wall.png", png())
    error = await refused(await new_project(), "material.import", {"path": str(path), **CREDIT, field: "  "})
    assert error.key == "material.value"


async def test_the_image_comes_back_in_parts(tmp_path, monkeypatch):
    data = png(40, 40)
    session = await new_project()
    await imported(session, write(tmp_path, "wall.png", data))
    monkeypatch.setattr(material_views, "PART_BYTES", 50)
    first, _blobs = await call(session, "material.image", {"sha256": sha(data)})
    assert first["parts"] == -(-len(data) // 50) and first["parts"] > 1
    got = b""
    for part in range(first["parts"]):
        _reply, blobs = await call(session, "material.image", {"sha256": sha(data), "part": part})
        got += blobs["data"].tobytes()
    assert got == data
    past = {"sha256": sha(data), "part": first["parts"]}
    assert (await refused(session, "material.image", past)).key == "material.image_part"
    assert (await refused(session, "material.image", {"sha256": "0" * 64})).key == "material.unknown_image"


# --- where a material goes ----------------------------------------------------------------------------------


async def test_an_override_is_one_undo_step_and_survives_the_project_file(tmp_path):
    session = await new_project()
    path = write(tmp_path, "stones.png", png())
    first = (await imported(session, path))["sha256"]
    reply = await ok(session, "material.use", {"name": "ballast", "sha256": first})
    assert reply["overrides"] == {"ballast": first}
    entries = len((await ok(session, "history.list"))["entries"])
    await ok(session, "material.use", {"name": "asphalt", "sha256": first})
    assert len((await ok(session, "history.list"))["entries"]) == entries + 1
    await ok(session, "history.undo")
    state = await ok(session, "material.list")
    assert state["overrides"] == {"ballast": first}
    assert list(state["materials"][0]["names"]) == ["ballast"]
    target = tmp_path / "kept.coypub"
    await saved(session, target)
    shutil.rmtree(path.parent) if path.parent != tmp_path else path.unlink()
    opened = Session(session_id="again", expected_token=None, hello_received=True)
    await ok(opened, "project.open", {"path": str(target)})
    assert (await ok(opened, "material.list")) | {"revision": 0} == state | {"revision": 0}
    _reply, blobs = await call(opened, "material.image", {"sha256": sha(png())})
    assert blobs["data"].tobytes() == png()
    await ok(session, "material.use", {"name": "ballast", "sha256": None})
    assert project_settings.MATERIALS not in session.project.settings


async def test_an_objects_own_material_is_one_undo_step(tmp_path):
    session = await new_project()
    first = (await imported(session, write(tmp_path, "a.png", png())))["sha256"]
    object_id = await placed(session)
    data = session.project.design[object_id].data
    assert '"materials"' not in data  # an object without one is written as before
    reply = await ok(session, "object.set_material", {"ids": [object_id], "sha256": first})
    assert list(reply["ids"]) == [object_id]
    assert await object_materials(session, object_id) == {"*": first}
    await ok(session, "object.set_material", {"ids": [object_id], "sha256": first, "name": "steel"})
    assert await object_materials(session, object_id) == {"*": first, "steel": first}
    await ok(session, "history.undo")
    assert await object_materials(session, object_id) == {"*": first}
    await ok(session, "object.set_material", {"ids": [object_id], "sha256": None})
    assert session.project.design[object_id].data == data


async def test_a_change_moves_every_use_and_removing_clears_them_in_one_step_each(tmp_path):
    session = await new_project()
    old = (await imported(session, write(tmp_path, "a.png", png())))["sha256"]
    object_id = await placed(session)
    await ok(session, "material.use", {"name": "ballast", "sha256": old})
    await ok(session, "object.set_material", {"ids": [object_id], "sha256": old})
    new = (await ok(session, "material.set", {"sha256": old, "size_m": 3.0, "name": "Big stones"}))["sha256"]
    assert new != old and old not in session.project.definitions
    (item,) = (await listed(session)).values()
    assert (item["sha256"], item["size_m"], item["name"]) == (new, 3.0, "Big stones")
    assert list(item["names"]) == ["ballast"] and item["objects"] == 1
    assert await object_materials(session, object_id) == {"*": new}
    await ok(session, "history.undo")
    assert await object_materials(session, object_id) == {"*": old}
    removed = await ok(session, "material.remove", {"sha256": old})
    assert list(removed["names"]) == ["ballast"] and removed["objects"] == 1
    state = await ok(session, "material.list")
    assert not state["materials"] and state["overrides"] == {}
    assert await object_materials(session, object_id) == {}
    await ok(session, "history.undo")
    state = await ok(session, "material.list")
    assert state["overrides"] == {"ballast": old} and state["materials"][0]["objects"] == 1


async def test_refused_uses_change_nothing(tmp_path):
    session = await new_project()
    held = (await imported(session, write(tmp_path, "a.png", png()), name="A"))["sha256"]
    await imported(session, tmp_path / "a.png", name="B")
    before = session.project.revision
    missing = "0" * 64
    use = {"name": "ballast", "sha256": missing}
    assert (await refused(session, "material.use", use)).key == "material.unknown"
    bad = {"name": "two\nlines", "sha256": held}
    assert (await refused(session, "material.use", bad)).key == "material.surface_name"
    setting = {"key": "materials.map", "value": {"ballast": missing}}
    assert (await refused(session, "project.set_setting", setting)).key == "material.unknown"
    setting = {"key": "materials.map", "value": {"ballast": "x"}}
    assert (await refused(session, "project.set_setting", setting)).key == "setting.bad_value"
    taken = {"sha256": held, "name": "B"}
    assert (await refused(session, "material.set", taken)).key == "material.name_taken"
    assert (await refused(session, "material.set", {"sha256": held, "size_m": 0.0})).key == "material.value"
    assert session.project.revision == before


# --- packs --------------------------------------------------------------------------------------------------


def _pack(folder: Path, size: float = 1.0) -> Path:
    write(folder / "materials" / "images", "wall_color.png", png(shade=55))
    text = (
        "schema: coypu/material/1\nname: Wall\nimages: {colour: images/wall_color.png}\n"
        f"size_m: {size}\nlicence: CC0-1.0\nsource: made here\n"
    )
    write(folder / "materials", "wall.yaml", text.encode())
    return folder


async def test_a_pack_brings_its_materials_with_their_images(tmp_path):
    session = await new_project()
    folder = _pack(tmp_path / "pack")
    write(folder / "materials", "spare.png", png())
    seen = await ok(session, "catalogue.inspect_pack", {"path": str(folder)})
    assert {item["kind"]: item["count"] for item in seen["counts"]}["material"] == 1
    assert list(seen["ignored"]) == ["materials/spare.png"]
    await ok(session, "catalogue.import_pack", {"path": str(folder)})
    (item,) = (await listed(session)).values()
    assert item["images"][0]["sha256"] == sha(png(shade=55))
    again = await ok(session, "catalogue.inspect_pack", {"path": str(folder)})
    assert again["held"] == 1 and not again["conflicts"]


async def test_replacing_a_material_from_a_pack_moves_its_uses(tmp_path):
    session = await new_project()
    await ok(session, "catalogue.import_pack", {"path": str(_pack(tmp_path / "one"))})
    old = (await listed(session))["Wall"]["sha256"]
    await ok(session, "material.use", {"name": "concrete", "sha256": old})
    params = {"path": str(_pack(tmp_path / "two", size=4.0)), "conflicts": {"material/Wall": "replace"}}
    await ok(session, "catalogue.import_pack", params)
    (item,) = (await listed(session)).values()
    assert item["size_m"] == 4.0 and list(item["names"]) == ["concrete"]
    params["conflicts"] = {"material/Wall": "rename"}
    params["path"] = str(_pack(tmp_path / "three", size=5.0))
    await ok(session, "catalogue.import_pack", params)
    assert sorted(await listed(session)) == ["Wall", "Wall_2"]


@pytest.mark.parametrize("name", ["../wall.png", "images/other.png"])
async def test_a_pack_whose_material_names_no_image_of_it_is_refused(tmp_path, name):
    folder = _pack(tmp_path / "pack")
    write(tmp_path, "wall.png", png())
    file = folder / "materials" / "wall.yaml"
    file.write_bytes(file.read_bytes().replace(b"images/wall_color.png", name.encode()))
    error = await refused(await new_project(), "catalogue.import_pack", {"path": str(folder)})
    assert error.key == "pack.invalid_file"


async def test_the_example_materials_import_from_the_bundled_packs():
    session = await new_project()
    packs = {item["name"]: item for item in (await ok(session, "catalogue.bundled_packs"))["packs"]}
    pack = packs["example_materials"]
    assert pack["title"] == "Example materials" and pack["description"].startswith("Six materials")
    await ok(session, "catalogue.import_pack", {"path": pack["path"]})
    held = await listed(session)
    assert len(held) == 6 and {item["licence"] for item in held.values()} == {"CC0-1.0"}
    assert all(item["images"][0]["bytes"] < 200_000 for item in held.values())


def test_the_example_images_are_what_their_tool_makes():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import make_example_textures as tool
    finally:
        sys.path.pop(0)
    folder = source_views.packs_root() / "example_materials" / "materials" / "images"
    for name in ("concrete", "bricks"):
        assert (folder / f"{name}_color.png").read_bytes() == tool.build(name), name


async def test_a_history_with_an_imported_material_is_no_recipe(tmp_path):
    """The project keeps the images and not the file they came from, so the step could not run again."""
    session = await new_project()
    await imported(session, write(tmp_path, "wall.png", png()))
    error = await refused(session, "history.export_recipe", {"path": str(tmp_path / "out" / "r.yaml")})
    assert error.key == "recipe.file_unavailable"
    assert error.message_args["method"] == "material.import"
