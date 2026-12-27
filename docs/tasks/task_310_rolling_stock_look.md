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

- **One surface for all.** Every opaque part of every vehicle is drawn by `vehicle_surface.gdshader`, every window by
  `vehicle_glass.gdshader`. What a face is made of (paint, rubber, tread, lamp, roof, ...) comes with its corners, so a car
  near the camera is one mesh for its body and one for its glass. No texture file is used; dirt, joints, ribs and lenses are
  computed. Cars of one kind share their meshes, and a car's colours are instance values.
- **Three levels**: details to 30 m, a middle one to 150 m, a plain one beyond. The windows of the last two are opaque and
  show a computed inside with seats and the far windows, so the VR look, which starts with the middle level, has no
  transparent layer at all.
- **Inside**: floor, seats, poles, a driver's desk and seat, and ceiling strips. The evening comes between 10° and 2° of the
  sun's height: the strips, the displays and the lamps rise with it, and one soft warm light goes ahead of the leading car
  (aimed lower on a road vehicle). No light falls out of the windows; it would take a light a car.
- **Faces**: white lamps ahead and red ones behind by the car's place in the set, wipers, mirrors and a display. It shows the
  last stop with a name, else the vehicle's name, in one line, then two, then cut with an ellipsis.
- **Gangways** bend: the bellows over the gap are one mesh whose corners the shader spreads between the two cars' ends.
- **The classic tram's** skirt hangs down between the wheels and arches over each of them.
- **Roofs** have a gutter where the wall ends, ribs, a seam at every fourth sheet and a darker, matt middle.
- **Wagons** have ladders, brake gear with a hand wheel, a made-up number and loads. The generic freight train got a sixth car,
  a flat wagon with timber, or that load would be in no set; its mass went from 410 t to 460 t.
- **Liveries**: `band`, `sweep`, `halves`, `ribbon`, `lined` and `slats`, drawn in the car's own axes over doors and nose alike.
  `trainset.set_livery` paints every car of a set, is kept with the vehicle in the project and can be undone. The application
  has no panel of a vehicle's details, so the choice is the **Livery** menu beside Compute runs on the Animate tab.
- **The pantograph** reaches to 2 cm under 5.5 m, as before: the usual wire. It does not follow a wire placed at another height.
- **Cost** at 1280 × 800 on this PC, median, before and after: a unit 8 m from the camera 2.47 and 2.59 ms a frame by day, 3.65
  and 3.78 ms in the evening. Twelve trams of three cars instead of one add 0.54 ms of GPU time seen from 90 m (0.52 before)
  and 0.11 ms from 220 m; equal cars are drawn as instances, so they add triangles and no draw calls.
- `vehicles_close_1280` takes every kind from the corner, from the side and in the evening. The coupled cars stand on an open
  stretch, seen from the sunny side and from beside their front corner, or the car ahead would hide them.
