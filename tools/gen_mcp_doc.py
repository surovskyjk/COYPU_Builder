"""Rewrite the generated lists of `docs/mcp.md` from the MCP server's tool table (ADR 0028 §4, T-232).

The page holds two lists between their markers: the exposed tools (tool, method, writes, stability) and the
excluded methods with their reasons. Everything else on the page is hand-written and kept. Run from backend/:
`uv run python ../tools/gen_mcp_doc.py`. `--check` renders to memory, diffs against the file on disk and
exits 1 on mismatch: this is the CI freshness gate. A method the registry gains is placed by running this
script (it becomes a tool) or by naming it in `coypu_mcp/exclusions.py`.
"""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

from coypu_mcp.tool_list import rewrite

ROOT = Path(__file__).resolve().parents[1]
DOCS_PATH = ROOT / "docs" / "mcp.md"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="diff against the file on disk instead of writing"
    )
    args = parser.parse_args(argv)

    with open(DOCS_PATH, encoding="utf-8", newline="") as handle:
        current = handle.read()
    doc = rewrite(current)
    if doc is None:
        print(f"{DOCS_PATH}: the markers of the generated lists are missing", file=sys.stderr)
        return 2
    if args.check:
        if current == doc:
            return 0
        diff = difflib.unified_diff(
            current.splitlines(keepends=True),
            doc.splitlines(keepends=True),
            fromfile=str(DOCS_PATH),
            tofile="<generated>",
        )
        sys.stdout.writelines(diff)
        return 1

    with open(DOCS_PATH, "w", encoding="utf-8", newline="") as handle:
        handle.write(doc)
    print(f"wrote {DOCS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
