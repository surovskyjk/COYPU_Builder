# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Commands

```powershell
# backend (run from backend/)
uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx  # Python 3.13 venv + dev deps + shapely/pyshp/rasterio + the MCP server + ifcopenshell + reportlab + openpyxl, as CI does
                                                                      # (uv is a winget package; if the current shell lacks it:
                                                                      # %LOCALAPPDATA%\Microsoft\WinGet\Packages\astral-sh.uv_*\uv.exe)
uv run pytest                              # all tests; golden fixtures live in tests/fixtures
uv run pytest tests/test_lrs_golden.py -k dense
uv run ruff check . ../tools ; uv run ruff format --check . ../tools   # CI's lint gate; drop --check to apply
uv run python ../tools/check_deps.py       # package and client-addon dependency rules (ADR 0012); a CI gate
uv run coypu-builder-backend inspect tests/fixtures/kralupy/kralupy_neratovice_092.xml
uv run coypu-builder-backend cuzk sheets tests/fixtures/kralupy/kralupy_neratovice_092.xml --dataset DMR5G   # ČÚZK sheets a corridor touches; `download --out <dir outside the repo>` fetches them
uv run coypu-builder-backend envelope tests/fixtures/kralupy/kralupy_neratovice_092.xml --buffer 250 -o $env:COYPU_DATA/Envelopes/kralupy_250m.geojson   # or .shp; COYPU_DATA = your data folder, outside the repo
uv run python ../tools/make_golden.py      # regenerate shared/golden/*.json (both test suites consume them)

# client (Godot 4.7.x, standard build)
..\tools\install_godot.ps1                 # one-time download into tools/godot (git-ignored)
tools\godot\Godot_v4.7.2-stable_win64.exe --path client --editor
uv run python ../tools/run_client_tests.py -a tests   # from backend/: client tests in an isolated run (own user://, home, port wait); -a tests/unit for the fast subset
tools\godot\Godot_v4.7.2-stable_win64_console.exe --headless --path client --import   # once after a fresh checkout or an addon move, before running tests
tools\run_dev.ps1                          # backend + client together
```

- System Python is 3.14; the backend is pinned to 3.13 (wheel coverage for IfcOpenShell/rasterio). Always go through `uv run`.
- The Windows console is cp1250 — use `python -X utf8` for scripts printing non-ASCII.

## Architecture invariants (see docs/adr)

- **Godot client = view + interaction only.** It never computes geometry the backend owns; it interpolates baked tables (`alignment.frame_table`, `run.get`) per frame and sends commands. No Qt, no other UI toolkit.
- **The backend is a uv workspace of packages** under `backend/packages/<name>/` (import name `coypu_<name>`, with `-` as `_`), in the tiers of ADR 0012. A package imports only what its `pyproject.toml` declares, and only from lower tiers. `tools/check_deps.py` enforces it in CI, and its pinned table belongs to the architect.
  - **The pure packages** (`kernel`, `kinematics`, `model`, `design`, `engines`, `params`) do no I/O and never import `protocol`.
  - The `io-*` packages convert formats ⇄ domain. `server` is the only package that knows the wire format.
  - Heavy optional deps (rasterio, OWSLib, ifcopenshell) are imported lazily inside their `io-*` modules.
  - `engines` is COYPU's vehicle and speed/cant engine, shared with COYPU and pinned by SHA-256. It changes only by the rule in its README: made in COYPU first, proven equal by COYPU's gate, then carried here with the pins.
- **float64 domain, float32 wire.** Every position sent to the client is relative to the Project Base Point (`coypu_kernel/crs.py: to_local`) and mapped to Godot axes `x = E−E0, y = H−H0, z = −(N−N0)`; meshes are additionally tile-local.
- **Stations are absolute metres** everywhere in the domain (LandXML `staStart` basis). COYPU's km appear only inside `coypu_io_coypu`.
- **Coordinate tokens** follow `coypu_io_landxml/dialects.py`, for every format:
  - *Order* says which token is the east axis and which the north axis.
    - `auto` is the format's native order: N, E for LandXML; E, N for LAS and GeoTIFF.
    - An explicit `EN` or `NE` always wins.
  - *Sign* applies only to Křovák values: positive (Y west, X south) values become `E = −Y`, `N = −X`.
  - So a LandXML Křovák file with positive tokens still gives `E = −t2`, `N = −t1`.
  - Never special-case a fixture.
- **Cant**: |mm|, `roll = −sign(κ)·asin(D/base)`, base 1500 mm default; `RotationPivot.LOW_RAIL` moves the track-plane centre, not the profile. Keep `coypu_kernel.lrs.frames` the single place this is applied.
- **Multi-modal**: `Mode` tags semantics; the LRS `(s, y, z)` model is shared by heavy rail, trams, trolleybus and service roads. Do not add rail-only assumptions to `coypu_kernel/lrs.py` or `coypu_model`.
- Prove geometry changes with the golden tests (`tests/test_lrs_golden.py`) — stations bit-identical to 1e-6, key points to 1e-9, dense polyline within the documented tolerance.

## Conventions

- Python: ruff (line length 110), type hints, frozen dataclasses for domain values, msgspec Structs for protocol messages. No comments that restate code.
- GDScript: typed, tabs, one autoload per concern (`Backend`, `Session`, `Origin`, `EventBus`), no logic in `.tscn`.
  - Code lives in feature addons, `client/addons/coypu_<feature>/` (`core`, `shell`, `viewport`, then one per authoring feature).
  - Each addon's `addon.cfg` declares the addons it may use, and `tools/check_deps.py` checks it.
  - `client/scene/main.tscn` and `project.godot` are the composition root; the autoloads live in `coypu_core`.
  - Commit the `.uid` file of every new script, tests included.
- Cross-language behaviour (frame interpolation, trainset chain, origin mapping) is validated against `shared/golden/*.json` on both sides.
  A test compares a golden float within a tolerance, never with `==`: a golden is written on one platform and read on all.
- Timing tests use `backend/tests/timing_budget.py` or `client/tests/helpers/timing_budget.gd`.
  - A test passes when the median is within the budget and at least 90 % of the samples are within 1.5 × the budget.
  - `COYPU_TIMING_SCALE` (default 1) multiplies every budget, for a slower machine. Hang guards stay unscaled.
  - Every script or test that starts a backend has a deadline, so a hang fails instead of waiting.
- ADRs in `docs/adr/` (numbered); update the relevant ADR when an invariant changes.
- No local absolute paths (a user profile folder, a personal data drive) in any committed file. Refer to the
  user's data folder as `${COYPU_DATA}` (an environment variable), and make tests skip when it is unset.
- LF line endings everywhere (`.gitattributes`); never rely on platform newlines in string literals.

## Working from a task specification

Implementation work is driven by self-contained work orders in `docs/tasks/task_*.md`, tracked in
`ROADMAP.md`. If the user names a task (e.g. "do T-110" or "implement task_110"), read that file plus
`docs/tasks/README.md` first and treat both as binding:

- Signatures and data shapes under **Contract** are what other tasks are written against, so do not rename or
  reshape them. If the contract is wrong, make the smallest change that satisfies its acceptance criteria and
  report it first, with the reason.
- Edit the paths under **Deliverables**. If the contract or an acceptance criterion can only be met by editing
  an unlisted file, make the minimal edit and list it in the report.
- Golden files are regenerated with `tools/make_golden.py`, never hand-edited. An unexpected golden change
  is a finding to report.
- `ROADMAP.md` is maintained by the architect session; workers do not edit it.
- Do not commit or push unless asked.

## Reference implementations (read-only, outside this repo)

Their locations on this machine are in `CLAUDE.local.md` (git-ignored, loaded locally).

- **COYPU Feeder**: `src/geometry/candidates.py` — PI/clothoid model; `src/landxml/builder.py` — Feeder LandXML
  dialect.
- **COYPU (thesis project)**: `readfile.py` (`ParseLandXML`, `discretizeSpiral`), `vehicle_engine.py`,
  `batch_export.py`, `gui.py` (around line 4106), `project_file.py` — COYPU parser, kinematics semantics,
  CSV/archive formats.
