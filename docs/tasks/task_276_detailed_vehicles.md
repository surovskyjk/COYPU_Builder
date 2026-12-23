# T-276 — Detailed vehicles: bodies, bogies and pantographs instead of boxes (client, vehicle catalogue)

**Milestone:** Phase 4, presentation. **Depends on:** T-255. **ADRs:** 0007 (posing stays), 0025, 0026.
**Estimate:** medium to large, M–L.

## Context

A running train is a coloured box on two flat bogies. It is the thing the eye follows in playback and in the headset,
so it may be fairly detailed. The models are built in code from the vehicle's dimensions, original and generic: no real
product, no operator's livery or logo.

## Contract

1. **Archetypes.** A car's look is one of: `emu_end`, `emu_mid`, `dmu_railcar`, `loco_electric`, `loco_diesel`, `coach`,
   `wagon_covered`, `wagon_tank`, `wagon_container`, `wagon_open`, `tram_classic_end` (a high-floor four-axle tram with
   rounded ends), `tram_lowfloor_end`, `tram_lowfloor_mid`, `trolleybus`, `bus`, `service_car`. It is chosen by a new
   optional field of the catalogue's cars (`look`, with `cab_ends` and `pantographs`), else derived from the mode, the
   dimensions, the position in the set and the name's plain words. The spec files of the shared catalogue get the
   field; an unknown or absent value never fails.
2. **Bodies** are lofted from a cross-section profile (rounded roof, tumblehome, skirts) along the car with shaped cab
   ends (raked windscreen, rounded nose), sized exactly by the car's length, width, height and floor height. They have
   window bands with separate panes, doors with seams at realistic places, a contrasting stripe and roof colour made
   from the car's colour, head and tail lights that glow by the direction of travel, roof equipment (cooling units,
   resistors), couplers or gangways between cars, underframe boxes.
3. **Running gear.** Bogies with side frames, springs and brake discs where they can be seen; wheels with a tread and a
   flange that turn with the distance run (Jacobs bogies as today). Rubber tyres, steering front axle look for road modes.
4. **Pantograph and poles.** A pantograph on electric cars, raised to a fixed height below the contact wire's usual
   height, or to the wire's height if the scene has it near (no new backend call per frame); trolley poles on a trolleybus.
5. **Cost.** Meshes are built once per car type and shared; at most 12 000 triangles per car near, a second level under
   1 500 beyond about 80 m and a third under 200 beyond 300 m; at most 6 materials per car, shared across cars. Posing
   allocates nothing, as today. In the VR look the middle level is the nearest one.
6. **The cab view** still never shows the lead car's own body, and the picks, bounds and dimensions of tests stay as
   they are: the body fits its box within 1 mm except mirrors, couplers and the pantograph.

## Deliverables

`client/addons/coypu_viewport/scene/vehicles/` (new builder files beside the present ones), the catalogue field in
`coypu_kinematics.vehicle`, `coypu_io_coypu` and the DTO, `shared/catalogue/vehicles/*.json`,
`docs/data-contracts/vehicle-catalogue.md`, tests, a paragraph and a picture in the playback chapter.

## Acceptance criteria

1. Unit tests per archetype: bounds, triangle limits per level, closed or double-sided faces, no degenerate normals.
2. Shared meshes: a train of eight equal cars builds each mesh once. Wheels turn by distance over radius.
3. The existing vehicle, playback and cab tests pass. Every catalogue file loads.
4. A capture `vehicles_1280` with close-ups of a multiple unit, a locomotive with coaches, a classic tram, a low-floor
   tram, a trolleybus and a freight set, front three-quarter views in the Presentation look. Look critically: does each
   read as its kind at a glance?

## Out of scope

Interiors, imported vehicle models, doors that open.

## As built

- **Catalogue.** The cars of a set take three optional fields: `look`, `cab_ends` (`front`, `rear`, `both`, `none`)
  and `pantographs`. The backend carries them and never fails on them; `VehicleLook` reads them, and derives an absent
  or unknown one from the mode, the length, the place in the set and the plain words of the name. The shared catalogue
  has eleven sets: the three it had, and eight generic ones, so that every look can be seen: an electric unit, a
  locomotive with coaches, a freight train, a classic and a low-floor tram, a trolleybus, a bus and a service car.
- **Builder.** `VehicleModel.of(spec)` makes and caches four meshes per kind of car: the body, its details, the middle
  level and the far level. `VehicleShell` lofts the body from seven bands of a cross-section and shapes the noses,
  `VehicleShape` collects the faces by material, `VehicleWagons` draws the four wagons and `VehicleRunningGear` the
  bogies, wheels and tyres. Six materials with vertex colours are shared by all cars.
- **The box.** The body mesh fills its box within 1 mm. Skirts, underframe boxes, lamps, steps, half gangways and
  buffers stand outside it, in the mesh of details, together with the mirrors, couplers and the pantograph which the
  contract names.
- **Cost.** 3 180 to 11 028 triangles near, 408 to 990 in the middle, 24 to 64 far.
- **The wheels** turn by the lead station over the wheel's radius, taken in float64 and kept under one turn. The VR
  look starts at the middle level, whose wheels do not turn.
- **The pantograph** is raised to 5.48 m, 2 cm under the usual contact wire. It does not look for the scene's own
  wire.
- **The body's layer.** The car bodies shared their visual layer with the editing overlays of T-234, so a view with
  the overlays off drew no train, and a cab view with them on drew the lead car's own body. The bodies now have a
  layer of their own (bit 19).
- **Road vehicles** stand on two axles; the pose comes from the same trainset chain, so the front wheels do not steer.
- **Captures.** A shot of the capture tool may have a `vehicle` block: a set of the catalogue on the scenario's run
  and where the camera stands beside it. `vehicles_1280` has ten such shots.
