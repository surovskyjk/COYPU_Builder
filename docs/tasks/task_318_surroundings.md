# T-318: Surroundings one wants to look at

**Milestone:** Phase 4, presentation. **Depends on:** T-245, T-279, T-306. **ADRs:** 0025, 0026. **Closes:** F451, F408, F410.
In the presentation look the grass reads as camouflage from above, buildings are blocks without windows, trees are plain lumps, and shrubs drawn as tall as trees look like eggs. The user sees this from the cab and, soon, through a headset, where the ground and the trees fill most of the picture.

## Contract, in this order (cut from the end)

1. **Ground.** Grass without a visible repeat or camouflage from 2 m to 2 km: two scales of colour, a soft change by slope and by distance, dry and fresh tones by position; bare soil on steep cuttings; field and meadow tones from the land-use areas of the context data where they exist. No pattern may move when the render origin moves (F408).
2. **Trees and shrubs.** Low poly as decided, but with a believable outline: at least four broadleaf and two conifer forms and three shrub forms, a trunk with branches, leaf clumps with holes in their outline, a colour that varies by tree, light through the crown. A shrub never grows as tall as a tree. Far trees are flat pictures made from the same models, without a visible jump.
3. **Buildings.** Walls with rows of windows by floor (about 3 m each) and a door side toward the street, a plinth, eaves; hipped and gabled roofs with a tile colour where the shape of the plan allows, flat roofs with a parapet otherwise; facade colours in a quiet range, chosen by the building's number so that they stay. Windows reflect the sky by day; some are lit in the evening. All in one material from the position on the wall, no picture files.
4. **Water, roads and paths** of the context: water with a slight flow and sky reflection, asphalt and gravel by the road's class, kerbs and centre lines only where the data name them.
5. **F410.** The track of the sample project disappears under the grass about 60 m behind station 15 997 m. Find out whether the terrain stands above the rails there; if so, the ground is cut under a track without a built corridor for the view only, as the drape already does elsewhere, and the user is told that the terrain lies above the line.

## Limits

- No downloaded file. The engineering look stays as it is, but for faults that both share.
- Budgets at 1280 × 800 on this PC over the example with buildings and 5 000 trees: at most 1.5 ms of GPU time more than today, no more draw calls than today plus 10. In VR the cheap versions apply and ADR 0026 §5 holds: no screen reading, no transparent layers over large areas, alpha to coverage or hard edges for leaves.
- Streaming, picking, shadows, X-ray, glTF export and offline rendering keep working.
- Vehicles belong to T-310, track and structures to nobody in this batch: leave both alone.

## Acceptance criteria

1. Captures before and after, same cameras: from the cab, from a meadow at eye height, from 60 m above, from 800 m above, in a street, in the evening. On one sheet, judged one by one.
2. Unit tests: window rows by height, the choice of a roof by plan, the same look after a move of the render origin, counts and budgets.
3. Chapter 28 of the manual (en, cs) where it describes the look.

## As built
