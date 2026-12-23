"""The one command that installs the backend's optional packages (T-305).

`uv sync` makes the environment match its arguments exactly: it removes the extras that are not named. A
message that named a single extra therefore removed the other ones when it was followed. Every message names
this command.
"""

from __future__ import annotations

from typing import Final

EXTRAS: Final = ("gis", "mcp", "ifc", "pdf", "xlsx")
"""Every optional extra of the backend, in the order the documentation gives them."""

SYNC_COMMAND: Final = "uv sync " + " ".join(f"--extra {name}" for name in EXTRAS)
