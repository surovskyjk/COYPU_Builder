"""The keyed sentences of the MCP server's resources (ADR 0019, T-232). Each key is a stable dotted name, its
template holds the English, and its `{name}` fields are the named arguments. A key is never reused for another
meaning."""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "mcp.resource.no_check_run": (
        "No check run has finished in this project yet: run checks_run, then read this resource again."
    ),
    "mcp.resource.no_quantities": (
        "No quantities have been computed for the active variant yet: run quantities_compute, then read this "
        "resource again."
    ),
    "mcp.resource.unknown": "There is no resource {uri}.",
}


def text(key: str, **args: object) -> str:
    """The English of `key` with its named arguments."""
    return MESSAGES[key].format(**args)
