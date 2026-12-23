# T-286 — Equipment for platforms, streets and track ends (backend catalogue, packs)

**Milestone:** Phase 4, assets. **Depends on:** T-273. **ADRs:** 0016, 0022, 0030. **Estimate:** medium, M.

## Contract

1. Items and assemblies from T-273's primitives and materials, generic in the built-ins (round values, no names), and with
   Czech values and sources in the packs where the research notes give them:
   - **track**: a fixed and a friction buffer stop, a wheel stop, a fouling point marker, a point machine with its rods, a
     hand lever with its lamp, a rail lubricator, a point heating cabinet, a section insulator, a tensioning weight on a mast;
   - **platform and stop**: a shelter in two sizes, a canopy, benches with and without a back, a bin, a light mast (one and
     two arms), a clock, an information display, a ticket machine, a timetable case, a tactile strip, a railing, steps, a ramp;
   - **street and line**: street lamps, a bollard, a fence with a gate, a noise barrier panel with a door, a guard rail, a
     protective screen for a bridge over wires, cable and signalling cabinets, a sand box, trees of three species as items.
2. **Detail** worth looking at from 5 m, and each reads as its kind from 30 m: legs, frames, glass, slats, lamps that glow.
   Under 3 000 triangles each. Sensible parameters (length, height, arms) with limits.
3. **Placement presets**: a layout rule `platform_furniture`: from a platform's length, places shelters, benches, bins, lights,
   clocks and displays at even spacing with their distances from the edge; one undo step; regenerated with the platform.
4. **Library groups** with thumbnails that show the item from its best side; Czech and English search words.

## Acceptance criteria

1. Every item loads, resolves at its limits, is closed, keeps its triangle limit; pack values have a source or `typical`.
2. The furniture rule on a 100 m platform: positions by formula, nothing nearer the edge than its limit, regeneration.
3. A capture `equipment_1280`: a furnished platform, a track end, a street stop, and the library page. Judge it critically.

## Out of scope

Signs and signals (T-281), level crossings (T-280), cables (T-282 makes its own cabinets and chambers).

## As built

**Items.** Thirty-seven new built-in items, one assembly (`stop_shelter_set`) and three redrawn in place (`bench`,
`bollard`, `fence_panel`: the same id, parameters and quantities, a new hash), in the groups track, platform, street
and vegetation; five Czech items and a layout rule in the pack (its fouling point marker is T-281's). Each is below 1700 triangles, also at its limits. All
have their length along x and their front towards −y.

**New members of `coypu/item/1`.** `limits` (least and greatest value of a parameter, checked at load, placement and
resolve) and `library` (group, thumbnail view); the search words are T-281's `keywords`. `catalogue.list` sends `group`,
`keywords`, `view` and `limits`.

**The rule `platform_furniture`** (`coypu_design/systems/furniture.py`, `example_platform_furniture.yaml`). Six
optional roles; `n = max(1, round(L / every))` places at `a + (k + 0.5) L / n`; the nearest part at the greater of
the role's offset and `edge_clearance`, the bow on a curve included; a taken place moves to the nearest free one; too
deep is not placed. Its key is `<role>@<design>:<k>`. It needs a platform placed by a platform rule and furnishes the
whole of it. It runs again, in the same command, when a platform rule is created, set or deleted, when a platform is
moved, set or deleted, after a design edit and after a change of a pack.

**Choices.**
- The platform must come from a rule; there is no length to type. Without its platform the furniture is kept and
  flagged, as with every other rule that is refused on a rerun.
- Only this rule may place a `world` definition on a track, and `object.move` accepts a track placement for an object
  that a rule stood on one.
- An offset below the clearance is raised to it, silently.

**Client.** A group filter in the library, search words with or without diacritics, a thumbnail view per item, the licence under the name in each row, **Platform
furniture** in the menu **Platform ▾** (an eighth button does not fit the Model tab at 1280 px), and the capture block `equipment`.

**Start-up.** The first read of the built-in catalogue takes about 5 s of YAML parsing (55 files), so the warm-up
thread does it and `catalogue.list` waits for it off the event loop.

**Left out.** The furniture keeps clear of its own items only, not of catenary masts or steps on the platform. The
tactile strip is one straight item, so on a curve it is placed in short pieces by hand.
