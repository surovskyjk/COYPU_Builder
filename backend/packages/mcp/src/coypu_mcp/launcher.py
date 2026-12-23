"""The `coypu-builder-mcp` console script (T-146).

The server module imports the `mcp` extra at load time, so the console script points here instead. Without the
extra this prints one line and exits with status 2, rather than a traceback.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

MISSING_EXTRA_LINE = (
    "coypu-builder-mcp: the MCP server is not installed; in the backend folder run "
    "uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx"
)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        import jsonschema  # noqa: F401
        import mcp  # noqa: F401
        import mcp_types  # noqa: F401
    except ImportError:
        print(MISSING_EXTRA_LINE, file=sys.stderr)
        return 2
    from coypu_mcp.server import main as serve

    return serve(None if argv is None else list(argv))
