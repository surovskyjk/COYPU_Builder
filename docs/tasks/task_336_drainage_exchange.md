# T-336 — Drainage handed to COYPU Designer and its results shown (backend, client)

**Milestone:** Phase 4, interoperability. **Depends on:** T-334 (areas and the case), T-335 (limits). **ADR:** 0033 §5 to §7, 0012, 0013. **Estimate:** L, two workers: A backend, B client.

## Context

Builder computes no flow. **What the user gets:** *Export for calculation* writes everything a hydraulic calculation needs; the file that comes back fills the table, the 3D view, the longitudinal section and the checks with flow, velocity and fill; and as soon as the
design changes, the numbers say that they are out of date. This works by files, with any program that keeps the contract, before Designer can be run from Builder.

This specification is also the contract for COYPU Designer's own task. It is built in two parts:
- **Part 1, the files** (contract 1 to 3, criteria 1 and 2 without Builder's writer): README, schemas, examples and their tool. It needs only ADR 0033 and T-330's text, no code of any other
  task, so it can be built first, beside T-330, and COYPU Designer can start from it.
- **Part 2, Builder's side**: everything else, after T-334 and T-335. If a schema has to change then, it changes in both repositories before either releases.

## Preconditions

Areas, case and limits (T-334, T-335). The repository `COYPU_Designer` holds no code when this is written: the results the tests need are written by this task.

## Deliverables

- `shared/exchange/drainage/`: `README.md` (the contract in words), `request_1.schema.json`, `result_1.schema.json`, `case_1.schema.json` (the calculation case that the request carries), and pairs `examples/<name>.request.json` and `.result.json`, made by a tool.
- `backend/packages/io-designer/`, tier 4, not pure, depending on `design`, `kernel` and `protocol`'s base alone, its row in `PINNED`, `packages.md` and ADR 0012's table; `coypu_design/drainage/request.py` (the content, pure).
- The result's rows, commands, reads; checks; the bands and columns left empty by T-332; IFC properties; the client; `drainage.md`; the drainage chapter (en, cs).

## Contract

1. **The request** `coypu/drainage_request/1`, UTF-8 JSON, SI units, numbers finite:

       schema, app: {name, version}, project: {id, name, variant_id, variant}, request_id, crs, height_system, language
       case: {sha256, text},  limits: {<name>: {value, unit, source}},  proposals_from: [{part, form, name, material, parameters}]
       systems: [{token, outlet_id, node_ids, link_ids}]
       nodes: [{id, name, kind, e, n, top, invert, part, parameters}]
       links: [{id, name, kind, from, to, length_m, invert_from, invert_to, material,
                profile: {shape: circle|trapezoid|rectangle, ...}, inflow_per_m: bool}]
       areas: [{receiver, side, class, area_m2, path_m, drop_m, cut_off, s_from, s_to}]

   No path, no user name, no e-mail address. `project.id` and `variant_id` are random ids; Designer keeps them with its calculation. `outlet_id` names a system: it is the first by text of `System.outlets`, which can be several. `material` is never empty: it is the part's, else the link's kind (for a part of
   `proposals_from` its form). A link of the kind `section_ditch` is cut where its profile or fall changes by more than the README's tolerances, as `<id>#<k>`; results use the same names. A request over 32 MiB is refused. What makes a system unfit (no areas run or out of date, unknown levels, a loop, no case) refuses the export of that system with its keys; the
   others are written.
2. **The token** of a system: four SHA-256 values joined by `-`, for the case, the limits, the network (its nodes and links) and its areas, each of canonical JSON (sorted keys, no spaces) after lengths, levels and coordinates are rounded to 0.001 m and areas to 0.01 m². The README lists the members. Names and texts are not
   part of it. The reader never expects Designer to compute it.
   - **The state** of a system's result is computed, never stored: `outdated` when a part that can be worked out now differs, `current` when all four are the same, else `unknown`. The case and the limits come from the document; the network needs the corridors and the areas a current run of `drainage.areas`, and neither is saved.
   - So after a project is opened the state is `unknown` until both are there. Reading a result starts neither. The result's entity keeps the token and the `outlet_id` of each system; exporting a request stores nothing.
3. **The result** `coypu/drainage_result/1`:

       schema, app: {name, version}, method: {name, settings}, created
       request_id, project: {id, variant_id}                     # copied from the request
       calculation: {id, name, file_name, file_sha256: str|null}   # Designer's own file; the hash null when it was not saved
       systems: [{token, outlet_id, state: done|failed, messages}]                                          # token and outlet_id copied; a failed one has an error
       links: [{id, flow_m3_s, capacity_m3_s, velocity_m_s, depth_m, fill, full: bool, duration_min}]     # fill: depth over the profile's inner height
       nodes: [{id, water_level, spilled_m3, storage_m3, emptying_h}]                                       # those that apply
       messages: [{level: info|warning|error, ids, text}]
       proposals: [{link_id|node_id, part, parameters, reason}]

4. **Reading.** At most 32 MiB; strict types; unknown members are kept out and counted; a doubled id, a number that is not finite, a fill below 0 or anything else of the README's list refuses the file with a key and changes nothing. No request is stored, so ids are compared with the design as it is: when every system of the file is
   `current`, an id outside them, a missing row of a `done` link or a row of a `failed` system refuses the file too; otherwise what belongs to elements that are gone is left out and counted in the reply, and the rest is taken. Text is shown as text, cut at 500 characters.
5. **Methods**: `drainage.export_request {path}` (a file, not a command); `drainage.import_result {path}` and `drainage.apply_proposals {ids}`, commands with undo; `drainage.results {}`: the numbers by element with `state: current|outdated|unknown|none` and by system the state with `why: [case|limits|network|areas]`, the parts of the token that differ or, for `unknown`, that are still to be worked out. The result is one entity `drainage_result` of the variant
   and holds `calculation` and `request_id` as they came. A new result replaces the earlier one for the systems it covers and leaves the others. A result for another project or variant is refused (`drainage.result_other_project`). A variant's copy starts without a result, for its ids are new.
6. **Showing it.** Colours by fill in 3D and on the plan with a legend; flow, capacity, velocity and fill in the table and the Inspector; the water line in the longitudinal view; the bands `flow` and `fill`; columns `flow`, `velocity`, `fill` in the link table; `COYPU_Drainage` in IFC with the method. An outdated number is grey with
   the word, on a sheet too, and IFC leaves it out. An unknown one is treated the same, with words of its own (*not checked against the design*) and the way to settle it, *Drained areas…*. The program, version, method and case stand under every table of results.
7. **Checks**, only on current results: `drainage.fill` against `drainage.fill.max`, `drainage.velocity_low` and `_high` against `drainage.velocity.min` and `.max`, `drainage.spills` without a limit. `not_checked` with `drainage.no_result`, `drainage.result_outdated` or `drainage.result_unknown` otherwise.
8. **Proposals** are listed with the present and the proposed part. Taking one is a change of the part like any other, and makes the result out of date.

## Invariants

- Builder computes no flow, capacity, velocity or fill anywhere, tests and hints included. The example results are computed by the tool of the examples, which is not part of the app.
- An import is all or nothing. Nothing in the file is run, opened or followed.
- The schemas are the contract with another repository: a change of meaning, a new required member and a new value of an enumeration are each a new version.

## Acceptance criteria

1. Example pairs: one pipe with one paved area; three pipes with two areas of different time of flow; a ditch into a culvert; a soakaway; an overloaded pipe; two systems of which one fails for want of a roughness and has two outlets. The tool computes them by the rational method and Manning's formula in closed or iterated form, with the working in the README; a second, separate implementation in the tests agrees within 0.5 %.
2. Every example validates against its schema, and Builder's writer gives the request of the example project byte for byte.
3. The token: a change of one invert by 2 mm, of an area, of the case or a limit changes that system's token only; a rename, a change of 1e-7 m, a save and a reopen (once the corridors are built and the areas run again) change none. Each change shows in its own part of the token alone, a moved invert that changes the areas excepted.
4. A result stops being current after each edit that matters, in the table, the view, the sheet and the checks: out of date at once for the case, the limits and the network, `unknown` until the areas are run for the ground and drawn areas. Undo and a new run bring it back as current. After save and reopen it is `unknown`, then
   `current` once the areas are run, or `outdated` with the right `why` after an edit in between. A result whose pipe was deleted since the export is taken, counts what it left out and is out of date.
5. A set of hostile files (size, depth, ids, numbers, types, control characters) is refused with a key, the document unchanged.
6. A capture `drainage_results_1280`: a current, an outdated and an unknown system side by side (en, cs).

## Out of scope

Running Designer (T-337). The link to Designer's file and its checks (T-339). Any other structure's exchange.

## Verification

The exchange, drainage, document, drawing, IFC and check tests, `check_deps.py`, the exact sets of README, the client's tests.

## Report back

What Designer's author must know that the README does not say; the size and time of scenario 1's request.
