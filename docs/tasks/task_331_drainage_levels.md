# T-331 — Drainage levels: ditches with a fall of their own, graded pipes, and a longitudinal view (backend, client)

**Milestone:** Phase 4, assets and systems. **Depends on:** T-330, T-257, T-320. **ADR:** 0033 §2, 0018. **Closes:** F562, F587, F588.
**Estimate:** L, two workers: A backend (in the order of the contract), B client.

## Context

On flat track a ditch parallel to the formation does not drain. **What the user gets:** one command gives a ditch or a chain of pipes a
fall, each side of the track on its own, and a longitudinal view beside the profile shows ground, formation, ditch bottom, pipes, manholes and
what crosses them, where levels are typed or dragged.

What was measured for ADR 0033: `parameter_profiles` on `ditch_depth` gives a straight fall exactly; 2 km of it take a build from 0.3 s to about 3 s; and
the built-in single section with a depth for each side sweeps to the same bits.

## Preconditions

T-330's network and levels. `SectionRegion.parameter_profiles` (T-320), `daylight.left` and `daylight.right` (T-257), `link_parameters` in
`sections/drivers.py`.

## Deliverables

- `coypu_design/sections/evaluate.py` and `rows.py` (contract 1 only); the built-in and the `cz_rail` section files that have a ditch, with the recipes and
  guides that name their hashes; `structures/family.py`, `schema.py`, `layout.py`, `mesh.py` (contract 3).
- `coypu_design/drainage/grading.py`, `long_section.py`; methods in `messages_drainage.py`; the server's handlers.
- `client/addons/coypu_drainage/`: the longitudinal panel and the *Grade…* dialog.
- `sections.md`, `structures.md`, `drainage.md`; ADR 0018 and 0029 amended by one paragraph each; the manual's drainage chapter and chapter 22 (en, cs).

## Contract

1. **Fast first (F562).** The daylight of sections whose rules differ only in their numbers is evaluated for many stations at once. Results are equal to the
   bit. A table of `ditch_depth` over 2 km of the built-in single section at 1 m adds at most 0.5 s to the build at `COYPU_TIMING_SCALE` 1.
2. **A depth for each side (F587).** Each shipped section with a cut ditch gains the parameters `ditch_depth_left` and `ditch_depth_right`, both `ditch_depth` by default, and
   its daylight a `left` and a `right` cut rule that read them. Left and right are those of the design, whichever side a second track lies on. Its shape, volumes,
   quantities and drawings are unchanged to the bit; only its hash is new. An older section embedded in a project is left as it is.
3. **A culvert with a fall (F588).** The culvert forms take two optional parameters `invert_left_m` and `invert_right_m`, the inside bottom at its two ends as a height
   above (below: negative) the top of rail at its station, both or none (`structure.parameter_missing`). The barrel is then straight between them in the mesh, the cross-section,
   the plan and IFC. Without them everything is as before.
4. **`drainage.grade`**, one undo step, and `drainage.grade_preview` with the same parameters, which gives the rows and the longitudinal view it would lead to:

       link_ids        # a chain in the direction of flow
       mode            "between": a straight fall between the inverts of the first and the last node
                       "gradient": the first node's invert and `gradient_permille`
                       "least": from the first node down at `gradient_permille` or more, deeper only where `min_depth_m` asks for it
       gradient_permille?, min_depth_m?, hold: node ids   # held nodes keep their invert and split the chain

   - Between two nodes the fall is uniform. A node's rule keeps its `from`; only its `value` changes.
   - For a `section_ditch` the command writes a depth table into the regions between the nodes: the depth is the start of the daylight less the wanted bottom.
     The table has as many points as keep the bottom within 5 mm of the wanted line, and values outside its stations stay. The parameter is the one the ditch's `depth`
     names. Refused, each with a key: a section whose depth is no single parameter (`drainage.ditch_not_graded`), one parameter for both sides when only one side
     is meant and the other has a ditch there (`drainage.ditch_both_sides`, with the way out: replace the section, or grade both), a depth of 0 or less, more than 200 points in a region.
   - The reply names what a held node makes impossible: a rise, or less depth than asked for, with its place.
5. **`drainage.long_section {link_ids}`** gives the chain by its own distance from the first node: the ground, the finished ground or the formation, the bottom and the
   crown of each link, the nodes with top, invert and drops, and what crosses in plan with its height: cables, other links, structures, tracks (the underside of the sleepers).
6. **Client.** A panel *Drainage profile* beside the Profile, for the chain through the selected element up to its outlet, with bands for distance, station, top, invert, depth,
   length, gradient and part. A node's invert is dragged or typed; a typed gradient moves everything downstream of it (`mode: gradient`). *Grade…* offers the three modes in plain words
   with the ghost in the panel and in 3D.

## Invariants

- The gradient is never stored (ADR 0033 §2). The client draws the rows it is sent.
- Goldens, scenarios and the volumes of every project that does not use the new parameters stay as they are, to the bit.
- Tables at a region's edge meet the neighbour's value, so no step appears in a ditch at the join, also with `transition_m`.

## Acceptance criteria

1. The timing of contract 1 before and after, and bit equality over every shipped section with a table of a slope, a depth and a ditch width.
2. Every shipped section, old file against new file: equal bits for cant, both hands, and the second track on either side.
3. A ditch graded over a vertical curve, a region boundary and a transition: its bottom within 5 mm of the straight line at every metre, the other side unmoved.
4. Each mode of `grade` against a chain worked out in the test, with a held node, a chain that rises, and a too shallow place.
5. A culvert with 1 % fall: its ends, mesh, plan and IFC. Every older family gives the old bytes.
6. Scenario 1's sawtooth ditches, made by regions today, can be made by one `drainage.grade` per ditch; shown by a test, the recipe itself is left alone.
7. A capture `drainage_profile_1280` (en, cs).

## Out of scope

Limits of gradient, cover and spacing (T-335). A drawing on a sheet (T-332).

## Verification

As T-330, with the section, corridor, structure, quantity, drawing and IFC tests, the accuracy tests, both scenarios (`-m scenario`) and the prepared items' check.

## Report back

The list of files whose hashes changed; both timings; any section the grade refuses and why.
