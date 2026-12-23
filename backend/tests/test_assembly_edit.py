"""T-194: the assembly editor's backend, `assembly.preview`, `assembly.edit` and `assembly.format`.

Criterion 1 (the starter built by edits formats to the starter byte for byte, with its hash), criterion 2
(a comment and an unusual key order survive an add and a remove of another part, every untouched line
byte-identical), criterion 3's transform (`T_parent · P · own⁻¹` to 1e-12), criterion 4 (a cycle, an unknown
point, a bad expression and one part over the cap are refused with their keys) and the 10 ms preview budget of
criterion 6. Also the mutants 'assembly.edit reformatting untouched lines' and 'rotation about the wrong
axis'.
"""

from __future__ import annotations

import difflib
import hashlib
import math
import statistics
import time
from importlib import resources

import numpy as np
import pytest

from coypu_design.placement import assembly_text, errors
from coypu_design.placement.assembly import flatten_full, load_any
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix, rotation
from coypu_server import assembly_editor, placement_catalogue
from coypu_server.session import Session
from fixtures.synthetic.placement import call, ok, refused

PREVIEW_BUDGET_MS = 10.0
GODOT_AXES = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])

NEW_ASSEMBLY = (
    "schema: coypu/assembly/1\nname: new_assembly\nparts: []\nlicence: CC0-1.0\nattribution: the author\n"
)
"""The text "New assembly…" opens (client/addons/coypu_library/assembly_editor/assembly_editor.gd)."""


def _catalogue_text(name: str) -> str:
    folder = resources.files("coypu_design.placement") / "catalogue"
    return (folder / f"{name}.yaml").read_bytes().decode("utf-8")


STARTER = _catalogue_text("catenary_mast_assembly")


def _resolver():
    folder = resources.files("coypu_design.placement") / "catalogue"
    loaded = [load_any(path.read_bytes().decode(), source=path.name) for path in folder.iterdir()]
    by_name = {("item" if isinstance(d, Item) else "assembly", d.name): d for d in loaded}

    def resolve(kind: str, ref: str):
        found = by_name.get((kind, ref))
        if found is None:
            raise PlacementError(errors.MISSING_PART, f"no {kind} '{ref}'", ref=ref)
        return found.sha256, found

    return resolve


async def _session() -> Session:
    session = Session(session_id="assembly", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    return session


async def _edit(session: Session, text: str, **op) -> str:
    return (await ok(session, "assembly.edit", {"text": text, "op": op}))["text"]


def _changed_lines(before: str, after: str) -> tuple[list[str], list[str]]:
    """The lines `after` drops from `before` and the lines it adds, line by line."""
    dropped: list[str] = []
    added: list[str] = []
    for line in difflib.ndiff(before.splitlines(keepends=True), after.splitlines(keepends=True)):
        if line.startswith("- "):
            dropped.append(line[2:])
        elif line.startswith("+ "):
            added.append(line[2:])
    return dropped, added


# --- the canonical text -------------------------------------------------------------------------------------


def test_the_starter_is_its_own_canonical_text():
    assert assembly_text.format_text(STARTER) == STARTER


MESSY = """# kept above everything
schema: coypu/assembly/1
licence: CC0-1.0
parameters:
    h: 9.50 m
    k: 1.50
parts:
  - item: foundation_block   # the root
    name: base
  - attach: {point: base,   to: base.top, rotation: 15.0}
    parameters: {height: h}
    item: catenary_mast_h
    name: mast
attribution: someone   # who
name: messy
"""


def test_format_puts_the_keys_in_schema_order_writes_short_numbers_and_keeps_comments():
    canonical = assembly_text.format_text(MESSY)
    assert canonical == (
        "# kept above everything\n"
        "schema: coypu/assembly/1\n"
        "name: messy\n"
        "parameters:\n"
        "  h: 9.50 m\n"
        "  k: 1.5\n"
        "parts:\n"
        "  - name: base\n"
        "    item: foundation_block   # the root\n"
        "  - name: mast\n"
        "    item: catenary_mast_h\n"
        "    parameters:\n"
        "      height: h\n"
        "    attach:\n"
        "      to: base.top\n"
        "      point: base\n"
        "      rotation: 15.0\n"
        "licence: CC0-1.0\n"
        "attribution: someone   # who\n"
    )
    assert assembly_text.format_text(canonical) == canonical
    assert "\r" not in canonical


# --- criterion 2: edits keep every untouched line -----------------------------------------------------------

EDITED_BY_HAND = """# a hand-written assembly: keep this comment
schema: coypu/assembly/1
name: hand_made
licence: CC0-1.0
parameters:
  mast_height:   8 m
parts:
  - item: foundation_block   # the root comes first
    name: foundation
  # the mast, with its keys in an unusual order
  - attach: {point: base,  to: foundation.top}
    parameters: {height: mast_height}
    name: mast
    item: catenary_mast_h
  - name: post
    item: signal_post
    attach:
        to: foundation.top
        point: base
  # this comment is about the cantilever below
  - name: cantilever
    item: cantilever_simple
    attach:
      to: mast.bracket
      point: root
attribution: someone
"""


async def test_a_comment_and_an_unusual_key_order_survive_an_add_and_a_remove_of_another_part():
    """Criterion 2. The text uses forms the writer would normalise (flow spacing, a four-space indent, the
    spaces after a colon), so a reformatted line shows. The add changes only the lines it adds; the remove
    drops only the post's lines. Kills the mutant 'assembly.edit reformatting untouched lines'."""
    session = await _session()
    added = await _edit(
        session,
        EDITED_BY_HAND,
        kind="add_part",
        ref="insulator_simple",
        parent="cantilever",
        parent_point="a",
        own_point="base",
    )
    dropped, new = _changed_lines(EDITED_BY_HAND, added)
    assert dropped == []
    assert new == [
        "  - name: insulator_simple\n",
        "    item: insulator_simple\n",
        "    attach:\n",
        "      to: cantilever.a\n",
        "      point: base\n",
    ]
    removed = await _edit(session, added, kind="remove_part", name="post")
    dropped, new = _changed_lines(added, removed)
    assert new == []
    assert dropped == [
        "  - name: post\n",
        "    item: signal_post\n",
        "    attach:\n",
        "        to: foundation.top\n",
        "        point: base\n",
    ]
    for line in ("# a hand-written assembly: keep this comment\n", "  mast_height:   8 m\n"):
        assert line in removed
    assert "  # this comment is about the cantilever below\n  - name: cantilever\n" in removed
    assert "  - attach: {point: base,  to: foundation.top}\n" in removed


async def test_a_removed_part_takes_its_own_comment_and_leaves_the_next_ones():
    session = await _session()
    text = await _edit(session, EDITED_BY_HAND, kind="remove_part", name="cantilever")
    assert "this comment is about the cantilever" not in text
    assert "  # the mast, with its keys in an unusual order\n" in text
    dropped, new = _changed_lines(EDITED_BY_HAND, text)
    assert new == [] and len(dropped) == 6


async def test_set_rotation_parameter_and_rename_change_only_their_lines():
    session = await _session()
    turned = await _edit(session, EDITED_BY_HAND, kind="set_rotation", name="cantilever", about_deg=375.0)
    assert _changed_lines(EDITED_BY_HAND, turned) == ([], ["      rotation: 15\n"])
    back = await _edit(session, turned, kind="set_rotation", name="cantilever", about_deg=0.0)
    assert back == EDITED_BY_HAND
    taller = await _edit(
        session, EDITED_BY_HAND, kind="set_parameter", name="", key="mast_height", value="9 m"
    )
    assert _changed_lines(EDITED_BY_HAND, taller) == (["  mast_height:   8 m\n"], ["  mast_height: 9 m\n"])
    renamed = await _edit(session, EDITED_BY_HAND, kind="rename", name="mast", to="pole")
    dropped, new = _changed_lines(EDITED_BY_HAND, renamed)
    assert dropped == ["    name: mast\n", "      to: mast.bracket\n"]
    assert new == ["    name: pole\n", "      to: pole.bracket\n"]


# --- criterion 1: the starter built by edits ----------------------------------------------------------------

HEADER = STARTER[: STARTER.index("schema:")]


STARTER_PARAMETERS = [
    ("", "mast_offset", "3 m"),
    ("", "wire_offset", "mast_offset"),
    ("", "contact_height", "5.5 m"),
    ("", "system_height", "1.4 m"),
    ("", "ground_drop", "0.6 m"),
    ("", "mast_height", "contact_height + system_height + 0.5 m + ground_drop"),
    ("", "reach", "wire_offset - 0.15 m"),
    ("foundation", "top_level", "-ground_drop"),
    ("mast", "height", "mast_height"),
    ("mast", "bracket_drop", "mast_height - ground_drop - contact_height - system_height"),
    ("cantilever", "reach", "reach"),
    ("cantilever", "system_height", "system_height"),
]
"""The starter's own parameters (part ""), then what its parts take: (part, parameter, text)."""


async def build_the_starter(session: Session) -> str:
    """The editor's steps: the template, each part dropped on its parent's point (named by default, then
    renamed in the tree), the parameters typed in the grid, and the header typed in the text tab."""
    text = NEW_ASSEMBLY
    drops = [
        ("foundation_block", "", "", ""),
        ("catenary_mast_h", "foundation_block", "top", "base"),
        ("cantilever_simple", "catenary_mast_h", "bracket", "root"),
        ("insulator_simple", "cantilever_simple", "a", "base"),
        ("insulator_simple", "cantilever_simple", "b", "base"),
    ]
    for ref, parent, parent_point, own_point in drops:
        text = await _edit(
            session,
            text,
            kind="add_part",
            ref=ref,
            parent=parent,
            parent_point=parent_point,
            own_point=own_point,
        )
    names = [
        ("foundation_block", "foundation"),
        ("catenary_mast_h", "mast"),
        ("cantilever_simple", "cantilever"),
        ("insulator_simple", "insulator_a"),
        ("insulator_simple_2", "insulator_b"),
    ]
    for old, new in names:
        text = await _edit(session, text, kind="rename", name=old, to=new)
    for name, key, value in STARTER_PARAMETERS:
        text = await _edit(session, text, kind="set_parameter", name=name, key=key, value=value)
    text = await _edit(session, text, kind="set_rotation", name="cantilever", about_deg=15.0)
    text = await _edit(session, text, kind="set_rotation", name="cantilever", about_deg=0.0)
    text = HEADER + text.replace(
        "name: new_assembly\n",
        "name: catenary_mast_assembly\n"
        "description: A foundation, an H-section mast, a cantilever and two insulators, "
        "sized to reach the contact wire.\n",
    ).replace("attribution: the author\n", "attribution: COYPU Builder project\n")
    return text


async def test_the_starter_built_in_the_editor_saves_to_the_starter_byte_for_byte():
    """Criterion 1 on the backend's side (the client's drops are `client/tests/integration/
    test_assembly_editor_live.gd`): the saved canonical text equals `assembly.format` of the starter, and its
    hash equals the starter's; `catalogue.import` keeps it under that hash."""
    session = await _session()
    built = await build_the_starter(session)
    saved = await ok(session, "assembly.format", {"text": built})
    starter = await ok(session, "assembly.format", {"text": STARTER})
    assert saved["text"].encode("utf-8") == starter["text"].encode("utf-8") == STARTER.encode("utf-8")
    builtin = placement_catalogue.builtin_by_name("assembly", "catenary_mast_assembly")
    assert builtin is not None
    assert saved["sha256"] == hashlib.sha256(STARTER.encode("utf-8")).hexdigest() == builtin.record.sha256
    imported = await ok(session, "catalogue.import", {"text": saved["text"]})
    assert imported["sha256"] == builtin.record.sha256


# --- criterion 3: where a part goes, and its turn -----------------------------------------------------------


async def test_a_cantilever_added_at_the_bracket_sits_at_t_parent_p_own_inverse():
    """Criterion 3's transform: the cantilever added at the mast's bracket is placed so its root lies on the
    bracket, `T = T_mast · P_bracket · P_root⁻¹`, to 1e-12."""
    session = await _session()
    text = await build_the_starter(session)
    flat = flatten_full(assembly_text.parse(text).assembly, None, _resolver())
    mast = next(instance for instance in flat.instances if instance.part == "mast")
    cantilever = next(instance for instance in flat.instances if instance.part == "cantilever")
    resolve = _resolver()
    _sha, mast_item = resolve("item", "catenary_mast_h")
    _sha, cantilever_item = resolve("item", "cantilever_simple")
    bracket = as_matrix(mast_item.resolve({"height": 8.0, "bracket_drop": 0.5}).attach_points["bracket"])
    root = as_matrix(cantilever_item.resolve({"reach": 3.0}).attach_points["root"])
    expected = as_matrix(mast.local_transform) @ bracket @ np.linalg.inv(root)
    assert np.max(np.abs(as_matrix(cantilever.local_transform) - expected)) <= 1e-12


async def test_set_rotation_turns_the_part_about_the_z_axis_of_its_attach_frame():
    """Contract item 3: `T = T_parent · P · Rz(θ) · own⁻¹`. The bracket is turned by -90° about z and sits
    off the mast's axis, so a turn about another axis, or about the assembly's z, lands elsewhere. Kills the
    mutant 'rotation about the wrong axis'."""
    session = await _session()
    text = await build_the_starter(session)
    turned = await _edit(session, text, kind="set_rotation", name="cantilever", about_deg=15.0)
    assert "      rotation: 15\n" in turned
    resolve = _resolver()
    plain = flatten_full(assembly_text.parse(text).assembly, None, resolve)
    flat = flatten_full(assembly_text.parse(turned).assembly, None, resolve)
    bracket = as_matrix(flat.attach_points["mast.bracket"])
    root = as_matrix(flat.attach_points["cantilever.root"])
    turn = np.eye(4)
    turn[:3, :3] = rotation(0.0, 0.0, math.radians(15.0))
    assert np.max(np.abs(root - bracket @ turn)) <= 1e-12
    assert np.max(np.abs(root[:3, 2] - bracket[:3, 2])) <= 1e-12  # the attach axis does not move
    assert np.max(np.abs(as_matrix(plain.attach_points["cantilever.root"]) - bracket)) <= 1e-12
    tip_plain = as_matrix(plain.attach_points["cantilever.b"])[:3, 3]
    tip = as_matrix(flat.attach_points["cantilever.b"])[:3, 3]
    assert np.linalg.norm(tip - tip_plain) == pytest.approx(
        2.0 * 2.85 / 4.0 * math.sin(math.radians(7.5)), abs=1e-12
    )


# --- criterion 4: refusals ----------------------------------------------------------------------------------


async def _refusal(session: Session, text: str, **op) -> tuple[str, dict]:
    error = await refused(session, "assembly.edit", {"text": text, "op": op})
    return error.key, error.message_args


async def test_a_cycle_an_unknown_point_a_bad_expression_and_a_part_over_the_cap_are_refused_with_keys():
    """Criterion 4: each refusal carries its key, and the text sent is not changed (the editor keeps it)."""
    session = await _session()
    starter = STARTER
    key, _args = await _refusal(
        session,
        starter,
        kind="add_part",
        ref="catenary_mast_assembly",
        parent="mast",
        parent_point="top",
        own_point="foundation.bottom",
    )
    assert key == errors.CYCLE
    key, args = await _refusal(
        session,
        starter,
        kind="add_part",
        ref="signal_post",
        parent="mast",
        parent_point="nowhere",
        own_point="base",
    )
    assert key == errors.UNKNOWN_POINT and args["point"] == "mast.nowhere"
    key, args = await _refusal(
        session, starter, kind="set_parameter", name="mast", key="height", value="mast_height +"
    )
    assert (
        key == errors.EXPRESSION
        and args["line"] == STARTER[: STARTER.index("height: mast_height\n")].count("\n") + 1
    )
    key, _args = await _refusal(
        session, starter, kind="set_parameter", name="mast", key="height", value="nope"
    )
    assert key == errors.EXPRESSION
    full = assembly_text.parse(starter)
    assert len(full.parts) == 5
    many = starter.replace(
        "licence: CC0-1.0\n",
        "".join(
            f"  - name: extra_{index}\n    item: signal_post\n"
            "    attach:\n      to: foundation.top\n      point: base\n"
            for index in range(256 - 5)
        )
        + "licence: CC0-1.0\n",
    )
    assert len(assembly_text.parse(many).parts) == 256
    key, args = await _refusal(
        session,
        many,
        kind="add_part",
        ref="signal_post",
        parent="foundation",
        parent_point="top",
        own_point="base",
    )
    assert key == errors.TOO_MANY_PARTS and args["count"] == 257


async def test_a_text_over_the_cap_a_part_in_use_and_an_unknown_part_are_refused():
    session = await _session()
    big = STARTER + "#" + "x" * (2 * 1024 * 1024) + "\n"
    key, _args = await _refusal(session, big, kind="rename", name="mast", to="pole")
    assert key == errors.TOO_LARGE
    key, args = await _refusal(session, STARTER, kind="remove_part", name="mast")
    assert key == errors.PART_IN_USE and args["by"] == "cantilever"
    key, _args = await _refusal(session, STARTER, kind="remove_part", name="ghost")
    assert key == errors.UNKNOWN_PART
    key, _args = await _refusal(session, STARTER, kind="rename", name="mast", to="cantilever")
    assert key == errors.DUPLICATE_PART
    key, _args = await _refusal(session, STARTER, kind="set_rotation", name="foundation", about_deg=15.0)
    assert key == errors.UNKNOWN_POINT
    missing = await refused(
        session,
        "assembly.edit",
        {"text": STARTER, "op": {"kind": "add_part", "ref": "no_such_item", "parent": "mast"}},
    )
    assert missing.key == errors.UNKNOWN_REF


# --- assembly.preview ---------------------------------------------------------------------------------------


async def test_the_preview_draws_the_flattened_instances_and_attach_frames_in_godot_axes():
    session = await _session()
    reply, blobs = await call(session, "assembly.preview", {"text": STARTER, "seq": 1})
    assert reply["refusal"] is None and reply["name"] == "catenary_mast_assembly"
    assert [part["name"] for part in reply["parts"]] == [
        "foundation",
        "mast",
        "cantilever",
        "insulator_a",
        "insulator_b",
    ]
    mast = reply["parts"][1]
    assert mast["parent"] == "foundation" and mast["parent_point"] == "top" and mast["own_point"] == "base"
    assert list(mast["parameters"]) == [
        {"name": key, "text": text} for part, key, text in STARTER_PARAMETERS if part == "mast"
    ]
    assert mast["line"] == STARTER[: STARTER.index("- name: mast\n")].count("\n") + 1
    assert list(reply["parameters"]) == [
        {"name": key, "text": text} for part, key, text in STARTER_PARAMETERS if part == ""
    ]
    flat = flatten_full(assembly_text.parse(STARTER).assembly, None, _resolver())
    rows = np.asarray(blobs["transforms"], dtype=np.float64).reshape(-1, 3, 4)
    assert [instance["part"] for instance in reply["instances"]] == [i.part for i in flat.instances]
    for instance, row in zip(flat.instances, rows, strict=True):
        matrix = as_matrix(instance.local_transform)
        expected = np.concatenate(
            [GODOT_AXES @ matrix[:3, :3], (GODOT_AXES @ matrix[:3, 3])[:, None]], axis=1
        )
        assert np.array_equal(row, expected.astype(np.float32).astype(np.float64))
    points = np.asarray(blobs["points"], dtype=np.float64).reshape(-1, 3, 4)
    assert len(reply["points"]) == len(points) == len(flat.attach_points)
    bracket = as_matrix(flat.attach_points["mast.bracket"])
    at = reply["points"].index("mast.bracket")
    assert np.allclose(points[at][:, 3], GODOT_AXES @ bracket[:3, 3], atol=1e-6)
    for instance in reply["instances"]:
        mesh, mesh_blobs = await call(session, "object.mesh", {"key": instance["mesh_key"]})
        assert mesh["item"] == instance["item"] and len(mesh_blobs["positions"]) > 0


async def test_the_preview_of_a_new_assembly_and_of_a_refused_text():
    session = await _session()
    reply, blobs = await call(session, "assembly.preview", {"text": NEW_ASSEMBLY, "seq": 2})
    assert reply["refusal"] is None and len(reply["parts"]) == 0 and len(blobs["transforms"]) == 0
    broken = STARTER.replace("      point: root\n", "      point: rooot\n")
    reply, blobs = await call(session, "assembly.preview", {"text": broken, "seq": 3})
    assert reply["refusal"]["key"] == errors.UNKNOWN_POINT
    assert reply["refusal"]["line"] == broken[: broken.index("rooot")].count("\n") + 1
    assert len(reply["instances"]) == 0 and len(blobs["points"]) == 0
    assert [part["name"] for part in reply["parts"]][-1] == "insulator_b"
    bad_yaml = STARTER.replace("  mast_offset: 3 m\n", "  mast_offset: [3 m\n")
    reply, _blobs = await call(session, "assembly.preview", {"text": bad_yaml, "seq": 4})
    assert reply["refusal"]["key"] == errors.DEFINITION and reply["refusal"]["line"] > 0
    selfish = STARTER.replace(
        "licence: CC0-1.0\n",
        "  - name: again\n    assembly: catenary_mast_assembly\n    attach:\n      to: mast.top\n"
        "      point: foundation.bottom\n" + "licence: CC0-1.0\n",
    )
    reply, _blobs = await call(session, "assembly.preview", {"text": selfish, "seq": 5})
    assert (
        reply["refusal"]["key"] == errors.CYCLE
        and reply["refusal"]["line"] == selfish[: selfish.index("- name: again")].count("\n") + 2
    )


async def test_an_older_preview_is_answered_superseded():
    session = await _session()
    await call(session, "assembly.preview", {"text": STARTER, "seq": 9})
    reply, _blobs = await call(session, "assembly.preview", {"text": STARTER, "seq": 8})
    assert reply["superseded"] is True and len(reply["instances"]) == 0


async def test_the_catalogue_gives_an_assemblys_text_and_no_items():
    session = await _session()
    entries = (await ok(session, "catalogue.list"))["entries"]
    by_name = {entry["name"]: entry for entry in entries}
    assert by_name["catenary_mast_assembly"]["text"] == STARTER
    assert by_name["catenary_mast_h"]["text"] == ""


def _forty_parts() -> str:
    """A portal of 40 parts: ten foundations, each with a mast, a cantilever and an insulator, the masts all
    of one height parameter."""
    parts = []
    for bay in range(10):
        parts.append(f"  - name: f{bay}\n    item: foundation_block\n")
        if bay:
            parts[-1] += f"    attach:\n      to: f{bay - 1}.top\n      point: top\n"
        parts.append(
            f"  - name: m{bay}\n    item: catenary_mast_h\n    parameters:\n      height: h\n"
            f"    attach:\n      to: f{bay}.top\n      point: base\n"
        )
        parts.append(
            f"  - name: c{bay}\n    item: cantilever_simple\n    attach:\n      to: m{bay}.bracket\n"
            "      point: root\n"
        )
        parts.append(
            f"  - name: i{bay}\n    item: insulator_simple\n    attach:\n      to: c{bay}.a\n"
            "      point: base\n"
        )
    return (
        "schema: coypu/assembly/1\nname: portal\nparameters:\n  h: 8 m\nparts:\n"
        + "".join(parts)
        + "licence: CC0-1.0\nattribution: test\n"
    )


async def test_a_preview_of_forty_parts_takes_at_most_ten_milliseconds():
    """Criterion 6: the median of 21 previews of a 40-part assembly as the editor sends them, each after an
    edit (a turn of another cantilever): the edit has read its text, so the preview does not read it again.
    The time of a preview with a new mast height, and of reading a new 40-part text, are printed."""
    session = await _session()
    text = _forty_parts()
    timings = []
    for step in range(21):
        text = await _edit(
            session, text, kind="set_rotation", name=f"c{step % 10}", about_deg=5.0 * (step + 1)
        )
        started = time.perf_counter()
        reply, _blobs = await call(session, "assembly.preview", {"text": text, "seq": 100 + step})
        timings.append((time.perf_counter() - started) * 1000.0)
        assert len(reply["instances"]) == 40 and reply["refusal"] is None
    median = statistics.median(timings)
    started = time.perf_counter()
    await call(session, "assembly.preview", {"text": text, "seq": 200, "parameters": {"h": 9.25}})
    taller = (time.perf_counter() - started) * 1000.0
    started = time.perf_counter()
    assembly_text.parse(_forty_parts().replace("name: portal", "name: portal_b"))
    reading = (time.perf_counter() - started) * 1000.0
    print(
        f"assembly.preview of 40 parts: median {median:.2f} ms, max {max(timings):.2f} ms; with a new mast "
        f"height {taller:.1f} ms; reading a new 40-part text {reading:.1f} ms"
    )
    assert median <= PREVIEW_BUDGET_MS


def test_an_edit_of_a_remembered_text_writes_what_an_edit_of_a_fresh_read_writes():
    """`edit` keeps the texts it read and wrote, and starts the next edit from a copy: the copy keeps the
    comments and the layout, so the text written is the same as from a fresh read."""
    add = assembly_text.AddPart(
        ref="insulator_simple",
        ref_kind="item",
        parent="cantilever",
        parent_point="a",
        own_point="base",
        default_name="insulator_simple",
    )
    turn = assembly_text.SetRotation(name="cantilever", about_deg=30.0)
    assembly_text._LOADED.clear()
    fresh_added = assembly_text.edit_text(EDITED_BY_HAND, add)
    assembly_text._LOADED.clear()
    fresh_turned = assembly_text.edit_text(fresh_added, turn)
    assert (EDITED_BY_HAND, assembly_text.SOURCE) not in assembly_text._LOADED
    assembly_text.edit_text(EDITED_BY_HAND, add)
    assert (EDITED_BY_HAND, assembly_text.SOURCE) in assembly_text._LOADED
    assert (fresh_added, assembly_text.SOURCE) in assembly_text._LOADED
    assert assembly_text.edit_text(EDITED_BY_HAND, add) == fresh_added
    assert assembly_text.edit_text(fresh_added, turn) == fresh_turned
    assert "# this comment is about the cantilever below\n" in fresh_turned
    assert "  - attach: {point: base,  to: foundation.top}\n" in fresh_turned


def test_a_resolved_item_is_kept_by_its_hash_and_exact_parameters():
    _sha, mast = _resolver()("item", "catenary_mast_h")
    first = mast.resolve({"height": 9.0})
    assert mast.resolve({"height": 9.0}) is first
    assert mast.resolve({"height": 9.5}) is not first
    assert mast.resolve({"height": 9.5}).parameters != first.parameters
    assert mast.resolve({"bracket_drop": 0.0}) is not mast.resolve({"bracket_drop": -0.0})


async def test_format_and_edit_need_a_session_and_refuse_bad_params():
    stranger = Session(session_id="x", expected_token=None, hello_received=False)
    assert (await refused(stranger, "assembly.format", {"text": STARTER})).code == "E_NO_SESSION"
    session = await _session()
    error = await refused(session, "assembly.edit", {"text": STARTER, "op": {"kind": "explode"}})
    assert error.code == "E_BAD_PARAMS"
    assert assembly_editor.parsed_of(STARTER).name == "catenary_mast_assembly"
