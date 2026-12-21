# T-242 — Scenario 2: a tram line, a trolleybus link and a service road on a blank project (backend)

**Milestone:** P4.M4 Presentation and VR, the MVP exit (D41, scenario 2).
**Depends on:** T-241 Part A (the scenario harness, `assemble_scenario`); T-213; T-220; T-227; T-231 B.
**ADRs:** 0028, 0027, 0024 (IfcRailway and IfcRoad), 0023, and Phase 3's 0015, 0018, 0020–0022; Phase 1's
terrain providers (T-133).
**Estimate:** large, L, 8–10 h.

## Context

D41's second scenario: "From a blank project: a tram line with a street junction, a trolleybus link and a
service road, from provider terrain to IFC." It proves that the shared LRS model serves tram, trolleybus and
road modes (CLAUDE.md, multi-modal), and that a project can start with no source file at all.

**Location.** The scenario needs open fields, open data, and terrain that CI can serve without a network. It is
placed beside the Kralupy line, inside the area the synthetic terrain covers (the fixture's stations 12 700 to
17 500 m). In CI, the detailed-terrain provider is served by the repository's synthetic sheet service, with
sheets sampled from the same analytic surface. The real-data run uses the live providers. The worker picks a
box of about 1.5 km by 1 km of open fields within 2 km of the line, using open land-use map data. Only the
box's coordinates go in the README.

**What "a street junction" means here.** A double-track tram line runs along a new street. At a cross street, a
single-track branch leaves it: a tram turnout on the near track, then a crossing over the far track, and the
branch continues along the cross street. This uses the synthetic tram families of T-186 and T-206
(`tram_turnout_r50_1in5`, `tram_branch_crossing`), and T-187's `continues` for the branch.
`tram_street_crossing` serves only the cross street.

## Deliverables

- `backend/tests/fixtures/scenarios/scenario_2/`: `recipe.yaml`, `drawing_set.yaml`, `expected.json`,
  `README.md`.
- `backend/tests/fixtures/scenarios/assemble.py`: scenario 2's inputs (contract 1), including T-241's
  `buffer_stop_simple` item.
- `backend/tests/fixtures/synthetic/cuzk_service.py` (extended): the synthetic sheet service. It publishes the sheets a
  box touches, each sampled from `terrain.surface` at 2 m, with the box's sheet outlines. It is a context manager,
  `with synthetic_sheet_service(box) as feeds:`, so its lifetime is the scenario's.
- `backend/tests/test_scenario_2.py`, marked `scenario`; `backend/tests/test_scenario_2_real.py`, marked
  `network`, skipped when `COYPU_DATA` is unset.
- A tutorial chapter, "A tram line from a blank project", in `docs/manual/en/` and `docs/manual/cs/`, after
  T-241's.

## Contract

1. **Assembly.** `assemble_scenario("scenario_2", dest, real=False)` starts the synthetic sheet service for the
   box and points the `cuzk-dmr5g` provider at it, through the test-only environment hook `COYPU_TEST_SHEET_FEEDS`, read
   once at backend start and set by `run_client_tests.py` and the e2e helpers. The feed URL stays out of canonical
   dumps. With
   `real=True` it does neither, and adds a `copernicus-glo30` import for the surroundings. The recipe's only
   input file is the buffer-stop item.
2. **The recipe**, in this order:
   1. **Project and terrain:** `project.new` from the built-in `tram` template, in EPSG:5514, with the base
      point at the box's centre. Then `import.run` with `provider: cuzk-dmr5g`, clipped to the box plus 200 m,
      and `catalogue.import` of the buffer-stop item.
   2. **The tram line:** `design.create_from_points` with the `tram` template, about 1.2 km along the new street,
      with at least two curves. Then `design.add_parallel` with the template's spacing. Sections:
      `tram_embedded` along the street and `tram_grass` beyond its end.
   3. **The cross street:** a road design from the `trolleybus` template, crossing the tram line at 60° to 90°,
      with the `trolleybus_road` section. The `tram_street_crossing` family is used only for this cross street,
      at 60° to 90°.
   4. **The street junction:**
      - a `tram_turnout_r50_1in5` on the near track, before the cross street;
      - a `tram_branch_crossing` (T-206 C) where the branch, continued from the turnout's leg, crosses the far track;
      - a branch design that continues from the turnout's diverging leg and runs about 300 m along the cross
        street. It ends at a buffer stop, T-241's `buffer_stop_simple` item, copied beside this recipe.
   5. **A tram stop:** platforms by rule on both tracks, 60 m long, with the tram platform height of the rule's
      parameters.
   6. **The overhead line:** catenary by rule over the tram line and the branch, in tram mode.
   7. **The trolleybus link:** a `trolleybus` road design of about 600 m from the far end of the cross street,
      with the `trolleybus_road` section and trolleybus wires by rule.
   8. **The service road:** a road design of about 400 m from the cross street to the edge of the box. It uses
      the `trolleybus_road` section, with parameter overrides that make it one 4.5 m carriageway with a 2.5 %
      one-sided crossfall. If the section has no parameters for this, the worker uses the closest the section
      allows and reports it. A new section file is out of scope.
   9. **Rules, stages, WBS and prices:**
      - the built-in tram and road example rule packs active;
      - "Stage 1": the tram line, the junction, the stop and the overhead line;
      - "Stage 2": the trolleybus link and the service road;
      - the example WBS template and the example price list active.

   **Exports:**
   - IFC 4.3, validated (T-227), with the terrain off;
   - quantities and the estimate as CSV and XLSX;
   - a drawing set as PDF and DXF: a plan at 1:500, one profile per design at 1:500/1:50, cross-sections every
     50 m, a junction detail at 1:200, and a schematic;
   - glTF.
3. **Checks pass:** zero errors. Each warning is listed in the README with its reason.
4. **`expected.json`** has the shape and the comparison rules of T-241's contract 5.

## Acceptance criteria

1. The build exits with code 0, in at most 3 min on the target PC and at most 8 min on a CI runner. Both times go
   in the report.
2. Every count and total in `expected.json` matches.
3. Terrain:
   - the project's sources list the provider with its licence and attribution (T-133);
   - the ground profile under the tram line equals `terrain.surface` within 0.05 m at every 10 m station.
     That is the error of the 2 m grid, measured and reported.
4. Modes:
   - the tram designs carry the mode `tram`, the cross street and the trolleybus link `trolleybus`, and the
     service road `road`;
   - every design's frame table and LRS behave as the heavy-rail designs do. The repository's golden tests
     are untouched.
5. The street junction:
   - the turnout and the crossing solve with no flag;
   - the crossing's angle lies inside the family's range;
   - the branch's start lies on the leg's end within 1 mm.
6. Checks: zero errors, and the warnings match the README's list.
7. Quantities:
   - every total equals the sum of its parts within 1e-9 relative;
   - the estimate equals the sum of its lines to the cent;
   - there are no unpriced lines;
   - the quantities split by stage add up to the whole within 1e-9 relative.
8. IFC:
   - the file passes the three validation layers;
   - it holds an `IfcRailway` for the tram, with its track parts and the junction's two turnout parts, and an
     `IfcRoad` for the trolleybus link, the cross street and the service road, with one carriageway part each;
   - it holds the six designs' alignments, and a work schedule with two tasks;
   - GlobalIds are stable across two exports.
9. Drawings: the set has the sheets of contract 2, and the DXF passes T-241's true-scale check on the junction
   detail.
10. Two CLI builds with the default seed give byte-identical canonical dumps.
11. The real-data test, run by hand with `-m network` and `COYPU_DATA` set, builds on live provider terrain and
    writes every export into `${COYPU_DATA}/Scenarios/scenario_2/`. Its times and warnings go in the report.
12. The tutorial chapter, in both languages, builds the scenario in the app from a new project. It has at least
    six screenshots made by the capture tool.

## Out of scope

- Road intersections as junction families, kerbs and road markings: the cross street and the service road meet
  the other designs by position only.
- Kinematics for trams and trolleybuses: the catalogue's vehicles are heavy rail.
- VR review of scenario 2: D41 asks it for scenario 1 only.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis --extra ifc --extra xlsx --extra pdf`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.
- `uv run pytest -m scenario -k scenario_2`, then by hand with `COYPU_DATA` set:
  `uv run pytest -m network -k scenario_2_real`.

## Report back

Deviations first; every measured time and count against its limit; the warnings and findings, each
with its severity; for real-data runs, the provider versions and the cache state.

## As built (2026-12-21)

- **The build.** The recipe and its inputs are in `backend/tests/fixtures/scenarios/scenario_2/`. The CLI
  builds the scenario in 58 s to 71 s against a synthetic sheet service (`fixtures/synthetic/cuzk_service.py`).
  The terrain reader finds the service through the test-only hook `COYPU_TEST_SHEET_FEEDS`, which takes a
  loopback http address only. The ground under Track 1 differs from the analytic surface by 0.4 mm at most.
- **Byte-identical dumps.** The canonical dump leaves out a provider source's `fetched_at`, as ADR 0028 already
  leaves out times.
- **The checks.** ADR 0021's amendment "A diamond's tracks" leaves a diamond's two designs, and a leg one of
  them continues from, out of the spacing check near the crossing. The check finds a diamond as a junction
  with no generated leg whose extents lie on two designs (F322). The final checks give no error, no warning
  and no info.
- **No host but loopback.**
  - The backend tests run behind `backend/tests/network_guard.py`: proxies to a closed loopback port, and a
    socket and event-loop guard. A test marked `network` lifts it.
  - `tools/run_client_tests.py` gives the backends it starts the same proxies.
  - `tools/capture.ps1` closes the network for every capture except `terrain_kralupy` and `xray_kralupy`, which
    import from live services and are named in it.
  - A capture's window opens on the screen `COYPU_CAPTURE_SCREEN` names, checked before anything is set.
- **The project for the captures.** `tools/write_scenario_2_sample.py` builds scenario 2 for the
  `tutorial_tram_*` captures, within 900 s. It starts the synthetic sheet service as a detached process on
  127.0.0.1, writes the service's address beside the project for `capture.ps1`, and leaves it running for the
  app. The service ends once the project file is gone, at once when a failed build writes the stop file, or after
  an hour. The script refuses an output folder inside the repository.
- **Chapter 32**, a tutorial in both languages, with seven images.
- **Findings:** F300 and F301 (closed here), F302 to F310, F321 and F322.
