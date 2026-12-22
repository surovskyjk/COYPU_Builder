# T-256 — Fix round: heading kinks found and named, deriving within a chosen tolerance, and the dev launcher's screen and console (backend, client, tools)

**Milestone:** Phase 4, fix rounds. **Depends on:** master after P4-8 (T-255).
**ADRs:** 0015 (deriving PIs: amend §7 with contract 2's tolerance rule), 0019, 0021 (checks).
**Estimate:** medium, M, 5–7 h.

## Context

Runs on eleven real COYPU archives (2026-12-21, after T-255) found:

1. **F325. Derive refuses clean files that miss by a millimetre or two.** `design.derive`
   (`coypu_server/design_commands.py`) accepts `pos_tol_m`, `sta_tol_m`, `sta_rel` and `h_tol_m`
   (`coypu_design/alignment/derive.py` defaults 1 mm, 1 mm, 1e-7 and 0.1 mm), but the client
   (`client/addons/coypu_alignment/alignment_editor.gd`) calls it with the alignment id only. Two real files whose
   element lengths and station spans differ by up to 0.8 mm miss by 1.4 and 2.6 mm and are refused; they derive at
   5 mm and 50 mm.
2. **F326. Heading kinks are refused under the wrong name.** Three real files have heading discontinuities where an
   exit spiral meets the next straight (8 joints up to 3.4°, 8 up to 0.94°, 1 of 0.11°). Derive rightly refuses
   them, but reports a position deviation at an earlier curve (about 0.1 m) or "curves at PI n and PI n+1 overlap
   by 0.8 m", never the kink. An exact synthetic copy without the kink derives to 0.0 mm. Nothing on import tells
   the user the file has kinks.
3. **F327.** The "overlap" refusal seen on one file is the same cause (that file has 8 kinks): confirm with the
   synthetic case.
4. **F329. `tools/run_dev.ps1` opens the backend in a visible console and takes no screen.** Windows must open on a
   chosen monitor (the user keeps one screen free).

## Deliverables

- `backend/packages/design/src/coypu_design/alignment/derive.py` (kink detection before the PI solve, refusal
  reason), the LandXML and COYPU importers' warnings (`coypu_io_landxml`, `coypu_io_coypu`), a check
  `alignment.heading_kink` (ADR 0021's registry), `coypu_server/design_commands.py` (tolerances passed through,
  limits).
- `client/addons/coypu_alignment/` (a Derive dialog with the tolerance), message keys (EN, CS).
- `tools/run_dev.ps1` (`-Screen <index>`, hidden backend with its log in the app's log folder).
- Tests with synthetic alignments only (never a real file), the manual's derive section (EN, CS), ADR 0015
  amendment, this spec copied to `docs/tasks/task_256_derive_kinks_and_tolerance.md`.

## Contract

1. **Kinks.** A heading discontinuity between consecutive elements larger than 0.01° (an import setting, default
   0.01°) is a kink. Import reports each as a warning `alignment.heading_kink` with the station and the angle (one
   message listing up to 10, then "and n more"); the check of the same id lists all of them in the checks report.
   Derive, before solving, refuses an alignment with kinks with `design.derive_kinks`, naming the first kink's
   station and angle and the count, instead of a deviation elsewhere.
2. **Derive within a tolerance.** The Derive dialog offers a position tolerance (1 mm default; choices 1, 5, 10,
   50 mm, or a value up to 100 mm), passed as `pos_tol_m` with `sta_tol_m` equal and `sta_rel` and `h_tol_m` scaled
   by the same factor (capped at 0.01 and 50 mm). A derived alignment records the tolerance it was derived with
   (shown in the Inspector); a tolerance above 1 mm adds a check note naming it. Above 100 mm is refused by the
   server.
3. **`run_dev.ps1`** takes `-Screen <index>` (non-number refused before anything starts; passed to Godot as
   `--screen`) and starts the backend hidden, output to a log file named in the console; the backend stops when
   the client exits.

## Acceptance criteria

1. A synthetic alignment with two kinks of 0.5° and 0.02° imports with one warning listing both stations and
   angles; the check lists both; derive refuses with `design.derive_kinks` naming the first.
2. The same alignment without kinks derives to within 1e-6 m (unchanged behaviour).
3. A synthetic alignment whose element lengths are off by 0.8 mm is refused at 1 mm and derives at 5 mm; the
   derived alignment carries the tolerance and the check note.
4. The overlap case (F327): a synthetic pair reproducing "curves overlap" because of a kink now gets
   `design.derive_kinks`.
5. Client: the Derive dialog sends the chosen tolerance (gdUnit with the mock backend).
6. `run_dev.ps1 -Screen x` stops with a message before starting anything; a parse check of the script passes.

## Verification

Targeted backend runs of design alignment derive, io-landxml, io-coypu and server design tests, the golden tests,
the cross-cutting tests (common.md); the client alignment tests. No window opens (no capture needed).

## As built

- **Kinks** (`coypu_design.alignment.derive`): `heading_kinks(horizontal, kink_deg)` reads
  `HorizontalAlignment.discontinuities()` and returns a `Kink(index, station_m, angle_deg)` per joint whose
  heading jumps by more than the threshold. Two straights that meet at an angle are a corner, not a kink: a PI
  without a curve keeps it exactly, so derive still accepts it. `kink_warning` builds the import's one keyed
  warning (ten kinks named, then "and n more"), and `kink_refusal` the refusal `design.derive_kinks`.
- **Derive order.** The structural parse of the element sequence runs first, so an arc of 180° or a reverse
  curve with no tangent keeps its own sentence. Then the kink rule refuses before any PI is solved.
  `Derivation` gained `tolerance_m`, `kinks` and `refusal`. On the wire `design.derive` raises the refusal as
  `E_BAD_PARAMS` with key `design.derive_kinks` and its args `count`, `threshold_deg`, `angle_deg` and
  `station`. It does not answer `stored: false`.
- **Threshold.** The import setting is the project setting `import.kink_deg` (`coypu_document.settings`, a
  number of degrees above 0 and at most 10, or null for 0.01°). The LandXML import, the COYPU import (both
  end in `to_alignment(..., kink_deg=)`), the check and derive all read it.
- **Import warning.** `ConversionReport` gained `kinks` and `keyed`. The alignment summary's `warning_refs`
  carries the key `alignment.heading_kink` and its args, and `import.coypu`'s reply carries them too.
- **Check.** `alignment.heading_kink` is registered with the new `Check.subject = "import"`. It runs once per
  imported alignment in a full run (`DocumentView.imports`, `kink_deg`), never on a live span, and reads no
  rule pack. Each kink is a warning on the import's id with its station, angle and threshold. `checks.issues`
  filters it by the import's mode.
- **Tolerance.** `design.derive` checks its four tolerances: above 0 and at most 0.1 m (position, station),
  0.01 (relative) and 0.05 m (height), else `design.derive_tolerance` with the name, value and limit. The
  report records `tolerance_m`, and the alignment summary of a design shows `derived_tolerance_m`, read from
  the stored report, so a reopened project keeps it. The "check note" of contract 2 is a note in the
  derivation report (`design.derive_tolerance_note`), which the design keeps. It is not an issue of the
  checks report.
- **Client.** `DeriveDialog` (`client/addons/coypu_alignment/derive_dialog.gd`) opens from Derive design…;
  `derive_selected()` stays the direct path at the default for the capture driver and the tests. The
  Inspector shows **Derived within** for a design, and `ChecksSession` names the new check.
- **Czech.** The client has no Czech catalogue yet (ADR 0019 §5), so the new keys are English templates in the
  backend tables and `tr()` strings in the client; the Czech text is in the manual.
- **`run_dev.ps1`.** `-Screen <index>` is checked first and goes before `--` as `--screen`, for the editor too.
  `-DryRun` prints the backend command, its log and Godot's arguments and starts nothing. The backend runs
  under a hidden `cmd.exe`, with stderr to `logs\run_dev-backend-<date>-<time>.log` and stdout, which carries
  the token, to NUL. It is started with `--exit-with-parent` set to the script's PowerShell, and the script
  stops it when Godot exits.
