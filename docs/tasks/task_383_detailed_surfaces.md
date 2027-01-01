# T-383: Detailed surfaces for advanced graphics

**Milestone:** M12
**Decisions this implements:** [ADR 0025](../adr/0025-rendering-and-output.md) §3.
**Preconditions:** T-380 is in `master`. It may run beside T-382; both read T-380's levels.

## Context

Close to the track the materials look flat: ballast, sleepers, concrete, grass and paving are colours and fine patterns without depth.

## Contract

- A switch `surfaces` joins T-380's list: `standard` at `STANDARD`, `detailed` at `HIGH`, `finest` at `FULL`.
- `detailed`: normal and roughness detail in two sizes for ballast, concrete, wood, steel, asphalt, paving, grass and soil, mixed with distance and
  slope so that no repeating pattern shows; worn rail heads, rust on the rail's sides, stains under the fastenings.
- `finest`: also height mapping (parallax with occlusion) for ballast, paving and soil within 25 m of the camera, single stones on the shoulder
  within 10 m, denser grass and edges of vegetation, and reflections that fit the place on water, glass and wet paving.
- The patterns lie in metres of the world, through `drawn_place.gdshaderinc`, so that they do not swim when the origin moves.
- A stone or a blade of grass is decoration: it is never picked, measured, counted or exported, and it covers no handle, label or highlight.
- Colours and materials a user or a pack has chosen stay recognisable; the detail changes light and structure, not the hue by more than a trace.

## Acceptance criteria

1. Tests: the switch, values outside the realistic look unchanged, picking and measuring give the same points at every level.
2. Pictures at eye height, at 1 m and at 100 m of ballasted track, slab track, a platform and a road, for the three values.
3. The cost of each part, measured as T-380 says, and the video memory used.
4. The manual, in every language it has. All gates and the client's unit tests pass.

## Limits

No new dependency. Textures are made by the repository's own tools. If photographed textures under a free licence would clearly be better, name
them with their licence and size in the report; the owner decides.
