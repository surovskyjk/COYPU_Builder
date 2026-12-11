"""Guard on the committed Claude Code configuration (T-126).

`.claude/agents/**/*.md` is committed so the worker/reviewer workflow is versioned, and Claude Code executes
that configuration for anyone who opens the repository: an agent definition may declare `hooks` (shell
commands) and `mcpServers`, and a committed `settings.json` may run commands or switch servers on. None of
that may be committed, and machine-local state must stay untracked.

Known limitation: frontmatter keys are matched line by line, so the rare YAML spellings that do not put a
key at the start of a line (merge keys such as `<<: *anchor`, the explicit `? hooks` key form, flow-style
`{hooks: ...}` on one line) are not recognised. Claude Code's agent files do not use them.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

_FORBIDDEN_AGENT_KEYS = {"hooks", "mcpservers"}
# Keys of a committed settings.json that run commands or enable servers for anyone opening the repository.
_FORBIDDEN_SETTINGS_KEYS = {
    "hooks",
    "mcpservers",
    "apikeyhelper",
    "enableallprojectmcpservers",
    "statusline",
}
_ALLOWED_PERMISSION_MODES = {"default", "plan"}
_FORBIDDEN_TRACKED_PREFIXES = (".claude/worktrees/", ".claude/agent-memory-local/")
_FORBIDDEN_TRACKED_FILES = (".claude/settings.local.json",)
_FORBIDDEN_TRACKED_NAMES = (".mcp.json",)
# A YAML mapping key at any indentation, bare or quoted.
_KEY = re.compile(r"""^\s*(?:"([^"]+)"|'([^']+)'|([A-Za-z][A-Za-z0-9_-]*))\s*:\s*(.*)$""")


def _frontmatter(text: str) -> list[str]:
    lines = text.lstrip("\ufeff").splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines or lines[0].strip() != "---":
        return []
    for end in range(1, len(lines)):
        if lines[end].strip() in {"---", "..."}:
            return lines[1:end]
    return lines[1:]


def tracked_files(root: Path = REPO_ROOT) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], check=True, capture_output=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def untracked_files(root: Path = REPO_ROOT) -> list[str]:
    """The files git neither tracks nor ignores: a new file, before it is staged (F101)."""
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--others", "--exclude-standard"],
        check=True,
        capture_output=True,
    ).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def checked_files(root: Path = REPO_ROOT) -> list[str]:
    """The tracked files and the untracked ones, so a worktree run checks its new files too (F101)."""
    return sorted(set(tracked_files(root)) | set(untracked_files(root)))


# COYPU installs the engines package from this repository through a `git+https` requirement, and pip and uv
# check out the whole tree under a temporary or cache folder whose own path takes about 80 characters. Windows
# refuses a path past 260 characters unless long paths are switched on, so every tracked path stays short.
MAX_TRACKED_PATH = 110


def long_path_violations(tracked: list[str], limit: int = MAX_TRACKED_PATH) -> list[str]:
    return [f"{name} is {len(name)} characters, over {limit}" for name in tracked if len(name) > limit]


def claude_config_violations(root: Path, tracked: list[str]) -> list[str]:
    """Every way the Claude Code configuration under `root` breaks the rules; empty when it is clean."""
    problems: list[str] = []

    agents = root / ".claude" / "agents"
    for path in sorted(agents.rglob("*.md")):
        label = path.relative_to(agents).as_posix()
        for line in _frontmatter(path.read_text(encoding="utf-8-sig")):
            match = _KEY.match(line)
            if match is None:
                continue
            key = match.group(1) or match.group(2) or match.group(3)
            value = match.group(4).strip().strip("'\"")
            if key.lower() in _FORBIDDEN_AGENT_KEYS:
                problems.append(f"{label}: frontmatter declares '{key}'")
            if key.lower() == "permissionmode" and value not in _ALLOWED_PERMISSION_MODES:
                problems.append(f"{label}: permissionMode '{value}' is not default or plan")

    settings = root / ".claude" / "settings.json"
    if settings.is_file():
        try:
            data = json.loads(settings.read_text(encoding="utf-8-sig"))
        except ValueError:
            problems.append("settings.json is not valid JSON")
        else:
            if isinstance(data, dict):
                for key in data:
                    if key.lower() in _FORBIDDEN_SETTINGS_KEYS:
                        problems.append(f"settings.json declares '{key}'")

    for name in tracked:
        normalised = name.replace("\\", "/")
        if (
            normalised in _FORBIDDEN_TRACKED_FILES
            or normalised.startswith(_FORBIDDEN_TRACKED_PREFIXES)
            or normalised.rsplit("/", 1)[-1] in _FORBIDDEN_TRACKED_NAMES
        ):
            problems.append(f"'{normalised}' is tracked by git")
    return problems


def test_committed_claude_configuration_is_clean():
    assert claude_config_violations(REPO_ROOT, tracked_files()) == []


def _copy_agents(tmp_path: Path) -> Path:
    shutil.copytree(REPO_ROOT / ".claude" / "agents", tmp_path / ".claude" / "agents")
    return tmp_path


def _worker(root: Path) -> Path:
    return root / ".claude" / "agents" / "coypu-worker.md"


def _inject(root: Path, extra: str, *, encoding: str = "utf-8") -> Path:
    """Add `extra` to the worker's frontmatter, right after its `color:` line."""
    agent = _worker(root)
    text = agent.read_text(encoding="utf-8")
    assert "color: blue\n" in text
    agent.write_text(text.replace("color: blue\n", "color: blue\n" + extra, 1), encoding=encoding)
    return agent


def test_a_clean_temporary_copy_of_the_agents_passes(tmp_path):
    assert claude_config_violations(_copy_agents(tmp_path), []) == []


def test_agent_declaring_hooks_fails(tmp_path):
    root = _copy_agents(tmp_path)
    _inject(root, "hooks:\n  PreToolUse: []\n")
    problems = claude_config_violations(root, [])
    assert any("coypu-worker.md" in p and "hooks" in p for p in problems), problems


def test_agent_declaring_mcp_servers_fails(tmp_path):
    root = _copy_agents(tmp_path)
    _inject(root, "mcpServers:\n  x: {}\n")
    assert any("mcpServers" in p for p in claude_config_violations(root, []))


@pytest.mark.parametrize("declaration", ['"hooks":', "'hooks':", '"mcpServers":', "  hooks:", "HOOKS:"])
def test_quoted_or_indented_forbidden_keys_are_caught(tmp_path, declaration):
    root = _copy_agents(tmp_path)
    _inject(root, f"{declaration}\n  x: []\n")
    assert claude_config_violations(root, []), declaration


@pytest.mark.parametrize(
    ("mode", "bad"),
    [("default", False), ("plan", False), ("acceptEdits", True), ("bypassPermissions", True)],
)
def test_agent_permission_mode(tmp_path, mode, bad):
    root = _copy_agents(tmp_path)
    _inject(root, f"permissionMode: {mode}\n")
    problems = claude_config_violations(root, [])
    assert bool(problems) is bad, problems


def test_a_quoted_permission_mode_key_is_caught(tmp_path):
    root = _copy_agents(tmp_path)
    _inject(root, '"permissionMode": bypassPermissions\n')
    assert any("permissionMode" in p for p in claude_config_violations(root, []))


def test_a_byte_order_mark_before_the_frontmatter_does_not_hide_it(tmp_path):
    root = _copy_agents(tmp_path)
    agent = _inject(root, "hooks:\n  Stop: []\n", encoding="utf-8-sig")
    assert agent.read_bytes().startswith(b"\xef\xbb\xbf")
    assert any("hooks" in p for p in claude_config_violations(root, []))


def test_agents_in_subdirectories_are_inspected(tmp_path):
    root = _copy_agents(tmp_path)
    nested = root / ".claude" / "agents" / "sub" / "deeper"
    nested.mkdir(parents=True)
    (nested / "x.md").write_text("---\nname: x\nhooks:\n  Stop: []\n---\nbody\n", encoding="utf-8")
    problems = claude_config_violations(root, [])
    assert any("sub/deeper/x.md" in p and "hooks" in p for p in problems), problems


def test_frontmatter_after_leading_blank_lines_is_inspected(tmp_path):
    root = _copy_agents(tmp_path)
    (root / ".claude" / "agents" / "y.md").write_text("\n\n---\nhooks:\n  Stop: []\n---\n", encoding="utf-8")
    assert any("y.md" in p for p in claude_config_violations(root, []))


@pytest.mark.parametrize(
    "key", ["hooks", "mcpServers", "apiKeyHelper", "enableAllProjectMcpServers", "statusLine"]
)
def test_command_running_keys_in_a_committed_settings_file_fail(tmp_path, key):
    root = _copy_agents(tmp_path)
    settings = root / ".claude" / "settings.json"
    settings.write_text(json.dumps({key: {}}), encoding="utf-8")
    assert any(f"settings.json declares '{key}'" in p for p in claude_config_violations(root, [])), key
    settings.write_text(json.dumps({"permissions": {}}), encoding="utf-8")
    assert claude_config_violations(root, []) == []


def test_a_settings_file_with_a_bom_is_still_inspected(tmp_path):
    root = _copy_agents(tmp_path)
    (root / ".claude" / "settings.json").write_text(json.dumps({"hooks": {}}), encoding="utf-8-sig")
    assert any("hooks" in p for p in claude_config_violations(root, []))


@pytest.mark.parametrize("name", [".mcp.json", "sub/.mcp.json"])
def test_a_committed_mcp_json_fails(tmp_path, name):
    root = _copy_agents(tmp_path)
    assert any(name in p for p in claude_config_violations(root, [name]))


@pytest.mark.parametrize(
    "name",
    [
        ".claude/settings.local.json",
        ".claude/worktrees/a/file.txt",
        ".claude/agent-memory-local/coypu-worker/MEMORY.md",
    ],
)
def test_machine_local_claude_state_must_not_be_tracked(tmp_path, name):
    root = _copy_agents(tmp_path)
    assert any(name in p for p in claude_config_violations(root, [name]))
    assert claude_config_violations(root, [".claude/agents/coypu-worker.md"]) == []


# T-127: the repository is LF everywhere (`.gitattributes`), checked on the index so the result does not
# depend on the platform's autocrlf setting.
_EOL_FIELD = re.compile(r"^i/(?P<index>\S+)\s+w/(?P<tree>\S*)\s+attr/(?P<attr>.*?)\t(?P<path>.+)$")
_CRLF_TEXT_ATTRIBUTES = {"*.cmd": "text eol=crlf", "*.bat": "text eol=crlf"}


def index_eol_violations(root: Path) -> list[str]:
    """Every tracked text file whose index content is not LF; empty when the policy holds."""
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--eol"], check=True, capture_output=True, text=True
    ).stdout
    problems: list[str] = []
    for line in out.splitlines():
        match = _EOL_FIELD.match(line)
        if match is None:
            problems.append(f"unparsable `git ls-files --eol` line: {line!r}")
        elif match["index"] in {"crlf", "mixed"}:
            problems.append(f"{match['path']} is {match['index']} in the index")
    return problems


def gitattributes_violations(root: Path) -> list[str]:
    path = root / ".gitattributes"
    if not path.is_file():
        return [".gitattributes is missing"]
    lines = [
        " ".join(line.split())
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    problems: list[str] = []
    if "* text=auto eol=lf" not in lines:
        problems.append(".gitattributes lacks '* text=auto eol=lf'")
    for pattern, attributes in _CRLF_TEXT_ATTRIBUTES.items():
        if f"{pattern} {attributes}" not in lines:
            problems.append(f".gitattributes lacks '{pattern} {attributes}'")
    return problems


def test_every_tracked_text_file_is_lf_in_the_index():
    assert index_eol_violations(REPO_ROOT) == []


def worktree_eol_violations(root: Path, names: list[str]) -> list[str]:
    """Every file among `names` (untracked, so not in the index) that holds a CR byte; empty when clean."""
    problems: list[str] = []
    for name in names:
        normalised = name.replace("\\", "/")
        path = root / normalised
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data and b"\r" in data:
            problems.append(f"{normalised} holds a CR byte in the working tree")
    return problems


def test_no_untracked_file_holds_a_carriage_return():
    assert worktree_eol_violations(REPO_ROOT, untracked_files()) == []


def test_gitattributes_declares_the_lf_policy():
    assert gitattributes_violations(REPO_ROOT) == []


def test_a_gitattributes_without_the_policy_fails(tmp_path):
    assert gitattributes_violations(tmp_path) == [".gitattributes is missing"]
    (tmp_path / ".gitattributes").write_text("* text=auto\n", encoding="utf-8")
    assert len(gitattributes_violations(tmp_path)) == 3


def _git(root: Path, *args: str, stdin: bytes | None = None) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.autocrlf=false", *args],
        check=True,
        capture_output=True,
        input=stdin,
    ).stdout.decode()


def test_a_crlf_text_file_in_the_index_is_reported(tmp_path):
    _git(tmp_path, "init", "-q")
    shutil.copy(REPO_ROOT / ".gitattributes", tmp_path / ".gitattributes")
    (tmp_path / "ok.py").write_bytes(b"x = 1\n")
    _git(tmp_path, "add", ".gitattributes", "ok.py")
    assert index_eol_violations(tmp_path) == []

    blob = _git(tmp_path, "hash-object", "-w", "--no-filters", "--stdin", stdin=b"x = 1\r\ny = 2\r\n").strip()
    _git(tmp_path, "update-index", "--add", "--cacheinfo", f"100644,{blob},bad.py")
    problems = index_eol_violations(tmp_path)
    assert len(problems) == 1 and problems[0].startswith("bad.py"), problems


# F64 (T-142): a hidden character can make source read differently from how it runs (a bidi override, a
# line separator, a zero-width character, a byte-order mark). The code points are written as escapes here.
_HIDDEN_CODE_POINTS = frozenset(
    {0x0085, 0x061C, 0x180E, 0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2028, 0x2029, 0x2060, 0xFEFF}
    | set(range(0x202A, 0x202F))  # the bidi embeddings and overrides, U+202A to U+202E
    | set(range(0x2061, 0x2065))  # the invisible operators, U+2061 to U+2064
    | set(range(0x2066, 0x206A))  # the bidi isolates, U+2066 to U+2069
)
# The Godot addon is vendored third-party code, not ours to edit.
_HIDDEN_EXCLUDED_PREFIXES = ("client/addons/",)


def hidden_character_violations(root: Path, tracked: list[str]) -> list[str]:
    """Every hidden character in the UTF-8 text files among `tracked`, as `file:line: U+XXXX`.

    Empty when clean. Binary files (any NUL byte) and files that are not UTF-8 are skipped. A byte-order mark
    is read as U+FEFF, so it is reported wherever it stands, at the start of a file included.
    """
    problems: list[str] = []
    for name in tracked:
        normalised = name.replace("\\", "/")
        if normalised.startswith(_HIDDEN_EXCLUDED_PREFIXES):
            continue
        path = root / normalised
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.split("\n"), 1):
            for char in line:
                if ord(char) in _HIDDEN_CODE_POINTS:
                    problems.append(f"{normalised}:{number}: U+{ord(char):04X}")
    return problems


def test_no_tracked_text_file_holds_a_hidden_character():
    assert hidden_character_violations(REPO_ROOT, checked_files()) == []


def test_an_untracked_file_with_a_hidden_character_is_reported_in_a_temporary_repository(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "new.py").write_bytes("value = 'a\u2028b'\n".encode("utf-8"))
    assert untracked_files(tmp_path) == ["new.py"]
    assert checked_files(tmp_path) == ["new.py"]
    assert hidden_character_violations(tmp_path, checked_files(tmp_path)) == ["new.py:1: U+2028"]


def test_an_untracked_file_with_a_cr_byte_is_reported_in_a_temporary_repository(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "new.py").write_bytes(b"x = 1\r\n")
    assert worktree_eol_violations(tmp_path, untracked_files(tmp_path)) == [
        "new.py holds a CR byte in the working tree"
    ]


def test_an_ignored_untracked_file_is_not_checked_in_a_temporary_repository(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_bytes(b"scratch.py\n")
    (tmp_path / "scratch.py").write_bytes("value = 'a\u2028b'\r\n".encode("utf-8"))
    assert untracked_files(tmp_path) == [".gitignore"]
    assert hidden_character_violations(tmp_path, checked_files(tmp_path)) == []


@pytest.mark.parametrize(
    "code_point",
    [
        "\u202e",
        "\u2066",
        "\u2028",
        "\u2029",
        "\u200b",
        "\u200d",
        "\u2060",
        "\ufeff",
        "\u061c",
        "\u0085",
        "\u180e",
        "\u2061",
        "\u2064",
    ],
)
def test_a_planted_hidden_character_is_reported_with_file_line_and_code_point(tmp_path, code_point):
    scratch = tmp_path / "sample.py"
    scratch.write_text(f"ok = 1\nvalue = 'a{code_point}b'\n", encoding="utf-8")
    assert hidden_character_violations(tmp_path, ["sample.py"]) == [f"sample.py:2: U+{ord(code_point):04X}"]


def test_the_list_of_tracked_files_is_decoded_as_utf8(monkeypatch):
    # The git output holds a non-ASCII name: a locale codepage would read it wrongly on Windows.
    raw = "caf\u00e9.gd\0plain.gd\0".encode("utf-8")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=raw))
    assert tracked_files(REPO_ROOT) == ["caf\u00e9.gd", "plain.gd"]


def test_a_byte_order_mark_at_the_start_of_a_file_is_reported(tmp_path):
    (tmp_path / "sample.gd").write_bytes(b"\xef\xbb\xbfextends Node\n")
    assert hidden_character_violations(tmp_path, ["sample.gd"]) == ["sample.gd:1: U+FEFF"]


def test_binary_and_vendored_files_are_not_scanned(tmp_path):
    (tmp_path / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xe2\x80\xae")
    (tmp_path / "invalid.txt").write_bytes(b"\xff\xfe\xe2\x80\xae not utf-8 text")
    (tmp_path / "client" / "addons" / "vendor").mkdir(parents=True)
    (tmp_path / "client" / "addons" / "vendor" / "x.gd").write_text("\u202e", encoding="utf-8")
    assert (
        hidden_character_violations(tmp_path, ["picture.png", "invalid.txt", "client/addons/vendor/x.gd"])
        == []
    )


def test_every_tracked_path_is_short_enough_for_a_git_install_on_windows():
    assert long_path_violations(tracked_files()) == []


def test_a_tracked_path_over_the_limit_is_reported_with_its_length():
    name = "a/" * 60 + "x.gd"
    assert long_path_violations([name, "short.gd"]) == [f"{name} is 124 characters, over 110"]
