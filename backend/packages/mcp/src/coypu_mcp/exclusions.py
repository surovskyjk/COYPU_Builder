"""The methods the MCP server does not expose, each with its reason (ADR 0028 §4, T-232 contract 3).

Every method of the registry is either a tool of the generated table or named here, by its exact name: no
pattern and no prefix, so a new method is never excluded by accident. The table of exposed tools is recorded
in `docs/mcp.md`, and `coverage_problems` compares the registry with both, so a new method fails the coverage
test until it is placed: excluded here, or listed by regenerating `docs/mcp.md` (`tools/gen_mcp_doc.py`).

The reasons are a closed set, the categories the recipe runner's `RECIPE_EXCLUDED` (T-231 A) also uses. The
two tables differ by purpose: a file-writing export is a tool here and a recipe `exports` entry there.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final

SESSION: Final = "session"
CLIENT_EVENT: Final = "client_event"
BINARY_DISPLAY: Final = "binary_display"
INTERNAL: Final = "internal"

REASONS: Final[Mapping[str, str]] = {
    SESSION: "session control and connection state, which the server itself handles",
    CLIENT_EVENT: "sent only by the app, for what it draws while the user drags or points",
    BINARY_DISPLAY: "a read whose whole answer is display data for the app: tiles, meshes, tables, images",
    INTERNAL: "stability `internal`: the app's own method",
}
"""The closed set of reasons, each with what it means."""

EXCLUDED: Final[Mapping[str, str]] = {
    # session control: the link says hello and keeps the connection; `job.cancel` stays a tool
    "session.hello": SESSION,
    "session.ping": SESSION,
    # stability internal: the app's halves of the view capture and of a snapshot upload
    "view.capture_result": INTERNAL,
    "review.attach_snapshot": INTERNAL,
    # the end of the app's project, and the copies of its unsaved work (T-326)
    "project.close": INTERNAL,
    "recovery.list": INTERNAL,
    "recovery.open": INTERNAL,
    "recovery.delete": INTERNAL,
    # the ghosts the app draws while a handle is dragged or the pointer moves; the command itself checks and
    # refuses with the same key, and its undo is one step
    "design.preview": CLIENT_EVENT,
    "object.preview": CLIENT_EVENT,
    "structure.preview": CLIENT_EVENT,
    "drainage.preview": CLIENT_EVENT,
    "junction.preview": CLIENT_EVENT,
    "generator.preview": CLIENT_EVENT,
    "assembly.preview": CLIENT_EVENT,
    # a pick on the sheet the app has composed; the composition is display data the server never asks for
    "drawing.pick": CLIENT_EVENT,
    # frame tables, meshes, tiles, images and pose tables the app draws
    "alignment.frame_table": BINARY_DISPLAY,
    "alignment.track_mesh": BINARY_DISPLAY,
    "terrain.tiles": BINARY_DISPLAY,
    "terrain.tile": BINARY_DISPLAY,
    "imagery.tiles": BINARY_DISPLAY,
    "imagery.tile": BINARY_DISPLAY,
    "context.tiles": BINARY_DISPLAY,
    "pointcloud.tiles": BINARY_DISPLAY,
    "pointcloud.tile": BINARY_DISPLAY,
    "pointcloud.section": BINARY_DISPLAY,
    "realitymesh.tiles": BINARY_DISPLAY,
    "realitymesh.tile": BINARY_DISPLAY,
    "context.tile": BINARY_DISPLAY,
    "context.mesh": BINARY_DISPLAY,
    "basemap.get": BINARY_DISPLAY,
    "speeds.get": BINARY_DISPLAY,
    "corridor.surface_mesh": BINARY_DISPLAY,
    "object.mesh": BINARY_DISPLAY,
    "object.instances": BINARY_DISPLAY,
    "structure.mesh": BINARY_DISPLAY,
    "cable.scene": BINARY_DISPLAY,
    "drainage.scene": BINARY_DISPLAY,
    "junction.mesh": BINARY_DISPLAY,
    "generator.mesh": BINARY_DISPLAY,
    "drawing.compose": BINARY_DISPLAY,
    "drawing.font": BINARY_DISPLAY,
    "review.snapshot": BINARY_DISPLAY,
    "material.image": BINARY_DISPLAY,
    "camera_path.bake": BINARY_DISPLAY,
    "label.model": BINARY_DISPLAY,
}
"""Each method the server does not expose, with its reason from `REASONS`."""


def coverage_problems(
    registry: Iterable[tuple[str, str]], excluded: Mapping[str, str], listed: Iterable[str]
) -> list[str]:
    """What breaks the coverage rule, one line per method, each naming it: a method of `registry` (its name
    and stability) that is neither excluded nor `listed`; one that is both; an `internal` method listed; an
    excluded name the registry does not hold; a reason outside the closed set; an `internal` method whose
    reason is not `internal`; and a listed name the registry does not hold."""
    stability = dict(registry)
    shown = set(listed)
    problems: list[str] = []
    for name in sorted(stability):
        if name not in excluded and name not in shown:
            problems.append(f"{name}: neither exposed nor excluded; list it or exclude it with a reason")
        elif name in excluded and name in shown:
            problems.append(f"{name}: both exposed and excluded")
        elif name in shown and stability[name] == "internal":
            problems.append(f"{name}: stability internal, so it is never exposed")
    for name, reason in sorted(excluded.items()):
        if name not in stability:
            problems.append(f"{name}: excluded, but the registry has no such method")
        if reason not in REASONS:
            problems.append(f"{name}: the reason {reason!r} is not one of {sorted(REASONS)}")
        elif stability.get(name) == "internal" and reason != INTERNAL:
            problems.append(f"{name}: stability internal, so its reason must be {INTERNAL!r}")
    for name in sorted(shown - set(stability)):
        problems.append(f"{name}: listed as a tool, but the registry has no such method")
    return problems
