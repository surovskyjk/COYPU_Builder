"""`coypu-builder-mcp`: an MCP server that is a client of the IPC protocol (ADR 0010, decision 6).

The package depends on the `mcp` SDK, which its modules import at module level.
"""

from importlib.metadata import version as _distribution_version

__version__ = _distribution_version("coypu-builder")
