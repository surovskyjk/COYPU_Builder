# ADR 0012 — Workspace packages and client feature addons

Status: accepted (2026-12-10). The user chose a monorepo of packages (Phase 2 definition D6, D10, 2026-12-10).

## Context

Phase 2 turns Builder from a viewer into an authoring tool: alignment design, sections, junctions, placement,
checks, drawings and IFC. These will all be added by workers in parallel. Today the backend is one Python
package (`coypu_builder`) whose layering (`domain/` pure, `io/` converts, `server/` knows the wire) is a
convention. Nothing enforces it. The client is one Godot project with folders by concern.

The user asked for a modular product, divided into separate packages (D6), as a monorepo (D10). The kernel
should be shareable with the other COYPU tools (I1). Mods are out of the MVP (D36), but their seams stay.

## Decision

1. **The backend becomes a uv workspace.**
   - The workspace root is `backend/`, and each package lives in `backend/packages/<name>/` with its own
     `pyproject.toml` and `src/coypu_<name>/`.
   - The distribution names are `coypu-<name>`.
   - The first cut:

     | Package | Holds | May depend on |
     |---|---|---|
     | `kernel` | crs; geometry elements; evaluated `Alignment`, LRS, frames, sampling, chainage mapping; TIN and grid surfaces and their queries | numpy, scipy, pyproj |
     | `params` | the definition language (ADR to come): schema, safe expressions, units, loading | — (third-party parsers only) |
     | `kinematics` | runs, run tables, trainsets, and later the engine shared with COYPU (D13) | `kernel` |
     | `model` | entities, ids, the common design fields, network and topology, anchors, assets, layers, WBS, sources and context features | `kernel` |
     | `design` | alignment design, sections and assemblies, corridors and earthworks, analysis, junction families, structures, placement and the rule engine, checks | `kernel`, `model`, `params`, `kinematics` |
     | `document` | the `.coypub` repository, codec, migrations, history journal, variants, embedded definitions | `kernel`, `model`, `design` |
     | `io-<family>` | one package per format family: `landxml`, `coypu`, `gis` (rasters, vectors, providers, imagery), `mesh`, `ifc`, and later `dxf`, `bcf`, `drawings`, `reports`, `render` | the layers above, plus their heavy optional dependencies, imported lazily |
     | `imports` | the import framework (registry, runner, staging, change reports) | the layers above and the `io-*` interfaces |
     | `protocol` | the msgspec wire messages | `kernel`, `model` (types only) |
     | `server` | IPC transport, sessions, command dispatch, handlers | everything above |
     | `cli` | the console entry points, and later the headless build (D36) | `server` or the layers directly |
     | `mcp` | the MCP server | `protocol` and its client only |

   - Pure packages (`kernel`, `params`, `kinematics`, `model`, `design`) do no I/O and never import
     `protocol`.
2. **A package may import only what its `pyproject.toml` declares.** `tools/check_deps.py` (standard library,
   `ast`) checks every import in every package against its declared workspace dependencies and the layer order
   above. CI fails on a violation. The `pyproject` files are the one place the rules live.
3. **The client becomes feature addons.**
   - Each lives in `client/addons/coypu_<feature>/`:
     - `core`: autoloads, IPC, origin, translation, and the domain mirror;
     - `shell`: ribbon, docks, presets, themes, dialogs, and later the command line;
     - `viewport`: cameras, terrain, context, track and vehicle display, view modes;
     - later, one addon per authoring feature (alignment, sections, junctions, library and placement,
       structures, profile and bands, plan, cross-section, sheets, checks), and `xr`.
   - Each addon declares the addons it may use in `addon.cfg`.
   - `tools/check_deps.py` also checks the client: a script may name another addon's `class_name`, `preload`
     its path or reach its autoload only if that addon is declared.
   - `client/scene/main.tscn` and `project.godot` stay at the client root as the composition root.
4. **Tests.**
   - Backend tests stay in one tree, `backend/tests`, in the first cut. They run across the workspace with one
     `conftest.py`, so fixtures and goldens do not move.
   - Moving the shareable packages' tests (`kernel`, `kinematics`) into their packages comes later.
   - Client tests stay in `client/tests`.
5. **The restructure is one scripted, repeatable move.**
   - `tools/restructure/` holds a mapping file (old path → new path) and a script. The script applies the
     moves with `git mv` and rewrites imports and `res://` paths. It is idempotent.
   - It is developed against a frozen base and re-applied once, when no other worktree is in flight.
   - Goldens must stay bit-identical, and every test must pass unchanged in substance.
   - After it lands, the script is deleted. The mapping file stays in `docs/` as the record.
6. **The kernel stays shareable.** `kernel` depends on nothing of Builder's, has no wire types and keeps
   stations in absolute metres (CLAUDE.md). Feeder and COYPU may depend on it by version later (I1).
7. **Mods.** ADR 0010's decisions 4 and 5 stay proposed (D36). The addon boundaries are drawn so that a later
   `ModApi` can expose an addon's public surface without reaching into its internals.

## Alternatives rejected

- **Separate repositories per package.** Cross-package changes would need coordinated releases, and parallel
  workers would need several checkouts. The user chose a monorepo (D10).
- **One package with an import-linter configuration.** This enforces layers, but it cannot give the kernel a
  release of its own, and nothing stops a heavy dependency from leaking into it.
- **Moving tests into each package now.** That doubles the size of the restructure for no runtime benefit.

## Consequences

- Every import path changes once. The scripted move keeps `git log --follow` history, and the mapping file
  records each change.
- A new feature starts by choosing its package and addon, and the checker keeps it honest.
- CLAUDE.md's commands and invariants are updated with the restructure: `domain/` becomes the pure packages.
