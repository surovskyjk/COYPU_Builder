# T-201 — Backend start-up: import only what start-up needs

**Milestone:** P3 polish. **Depends on:** integration 8.
**ADRs:** 0012 (package architecture), 0001 (the client starts the backend).

## Context

The client starts the backend and waits for READY before it shows anything live. During T-188 the backend
took 16 s to become READY on the development machine under load, and `test_provider_snapshot_live`'s 15 s wait
failed. The architect measured `import coypu_server.app, coypu_server.handlers` with `-X importtime` on
integration 8's head. Under load it took 15.3 s, and almost all of that was modules that only one feature
needs:

| Module | Cumulative | Needed by |
|---|---|---|
| `networkx`, including its drawing package | 2.6 s | the derived network (`coypu_model.topology`) |
| `scipy.special` and `scipy.linalg` | 2.4 s | clothoid evaluation (Fresnel integrals) |
| `numpy.f2py` and `numpy.testing` | 0.5 s | nothing in the product |
| `coypu_io_gis.imagery.cuzk_wmts`, through `urllib.request` | 1.2 s | imagery fetches |
| `coypu_document.coypub` | 4.9 s | opening a project; most of this is the modules above, reached through it |

ADR 0012 already says the heavy optional dependencies are imported lazily inside their `io-*` modules. This
task extends that rule to the server's start-up path.

## Deliverables and contract

1. **The start-up path imports no feature-only module.**
   - `import coypu_server.app`, and whatever `serve` runs before it answers READY, loads none of these:
     `networkx`, `scipy`, `numpy.testing`, `numpy.f2py`, `ezdxf`, `ifcopenshell`, `rasterio`, `owslib`,
     `urllib.request`, `matplotlib`, `pydoc`.
   - Move each import into the function or the first-use helper that needs it. A pure package stays pure:
     moving an import does not add I/O.
   - Find out which module pulls in `numpy.testing` and `numpy.f2py`, and remove that path. If it is a
     dependency's own top-level import that cannot be avoided, report it and leave it.
2. **The first use stays fast where it matters.**
   - No frame-rate path pays a deferred import on its first call. Those paths are `design.preview`, the ghost
     previews and the `frame_table` reads.
   - After READY, the server imports the deferred modules in one background thread. A request that needs a
     module before that thread has loaded it imports it itself; Python's import lock makes that safe.
   - Skip the background warm-up if measurement shows it delays the first requests, meaning a
     `session.ping` taking over 100 ms during the warm-up. Report the numbers either way.
3. **A test of the import set.**
   - New `backend/tests/test_startup_imports.py`. In a fresh subprocess it imports `coypu_server.app` and
     asserts that none of the modules in item 1 is in `sys.modules`.
   - The test does not depend on machine load, because it checks module names, not time.
4. **The measurement.**
   - Report the median of 5 runs of `python -X importtime -c "import coypu_server.app"`, before and after,
     on the same machine with nothing else running. Report the time from process start to READY the same way.
   - The target is READY within 2 s on a quiet development machine. If it can't be reached, report what the
     rest of the time is spent on.
5. **`test_provider_snapshot_live.gd`.** It fails under load for two reasons, and both get fixed:
   - It waits 15 s for READY on its own. Make it use the runner's port wait, 60 s (T-160), from the same place
     the other live tests get it.
   - It runs `tools/make_provider_snapshot_live_project.py` with a blocking `OS.execute` while the backend is
     connected. Under load that writer takes about 8 s, which is mostly the same cold imports. The client's
     main thread is then blocked past the heartbeat limit (3 missed pings at 2 s), and the backend drops the
     connection with `E_DISCONNECTED`. Run the writer before `Backend.start()`, or without blocking the main
     thread.
6. **ADR 0012.** Add one sentence: the server's start-up path imports only what READY needs; a module that
   one feature needs is imported on first use, and `test_startup_imports.py` guards the list.

## Acceptance criteria

1. `test_startup_imports.py` passes. It fails when any one of the deferred imports is put back at module top
   level; show this with two mutants, `networkx` in `coypu_model.topology` and `scipy.special` in the clothoid
   module.
2. The quiet medians before and after are reported. READY is within 2 s, or the remaining cost is explained.
3. During the warm-up, every `session.ping` is answered within 100 ms. Show this with a test that sends 20
   pings during the first 2 s after READY. Under load the test keeps the median and 90 % rule.
4. The full backend suite passes, and so do the client's live tests, `check_deps`, ruff, the protocol docs
   check and the golden check. The golden values are unchanged.

## Outcome (2026-12-14)

- READY fell from 10.75 s to 5.79 s (quiet medians of 5), and the import time from 10.71 s to 5.31 s.
  The 2 s target is not met, and criterion 2's explanation is roadmap finding F106: the eager handler
  registry imports every feature.
- During the warm-up every ping is answered within 100 ms.

## Out of scope

- Changing any geometry, or replacing scipy or networkx.
- Client start-up beyond the READY wait.
