# T-302 — A reopened project gives the same results

**Milestone:** Phase 4, correctness. **Depends on:** T-240, T-259, T-297. **ADRs:** 0013, 0018, 0020.

## Why

T-297 opened the project of `-m scenario` scenario 2 outside its test and built the corridors: about 5.0 million m³ of cut, with the warning "the reader now reads 20 objects differently" on the source *detailed terrain*.
Inside the test the earthworks are right. The base commit did the same, so the fault is older. A project that computes other volumes after it is opened again is the worst kind of error, if it is one.

## Contract

1. **Find the cause.** Build scenario 2's project (its recipe and support module in `backend/tests`), save it, open it in a fresh process, build its corridors and compute its quantities; compare every number with the first process.
   Name the cause: a source file that is not beside the project, heights read in another unit or datum, a terrain that is missing and replaced by 0, a reader's setting that is not stored, or the test's own set-up.
2. **Mend what is wrong.** If data is missing or read differently after opening, the project says so where the volumes are shown, and no volume is computed from a terrain that is not the one the project was made with: the corridor
   is marked stale with the reason. If the reader's settings were not stored, store them.
3. **The message.** "The reader now reads N objects differently" says what it means for the user and what to do.
4. **A round-trip test** over the results, not the rows: save, open in a fresh session, rebuild, and the quantities, checks and earthworks equal the first ones; for scenario 1 and 2 under `-m scenario`, and a small synthetic
   project in the ordinary suite with a detailed terrain (breaklines or clipped surface), a junction, a structure and a placed system.

## Acceptance criteria

1. The report names the cause with the evidence, and says plainly if the finding was only the test's set-up.
2. The new tests fail on the base where the fault is real.

## As built

- **The cause.** Part test set-up, part a real fault. Scenario 2's terrain comes from a provider, whose source
  keeps only its query. The test points the provider at synthetic sheets; outside the test the same query asks the
  real service (inferred, no live request was made: finding F300 saw its ground 49 m higher, and synthetic sheets
  48.7 m higher gave 8.7 million m³ of cut and the same warning). The fault is what the program did then: an open asked the service before its
  own cache, took whatever came, gave volumes on it with one unclear warning, and the next save made it permanent.
  A user meets the same when a service publishes new sheets. Units, datum and reader settings were stored and read
  right. A terrain that could not be fetched gave earthworks of 0 with no word beside them.
- **The cache first.** `runner._fetched`: an open reads the recorded files from the provider's cache, each verified by
  its SHA-256, with no request. The service is asked only when one is missing. The warning "opened from the cache" is
  gone, since the data is the same.
- **Other heights.** An online terrain that had to be fetched and differs opens unavailable
  (`handlers.OTHER_TERRAIN_REASON`); a save keeps its record; a re-import takes the new heights.
- **No volume on another ground.** `sections.ground_note` is the one rule: a shown terrain source that is not
  available. Then a corridor is built on no ground and `is_stale` is true, `corridor.volumes` carries
  `stale_reason` (key `corridor.terrain_not_available`), `quantities.get` lists `<design>/earthworks` with the reason
  `no_terrain`, and `alignment.ground_profile` keeps its line, with no cut or fill.
- **Client.** The Volumes row names the terrain in place of the totals, the Layers badge gives the reason, the
  Quantities footer counts the designs, and Auto rebuild does not start a build that cannot help.
- **The messages.** "The reader now reads N objects differently" is two messages: another version of the program read
  the same files differently (compare before you save), or the service now gives other data (imagery).
- **Same files, another reader.** A terrain from the user's files that a newer version reads differently stays in use,
  with the first message: the ground is the project's own, and a block would stop every old project at an upgrade.
- **Tests.** `test_reopened_projects.py` compares volumes, quantities and check counts of a small project (clipped
  provider sheets, turnout, bridge, masts) before and after an open. The scenario modules compare every quantity code
  of the build's own report with the project opened in another process.
