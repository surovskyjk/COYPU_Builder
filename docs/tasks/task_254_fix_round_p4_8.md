# T-254 — Fix round after P4-8's first wave: long offline frames, drawing sets and issues, the generator's label, the section parse, track ends (backend, client, tools)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-8's first wave on master.
**ADRs:** 0019 (message keys), 0021 (rules and checks), 0022 (placed objects), 0023 (drawings), 0025 (rendering
and output).
**Estimate:** medium to large, M–L, 7–9 h.

## Context

The reviews of batch P4-8's first wave found these defects. The cause of each is known or narrowed.

1. **A long offline frame is stopped as silent (F268).** The render job stops a Blender run that prints nothing
   for `DEFAULT_SILENCE_S` (120 s, `coypu_io_render/job.py`). Blender 5.0 prints nothing while Cycles samples
   one frame: the `render_stats` handler fires only around a frame's start and end, and Cycles' own log is
   silent between "Sample 1" and the end. So any still or frame that renders longer than 120 s is stopped with
   `render.silent`. T-236 B's first real final still was stopped after 127 s.
2. **The smoke recipe's masts stand in the track (F269).** `backend/tests/fixtures/recipes/kralupy_smoke/recipe.yaml`
   places its catenary masts with an array generator that has no lateral offset, so a mast stands on the
   centreline every 50 m from s 3900. A camera at a mast's station sits inside it.
3. **No capture shows the Offline tab, and chapter 28 says two tabs (F270).** `output_kralupy` takes no shot of
   the Output panel. Manual chapter 28 still says the Output mode has two tabs.
4. **`drawing.templates` lists no built-in drawing set (F272).** `handle_drawing_templates`
   (`coypu_server/drawing_views.py`) lists the built-in templates and styles, not `coypu_drafting.sets.BUILTIN_SETS`.
   The client offers the built-in set by its name `default` as a workaround (T-221 A).
5. **Drawing issues carry no English (F273).** `DrawingIssueDTO` and `DrawingExportIssueDTO`
   (`coypu_protocol/messages_drawings.py`) have `key` and `args` but no `message`, against ADR 0019 §2. With no
   client template the strip shows the key and its arguments, for example `drawing.sections_unavailable (id: …)`.
6. **A plan sheet draws a stretch outside its range (F274).** In the `sheets` capture, plan sheet 2 (km 0.000 to
   km 0.768 of the derived Kralupy design) draws a diagonal stretch of the alignment from the window's right
   edge to the frame's bottom. Whether that is the alignment's own geometry near its start (a hairpin is seen
   in 3D) or the plan view drawing the whole alignment inside its window is not known.
7. **A rule generator's history label is cut (F275).** `generator.create`'s label is
   `f"Create {kind} of {ref}"` (`coypu_server/placement_commands.py`), and a rule generator has no `ref`, so
   its history entry reads "Create rule of ".
8. **A project's section is parsed again on every use (F278).** `section_by_ref` (`coypu_server/sections.py`)
   parses the project's copy of a section's text on each call, about 0.23 s each. `corridor_design` calls it
   once per region, so scenario 1's 30 regions cost about 500 parses per build: 117 s of a profiled 405 s.
9. **A track a hair longer than a chunk breaks the glTF export (F279).** `scene_export` cuts a track into
   chunks of `TRACK_CHUNK_M` (250 m). A track 250.0000000001 m long gives a last chunk with no triangles, and the
   export fails with "mesh track:…:1 has no triangles".
10. **A missing corridor reads as a missing limit (F280).** `checks.corridor_not_built` not-checked entries carry
    the default reason `no_limit`, so the client's footer says "the pack sets no limit" for them.
11. **A station a hair past a track's end is refused (F281).** Scenario 1's siding is 249.99999999999517 m long,
    so placement refuses a buffer stop at `s: 250.0`. The recipe gives `s: 249.99999999999` instead.

## Deliverables

- `backend/packages/io-render/src/coypu_io_render/process.py`, `job.py`, `bridge/coypu_blender_bridge.py`,
  `backend/tests/fakes/fake_blender.py` and the render tests (contract 1).
- `backend/tests/fixtures/recipes/kralupy_smoke/recipe.yaml` and the tests that read it (contract 2).
- `client/tools/capture/capture_driver.gd` and the `output_kralupy` scenario; `docs/manual/{en,cs}/28-*.md`
  (contract 3).
- `backend/packages/server/src/coypu_server/drawing_views.py`; `client/addons/coypu_sheets/` where it offers the
  built-in set (contract 4).
- `backend/packages/protocol/src/coypu_protocol/messages_drawings.py` and the server code that makes the two
  issue DTOs (contract 5).
- The drafting plan view, if contract 6's verification finds a defect (contract 6).
- `backend/packages/server/src/coypu_server/placement_commands.py` (contract 7).
- `backend/packages/server/src/coypu_server/sections.py` (contract 8).
- `backend/packages/server/src/coypu_server/scene_export.py` or the chunker it calls (contract 9).
- `backend/packages/design/src/coypu_design/checks/` where `corridor_not_built` is reported; the client footer's
  text for the new reason (contract 10).
- The placement code that refuses a station past a track's end;
  `backend/tests/fixtures/scenarios/scenario_1/recipe.yaml` (contract 11).
- The tests beside each; `client/locale/coypu.pot`, `docs/protocol/ipc.md` and `docs/protocol/messages.md`
  (regenerated).

## Contract

1. **Silence outside frames only.**
   - The bridge announces each frame before it renders it: a progress line with phase `rendering` whose
     `done` is the number of frames rendered so far, as today, followed by the render.
   - The parent knows a frame is rendering between that line and the next progress line. While a frame renders,
     the silence limit is `frame_limit_s`: the job's remaining deadline, at most 3600 s. Outside a frame it stays
     `DEFAULT_SILENCE_S`.
   - `render.silent` names the limit that applied.
   - Cancel and the job's deadline end a frame as they do today.
   - FFmpeg's encode keeps its own silence limit.
2. **Masts beside the track.** The smoke recipe's catenary masts stand beside the track, at the lateral offset
   scenario 1 uses (3.5 m, on one side). Every test that reads the recipe passes with the new expected values.
   An unexpected change outside the masts is a finding.
3. **The Offline tab in a capture.**
   - `output_kralupy` takes one shot of the Output panel on its Offline tab, with Blender's state as the test
     machine reports it. The shot's name is new; no existing shot changes.
   - Chapter 28, English and Czech, says the Output mode has three tabs and points to chapter 29 for Offline.
4. **Built-in sets listed.** `drawing.templates` lists each built-in drawing set with `builtin: true`, as it
   lists the built-in templates and styles. The client offers the listed set and drops the by-name fallback,
   keeping its label "Example drawing set (built-in)".
5. **English on drawing issues.** `DrawingIssueDTO` and `DrawingExportIssueDTO` gain `message: str`, the English
   of the key with its arguments, from the drawing keys' `message_keys` table. Every key a drawing issue can carry
   has a row there. The client's issue strip and the export dialog already read `message` through `Messages`.
6. **Verify, then fix.**
   - First establish what plan sheet 2 of the capture's set draws. Plot the derived design's plan near
     km 0 to 0.77 from its frame table. Compare it with the sheet's composed paths, read back from the
     composition (`drawing.compose`).
   - If the stretch is the alignment's own geometry, report it with a picture, and change nothing.
   - If the plan view draws parts of the alignment outside the sheet's range, the view draws the alignment over
     its range only, with the same margin the profile uses. Report the rule chosen before changing it.
7. **The label of a rule generator.** A rule generator's history entry names its rule, for example "Create
   rule example_catenary". Every other generator's label is unchanged.
8. **One parse per text.** `section_by_ref` keeps the parsed section of a project's copy keyed by the SHA-256 of
   its text, so a text is parsed once per session. An edited section has a new text and a new key. Measure
   scenario 1's CLI build before and after on the target PC under the lock, and report both.
9. **No empty chunk.** A track whose length passes a multiple of `TRACK_CHUNK_M` by less than a sampling step
   folds that remainder into its last chunk. Test lengths of exactly 250 m, 250 m plus 1e-10 m, and 250 m plus
   1 m.
10. **Its own reason.** A not-checked entry for a check that needs a corridor no design has yet carries the
    reason `corridor_not_built`. The client's footer says so in its own sentence, through `tr()`, as it does for
    the reason `junction_geometry`, so the translation template carries it.
11. **A station at the end.**
    - Placement accepts a station within 1e-6 m past a track's end, and places the object at the end.
    - Beyond 1e-6 m the refusal is as today.
    - Scenario 1's recipe gives the buffer stop `s: 250.0`. `expected.json` is unchanged by this.

## Acceptance criteria

1. Contract 1: with Part A's fake Blender, a frame that prints nothing for 3 × `DEFAULT_SILENCE_S` (at a scaled
   test limit) completes, and a run silent for longer than `DEFAULT_SILENCE_S` outside a frame is stopped with
   `render.silent`. Cancel during a silent frame ends the run within 2 s. On the target PC under the lock, one
   final still of `kralupy_smoke` rendered through the real Blender that takes longer than 120 s completes
   (a CPU render at a sample count that makes it so). Record its time.
2. Contract 2: a 1920 × 1080 offline still from the smoke recipe at the station where T-236 B's camera sat
   inside a mast (s 4900) shows the track with the masts beside it. Look at it and say what it shows.
3. Contracts 3 to 5, 7, 9, 10 and 11: a test for each, failing on the base and passing after the change.
4. Contract 6: the report holds the comparison and, if anything changed, a test that fails on the base.
5. Contract 8: the build's time before and after, both under the lock in one window.
6. The full scenario suite passes, with `expected.json` changed only where the report explains it.
7. Mutants, each killed by a named test:
   - the frame's limit applied outside frames too;
   - `drawing.templates` without the sets;
   - a drawing issue without its `message`;
   - the section memo keyed by the section's name, not its text;
   - the end tolerance set to 0.

## Verification

- The gates and the hygiene set.
- Targeted backend runs of every changed module's tests, the render tests, the drawing tests, the check tests and
  the scenario suite.
- The client unit suites of `coypu_sheets`, `coypu_checks` and `coypu_output`, under the lock.
- The `output_kralupy`, `sheets` and `sheets_1600` captures under the lock, each exit 0; look at the new shot.
- The real Blender run of criterion 1, under the lock, with a deadline of 60 minutes. Download or install
  nothing: Blender 5.0 is already on this PC, and FFmpeg stays absent.

## Added after the spec (2026-12-21)

Two defects found after the spec was written, given to the worker as items 12 and 13:

12. **The CLI's streams (F289).** The CLI's entry point makes stdout and stderr UTF-8 for every command when
    they are not a console, so `inspect` no longer fails when its output goes to a file or a pipe. A test runs
    it as a subprocess whose output is a pipe and whose environment has no `PYTHONUTF8`.
13. **A vertical curve with no change of grade (F291).** `design.derive` keeps a VPI whose curve joins two
    equal grades without that curve, with a note in its report, instead of refusing the alignment. Its
    rebuild-and-compare step proves the profile unchanged within `h_tol`. Mutant: the curve kept with an
    infinite radius.

F290, the COYPU import's refusals, is T-255's.

## As built (2026-12-21)

- **1, long frames.** A frame starts at a `rendering` progress line whose `done` is below its `total`, and ends
  at the next progress line. Its silence limit is the job's remaining deadline, at most `FRAME_SILENCE_MAX_S`
  (3600 s), taken when the frame starts. A camera off the track converges in about 30 s at any sample count
  (F318). A camera inside a mast rendered 512 samples in 483.5 s and completed.
- **2, the masts** stand 3.5 m to the right of the track (`side: -1`, `offset_y: 3.5`).
- **3, the Offline tab.** The shot key `output_tab` opens the Output panel on a tab and records what
  `render.status` says. The shot uses the presentation look: an engineering-look shot before the others ends
  the capture with engine errors (F314).
- **5, English on issues.** `message` is a required field of both drawing issue DTOs. The Export dialog does
  not show its issues yet (F315).
- **6, the plan sheet.** The diagonal is the plan's match line, drawn across the frame as B13 says. Nothing
  changed (F319).
- **8, one parse per text.** `coypu_server/section_memo.py` keeps 64 parses per project, by the SHA-256 of the
  section's text. Scenario 1's build median went from 147 s to 90 s in interleaved runs.
- **9, track chunks.** The folded remainder is in `docs/data-contracts/track-mesh.md`. The corridor surfaces
  may have the same problem (F316).
- **11, a station at a track's end** reuses `EDGE_TOLERANCE_M`, 1 µm.
- **12 and 13.** The CLI reconfigures stdout and stderr to UTF-8 when they are not a console. A VPI whose curve
  has no change of grade is kept without the curve, with a note.
- **Findings:** F314 to F318, F320.
