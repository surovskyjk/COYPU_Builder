# COYPU Builder backend

Python 3.13 service behind the Godot client: float64 railway domain kernel (alignments, LRS, cant,
kinematics), GIS ingestion, IFC 4.3 mapping and the `.coypub` SQLite document, exposed to the client over a
local WebSocket IPC (see `docs/protocol/`).

```powershell
uv sync                                   # create .venv with Python 3.13 and all dev deps
uv run pytest                             # golden + unit tests (fixtures in tests/fixtures)
uv run ruff check .                       # lint
uv run coypu-builder-backend inspect tests\fixtures\kralupy\kralupy_neratovice_092.xml
uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx   # optional: the GIS, MCP, IFC, PDF and XLSX packages
```

On a slow or low-clock machine, `COYPU_TIMING_SCALE` (a float, default 1.0) multiplies every timing budget the
tests check through `tests/timing_budget.py`; CI does not set it.

Package layout: the workspace packages under `packages/` (ADR 0012). The pure packages (`kernel`, `kinematics`,
`model`, `design`) do no I/O. The format families are `io-landxml`, `io-coypu`, `io-gis`, `io-mesh` and `io-ifc`.
`protocol` and `server` carry the IPC, and `cli` holds the console entry points.
