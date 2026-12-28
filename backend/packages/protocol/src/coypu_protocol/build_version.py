"""The version of the running build (T-343), such as `0.1.424+1a2b3c4d`: the commits up to it, and its commit.

The number rises with every merge, so another program can tell two builds apart and order them. The agreement
is in `docs/data-contracts/launcher.md`. Files and exports carry `coypu_kernel.__version__` instead, which
does not change with each commit.
"""

from __future__ import annotations

import os
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from coypu_kernel import __version__

GIT_TIMEOUT_S = 3.0
COMMIT_DIGITS = 8


def _checkout() -> Path | None:
    """The git checkout this module runs from, or None: an installed copy may lie in somebody else's."""
    for folder in Path(__file__).resolve().parents:
        if (folder / "backend" / "packages" / "protocol").is_dir():
            return folder if (folder / ".git").exists() else None
    return None


def _git_program() -> str:
    """git by its full path, looked for on `PATH` alone: Windows would run one in the current folder first."""
    name = "git.exe" if sys.platform == "win32" else "git"
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if os.path.isabs(folder) and os.path.isfile(program := os.path.join(folder, name)):
            return program
    raise FileNotFoundError(name)


def _git(root: Path, *args: str) -> list[str]:
    """The lines git answers with. `GIT_DIR` and its like, set inside a git hook, would name another
    repository."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    out = subprocess.run(
        [_git_program(), "-C", str(root), *args],
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=GIT_TIMEOUT_S,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout
    return out.decode("utf-8", "replace").split()


def version_of(root: Path | None) -> str:
    """The version of the checkout at `root`. The plain `coypu_kernel.__version__` when git cannot say: no
    checkout, no git, or a shallow copy, whose count of commits would be too low."""
    if root is None:
        return __version__
    try:
        shallow, commit = _git(
            root, "rev-parse", "--is-shallow-repository", f"--short={COMMIT_DIGITS}", "HEAD"
        )
        if shallow != "false":
            return __version__
        (count,) = _git(root, "rev-list", "--count", "HEAD")
    except (OSError, ValueError, subprocess.SubprocessError):
        return __version__
    major, minor, _patch = __version__.split(".")
    return f"{major}.{minor}.{int(count)}+{commit[:COMMIT_DIGITS]}"


@lru_cache(maxsize=1)
def build_version() -> str:
    """The version of this process's build, asked once: a later `git pull` does not change what runs."""
    return version_of(_checkout())
