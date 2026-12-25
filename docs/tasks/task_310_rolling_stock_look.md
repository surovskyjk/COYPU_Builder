# T-310: Rolling stock that looks real

**Milestone:** Phase 4, presentation. **Depends on:** T-276, T-295, T-301. **ADRs:** 0025, 0026.
The user asks for better graphics of the vehicles. Today (capture `vehicles_1280`): good proportions, but windows are opaque slabs, paint is one flat colour, the destination display shows bars instead of a text, lamps are white rectangles, sides have no depth, and roofs carry plain boxes. It reads as a toy at 10 m.

## Contract, in this order (cut from the end)

1. **Glass and what is behind it.** Windows see through, with a slight tint and reflection. Behind them near the camera: floor, seats in rows, poles and handrails, a driver's desk and seat, ceiling light strips lit in the evening. Farther away a cheap stand-in so that a window is never a hole.
2. **Surface.** Paint with a clear coat, thin joints between panels, door leaves with rubber edges and a step, window frames, a dirt gradient toward the bottom, matt roof, worn metal on couplers and wheel treads. One shared set of shaders and textures made in code or by the repository's own tool, not per vehicle.
3. **Faces.** Ends with a believable shape for each kind: the low-floor tram, the classic single-car tram, the multiple unit, the locomotive, the railcar, the bus and the trolleybus. Lamps with a housing and a lens; white ahead and red behind by the direction of travel; in the evening they light the track. Wipers, mirrors or cameras, a readable
   destination: the last stop of the run, else the vehicle's name.
4. **Running gear and roof.** Bogie frames with springs, brake discs and a gear case, seen between skirts; turning wheels as now; gangway bellows that bend with the angle between cars; buffers and screw couplings or a centre coupler; cooling units, resistors and cable ducts on the roof; the pantograph's head touching the wire where a wire is.
5. **Freight wagons** with ribs, ladders, brake gear, lettering of a made-up number, and a load where it belongs (container, coal in the open wagon, timber on the flat one).
6. **Colours.** Six made-up liveries (none of a real operator) chosen in the vehicle's details, kept with the vehicle; the paint pattern follows the body's shape.

## Limits

- No operator, maker or product name, logo or livery; no downloaded file. The outer size, bogie distances and the swept envelope stay those of the vehicle's data: a test compares the body's bounds with them, and no part may leave the envelope the checks use, except mirrors, pantograph and couplers, as listed today.
- Budgets: at most 45 000 triangles and 14 draw calls for a car within 30 m, 9 000 and 6 within 150 m, 1 500 and 2 beyond. Twelve trains of three cars in one view add at most 2 ms of GPU time at 1280 × 800 on this PC. The VR look keeps no transparent layer over more than the windows themselves, and stays within ADR 0026 §5.
- X-ray, selection, ghosts, shadow, glTF export and offline rendering keep working with the new materials.

## Acceptance criteria

1. Unit tests: bounds against the vehicle data, the three levels' counts, lamps by direction and time of day, display text, the bellows' bend.
2. Captures of every kind at 1280 × 800, from 8 m at the front corner, from the side at 15 m, and in the evening; before and after on one sheet, judged one by one in the report. Frame time before and after.
3. Chapter 5 of the manual (en, cs) with a new picture.

## As built
