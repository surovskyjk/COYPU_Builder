"""The `coypu-builder-mcp` console script (T-146).

The script is a meta-package entry point, so it installs without the mcp extra. The server it starts is in
coypu_mcp, which needs that extra. Without it this prints one line and exits with status 2, not a traceback.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

MISSING_EXTRA_LINE = (
    "coypu-builder-mcp: the MCP server is not installed; install the backend with --extra mcp"
)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        from coypu_mcp.launcher import main as serve
    except ImportError:
        print(MISSING_EXTRA_LINE, file=sys.stderr)
        return 2
    return serve(argv)
