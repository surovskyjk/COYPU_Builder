"""Tests for the client addon restructure (T-164 Part B): the apply script and the addon checker.

Run from the repository root:
    python -m unittest discover -s tools/restructure -t tools/restructure -v
Every test builds its own small client tree in a temporary folder, except the one that checks the real tree.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


apply_client = _load("apply_client", HERE / "apply_client.py")
check_deps_client = _load("check_deps_client", REPO / "tools" / "check_deps_client.py")


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }


def run_checker(client: Path) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = check_deps_client.main(["--client", str(client)])
    return code, out.getvalue()


VALID_TREE = {
    "client/project.godot": '[autoload]\n\nOrigin="*res://addons/coypu_core/core/origin.gd"\n',
    "client/addons/coypu_core/core/origin.gd": "class_name Origin\nextends RefCounted\n",
    "client/addons/coypu_core/addon.cfg": "[addon]\ndepends=[]\n",
    "client/addons/coypu_viewport/cameras/camera_rig.gd": (
        'class_name CameraRig\nextends Node\nvar _o := Origin\nvar _r := preload("res://addons/coypu_viewport/cameras/camera_rig.gd")\n'
    ),
    "client/addons/coypu_viewport/addon.cfg": '[addon]\ndepends=["coypu_core"]\n',
    "client/addons/coypu_viewport/scene/vehicles/car.tscn": (
        "[gd_scene format=3]\n"
        '[ext_resource type="Script" path="res://addons/coypu_viewport/cameras/camera_rig.gd" id="1"]\n'
    ),
    "client/addons/coypu_shell/ui/top_bar/ribbon.gd": (
        "class_name Ribbon\nextends Control\nvar _cam: CameraRig\nvar _origin := Origin\n"
    ),
    "client/addons/coypu_shell/addon.cfg": '[addon]\ndepends=["coypu_core", "coypu_viewport"]\n',
    "client/scene/main.gd": "extends Node\nvar _ribbon := Ribbon\nvar _cam := CameraRig\n",
}


class ClientCheckerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "client"
        for rel, text in VALID_TREE.items():
            write(Path(self._tmp.name), rel, text)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _edit(self, rel: str, text: str, *, append: bool = False) -> None:
        path = self.root.parent / rel
        old = path.read_bytes().decode("utf-8") if append else ""
        write(self.root.parent, rel, old + text)

    def test_valid_tree_passes_and_prints_graph(self) -> None:
        code, out = run_checker(self.root)
        self.assertEqual(code, 0, out)
        self.assertIn("coypu_shell -> coypu_core, coypu_viewport", out)

    def test_viewport_naming_shell_class_without_declaring_shell_fails(self) -> None:
        self._edit("client/addons/coypu_viewport/cameras/camera_rig.gd", "var _x: Ribbon\n", append=True)
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("camera_rig.gd:5", out)
        self.assertIn("uses class_name Ribbon belongs to coypu_shell", out)

    def test_core_preloading_a_viewport_path_fails(self) -> None:
        self._edit(
            "client/addons/coypu_core/core/origin.gd",
            'const _P := preload("res://addons/coypu_viewport/cameras/camera_rig.gd")\n',
            append=True,
        )
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("belongs to coypu_viewport; coypu_core does not declare it", out)

    def test_autoload_use_without_declaration_fails(self) -> None:
        write(self.root.parent, "client/addons/coypu_viewport/addon.cfg", "[addon]\ndepends=[]\n")
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("reaches autoload Origin", out)

    def test_addon_reaching_the_composition_root_fails(self) -> None:
        self._edit(
            "client/addons/coypu_core/core/origin.gd",
            'const _R := preload("res://scene/main.gd")\n',
            append=True,
        )
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("reaches the composition root", out)

    def test_dependency_cycle_fails(self) -> None:
        write(self.root.parent, "client/addons/coypu_core/addon.cfg", '[addon]\ndepends=["coypu_shell"]\n')
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("dependency cycle", out)

    def test_scene_reference_into_undeclared_addon_fails(self) -> None:
        write(
            self.root.parent,
            "client/addons/coypu_viewport/scene/vehicles/car.tscn",
            "[gd_scene format=3]\n"
            '[ext_resource type="Script" path="res://addons/coypu_shell/ui/top_bar/ribbon.gd" id="1"]\n',
        )
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("car.tscn:2", out)

    def test_names_in_comments_and_strings_are_not_uses(self) -> None:
        self._edit(
            "client/addons/coypu_viewport/cameras/camera_rig.gd",
            '## Ribbon and Session in a doc comment.\n# CameraRig.\nvar _s := "Ribbon Session res://scene/main.gd"\n',
            append=True,
        )
        code, out = run_checker(self.root)
        self.assertEqual(code, 0, out)

    def test_bare_project_root_is_not_a_reach(self) -> None:
        self._edit(
            "client/addons/coypu_core/core/origin.gd",
            'var _dir := ProjectSettings.globalize_path("res://").path_join("../backend")\n',
            append=True,
        )
        code, out = run_checker(self.root)
        self.assertEqual(code, 0, out)

    def test_missing_addon_cfg_fails(self) -> None:
        (self.root / "addons" / "coypu_core" / "addon.cfg").unlink()
        code, out = run_checker(self.root)
        self.assertEqual(code, 1)
        self.assertIn("missing addon.cfg", out)

    def test_zero_addons_is_a_violation_not_a_pass(self) -> None:
        shutil.rmtree(self.root / "addons")
        write(self.root.parent, "client/project.godot", "[autoload]\n")
        code, out = run_checker(self.root)
        self.assertEqual(code, 1, out)
        self.assertIn("no coypu_* addon found", out)

    def test_real_client_tree_passes(self) -> None:
        if not (REPO / "client" / "addons" / "coypu_core").is_dir():
            self.skipTest("the addons are not applied in this checkout")
        code, out = run_checker(REPO / "client")
        self.assertEqual(code, 0, out)


MINI_MAP = """\
[addons]
coypu_core = []
coypu_shell = ["coypu_core"]

[keep]
files = ["client/project.godot", "client/README.md", "client/scene/main.gd", "client/scene/main.tscn"]
prefixes = ["client/tests/"]

[moves]
"client/core/origin.gd" = "client/addons/coypu_core/core/origin.gd"
"client/core/user_settings.gd" = "client/addons/coypu_shell/settings/user_settings.gd"
"client/ui/shell/ui_preset.gd" = "client/addons/coypu_shell/ui/shell/ui_preset.gd"
"client/ui/shell/ui_shell.tscn" = "client/addons/coypu_shell/ui/shell/ui_shell.tscn"
"client/assets/icons/check_on.svg" = "client/addons/coypu_shell/assets/icons/check_on.svg"

[docs]
layout_file = "client/README.md"
files = ["client/README.md", "docs/notes.md"]

[docs.aliases]
"core/" = "addons/coypu_core/core/"

[docs.addon_text]
coypu_core = "autoloads."
coypu_shell = "the UI."

[docs.root_text]
"scene/" = "the composition root."
"""


def mini_client(root: Path) -> None:
    write(root, "client/project.godot", '[autoload]\n\nOrigin="*res://core/origin.gd"\n')
    write(root, "client/core/origin.gd", "class_name Origin\n")
    write(root, "client/core/origin.gd.uid", "uid://origin\n")
    write(root, "client/core/user_settings.gd", 'const P := preload("res://ui/shell/ui_preset.gd")\n')
    write(root, "client/ui/shell/ui_preset.gd", "class_name UiPreset\n")
    write(
        root,
        "client/ui/shell/ui_shell.tscn",
        '[gd_scene]\n[ext_resource path="res://ui/shell/ui_preset.gd" id="1"]\n',
    )
    write(root, "client/assets/icons/check_on.svg", "<svg/>\n")
    old_hash = apply_client.godot_md5("res://assets/icons/check_on.svg")
    imported = f"res://.godot/imported/check_on.svg-{old_hash}.ctex"
    write(
        root,
        "client/assets/icons/check_on.svg.import",
        f'[remap]\n\npath="{imported}"\n\n[deps]\n\n'
        'source_file="res://assets/icons/check_on.svg"\n'
        f'dest_files=["{imported}"]\n',
    )
    write(root, "client/scene/main.gd", "extends Node\n")
    write(
        root,
        "client/scene/main.tscn",
        '[gd_scene]\n[ext_resource path="res://ui/shell/ui_shell.tscn" id="1"]\n',
    )
    write(root, "client/tests/unit/test_origin.gd", 'const O := preload("res://core/origin.gd")\n')
    write(
        root,
        "client/README.md",
        "# Client\n\n```\ncore/          origin\nui/            shell\n```\n\n"
        "See `core/origin.gd`, the `core/` folder, client/core/origin.gd and `ui/shell/ui_preset.gd`.\n",
    )
    write(root, "docs/notes.md", "Look at client/core/origin.gd and core/user_settings.gd.\n")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


class ApplyClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        git(self.repo, "init", "-q")
        mini_client(self.repo)
        git(self.repo, "add", "-A", "client")
        self.map = self.repo / "client_map.toml"
        self.map.write_bytes(MINI_MAP.encode("utf-8"))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *extra: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = apply_client.main(["--repo", str(self.repo), "--map", str(self.map), *extra])
        return code, out.getvalue()

    def test_unmapped_file_stops_and_changes_nothing(self) -> None:
        write(self.repo, "client/ui/shell/new_panel.gd", "class_name NewPanel\n")
        before = snapshot(self.repo)
        code, out = self._run()
        self.assertEqual(code, 2, out)
        self.assertIn("client/ui/shell/new_panel.gd", out)
        self.assertEqual(snapshot(self.repo), before)

    def test_mapped_file_that_vanished_stops(self) -> None:
        (self.repo / "client/core/origin.gd").unlink()
        code, out = self._run()
        self.assertEqual(code, 2)
        self.assertIn("client/core/origin.gd", out)

    def test_reference_into_a_moved_folder_that_the_map_does_not_name_stops(self) -> None:
        write(self.repo, "client/tests/unit/test_gone.gd", 'const G := preload("res://ui/shell/gone.gd")\n')
        before = snapshot(self.repo)
        code, out = self._run()
        self.assertEqual(code, 2)
        self.assertIn("res://ui/shell/gone.gd", out)
        self.assertEqual(snapshot(self.repo), before)

    def test_applies_moves_rewrites_paths_and_writes_addon_cfg(self) -> None:
        code, out = self._run()
        self.assertEqual(code, 0, out)
        self.assertTrue((self.repo / "client/addons/coypu_core/core/origin.gd").is_file())
        self.assertTrue((self.repo / "client/addons/coypu_core/core/origin.gd.uid").is_file())
        self.assertTrue((self.repo / "client/addons/coypu_shell/settings/user_settings.gd").is_file())
        self.assertTrue((self.repo / "client/addons/coypu_shell/assets/icons/check_on.svg.import").is_file())
        self.assertFalse((self.repo / "client/core").exists())
        self.assertFalse((self.repo / "client/assets").exists())
        self.assertIn(
            'Origin="*res://addons/coypu_core/core/origin.gd"',
            (self.repo / "client/project.godot").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "res://addons/coypu_shell/ui/shell/ui_shell.tscn",
            (self.repo / "client/scene/main.tscn").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "res://addons/coypu_core/core/origin.gd",
            (self.repo / "client/tests/unit/test_origin.gd").read_text(encoding="utf-8"),
        )
        self.assertIn(
            'source_file="res://addons/coypu_shell/assets/icons/check_on.svg"',
            (self.repo / "client/addons/coypu_shell/assets/icons/check_on.svg.import").read_text(
                encoding="utf-8"
            ),
        )
        self.assertEqual(
            (self.repo / "client/addons/coypu_shell/addon.cfg").read_bytes(),
            b'[addon]\ndepends=["coypu_core"]\n',
        )
        self.assertNotIn(b"\r", (self.repo / "client/addons/coypu_shell/addon.cfg").read_bytes())

    def test_second_run_changes_nothing(self) -> None:
        self._run()
        before = snapshot(self.repo)
        code, out = self._run()
        self.assertEqual(code, 0, out)
        self.assertIn("nothing to do", out)
        self.assertEqual(snapshot(self.repo), before)

    def test_check_mode_changes_nothing(self) -> None:
        before = snapshot(self.repo)
        code, out = self._run("--check")
        self.assertEqual(code, 0, out)
        self.assertEqual(snapshot(self.repo), before)

    def test_map_that_names_an_undeclared_addon_stops(self) -> None:
        self.map.write_bytes(MINI_MAP.replace('"coypu_core"]', '"coypu_nope"]').encode("utf-8"))
        code, out = self._run("--check")
        self.assertEqual(code, 2)
        self.assertIn("coypu_nope", out)

    def test_import_hash_follows_the_new_path(self) -> None:
        old_hash = apply_client.godot_md5("res://assets/icons/check_on.svg")
        new_hash = apply_client.godot_md5("res://addons/coypu_shell/assets/icons/check_on.svg")
        self.assertNotEqual(old_hash, new_hash)
        code, out = self._run()
        self.assertEqual(code, 0, out)
        text = (self.repo / "client/addons/coypu_shell/assets/icons/check_on.svg.import").read_text(
            encoding="utf-8"
        )
        self.assertIn(f"check_on.svg-{new_hash}.ctex", text)
        self.assertEqual(text.count(new_hash), 2)
        self.assertNotIn(old_hash, text)

    def test_import_hash_rule_matches_the_known_godot_value(self) -> None:
        # Godot 4.7 writes this hash for res://addons/coypu_shell/assets/icons/check_on.svg in the worktree.
        self.assertEqual(
            apply_client.godot_md5("res://addons/coypu_shell/assets/icons/check_on.svg"),
            "0dd75d533c3e660c469b85fe78c774c8",
        )

    def test_folder_string_that_a_split_or_partly_kept_tree_leaves_is_refused(self) -> None:
        write(self.repo, "client/tests/unit/test_split.gd", 'const UI := "res://ui/"\n')
        before = snapshot(self.repo)
        code, out = self._run()
        self.assertEqual(code, 2, out)
        self.assertIn("res://ui/", out)
        self.assertEqual(snapshot(self.repo), before)

    def test_folder_string_of_a_fully_moved_folder_is_rewritten(self) -> None:
        write(self.repo, "client/tests/unit/test_icons.gd", 'const ICONS := "res://assets/icons/"\n')
        code, out = self._run()
        self.assertEqual(code, 0, out)
        text = (self.repo / "client/tests/unit/test_icons.gd").read_text(encoding="utf-8")
        self.assertIn('"res://addons/coypu_shell/assets/icons/"', text)

    def test_folder_string_of_a_kept_folder_is_not_refused(self) -> None:
        write(self.repo, "client/tests/unit/test_scene.gd", 'const SCENE := "res://scene/"\n')
        code, out = self._run()
        self.assertEqual(code, 0, out)

    def test_untracked_moved_file_is_renamed_without_staging(self) -> None:
        extra = '"client/ui/shell/ui_extra.gd" = "client/addons/coypu_shell/ui/shell/ui_extra.gd"\n'
        map_text = MINI_MAP.replace("\n[docs]\n", "\n" + extra + "\n[docs]\n", 1)
        self.map.write_bytes(map_text.encode("utf-8"))
        write(self.repo, "client/ui/shell/ui_extra.gd", "class_name UiExtra\n")
        code, out = self._run()
        self.assertEqual(code, 0, out)
        self.assertTrue((self.repo / "client/addons/coypu_shell/ui/shell/ui_extra.gd").is_file())
        self.assertFalse((self.repo / "client/ui/shell/ui_extra.gd").exists())
        index = subprocess.run(
            ["git", "ls-files"], cwd=self.repo, capture_output=True, text=True, check=True
        ).stdout
        self.assertNotIn("ui_extra.gd", index)

    def test_docs_layout_block_is_marked_once_and_prose_paths_are_rewritten(self) -> None:
        code, out = self._run()
        self.assertEqual(code, 0, out)
        readme = (self.repo / "client/README.md").read_text(encoding="utf-8")
        self.assertEqual(readme.count(apply_client.BEGIN), 1)
        self.assertEqual(readme.count(apply_client.END), 1)
        self.assertIn("addons/coypu_core/  (depends on nothing): core/", readme)
        self.assertIn("addons/coypu_shell/  (depends on coypu_core): ", readme)
        self.assertIn("`addons/coypu_core/core/origin.gd`", readme)
        self.assertIn("`addons/coypu_core/core/` folder", readme)
        self.assertIn("client/addons/coypu_core/core/origin.gd", readme)
        self.assertIn("`addons/coypu_shell/ui/shell/ui_preset.gd`", readme)
        self.assertNotIn("`core/origin.gd`", readme)
        notes = (self.repo / "docs/notes.md").read_text(encoding="utf-8")
        expected = (
            "Look at client/addons/coypu_core/core/origin.gd "
            "and addons/coypu_shell/settings/user_settings.gd.\n"
        )
        self.assertEqual(notes, expected)

    def test_docs_second_run_is_a_no_op(self) -> None:
        self._run()
        before = snapshot(self.repo)
        code, out = self._run()
        self.assertEqual(code, 0, out)
        self.assertEqual(snapshot(self.repo), before)


class DirectoryMapTest(unittest.TestCase):
    def test_uniform_folders_map_to_one_target(self) -> None:
        primaries = ["client/ui/a/x.gd", "client/ui/b.gd"]
        moves = {
            "client/ui/a/x.gd": "client/addons/coypu_shell/ui/a/x.gd",
            "client/ui/b.gd": "client/addons/coypu_shell/ui/b.gd",
        }
        self.assertEqual(
            apply_client.uniform_dirs(primaries, moves),
            {"ui/": "addons/coypu_shell/ui/", "ui/a/": "addons/coypu_shell/ui/a/"},
        )

    def test_a_folder_split_between_two_targets_is_not_uniform(self) -> None:
        primaries = ["client/core/a.gd", "client/core/b.gd"]
        moves = {
            "client/core/a.gd": "client/addons/coypu_core/core/a.gd",
            "client/core/b.gd": "client/addons/coypu_shell/settings/b.gd",
        }
        self.assertNotIn("core/", apply_client.uniform_dirs(primaries, moves))

    def test_a_folder_with_a_kept_file_is_not_uniform(self) -> None:
        primaries = ["client/scene/main.gd", "client/scene/terrain/t.gd"]
        moves = {"client/scene/terrain/t.gd": "client/addons/coypu_viewport/scene/terrain/t.gd"}
        self.assertNotIn("scene/", apply_client.uniform_dirs(primaries, moves))

    def test_doc_rewriter_matches_whole_paths_only(self) -> None:
        rewrite = apply_client.doc_rewriter(
            {"core/": "addons/coypu_core/core/", "core/origin.gd": "addons/coypu_core/core/origin.gd"}
        )
        self.assertEqual(rewrite("see `core/origin.gd`"), "see `addons/coypu_core/core/origin.gd`")
        self.assertEqual(rewrite("the core/ folder"), "the addons/coypu_core/core/ folder")
        self.assertEqual(rewrite("client/core/origin.gd"), "client/addons/coypu_core/core/origin.gd")
        self.assertEqual(rewrite("addons/coypu_core/core/origin.gd"), "addons/coypu_core/core/origin.gd")
        self.assertEqual(
            rewrite("mycore/origin.gd and coypu_core/core/"), "mycore/origin.gd and coypu_core/core/"
        )

    def test_rewriting_twice_changes_nothing(self) -> None:
        rewrite = apply_client.doc_rewriter({"core/": "addons/coypu_core/core/"})
        once = rewrite("the core/ folder")
        self.assertEqual(rewrite(once), once)


if __name__ == "__main__":
    sys.exit(unittest.main())
