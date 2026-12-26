"""The link of a linked file (T-312, ADR 0032, point 3): its text, how it is made, and how it becomes a path.

A link is relative, with "/" between its parts. Its root is `project`, the folder of the project file, or the
name of a root that each computer maps to a folder of its own. A file that neither reaches has no link in the
project, and only the settings of the computer that made it know its place (`link_settings.py`).

A project file is untrusted, so a link becomes a path only here: each part must pass the checks of
`store.unsafe_reason`, `..` may lead only a link below the project's folder, and only when the user of this
computer made that link, and no part below the root may be a symbolic link or a junction.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path

from coypu_document import store as project_store
from coypu_model.context import refused_character

PROJECT_ROOT = "project"
MAX_LINK_PARTS = 64
MAX_LINK_CHARS = 1024
MAX_LEADING_UPS = 8  # the most `..` a link read from a file may begin with
MAX_NEW_UPS = 3  # and the most a new link is given: a file further away is better under a named root
_ROOT_NAME = re.compile(r"[a-z][a-z0-9_-]{0,39}", re.ASCII)
_UP = ".."


@dataclass(frozen=True)
class SourceInfo:
    """The fields a common data environment asks for (ADR 0032, point 6), all optional."""

    code: str = ""
    revision: str = ""
    status: str = ""
    suitability: str = ""
    discipline: str = ""
    author: str = ""
    note: str = ""


INFO_STATUSES = ("", "wip", "shared", "published", "archived")
MAX_INFO_CHARS = 200
MAX_NOTE_CHARS = 2_000


def info_field_error(info: SourceInfo) -> str | None:
    """The name of the first field a project cannot hold, or None."""
    for item in fields(info):
        value = getattr(info, item.name)
        limit = MAX_NOTE_CHARS if item.name == "note" else MAX_INFO_CHARS
        if not isinstance(value, str) or len(value) > limit:
            return item.name
        if any(0xD800 <= ord(character) < 0xE000 for character in value):
            return item.name  # half a surrogate pair: a project file is UTF-8
        lines = value.replace("\n", "") if item.name == "note" else value  # a note may have lines
        if any(refused_character(character) for character in lines):
            return item.name
    return "status" if info.status not in INFO_STATUSES else None


def root_name_ok(name: object) -> bool:
    """Whether `name` may name a root: `project` is the project's own and is never mapped."""
    return isinstance(name, str) and _ROOT_NAME.fullmatch(name) is not None and name != PROJECT_ROOT


def leading_ups(link: str) -> int:
    count = 0
    for part in link.split("/"):
        if part != _UP:
            break
        count += 1
    return count


def link_ok(root: str | None, link: str | None) -> bool:
    """Whether the text of a link may be used at all. It says nothing about the disk."""
    if root is None or link is None:
        return root is None and link is None
    if root != PROJECT_ROOT and not root_name_ok(root):
        return False
    if not isinstance(link, str) or not 0 < len(link) <= MAX_LINK_CHARS:
        return False
    parts = link.split("/")
    ups = leading_ups(link)
    if ups and (root != PROJECT_ROOT or ups > MAX_LEADING_UPS):
        return False
    named = parts[ups:]
    return 0 < len(named) and len(parts) <= MAX_LINK_PARTS and all(map(project_store.safe_name, named))


def joined(base: Path, link: str) -> Path:
    """The path of a link that passed `link_ok`, without looking at the disk."""
    path = base
    for part in link.split("/"):
        path = path.parent if part == _UP else path / part
    return path


def is_redirected(base: Path, link: str) -> bool:
    """Whether a part of the link below its lowest folder is a symbolic link or a junction, so the path
    would leave the folder it names. The folder itself may be one: the user chose it. This looks at the
    disk, so a slow drive makes it wait: it runs only where the file itself is looked at."""
    path = base
    for part in link.split("/"):
        if part == _UP:
            path = path.parent
            continue
        path = path / part
        if os.path.islink(path) or os.path.isjunction(path):
            return True
    return False


def _parts_below(path: Path, folder: Path) -> tuple[str, ...] | None:
    """The parts of `path` below `folder`, or None when it is not below it. Letter case counts as the
    system's file names do."""
    own = path.parts
    base = folder.parts
    if len(own) <= len(base):
        return None
    if any(os.path.normcase(a) != os.path.normcase(b) for a, b in zip(own, base, strict=False)):
        return None
    return own[len(base) :]


def absolute(path: Path) -> Path:
    """`path` made absolute, with `.` and `..` taken out and no link followed."""
    return Path(os.path.abspath(path))


def without_redirects(path: Path) -> Path:
    """`path` made absolute, and where it leads when a part of it is a symbolic link or a junction: a link
    names the file itself, since a redirected part is never followed. Any other path keeps its spelling, so a
    mapped drive stays the drive the user chose."""
    own = absolute(path)
    parts = (own, *own.parents)
    if any(os.path.islink(part) or os.path.isjunction(part) for part in parts):
        return Path(os.path.realpath(own))
    return own


def _upwards(path: Path, folder: Path) -> str | None:
    """A link that leaves `folder` by `..`, or None when the two share no folder that is a place of the
    project's own: a drive, a share, or the folder that holds the users' folders."""
    try:
        users = Path.home().parent
    except (OSError, RuntimeError):
        users = None
    for ups in range(1, MAX_NEW_UPS + 1):
        if ups > len(folder.parts) - 1:
            return None
        common = folder.parents[ups - 1]
        if common == Path(common.anchor) or (users is not None and _parts_below(users / "x", common)):
            return None  # the drive itself, or a folder above the users' folders
        below = _parts_below(path, common)
        if below is not None:
            return "/".join((_UP,) * ups + below)
    return None


def link_for(
    path: Path, project_folder: Path | None, roots: Mapping[str, Path]
) -> tuple[str | None, str | None]:
    """The root and the link a file gets: below the project's folder first, then below the named root that
    leaves the shortest link, then beside the project's folder by `..`. (None, None) when none reaches it:
    then only this computer's settings know its place."""
    own = absolute(path)
    if project_folder is not None:
        below = _parts_below(own, absolute(project_folder))
        if below is not None and link_ok(PROJECT_ROOT, "/".join(below)):
            return PROJECT_ROOT, "/".join(below)
    best: tuple[int, str, str] | None = None
    for name in sorted(roots):
        below = _parts_below(own, absolute(roots[name]))
        if below is None or not link_ok(name, "/".join(below)):
            continue
        if best is None or len(below) < best[0]:
            best = (len(below), name, "/".join(below))
    if best is not None:
        return best[1], best[2]
    if project_folder is not None:
        text = _upwards(own, absolute(project_folder))
        if text is not None and link_ok(PROJECT_ROOT, text):
            return PROJECT_ROOT, text
    return None, None
