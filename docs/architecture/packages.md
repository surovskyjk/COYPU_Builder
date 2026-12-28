# Backend packages

The backend is a uv workspace (ADR 0012). Each package lives in `backend/packages/<name>/` with its own
`pyproject.toml` and `src/coypu_<name>/`. `tools/check_deps.py` enforces the rules below, and CI runs it.

## Layers

| Package | Tier | Pure | Holds | Declared Builder dependencies |
|---|---|---|---|---|
| `kernel` | 0 | yes | crs, ids and modes, geometry, Alignment, LRS, frames, sampling | none |
| `params` (foreign) | 0 | yes | the definition language (ADR 0016) | none |
| `engines` (foreign) | 0 | yes | COYPU's vehicle and speed engines, vendored byte-identical | none |
| `kinematics` | 1 | yes | runs, run tables, trainsets, vehicle definitions | kernel |
| `model` | 1 | yes | entities, design fields, network and topology, sources | kernel |
| `design` | 2 | yes | alignment design, sections, corridors, earthworks, analysis, placement (items, assemblies, generators) | kernel, model, params |
| `protocol` | 2 | no | the msgspec wire messages; the user folders (`paths`); the version of the running build (`build_version`) | kernel, model |
| `document` | 3 | no | the `.coypub` codec, migrations, repository and store | kernel, model, kinematics, design, protocol |
| `mcp` | 3 | no | the MCP server, a client of the protocol | protocol |
| `io-landxml` | 4 | no | LandXML reader and writer | kernel |
| `io-mesh` | 4 | no | mesh export, optional `gis` extra (shapely) | kernel, model, design |
| `io-ifc` | 4 | no | IFC import and export, optional `ifc` extra | none |
| `io-coypu` | 5 | no | COYPU inputs and kinematics CSV | kernel, kinematics, io-landxml |
| `io-gis` | 6 | no | the import framework (registry, runner, jobs), rasters, vectors, providers, imagery, caches | kernel, model, kinematics, design, document, protocol, io-landxml, io-mesh, io-ifc, io-model |
| `server` | 7 | no | IPC transport, sessions, handlers | everything above, and document |
| `cli` | 8 | no | the console entry points | server, io-gis, io-coypu, io-landxml, kernel, protocol |
| `coypu-builder` | meta | no | docstring only; the console scripts live in `cli` and `mcp` | all members |

The tier and the pure flag of each package are pinned in the architect's table in `tools/check_deps.py`
(`PINNED`). A package's `[tool.coypu]` must agree with its row, so a package cannot promote itself.

The last column is what each `pyproject.toml` declares today. ADR 0012's table says what a package may
depend on; a package declares only what it uses, which may be less.

## Rules the checker enforces

- A package imports only the workspace packages and third-party modules its `pyproject.toml` declares,
  optional extras included. An extra-only dependency may not be imported at module level.
- A package imports only packages of a strictly lower tier, and no package imports the meta-package.
- A pure package does no I/O: no stdlib I/O module (`socket`, `sqlite3`, `subprocess`, `urllib`, `shutil`,
  `tempfile`, `asyncio`, and the others in `IO_MODULES`), no builtin `open` and no pathlib file reads or
  writes. It uses only the third-party modules its `PINNED` row allows.
- Literal `import_module("x")` and `__import__("x")` count as imports.
- Every `backend/packages/<name>/` has a `pyproject.toml` and `src/<import_name>/`, and no module lies
  outside that source package. A syntax error is reported with its file name.
- The import graph is acyclic.
- `JOB_PACKAGES` in `coypu_io_gis.jobs` is a subset of the workspace import names. A job target may name only
  a module inside those packages.
- When `tools/check_deps_client.py` exists, its `main([])` exit code and violations are folded into the result.

## Decisions recorded for the restructure

- **Readers stay outside the document layer.** The project file (`coypu_document.coypub`) does not import the
  reader registry. The caller passes a `ReaderCatalogue` (`coypu_document/readers.py`). The installed catalogue
  is `coypu_io_gis.catalogue.INSTALLED`, and `NO_READERS` is the default for a caller that installs none.
- **The user folders live in `coypu_protocol.paths`.** It gives the config, runtime and cache folders, all
  moved by `COYPU_BUILDER_HOME`. The attach discovery file is part of the protocol, and protocol is the lowest
  non-pure package, so it is the one place every higher package can reach.
  `coypu_document/locations.py` builds the provider cache folders on it and checks provider ids. The store
  and the provider cache (`coypu_document/cache.py`) use it, so `document` declares `protocol`.
- **The import framework stays in io-gis.** It is deferred (ADR 0012): the registry, runner and jobs are not a
  separate `imports` package until a second reader family exists. The reader contract a plugin imports is
  `coypu_io_gis.sources.registry` (ADR 0010).
- **io-* packages may depend on other io-* packages below them** that the restructure map lists.
- **Foreign members.** `params` and `engines` are not written by the restructure. `check_deps` binds their table
  rows when their directories exist, and they may be absent on a base that lacks them.

## Corrections to the earlier layout note

- io-gis does not declare or import io-coypu. An earlier draft of this note listed that edge in error.
- `document` depends on `design` as well as `kernel`, `model` and `kinematics` (ADR 0012).
- `mcp` depends on `protocol` only, and reads the product version from the installed metadata.
- `io-mesh` has a `gis` extra (shapely). `coypu-builder[gis]` forwards to the gis extras of io-gis, io-mesh and
  server.
- The shareable packages (`kernel`, `kinematics`, `params`, `engines`) declare `requires-python = ">=3.13"` with
  no upper bound.
