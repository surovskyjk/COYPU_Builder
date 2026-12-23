# T-290 — The track as it is built: rails over crossings, ballast width, bearers

**Milestone:** Phase 4, graphics. **Findings:** F395, F440, F418, F419, F397. **Depends on:** T-279, T-280. **ADRs:** 0006, 0021.

## Contract, in this order (cut from the end)

1. **Dashed rails over a crossing's panels (F395).** Find the cause first and prove it with pictures: likely a rail head under one pixel wide in a dark
   colour, and the edge of the strip or panel hiding the nearest rail. Then: the bright running band of T-279 on the rails of a crossing and of
   an embedded track, a short ramp between the road strip and the panel, and, if it is the pixel width, a least screen width for the head's top
   face at distance (in the shader, no work per frame). The rails read as two unbroken lines from 5 m to 150 m, from the side and from the cab.
2. **The ballast follows the section (F418).** The track's own mesh takes the width of its ballast shoulder from the section's track component (the
   sleeper's length plus the section's shoulder), so no sleeper end stands over the slope; a street track with grooved rails draws no ballast.
   With no section, the default is wide enough for the longest sleeper drawn.
3. **Sleepers outside an embedded crossing (F440)** end where the panel ends; none shows through the road.
4. **Turnout bearers (F419)** carry the fastenings of the section's type at each rail, and follow a section change without redrawing the junction by hand;
   the second track of a double section takes the section's types.

## Acceptance criteria

1. Unit tests on the arrays (widths by formula, no vertex of a sleeper outside the ballast's top, bearers' fastening counts).
2. Draw calls and vertices of the 15 km fixture before and after; the budget of about 700 draws in the VR proxy scene holds.
3. Captures: `level_crossing_1280`, a tram crossing, and a turnout from 5 m, before and after.
4. The track mesh is in exports: run the glTF and IFC export test files and the client's track and terrain live files.

## As built

- **The cause of the dashes (F395)** is the width of the head. At 1280 x 800 and a 70 degree view its 52 mm top, seen from the side at eye
  height, is 0.07 pixels high at 26 m and 0.002 at 150 m; from the cab it is 1.1 pixels wide at 26 m and 0.2 at 150 m. A junction's rails
  had no bright band either, and the panel's riser stood in front of the first rail.
- **The rail's shader** `track_rail.gdshader` replaces T-279's band texture on every rail a wheel runs on, the track's and a junction's
  (a check rail keeps the plain look). It moves the two edges of the head's top on the screen until the top is 1.6 pixels wide: the far edge up and
  the near one kept from the side, half each from along the track. It works in the vertex stage, for a perspective view, up to 800 m. T-279 kept the rail
  above level paving with `Z_CLIP_SCALE`, whose shift is far more than its 1 cm at 20 m and showed the rail's side through the panel; the
  shader pulls the rail towards the camera by 0.05 % of its distance instead. It keeps its look in the presentation style, and the project's own rail material still replaces it by name.
- **The ramp**: the road strip runs from its own surface to the panel's edge over its last 1.5 m, each side to its own corner, so the
  upright risers are gone.
- **The bed (F418)** is `TrackRange.ballast_half_width_m`: half the sleeper and the section's `ballast_shoulder`, or its `ballast_crown`, with
  the section's side slope; 0.2 m of shoulder without a section, so two tram tracks 3 m apart do not overlap. Grooved rails with no
  sleepers have none. Both sizes are on the wire with the ranges, so a change of the shoulder alone builds the track again.
- **The crossing's sleepers (F440)** were the junction's own bearers, drawn in the mode's default type on a track without any. `junction.mesh` has
  no bearers where the main track's range has no sleepers; the IFC export and the quantities keep them.
- **Bearer fastenings (F419)**: `junction_mesh.fastening_seats` gives one seat for each running rail on each bearer, on both sides or, where
  another rail stands within reach, on the free side; the reply's `seats_0` carries them and `track` the types. The client draws them
  in at most two `MultiMesh`es a junction, within 60 m of it. The bearers' top lies under the fastening, and the rail takes the
  section's height; its head and foot stay the junction's own.
- **The second track (F419)**: `track_detail.ranges_of` fills the stretches where a track has no section of its own from the double section that
  carries it, read at the feet of that region's ends. The corridors and the junctions read their types again after a change without spans that
  names another alignment.
- **Exports**: the glTF scene takes the new ballast. The IFC export has no swept ballast and changes only where a second track now takes its
  double section's types.
- **Cost**: the 18 km fixture's track mesh keeps its 219 surfaces and 587 264 vertices, and a 10 s cab run its frame time (1.7 ms median). A
  junction adds at most two draw calls, near the camera only.
- **Left out**: F397, the seam between a tunnel's rings, which the contract does not name.
