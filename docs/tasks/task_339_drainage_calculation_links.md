# T-339 — Calculations linked to the project (backend, client)

**Milestone:** Phase 4, interoperability. **Depends on:** T-336, T-312. **ADR:** 0033 §6a, 0032, 0014. **Estimate:** M, one worker.

## Context

A result says how full a pipe runs, but not which file it was calculated in. **What the user gets:** a list of the project's calculations, each with a link to its COYPU Designer file, that says for every drainage system whether it is calculated, whether
the result still fits the design, and whether the calculation has been changed since. It works by files; one button comes with T-337.

## Preconditions

T-336's request, token and result with its `calculation` block. The links, named roots, states and *Pack project…* of `docs/data-contracts/references.md`.

## Deliverables

`coypu_document/drainage_rows.py` (the entity), `coypu_server/drainage_calculations.py`, methods in `messages_drainage.py`; `coypu_design/drainage/checks.py`; the pack and its list; the client's *Calculations* panel; `drainage.md`,
`references.md`; the drainage chapter (en, cs); tests.

## Contract

1. **The entity** `drainage_calculation` of a variant, undoable: `guid`, `name`, `designer_id` (Designer's id of its file, or ""), `link {name, size, sha256, root, path}` or null, `outlet_ids` (the systems it covers), `note`. A system belongs to at most one calculation. A calculation is not a
   source and brings no geometry; only the link's rules are shared, by calling the same functions.
2. **The folder.** *New calculation…* makes `<project>_files/calculations/<name>/` with `request.json`. Designer saves its own file and `result.json` there. The user may choose another folder. The names are a convention; the ids in the files decide.
3. **Commands**: `drainage.add_calculation {name, outlet_ids, folder?}`, `drainage.set_calculation`, `drainage.link_calculation {id, path}` (also after a move, as *Locate…*), `drainage.delete_calculation` (the record alone, never a file). `drainage.import_result` finds the calculation by
   `designer_id`, else makes one, and takes the systems it covers from any other; the reply says so.
4. **`drainage.calculations {}`**, read without waiting for a slow folder (the deadline of references):

       calculations: [{id, name, link_state: ok|changed|missing|root_unmapped|unchecked|none, program, version, method, case, created,
                       newer_result: bool,                  # a result.json beside it that has not been taken
                       systems: [{outlet_id, name, state: current|outdated|unknown|none, why: [case|limits|network|areas]}]}]
       uncalculated: [outlet_id]

   - `link_state` compares the file's hash now with `calculation.file_sha256` of the result taken; `changed` means *saved since this result*. A null hash gives `unchecked` with the reason.
   - `state` and `why` are those of `drainage.results` (T-336, contracts 2 and 5): the four parts of the stored token, compared with the design as it is. Nothing of the request is kept. A project just opened gives `unknown` with `why: [network, areas]` until the corridors are built and the areas run; the list does not
     start either and offers *Drained areas…*.
5. **Checks**, family `drainage`, no limit: `drainage.calculation_missing`, `drainage.calculation_changed`, `drainage.calculation_outdated`, each a warning, and `drainage.system_uncalculated`, a note (a system that is `unknown` gives no issue of its own: T-336 lists it as not checked), given only in a project that has a calculation. They stand in the issue list, the report and on
   the first page of the drainage tables: program, version, calculation, date and state.
6. **Taking a newer result** is offered, never done alone. The offer says how many links change and which become too full.
7. **Pack project…** copies linked calculations under `references/calculations/` and lists them in `references.json` with the kind `calculation`. A project saved elsewhere keeps its links as other links do.
8. **Client.** A panel *Calculations* in the Drainage group: a row for each calculation with its state in words and colour, its systems below, and *Take the new result*, *Export again*, *Locate…*, *Show the folder*. A click on a system selects it; the Inspector of a pipe names its calculation.

## Invariants

- No absolute path in the project, the request or a report. The content of Designer's file is hashed, never parsed or run.
- States are computed, never stored. Only commands change the document.
- A project without calculations gives the bytes, issues and packs it gave before.

## Acceptance criteria

1. Every pair of the two questions of ADR 0033 §6a in one table of tests: design changed or not, file same, changed, missing, not saved.
2. `why` names the right part for one change of each kind, and undo makes the result current again; after save and reopen the state is `unknown`, and `current` once the areas are run.
3. A project moved with its folder, opened on another computer by a named root, and packed and unpacked: all links `ok`.
4. Two calculations for two systems, then one result for both: the systems move, the reply says it, one undo restores it.
5. A result of another project, a folder that does not answer, a file replaced while it is hashed: each refused or reported with its key, the document unchanged.
6. A capture `drainage_calculations_1280` with a current, an out of date and a missing calculation (en, cs).

## Out of scope

Starting Designer (T-337). Watching folders in the background. Calculations of other structures: the entity's fields are kept free of drainage words where they can be, so a later task can widen it.

## Verification

The exchange, reference, pack, check, report and document tests, `check_deps.py`, the exact sets of README, the client's tests.

## Report back

What Designer must keep in its file for the way back; any state a user could misread.
