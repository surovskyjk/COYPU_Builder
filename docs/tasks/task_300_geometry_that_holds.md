# T-300 — Geometry that holds together: crossovers, wires and platforms

**Milestone:** Phase 4, correctness and graphics. **Depends on:** T-184 to T-188, T-198, T-286. **ADRs:** 0021, 0022.

Finding numbers are those of the audit of 2026-12-23.

## Contract, in this order (cut from the end)

1. **Rails and bearers over a whole crossover (1).** A single crossover takes 200.0 to 269.23 on both tracks and its rails cover half of each. Add the through rails and the bearers for both tracks
   (`junctions/solve.py`), for every family and hand. A test over all built-in families: on each track the rails cover the junction's whole extent, without a gap or a double.
2. **Wires that hang on their masts (8).** The mast assembly declares `mast_offset` and `contact_height`, and the catenary rule passes them: the cantilever reaches the wire at every offset and height the rule allows; the wire
   runs through the registration arm; a messenger wire with droppers above the contact wire; the foundation's top follows the ground beside the track, not the rail.
3. **Sharp edges (9).** `sweep.py` splits normals where a section turns by more than 30°, so platforms and edges have flat faces. Track meshes use the same function: check that rails keep their round shapes, and give the vertex counts before and after.
4. **A tram's own rules (6).** A tram platform and a tram overhead line rule with a round, generic example pack for trams; when no rule serves the design's mode, the Systems dialog says so on opening and Place is disabled. Never offer a pack of another mode.

## Acceptance criteria

1. Unit tests by formula for 1 to 3 (wire against arm end within 1 mm at three offsets and two heights). Goldens that change are regenerated with the reason named; `-m scenario` once, each changed count explained.
2. Captures: a crossover from above, a mast from 10 m, a platform from the track, before and after.
3. A changed or new shipped item: say so in the report and run `tools/gen_prepared_items.py` (your base has it).

T-290 changes the track's drawing (ballast width, bearers' fastenings, crossings) and T-297 the quantities of a junction's range; keep out of `scene/track` and the quantity engine.

## As built

- **Crossovers.** `solve.py` adds plain rails (`through`) on each track where no turnout lies, for single crossovers and
  scissors, and one bearer zone over the whole extent. Bearers longer than `max_length_m` are cut between the two tracks
  first; a gap inside one track, or one too narrow for two sleeper ends, is cut last.
- **Overhead line.** A support takes `contact_height`, `system_height`, `ground_drop`, `stagger`, `mast_offset` and the new
  `wire_offset` (the offset less the stagger towards the support), those that it declares. `catenary_mast_assembly` and
  `cantilever_simple` are sized with them, so the registration arm ends at the contact wire and the stay at the messenger wire.
- The catenary kind has an optional role `messenger`: `catenary_messenger_wire`, a sagging wire with seven droppers, one
  object per span (`messenger@<design>:<k>`).
- **Foundation.** Its top lies the rule's `ground_drop` below the rail (0.6 m, 0.2 m for a tram). Rules have no terrain input,
  so it does not follow the terrain model; on a bank the user enters the bank's height.
- **Sharp edges.** `sweep.ring_of` doubles a corner of more than 30°. Rails and ballast are `round` and keep one normal per
  point, so the track's meshes are byte for byte as before. A platform's section goes from 4 to 8 vertices per ring.
- **Trams.** New rules `example_tram_catenary` and `example_tram_platform`, new item `tram_pole_assembly`; the tram pack was
  generic already. The Systems dialog offers only rules and packs of the design's mode. With none, it says so and Place is
  disabled.
