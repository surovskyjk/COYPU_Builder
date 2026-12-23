# T-297 — Results and refusals put right after the audit of 2026-12-23

**Milestone:** Phase 4, correctness. **Depends on:** T-211, T-219, T-285 to T-288. **ADRs:** 0003, 0016, 0027, 0030.

An audit on 2026-12-23 compared the app's results with hand calculations. The numbers in brackets are its findings.

## Contract, in this order (cut from the end)

1. **Quantities counted once.** (3) A junction's range is left out of the section's rails, sleepers, fastenings and
   ballast, by the same ranges the track's drawing leaves out, so a track with a turnout has less plain track and the
   turnout's own parts. (2) The fill's datum is the section's subgrade where it has one, so a sub-ballast layer is
   counted once, and the cut reaches the subgrade. The quantity's description says what each volume includes. Where
   stripped topsoil lies inside the cut, it is taken out of the cut.
2. **CRS traps.** (5) A LandXML file that names a CRS other than the project's gives a keyed warning the client shows
   (and *New project from LandXML* takes the file's own). (6) `project.new` refuses a CRS that is not projected or not
   in metres, with a sentence that says what to choose.
3. **The Czech tram signs rule places** (4): the missing limit is added to the tram pack (marked typical if no source
   in the pack gives it), and a test places every shipped layout rule with the shipped pack of its mode.
4. **`section.list` with a pack** (7): each held section text is read once (cached by its hash).
5. **Refusals that help** (12, 13, 14): sentences with keys for an unknown CRS, an empty or broken LandXML, an empty
   raster or vector file, a folder as input, a read-only file on saving; a read-only project says so when it opens;
   design names follow the place labels' rule.
6. **"Not checked" with its mode** (11), and one signal per toe and direction (9).

## Acceptance criteria

1. The audit's own numbers as tests: 400 m of track with a turnout (rail, sleepers and ballast less the junction's
   range); the 1 074.6 m fill on flat ground (36 534.9 m³ to the subgrade and 1 998.8 m³ of sub-ballast); the cut
   section of 61.208 m² less topsoil.
2. Changed quantities and prices in goldens and in the scenarios' expected files are listed with the reason for each.
3. A test per refusal. Manual chapters 22 and 24: one sentence each on what cut, fill and layers include (en, cs).

Left to others: the free-space checks, the rest of the manual, and the toe of canted ballast (8).

## As built

- **Earthworks.** `earthwork_surface` (`coypu_design/sections/evaluate.py`) is what cut and fill are measured to: the
  upper envelope of the `subgrade` links, and of the `formation` links where a section has none. The cut starts from
  the ground lowered by the topsoil strip; the fill starts from the original ground, so a refill of the strip is not
  counted. The hatches of the cross-section and the IFC bodies follow. `earthwork_datum` stays the formation, for the
  structures that stand on it.
- **Junction ranges.** `coypu_design/quantities/junction_ranges.py` takes the drawing's ranges out of a section's
  quantities named `rail…`, `sleeper…`, `fastening…` and `ballast…` and out of its layers named so; of a section of two
  tracks only the junction's track. A record keeps the ranges it lost (`without`), so a split by station leaves them
  out too. The ballast under a turnout is in no code yet.
- **CRS.** `coypu_server/input_checks.py` holds the checks of a project's CRS and of an input file. The warning
  `import.other_crs` compares the two systems, so the two codes of the Křovák grid agree. *New project from LandXML*
  uses the chosen CRS only for a file that names none.
- **Refusals.** Keys `crs.unknown`, `crs.not_metres`, `file.is_folder`, `file.not_found`, `file.empty`,
  `landxml.not_xml`, `project.file_read_only`, `design.bad_name` and `source.empty_file`. A project whose file is marked
  read-only opens read-only with a warning; *Save As* makes it writable.
- **Tram pack.** `cz_tram` has `cant_deficiency.max: 100 mm`, marked typical. So the speed on a tram curve, and the
  checks that read it, now run for trams, as warnings.
- **Not checked.** `NotCheckedDTO.mode` with the reason `no_pack`; the issue list writes one line per mode.
- **Signals.** The routes that enter a turnout by one toe in one direction share one signal, with the first route's
  slot key; a project's second signal goes when its rule runs next.
- **Scenarios.** Scenario 1 has five signals instead of ten, and its cut is 9 650 m³ less, the topsoil inside it.
  Scenario 2's estimate falls by the 96.6 m of rail its crossings and turnout replace.
