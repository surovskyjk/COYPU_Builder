# T-288 — The shipped items, read beforehand

**Milestone:** Phase 4, performance. **Findings:** F448 (again), F429, F438. **Depends on:** T-286. **ADRs:** 0012, 0016.

## Why

After T-286 the start-up warm-up parsed the 116 items of the starter catalogue: 6.5 s of pure Python in a thread, longer on a CI runner. Each
hand-over of a preview waited for it. 61025d4e shortened the interpreter's switch interval while the warm-up ran. That cured both Windows
runners (VPI drag above 30 ghosts a second again) and hurt Ubuntu: 12 to 15 ghosts a second against 52 to 145 before, and a `move_pi` commit of
428 to 474 ms against 37 to 52. The parse itself has to go.

## Contract

1. `tools/gen_prepared_items.py` reads and checks every shipped item and assembly (the starter catalogue and the bundled packs) and writes their
   plain values, by the SHA-256 of the text, to `placement/prepared_items.json` and `packs/prepared_items.json`. `--check` fails when they are
   out of date.
2. The server reads these files and gives them to `load_any`, which takes a shipped item's values from there. Any other text is read from its YAML as before, so a changed or an
   imported file is never taken for a shipped one. A prepared definition reads its YAML when something asks for its document.
3. The warm-up keeps the interpreter's own switch interval.

## Acceptance criteria

1. The check is a test. A prepared definition gives the same item as its YAML; no shipped item reads its YAML; a changed text does and is refused
   at its line.
2. The catalogue's first build under 1 s on the reference PC, from 6.5 s.
3. The client's profile, alignment, structures and import dialog live tests pass on both CI systems.

## As built

- As the contract says. The files hold one definition a line, sorted by hash, 390 KiB each; a definition is decoded when it is asked for.
- The design package opens no file (ADR 0012), so the server reads the values and passes them in.
- Two small gains beside it: an expression is compiled once per text, and a length or a plain number skips the check of its exponents.
- The starter catalogue builds in 0.65 to 0.8 s here with ten other jobs on the PC, against 6.5 to 6.8 s.
- The packs' sections, layouts and rules are still read from YAML: 20 files that no start-up reads.
- After a change to a shipped item, run the generator; `test_prepared_items.py` says so when it was forgotten.
