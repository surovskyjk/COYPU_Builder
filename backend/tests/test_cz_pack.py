"""T-266 contract 4, criteria 1 and 5: the packs bundled in `coypu_design/packs/`. What holds for any pack is
proven on every one (T-287 added `cz_street`); the sections and the rule pack are the heavy-rail pack's own.

Every file loads with the app's own pack reader and loaders; the recipe builds a project holding every item,
assembly and layout rule; each section's formation edges on a straight are the pinned 3.0 m and 3.2 m of a
single track and the outer 3.2 m of a double track, and the single-track formation falls inward in a curve. A
fill deeper than 6 m breaks onto the flatter lower slope. `catalogue.bundled_packs` lists the pack, its import
copies every definition with its sources, and `rules.details` lists its limits and outlines with theirs.

The rule packs beside it (T-285), for trams and trolleybuses, load too, and each limit of the three names its
source or is typical.

The hygiene test reads every file of the bundled packs: no drive-letter or home-folder path, no e-mail,
nothing of who built it or from whose copies, nothing about redistribution, and every `sources` entry with a
reference unless it is typical.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.placement.item import load_item
from coypu_design.placement.primitives import item_mesh, volume
from coypu_design.rules import load_pack
from coypu_design.rules.details import entries
from coypu_design.sections.evaluate import CorridorDesign
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from coypu_params import load as load_definition
from coypu_server import pack_views
from coypu_server.inproc import InProcessSession
from coypu_server.recipes.runner import run_recipe
from fixtures.synthetic.check_objects import ARC_STATION, curve
from fixtures.synthetic.closed_mesh import open_edges
from fixtures.synthetic.placement import ok, refused
from fixtures.synthetic.systems import new_project
from test_checks_earthworks import ground
from test_section_daylight_sides import side_points
from test_sections import load, whole

PACKS = Path(str(resources.files("coypu_design").joinpath("packs")))
BUNDLED = sorted(folder.name for folder in PACKS.iterdir() if (folder / "README.md").is_file())
WITH_ITEMS = [name for name in BUNDLED if (PACKS / name / "items").is_dir()]
WITH_RULES = [name for name in BUNDLED if (PACKS / name / "rules").is_dir()]
ROOT = PACKS / "cz_rail"
MAX_ITEM_TRIANGLES = 2500
# What a layout rule or an assembly fills in, or follows from other values: the item's own value only draws it
# alone, so it needs no source.
FILLED_IN = {
    f"parameters/{name}"
    for name in ("bracket_drop", "closed", "drop", "length", "mast_offset", "raised", "reach", "rise", "span")
}
KINDS = ("sections", "items", "assemblies", "layouts", "rules")
SINGLE = sorted(p.name for p in (ROOT / "sections").glob("cz_hr_single_*.yaml"))
DOUBLE = sorted(p.name for p in (ROOT / "sections").glob("cz_hr_double_*.yaml"))
STATION = sorted(p.name for p in (ROOT / "sections").glob("cz_hr_station_*.yaml"))
EXACT = 1e-9


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _files(kind: str, pack: str = "cz_rail") -> list[Path]:
    return sorted((PACKS / pack / kind).glob("*.yaml"))


def _sources(relative: str) -> dict:
    """The `sources` map of the pack file `relative`, as written, to compare the app's output with."""
    return load_definition(_text(ROOT / relative), source=relative).data["sources"]


def _names(kind: str, pack: str) -> set[str]:
    return {load_definition(_text(p), source=p.name).data["name"] for p in _files(kind, pack)}


def _straight_design(design_id: str, north: float) -> AlignmentDesign:
    return AlignmentDesign(
        id=design_id,
        name=design_id,
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, north, None), PI(600.0, north, None)),
        vpis=(VPI(0.0, 200.0), VPI(600.0, 200.0)),
    )


def _section_at(name: str, line, station: float, level: float = 199.0, targets=None):
    section = load(_text(ROOT / "sections" / name), source=name)
    kw = {}
    if "other_track" in section.roles:
        kw["bindings"] = {"other_track": "t"}
    region = whole(line, section, **kw)
    design = CorridorDesign(line, (region,), targets=targets or {}, heights=ground(level))
    corridor = sweep(design, stations=np.array([station]))
    return corridor.sections[0]


def _edges(section) -> list[tuple[float, float]]:
    return sorted(
        (float(o), float(h))
        for code, o, h in zip(section.code, section.offset, section.height, strict=True)
        if code == "formation_edge"
    )


def _axis(section) -> float:
    return next(
        float(h) for code, h in zip(section.code, section.height, strict=True) if code == "formation_axis"
    )


# --- criterion 1: every file loads, the recipe builds ---------------------------------------------------


def test_the_pack_holds_every_kind_folder_and_its_recipe_and_readme():
    assert BUNDLED == ["cz_rail", "cz_street", "cz_tram", "cz_trolleybus", "example_materials"]
    assert WITH_ITEMS == ["cz_rail", "cz_street"] and WITH_RULES == ["cz_rail", "cz_tram", "cz_trolleybus"]
    for kind in KINDS:
        assert _files(kind), kind
    for pack in WITH_ITEMS:
        assert _files("items", pack) and _files("layouts", pack), pack
        assert (PACKS / pack / f"{pack}_library.recipe.yaml").is_file()


@pytest.mark.parametrize("pack", BUNDLED)
def test_every_file_loads_with_the_apps_pack_reader(pack):
    raw = pack_views.read_pack(str(PACKS / pack))
    parsed = pack_views.parse_all(raw.files)
    counts = {kind: sum(1 for item in parsed if item.kind == kind) for kind in pack_views.FOLDERS.values()}
    assert counts == {
        "section": len(_files("sections", pack)),
        "item": len(_files("items", pack)),
        "assembly": len(_files("assemblies", pack)),
        "layout": len(_files("layouts", pack)),
        "rules": len(_files("rules", pack)),
        "material": len(_files("materials", pack)),
    }
    assert raw.ignored == ()


@pytest.mark.parametrize(
    "path", [p for pack in WITH_ITEMS for p in _files("items", pack)], ids=lambda p: p.stem
)
def test_every_item_is_closed_light_and_has_an_ifc_class(path):
    item = load_item(_text(path), source=path.name)
    assert item.ifc_class
    mirrors = any(p.name == "side" and p.default in (1.0, -1.0) for p in item.parameters)
    for values in ({}, {"side": -1.0}) if mirrors else ({},):
        mesh = item_mesh(item.resolve(values))
        assert len(mesh.triangles) < MAX_ITEM_TRIANGLES
        assert open_edges(mesh) == 0
        assert volume(mesh.positions, mesh.triangles) > 0.0


@pytest.mark.parametrize(
    "path",
    [p for pack in WITH_ITEMS for kind in ("items", "layouts") for p in _files(kind, pack)],
    ids=lambda p: p.stem,
)
def test_every_number_of_an_item_or_a_layout_names_its_source(path):
    """A parameter that holds a text is an example, so it needs none."""
    data = load_definition(_text(path), source=path.name).data
    numbers = {f"parameters/{k}" for k, value in data["parameters"].items() if not isinstance(value, dict)}
    assert numbers - set(data.get("sources") or {}) <= FILLED_IN


@pytest.mark.parametrize("pack", WITH_ITEMS)
def test_the_recipe_builds_a_project_holding_every_item_assembly_and_layout_rule(pack, tmp_path):
    out = tmp_path / f"{pack}_library.coypub"
    run_recipe(PACKS / pack / f"{pack}_library.recipe.yaml", out)
    session = InProcessSession()
    try:
        session.open_project(str(out), read_only=True)
        held = {(record.kind, record.name) for record in session.project.definitions.values()}
        active = session.call("rules.list")["packs"]
    finally:
        session.close()
    for kind, folder in (("item", "items"), ("assembly", "assemblies"), ("layout", "layouts")):
        assert {(kind, name) for name in _names(folder, pack)} <= held, folder
    if _files("rules", pack):
        assert any(item["name"] == "CZ heavy rail" and "heavy_rail" in item["active_for"] for item in active)


# --- criterion 1: the pinned key points ---------------------------------------------------------------


@pytest.mark.parametrize("name", SINGLE)
def test_a_single_track_formation_has_edges_of_3_0_m_and_3_2_m_on_a_straight(name):
    """fall = 1: the formation falls to the right (negative offsets), 3.2 m on the low side."""
    line = evaluate_full(_straight_design("d", 0.0)).alignment
    section = _section_at(name, line, 300.0)
    (right, right_h), (left, left_h) = _edges(section)
    assert (left, right) == pytest.approx((3.0, -3.2), abs=EXACT)
    axis = _axis(section)
    assert left_h - axis == pytest.approx(0.05 * 3.0, abs=1e-9)
    assert right_h - axis == pytest.approx(-0.05 * 3.2, abs=1e-9)


@pytest.mark.parametrize("name", DOUBLE)
def test_a_double_track_formation_has_outer_edges_3_2_m_from_the_outer_axes_on_a_straight(name):
    main = evaluate_full(_straight_design("d", 0.0)).alignment
    other = evaluate_full(_straight_design("t", 4.0)).alignment
    section = _section_at(name, main, 300.0, targets={"t": other})
    (right, _), (left, _) = _edges(section)
    assert (right, left) == pytest.approx((-3.2, 4.0 + 3.2), abs=EXACT)


@pytest.mark.parametrize("name", SINGLE)
def test_a_single_track_formation_falls_inward_in_a_left_hand_curve(name):
    """The cross-fall turned inward by `fall_here`: in the left-hand arc of `curve()` the low side is the
    left, 3.2 m out.
    Mutant: `fall` in place of `fall_here` keeps it falling to the right."""
    section = _section_at(name, curve().alignment, ARC_STATION)
    (right, right_h), (left, left_h) = _edges(section)
    axis = _axis(section)
    assert left == pytest.approx(3.2, abs=EXACT)
    assert left_h < axis < right_h
    assert left_h - axis == pytest.approx(-0.05 * 3.2, abs=1e-9)


@pytest.mark.parametrize("name", SINGLE + DOUBLE + STATION)
def test_a_fill_deeper_than_6_m_breaks_onto_the_flatter_lower_slope(name):
    """A fill 10 m deep runs at 1:1.5 for 6 m, then at 1:1.75 to the ground."""
    main = evaluate_full(_straight_design("d", 0.0)).alignment
    other = evaluate_full(_straight_design("t", 4.0)).alignment
    section = _section_at(name, main, 300.0, level=180.0, targets={"t": other})
    for mark in ("L", "R"):
        points = side_points(section, mark)
        assert len(points) == 3, (mark, points)
        (y0, h0), (y1, h1), (y2, h2) = points
        assert h0 - h1 == pytest.approx(6.0, abs=1e-9)
        assert abs(h0 - h1) / abs(y1 - y0) == pytest.approx(1.0 / 1.5, rel=1e-9)
        assert abs(h1 - h2) / abs(y2 - y1) == pytest.approx(1.0 / 1.75, rel=1e-9)
        assert h2 == pytest.approx(180.0, abs=1e-6)


# --- the bundled pack on the wire -----------------------------------------------------------------------


async def test_the_bundled_packs_are_listed_with_their_title_description_and_folder():
    session = await new_project()
    packs = (await ok(session, "catalogue.bundled_packs"))["packs"]
    (pack,) = [item for item in packs if item["name"] == "cz_rail"]
    assert pack["title"] == "CZ heavy rail"
    assert pack["description"].startswith("Czech heavy-rail limits")
    assert Path(pack["path"]).is_absolute() and Path(pack["path"]) == ROOT
    (street,) = [item for item in packs if item["name"] == "cz_street"]  # no rule pack: from its README
    assert street["title"] == "Czech street and tram signs"
    assert street["description"].startswith("Czech road signs that go with a tram line")
    assert Path(street["path"]) == PACKS / "cz_street"


async def test_importing_the_bundled_pack_brings_every_definition_with_its_sources():
    session = await new_project()
    path = (await ok(session, "catalogue.bundled_packs"))["packs"][0]["path"]
    await ok(session, "catalogue.import_pack", {"path": path, "activate": True})
    listed = {item["name"]: item for item in (await ok(session, "section.list"))["sections"]}
    single = listed["cz_hr_single_60e2_b91s1"]
    written = _sources("sections/cz_hr_single_60e2_b91s1.yaml")["ballast_slope"]
    expected = {"ref": written["ref"], "typical": False, "note": written["note"]}
    assert single["sources"]["ballast_slope"] == expected
    assert written["ref"] and written["note"] == "the ballast bed's slopes 1:1.25"
    assert single["sources"]["sleeper_height"]["typical"] is True
    entries = {item["name"]: item for item in (await ok(session, "catalogue.list"))["entries"]}
    post = {p["name"]: p for p in entries["cz_km_post"]["parameters"]}
    post_radius = _sources("items/cz_km_post.yaml")["parameters/post_radius"]
    post_ref = post_radius if isinstance(post_radius, str) else post_radius["ref"]
    assert post["post_radius"]["source"]["ref"] == post_ref
    assert post["post_radius"]["source"]["ref"]
    assert post["board_width"]["source"] == {"ref": "", "typical": True, "note": ""}
    packs = (await ok(session, "rules.list"))["packs"]
    (cz,) = [item for item in packs if item["name"] == "CZ heavy rail"]
    assert list(cz["active_for"]) == ["heavy_rail"]
    details = await ok(session, "rules.details", {"hash": cz["hash"]})
    limits = {item["key"]: item for item in details["limits"]}
    assert limits["cant.max"]["text"] == "150 mm" and limits["cant.max"]["value"] == 150.0
    assert limits["cant.max"]["unit"] == "mm"
    cant = _sources("rules/cz_heavy_rail.yaml")["cant.max"]
    assert limits["cant.max"]["source"]["ref"] == (cant if isinstance(cant, str) else cant["ref"])
    assert limits["cant.max"]["source"]["ref"] and not limits["cant.max"]["source"]["typical"]
    assert limits["catenary.stagger_m"]["source"]["typical"] is True
    assert limits["gauge.default"]["value"] is None and limits["gauge.default"]["text"] == "ep_2_2_45"
    assert limits["x_cess_min"]["value"] == pytest.approx(0.55) and limits["x_cess_min"]["unit"] == "m"
    gauges = {item["name"]: item for item in details["gauges"]}
    assert set(gauges) == {"ep_2_2_45", "ep_2_2_gic3", "ep_2_5_45", "ep_2_5_gic3", "ep_3_0"}
    assert gauges["ep_2_2_45"]["default"] is True and gauges["ep_2_2_45"]["points"] == 10
    assert "read off the dimensioned drawing" in gauges["ep_3_0"]["source"]["ref"]


async def test_the_details_of_a_built_in_pack_list_its_limits_without_sources():
    session = await new_project()
    packs = (await ok(session, "rules.list"))["packs"]
    example = next(item for item in packs if item["source"] == "builtin")
    details = await ok(session, "rules.details", {"hash": example["hash"]})
    assert details["source"] == "builtin" and details["limits"]
    assert all(item["source"] is None for item in details["limits"])


async def test_the_details_of_an_unknown_pack_are_refused_with_its_key():
    session = await new_project()
    error = await refused(session, "rules.details", {"hash": "0" * 64})
    assert error.code.name == "NOT_FOUND" and error.key == "gauge.unknown_pack"


# --- criterion 5: hygiene -------------------------------------------------------------------------------

FORBIDDEN = (
    (re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]"), "a drive-letter path"),
    (re.compile(r"(?i)\\\\users\\\\|/users/|/home/|%userprofile%|%appdata%|~[\\/]"), "a home-folder path"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "an e-mail address"),
    (re.compile(r"(?i)user's own|users' own|own copies|own sources"), "who built it or from whose copies"),
    (re.compile(r"(?i)redistribut"), "a word about redistribution"),
)


def png_chunks(data: bytes) -> set[str]:
    """The kinds of chunk in a PNG file."""
    assert data.startswith(bytes((0x89,)) + b"PNG")
    found, at = set(), 8
    while at < len(data):
        found.add(data[at + 4 : at + 8].decode("ascii"))
        at += 12 + int.from_bytes(data[at : at + 4], "big")
    return found


@pytest.mark.parametrize(
    "path", sorted(p for p in PACKS.rglob("*") if p.is_file() and p.suffix != ".pyc"), ids=lambda p: p.name
)
def test_no_file_of_the_pack_holds_a_path_an_e_mail_or_who_built_it(path):
    if path.suffix == ".png":  # a picture says something only in its text chunks: it has none
        assert png_chunks(path.read_bytes()) <= {"IHDR", "PLTE", "gAMA", "sRGB", "pHYs", "IDAT", "IEND"}
        return
    text = _text(path)
    for pattern, what in FORBIDDEN:
        found = pattern.search(text)
        assert found is None, f"{path.name} holds {what}: {found.group(0) if found else ''}"
    assert "\r" not in text


@pytest.mark.parametrize("path", sorted(PACKS.rglob("*.yaml")), ids=lambda p: p.name)
def test_every_sources_entry_has_a_reference_unless_it_is_typical(path):
    data = load_definition(_text(path), source=path.name).data
    for key, entry in (data.get("sources") or {}).items():
        if isinstance(entry, str):
            assert entry.strip(), key
            continue
        assert entry.get("typical") is True or str(entry.get("ref", "")).strip(), (path.name, key)


@pytest.mark.parametrize("name", WITH_RULES)
def test_every_limit_of_a_bundled_rule_pack_names_its_source_or_is_typical(name):
    (path,) = _files("rules", name)
    pack = load_pack(_text(path), source=path.name)
    assert pack.name.startswith("CZ ")
    assert not [entry.key for entry in entries(pack, _text(path)) if entry.source is None]


def test_the_hygiene_patterns_catch_what_they_name():
    upper, lower = chr(ord("A") + 2), chr(ord("a") + 3)
    for sample in (
        upper + ":/x",
        lower + ":" + chr(92) + "data",
        "/".join(("", "home", "someone")),
        "someone@example.org",
        "user's own",
        "redistribution",
    ):
        assert any(pattern.search(sample) for pattern, _ in FORBIDDEN), sample
